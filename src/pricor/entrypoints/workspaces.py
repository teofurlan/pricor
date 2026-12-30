"""Private workspaces for the hosted demo: one SQLite database per visitor.

A visitor gets a random token, kept in an HttpOnly cookie and shown as a personal link
(`/app#w=<token>`, the token in the URL fragment so it never reaches a server log) to come back from another device. Requests to the data paths (imports,
memories, output format, preferences, sheets, suppliers) go to that visitor's own app over its own database; the
configuration, the sample lists and the web shell are public. The models are built once and
shared by every workspace (see `wiring.workspace_app_from_env`).

The token is a bearer secret: files and backups are named by its SHA-256, and it is never
logged. After every successful change the database is copied to the `WorkspaceBackup` before
the answer completes, so a server that restarts with an empty disk restores it on return.

More than one server may use the backup. Each request first compares the stored version with the
one the local file came from, and downloads it again if another server changed it. A change is
uploaded only over that version; otherwise it is refused (`workspace_conflict`).

A workspace without an account is deleted after 90 days without use (`ExpireAnonymousWorkspaces`).
Opening Pricor or changing something counts as use. `POST /workspace/delete` deletes a workspace,
and its account, at once. `POST /workspace/password` and `POST /workspace/google/link` change how
the account signs in; changing the password moves the workspace to a new token.

An account is created only with `terms_version`, the current version of the terms its owner
accepted, which is stored with the date. Without it `POST /workspace/sign-up` answers 422
`terms_required`; `POST /workspace/google` answers `{"status": "terms_required"}` for a Google
account that Pricor does not know yet, and the web app asks and sends the credential again.
"""

import asyncio
import hashlib
import json
import logging
import re
import secrets
import sqlite3
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Iterator
from contextlib import closing, contextmanager, suppress
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.workspace_accounts import (
    MAX_PASSWORD_LENGTH,
    MIN_PASSWORD_LENGTH,
    TERMS_VERSION,
    AccountEmailExistsError,
    AccountStoreUnavailableError,
    LastSignInMethodError,
    PasswordConfirmationRequiredError,
    StaleCredentialsError,
    WorkspaceAccountStore,
    WorkspaceAlreadyLinkedError,
    WorkspaceMovedError,
    hash_password,
    is_valid_email,
    normalize_email,
)
from pricor.workspaces.ports.google_auth import GoogleTokenVerifier, InvalidGoogleTokenError
from pricor.workspaces.ports.password_reset_mailer import PasswordResetDeliveryError, PasswordResetMailer
from pricor.workspaces.ports.workspace_backup import BackupConflictError, WorkspaceBackup

logger = logging.getLogger(__name__)


class WorkspaceRestoreError(Exception):
    """Raised when the stored copy of a workspace cannot be read, so it is not known to be missing."""


class WorkspaceBackupError(Exception):
    """Raised when saving a rotated workspace durably to backup fails."""


class WorkspaceBusyError(Exception):
    """Raised when a workspace is temporarily frozen during rotation and callers must retry."""


class WorkspaceDeletionError(Exception):
    """Raised when a workspace was revoked but one of its copies could not be deleted."""


class _WorkspaceRevokedError(Exception):
    """Internal signal that a workspace key was already revoked before it was frozen."""


class _ResetTokenInvalidError(Exception):
    """Internal signal to roll back a prepared workspace clone when a reset token became invalid."""

COOKIE_NAME = "pricor_workspace"
COOKIE_MAX_AGE = 365 * 24 * 60 * 60
DEFAULT_MAX_OPEN = 16
# First path segments that hold a visitor's data; everything else is public.
WORKSPACE_PREFIXES = frozenset(
    {
        "activity", "assistant", "compared-products", "imports", "memories", "output-format", "preferences",
        "sheets", "suppliers",
    }
)
_TOKEN = re.compile(r"^[A-Za-z0-9_-]{43}$")
_SAFE_HOST = re.compile(r"^[A-Za-z0-9.\-:\[\]]+$")
_READS = frozenset({"GET", "HEAD", "OPTIONS"})
_READ_ONLY_PATHS = frozenset({"/assistant/ask", "/compared-products/candidates/comments"})
_RESOLUTIONS = ("auto", "use_account", "link_current")
# Every password-reset request is answered this many seconds after it arrives (see `_dispatch_within`).
PASSWORD_RESET_WINDOW = 3.0
_CONFLICT_CODE = "workspace_conflict"
_CONFLICT_MESSAGE = "the workspace changed on another server; nothing was saved, please try again"


@dataclass(frozen=True)
class OpenWorkspace:
    app: ASGIApp
    close: Callable[[], None]


@dataclass
class _Entry:
    workspace: OpenWorkspace
    users: int = 0


@dataclass
class _Copy:
    """What this server knows about the local file of one workspace; it outlives the open entry."""

    lock: threading.Lock = field(default_factory=threading.Lock)  # one upload or check at a time
    version: int | None = None  # the stored version it came from; None: never stored, or unknown
    refused: bool = False  # it holds a change that was not stored: download again, never upload

    def matches(self, stored: int | None) -> bool:
        return not self.refused and stored == self.version


@dataclass
class _RestoreSlot:
    lock: threading.Lock = field(default_factory=threading.Lock)
    waiters: int = 0


@dataclass(frozen=True)
class Lease:
    key: str
    workspace: OpenWorkspace


def is_valid_token(token: str | None) -> bool:
    return token is not None and _TOKEN.fullmatch(token) is not None


def workspace_key(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


class WorkspaceRegistry:
    """Opens workspaces on demand, keeps at most `max_open` idle ones, and backs them up."""

    def __init__(
        self,
        directory: Path,
        open_workspace: Callable[[Path], OpenWorkspace],
        backup: WorkspaceBackup,
        max_open: int = DEFAULT_MAX_OPEN,
        clock: Callable[[], datetime] | None = None,
    ):
        if max_open < 1:
            raise ValueError("max_open must be at least 1")
        self._directory = Path(directory)
        self._open_workspace = open_workspace
        self._backup = backup
        self._max_open = max_open
        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._open: OrderedDict[str, _Entry] = OrderedDict()
        self._restoring: dict[str, _RestoreSlot] = {}
        # Lock order: a restore slot, then a copy's lock, then `_cond`. The bucket is never
        # called while `_cond` is held.
        self._copies: dict[str, _Copy] = {}
        self._freezing: set[str] = set()
        self._revoked_local: set[str] = set()
        self._unfinished_deletions: set[str] = set()  # revoked, but a copy is still stored
        self._is_revoked: Callable[[str], bool] | None = None
        self._clock = clock or (lambda: datetime.now(UTC))
        self._used_day: date | None = None
        self._used_keys: set[str] = set()  # workspaces already marked as used on `_used_day`

    def set_revocation_check(self, is_revoked: Callable[[str], bool]) -> None:
        self._is_revoked = is_revoked

    def _is_key_revoked(self, key: str) -> bool:
        return key in self._revoked_local or (
            self._is_revoked is not None and self._is_revoked(key)
        )

    def _path(self, key: str) -> Path:
        return self._directory / f"{key}.sqlite"

    def _copy(self, key: str) -> _Copy:
        return self._copies.setdefault(key, _Copy())

    def _forget_version(self, key: str) -> None:
        copy = self._copy(key)
        copy.version, copy.refused = None, False

    def create(self) -> str:
        """A new empty workspace, backed up at once so its link survives a restart."""
        token = secrets.token_urlsafe(32)
        lease = self._acquire(token, create=True)
        assert lease is not None  # a new token always opens
        try:
            self.backup_quietly(lease)
        finally:
            self.release(lease)
        return token

    def _freeze(self, key: str) -> None:
        """Refuse new users of a workspace and wait until the current ones are done with it."""
        with self._cond:
            while key in self._freezing:
                self._cond.wait()
            if self._is_key_revoked(key):
                raise _WorkspaceRevokedError("workspace is already revoked")
            self._freezing.add(key)
            while key in self._open and self._open[key].users > 0:
                self._cond.wait()
            in_flight_slot = self._restoring.get(key)
            if in_flight_slot is not None:
                in_flight_slot.waiters += 1

        # Wait for any concurrent `_restore` on `key` without holding `_cond` (deadlock-free).
        if in_flight_slot is not None:
            try:
                with in_flight_slot.lock:
                    pass
            finally:
                with self._cond:
                    in_flight_slot.waiters -= 1
                    if in_flight_slot.waiters == 0 and self._restoring.get(key) is in_flight_slot:
                        self._restoring.pop(key, None)

    def _unfreeze(self, key: str) -> None:
        with self._cond:
            self._freezing.discard(key)
            self._cond.notify_all()

    @contextmanager
    def freeze_and_clone(self, old_token: str) -> Iterator[str]:
        """Freeze `old_token`, drain active leases, clone & durably save a fresh token, and
        revoke/evict `old_token` only if the `with` block succeeds.

        On any exception before commit, unfreezes `old_token` cleanly and deletes the unused clone.
        Raises `WorkspaceRestoreError` if backup restore fails (never substituting an empty DB)
        or `WorkspaceBackupError` if durable backup of the new workspace fails.
        """
        if not is_valid_token(old_token):
            raise WorkspaceRestoreError("invalid workspace token")
        old_key = workspace_key(old_token)
        old_path = self._path(old_key)

        self._freeze(old_key)
        new_token = secrets.token_urlsafe(32)
        new_key = workspace_key(new_token)
        new_path = self._path(new_key)
        backup_saved = False

        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            has_old = self._make_current(old_key, old_path)
            if has_old:
                source = sqlite3.connect(old_path)
                target = sqlite3.connect(new_path)
                try:
                    source.backup(target)
                finally:
                    target.close()
                    source.close()
                try:
                    with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
                        copy = Path(scratch) / "copy.sqlite"
                        src = sqlite3.connect(new_path)
                        dst = sqlite3.connect(copy)
                        try:
                            src.backup(dst)
                        finally:
                            dst.close()
                            src.close()
                        self._copy(new_key).version = self._backup.save(new_key, copy, None)
                        backup_saved = True
                except Exception as error:
                    new_path.unlink(missing_ok=True)
                    raise WorkspaceBackupError("failed to persist cloned workspace") from error
            else:
                # Confirmed absent locally and in reachable backup: initialize a fresh empty workspace.
                lease = self._acquire(new_token, create=True)
                assert lease is not None
                try:
                    self.save(lease)
                    backup_saved = True
                except Exception as error:
                    self.release(lease)
                    self._discard_workspace(new_key)
                    raise WorkspaceBackupError("failed to persist fresh workspace") from error
                self.release(lease)

            yield new_token
        except BaseException:
            self._discard_workspace(new_key, delete_backup=backup_saved)
            self._unfreeze(old_key)
            raise
        else:
            self._evict_revoked_old(old_key, old_path)

    def _close_revoked(self, key: str) -> None:
        """Close a frozen workspace for good: from here on nobody can open it."""
        with self._cond:
            self._revoked_local.add(key)
            entry = self._open.pop(key, None)
            self._freezing.discard(key)
            self._cond.notify_all()
        if entry is not None:
            entry.workspace.close()

    def _evict_revoked_old(self, old_key: str, old_path: Path) -> None:
        self._close_revoked(old_key)
        try:
            old_path.unlink(missing_ok=True)
            self._forget_version(old_key)
        except OSError:
            pass
        # The account already points at the clone, so nothing can open this copy again.
        self._delete_backup(old_key)

    def deletion_unfinished(self, token: str) -> bool:
        """Whether an earlier `delete` revoked this workspace but left a copy behind."""
        return workspace_key(token) in self._unfinished_deletions

    def delete(self, token: str, revoke: Callable[[], None]) -> None:
        """Delete a workspace for good; `revoke` durably records that its token no longer works.

        When `revoke` fails nothing is lost and its error is raised. After it, a copy that cannot
        be deleted raises `WorkspaceDeletionError`: nobody can open the workspace any more, and
        calling this again deletes what is left (or the expiry of unused workspaces does).
        Raises `_WorkspaceRevokedError` for a workspace revoked by anything else, such as a
        password reset: its account lives on in another one.
        """
        key = workspace_key(token)
        if key not in self._unfinished_deletions:
            self._freeze(key)
            try:
                revoke()
            except BaseException:
                self._unfreeze(key)
                raise
            self._unfinished_deletions.add(key)
            self._close_revoked(key)
        failure: Exception | None = None
        for remove in (lambda: self._remove_local(key), lambda: self._backup.delete(key)):
            try:
                remove()
            except Exception as error:
                logger.warning("deleted workspace copy not removed (%s)", type(error).__name__)
                failure = error
        if failure is not None:
            raise WorkspaceDeletionError("a copy of the workspace could not be deleted") from failure
        self._unfinished_deletions.discard(key)

    def _remove_local(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)
        self._forget_version(key)

    def _discard_workspace(self, key: str, *, delete_backup: bool = False) -> None:
        to_close: OpenWorkspace | None = None
        with self._cond:
            entry = self._open.get(key)
            if entry is not None and entry.users == 0:
                del self._open[key]
                to_close = entry.workspace
        if to_close is not None:
            to_close.close()
        try:
            self._remove_local(key)
        except OSError:
            pass
        if delete_backup:
            self._delete_backup(key)

    def _delete_backup(self, key: str) -> None:
        """Delete the copy of a workspace nobody can open; a failure only leaves a warning."""
        try:
            self._backup.delete(key)
        except Exception as error:
            logger.warning(
                "failed to delete discarded workspace backup (%s)",
                type(error).__name__,
            )

    def forget_local(self, key: str) -> None:
        """Drop this server's copy of a workspace whose backup was deleted, unless it is in use."""
        with self._cond:
            entry = self._open.get(key)
            if (entry is not None and entry.users > 0) or key in self._restoring or key in self._freezing:
                return
            if entry is not None:
                del self._open[key]
                entry.workspace.close()
            try:
                self._remove_local(key)
            except OSError as error:
                logger.warning("local workspace copy not deleted (%s)", type(error).__name__)

    def _mark_used(self, lease: Lease) -> None:
        """Record in the backup, once a day, that the workspace was used."""
        today = self._clock().date()
        with self._lock:
            if self._used_day != today:
                self._used_day = today
                self._used_keys.clear()
            if lease.key in self._used_keys:
                return
        try:
            # A copy that was stored and is gone was deleted by another server: not uploaded again.
            if not self._backup.touch(lease.key) and self._copy(lease.key).version is None:
                self.save(lease)  # its first backup failed
        except Exception as error:
            logger.warning("workspace use not recorded (%s)", type(error).__name__)
            return
        with self._lock:
            if self._used_day == today:
                self._used_keys.add(lease.key)

    def exists(self, token: str | None) -> bool:
        """Whether the visitor's workspace is there; asking counts as using it.

        Raises `WorkspaceRestoreError` when the backup cannot tell.
        """
        lease = self.acquire(token)
        if lease is None:
            return False
        try:
            self._mark_used(lease)
        finally:
            self.release(lease)
        return True

    def is_empty(self, token: str | None) -> bool:
        lease = self.acquire(token)
        if lease is None:
            return True
        try:
            path = self._path(lease.key)
            if not path.is_file():
                return True
            with closing(sqlite3.connect(path)) as conn:
                tables = {
                    row[0]
                    for row in conn.execute(
                        "SELECT name FROM sqlite_master WHERE type = 'table'"
                    ).fetchall()
                }
                for table in (
                    "sessions", "plans", "memories", "output_format", "supplier_markups", "store_links",
                    "compared_products",
                ):
                    if table in tables:
                        count = conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
                        if count > 0:
                            return False
            return True
        finally:
            self.release(lease)

    @contextmanager
    def lease(self, token: str | None) -> Iterator[OpenWorkspace | None]:
        """The open workspace for `token` while the block runs (never closed meanwhile), or None."""
        held = self.acquire(token)
        try:
            yield held.workspace if held is not None else None
        finally:
            if held is not None:
                self.release(held)

    def acquire(self, token: str | None) -> Lease | None:
        """The open workspace for `token` (restored from the backup if needed), or None."""
        if not is_valid_token(token):
            return None
        assert token is not None
        return self._acquire(token, create=False)

    def _acquire(self, token: str, *, create: bool) -> Lease | None:
        key = workspace_key(token)
        path = self._path(key)
        if not create and not self._refresh(key, path):
            return None
        with self._cond:
            if not create and key in self._freezing:
                raise WorkspaceBusyError("workspace is rotating; retry shortly")
            if not create and self._is_key_revoked(key):
                return None
            entry = self._open.get(key)
            if entry is not None:
                self._open.move_to_end(key)
                entry.users += 1
                self._evict_idle()
                return Lease(key, entry.workspace)
            self._directory.mkdir(parents=True, exist_ok=True)
            if create or (path.is_file() and key not in self._restoring):
                entry = _Entry(self._open_workspace(path))
                self._open[key] = entry
                self._open.move_to_end(key)
                entry.users += 1
                self._evict_idle()
                return Lease(key, entry.workspace)
            slot = self._restoring.get(key)
            if slot is None:
                slot = _RestoreSlot()
                self._restoring[key] = slot
            slot.waiters += 1

        try:
            with slot.lock:
                with self._cond:
                    if key in self._freezing:
                        raise WorkspaceBusyError("workspace is rotating; retry shortly")
                    if self._is_key_revoked(key):
                        return None
                    entry = self._open.get(key)
                    if entry is not None:
                        self._open.move_to_end(key)
                        entry.users += 1
                        self._evict_idle()
                        return Lease(key, entry.workspace)
                with self._copy(key).lock:
                    restored = path.is_file() or self._download(key, path)
                with self._cond:
                    if self._is_key_revoked(key):
                        path.unlink(missing_ok=True)
                        return None
                    if key in self._freezing:
                        raise WorkspaceBusyError("workspace is rotating; retry shortly")
                    if not restored:
                        return None
                    entry = self._open.get(key)
                    if entry is None:
                        entry = _Entry(self._open_workspace(path))
                        self._open[key] = entry
                    self._open.move_to_end(key)
                    entry.users += 1
                    self._evict_idle()
                    return Lease(key, entry.workspace)
        finally:
            with self._cond:
                slot.waiters -= 1
                if slot.waiters == 0 and self._restoring.get(key) is slot:
                    self._restoring.pop(key, None)
                    if not path.is_file():
                        self._copies.pop(key, None)  # any well-formed cookie gets here

    def _refresh(self, key: str, path: Path) -> bool:
        """Drop the local file when another server changed or deleted the workspace, so that it is
        downloaded again. False when it was deleted.
        """
        with self._cond:
            if key in self._freezing:
                raise WorkspaceBusyError("workspace is rotating; retry shortly")
            # Without a local file, or while one is being downloaded, there is nothing to compare.
            if self._is_key_revoked(key) or key in self._restoring or not path.is_file():
                return True
        copy = self._copy(key)
        try:
            if copy.matches(self._backup.version(key)):
                return True
            # This server's own upload changes the version too: wait for it and ask again.
            with copy.lock:
                stored = self._backup.version(key)
                return copy.matches(stored) or self._drop_outdated(key, deleted=stored is None)
        except (WorkspaceBusyError, WorkspaceRestoreError):
            raise
        except Exception as error:
            logger.warning("workspace version not checked (%s)", type(error).__name__)
            if copy.refused:
                raise WorkspaceRestoreError("workspace backup could not be reached") from error
            return True

    def _drop_outdated(self, key: str, *, deleted: bool) -> bool:
        """Close and remove an outdated local file, unless somebody is using it."""
        with self._cond:
            if key in self._restoring or key in self._freezing:
                return True  # the caller waits for it, or is refused, when it opens the workspace
            entry = self._open.get(key)
            if entry is not None and entry.users > 0:
                if deleted:
                    return False
                raise WorkspaceBusyError("workspace changed on another server; retry shortly")
            self._close_and_remove(key)
        return not deleted

    def _close_and_remove(self, key: str) -> None:
        """Remove an idle local file; the caller holds `_cond`."""
        entry = self._open.pop(key, None)
        if entry is not None:
            entry.workspace.close()
        self._remove_local(key)

    def _make_current(self, key: str, path: Path) -> bool:
        """Leave at `path` the stored copy of a frozen workspace; False when there is none."""
        copy = self._copy(key)
        with copy.lock:
            try:
                stored = self._backup.version(key)
            except Exception as error:
                raise WorkspaceRestoreError("workspace backup could not be reached") from error
            if path.is_file() and copy.matches(stored):
                return True
            with self._cond:
                self._close_and_remove(key)
            return self._download(key, path)

    def _download(self, key: str, path: Path) -> bool:
        """Restore the stored copy, holding its lock; False when there is none."""
        try:
            version = self._backup.restore(key, path)
        except Exception as error:
            logger.warning("workspace restore failed (%s)", type(error).__name__)
            path.unlink(missing_ok=True)
            raise WorkspaceRestoreError("workspace backup could not be reached") from error
        if version is None:
            path.unlink(missing_ok=True)
        copy = self._copy(key)
        copy.version, copy.refused = version, False
        return path.is_file()

    def release(self, lease: Lease) -> None:
        with self._cond:
            entry = self._open.get(lease.key)
            if entry is not None:
                entry.users -= 1
                if entry.users == 0:
                    self._cond.notify_all()
            self._evict_idle()

    def _evict_idle(self) -> None:
        for key in list(self._open):
            if len(self._open) <= self._max_open:
                return
            entry = self._open[key]
            if entry.users == 0:
                del self._open[key]
                entry.workspace.close()

    def save(self, lease: Lease) -> None:
        """Copy the workspace database (SQLite backup API) and hand the copy to the backup.

        Raises `BackupConflictError` when the stored copy is not the one this file came from.
        """
        copy = self._copy(lease.key)
        with copy.lock, tempfile.TemporaryDirectory(dir=self._directory) as scratch:
            if copy.refused or self._is_key_revoked(lease.key):
                raise BackupConflictError("the local copy of the workspace is out of date")
            snapshot = Path(scratch) / "copy.sqlite"
            source = sqlite3.connect(self._path(lease.key))
            target = sqlite3.connect(snapshot)
            try:
                source.backup(target)
            finally:
                target.close()
                source.close()
            try:
                copy.version = self._backup.save(lease.key, snapshot, copy.version)
            except BackupConflictError:
                copy.refused = True
                raise

    def backup_quietly(self, lease: Lease) -> None:
        """`save`, but an unreachable backup only leaves a warning; a conflict is still raised."""
        try:
            self.save(lease)
        except BackupConflictError:
            raise
        except Exception as error:
            logger.warning(
                "workspace backup failed (%s); the change is kept on this server only",
                type(error).__name__,
            )

    def close_all(self) -> None:
        with self._lock:
            entries = list(self._open.values())
            self._open.clear()
        for entry in entries:
            entry.workspace.close()


def _scheme(request: Request) -> str:
    raw = request.headers.get("x-forwarded-proto", "")
    forwarded = raw.split(",")[-1].strip().lower() if raw else ""
    if forwarded in ("http", "https"):
        return forwarded
    return request.url.scheme if request.url.scheme in ("http", "https") else "http"


def _with_cookie(response: Response, token: str, request: Request) -> Response:
    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=COOKIE_MAX_AGE,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_scheme(request) == "https",
    )
    return response


def _clear_cookie(response: Response, request: Request) -> Response:
    response.delete_cookie(
        COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="lax",
        secure=_scheme(request) == "https",
    )
    return response


def _not_found() -> JSONResponse:
    return JSONResponse(
        {"error": {"code": "workspace_not_found", "message": "this workspace link does not exist"}},
        status_code=404,
    )


def _workspace_required() -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": "workspace_required",
                "message": "open the app first to get a private workspace",
            }
        },
        status_code=401,
    )


def _unsupported_media_type() -> JSONResponse:
    return JSONResponse(
        {
            "error": {
                "code": "unsupported_media_type",
                "message": "send the token as a JSON body (Content-Type: application/json)",
            }
        },
        status_code=415,
    )


def _no_store(response: Response) -> Response:
    response.headers["Cache-Control"] = "no-store"
    return response


def _link(request: Request, token: str) -> str:
    host = request.headers.get("host") or request.url.netloc
    return f"{_scheme(request)}://{host}/app#w={token}"


def _reset_origin(request: Request, public_url: str | None) -> str:
    if public_url:
        return public_url.rstrip("/")
    raw_host = (request.headers.get("host") or "").strip()
    host = raw_host if raw_host and _SAFE_HOST.fullmatch(raw_host) else request.url.netloc
    return f"{_scheme(request)}://{host}"


def _dispatch_password_reset(
    accounts: WorkspaceAccountStore,
    email: str,
    origin: str,
    mailer: PasswordResetMailer,
) -> None:
    try:
        raw_token = accounts.create_password_reset_token(email)
    except AccountStoreUnavailableError:
        logger.warning("account store unavailable during password reset request")
        return
    if raw_token is None:
        return
    # Keep the raw reset token in the URL fragment so it never reaches access logs or Referer headers.
    reset_url = f"{origin}/ingresar#reset={raw_token}"
    try:
        mailer.send_password_reset(email, reset_url)
    except PasswordResetDeliveryError:
        try:
            accounts.revoke_password_reset_token(raw_token)
        except AccountStoreUnavailableError:
            logger.warning("account store unavailable while revoking undelivered reset token")
        logger.warning("password reset email delivery failed")


# Deliveries slower than the window keep running after the response; holding a reference keeps the
# task from being garbage-collected before it ends.
_late_dispatches: set[asyncio.Future[None]] = set()


def _dispatch_finished(task: asyncio.Future[None]) -> None:
    _late_dispatches.discard(task)
    if not task.cancelled() and task.exception() is not None:
        logger.warning("password reset dispatch failed (%s)", type(task.exception()).__name__)


async def _dispatch_within(
    window: float,
    dispatch: Callable[[], None],
    *,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> None:
    """Run `dispatch` while the request is open, and return `window` seconds after starting.

    Cloud Run with request-based CPU only runs code while a request is open, so the email has to
    leave before the response, not in a task that runs after it (#109). Every request takes the same
    `window`, whether or not the account exists and however fast SMTP answers, so the timing does
    not reveal which emails have accounts. A delivery slower than the window keeps running after
    the response, without the CPU guarantee.
    """
    clock = clock or asyncio.get_running_loop().time
    deadline = clock() + window
    task = asyncio.ensure_future(run_in_threadpool(dispatch))
    _late_dispatches.add(task)
    task.add_done_callback(_dispatch_finished)
    await asyncio.wait({task}, timeout=window)
    remaining = deadline - clock()
    if remaining > 0:
        await sleep(remaining)


def _confirm_reset_and_rotate(
    registry: WorkspaceRegistry,
    accounts: WorkspaceAccountStore,
    raw_token: str,
    new_password_hash: str,
) -> tuple[str, str | None]:
    """Atomically clone, rotate, update password, and durably revoke the old workspace."""
    peeked = accounts.peek_password_reset_token(raw_token)
    if peeked is None:
        return ("invalid", None)
    current_token = peeked.token
    for _ in range(3):
        try:
            with registry.freeze_and_clone(current_token) as new_token:
                completed = accounts.complete_password_reset(
                    raw_token,
                    new_password_hash,
                    expected_old_token=current_token,
                    new_token=new_token,
                )
                if completed is None:
                    raise _ResetTokenInvalidError()
                return ("ok", current_token)
        except WorkspaceMovedError as moved:
            current_token = moved.current_token
            continue
        except _WorkspaceRevokedError:
            refreshed = accounts.peek_password_reset_token(raw_token)
            if refreshed is None:
                return ("invalid", None)
            if refreshed.token != current_token:
                current_token = refreshed.token
                continue
            raise WorkspaceRestoreError("account workspace was revoked before reset completed")
        except _ResetTokenInvalidError:
            return ("invalid", None)
    raise WorkspaceRestoreError("account workspace kept moving during reset")


def _change_password(
    registry: WorkspaceRegistry,
    accounts: WorkspaceAccountStore,
    email: str,
    new_password: str,
    credential_version: str | None,
) -> bool:
    """Change a password as a reset does: the work moves to a new token and the old one is revoked,
    so no other browser stays signed in. False when the account changed in the meantime."""
    ticket = accounts.create_password_reset_token(
        email, expected_credential_version=credential_version
    )
    if ticket is None:
        return False
    try:
        outcome, _ = _confirm_reset_and_rotate(
            registry, accounts, ticket, hash_password(new_password)
        )
    except BaseException:
        with suppress(AccountStoreUnavailableError):
            accounts.revoke_password_reset_token(ticket)
        raise
    return outcome == "ok"


def _is_json(request: Request) -> bool:
    media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    return media_type == "application/json"


def _error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status_code)


def _invalid_credentials() -> JSONResponse:
    return _error_response(401, "invalid_credentials", "invalid email or password")


def _workspace_busy() -> JSONResponse:
    response = _error_response(
        503,
        "workspace_busy",
        "workspace is temporarily busy; please retry",
    )
    response.headers["Retry-After"] = "1"
    return _no_store(response)


def _workspace_unavailable() -> JSONResponse:
    return _no_store(
        _error_response(
            503,
            "workspace_unavailable",
            "workspace storage is temporarily unavailable; please retry",
        )
    )


def _workspace_conflict() -> JSONResponse:
    return _no_store(_error_response(409, _CONFLICT_CODE, _CONFLICT_MESSAGE))


def _conflict_event() -> bytes:
    """The same refusal as a last line of a progress stream, whose status is already sent."""
    event = {
        "type": "error",
        "status": 409,
        "error": {"code": _CONFLICT_CODE, "message": _CONFLICT_MESSAGE},
    }
    return (json.dumps(event) + "\n").encode("utf-8")


async def _read_json_object(request: Request) -> tuple[dict[str, Any] | None, JSONResponse | None]:
    if not _is_json(request):
        return None, _no_store(_unsupported_media_type())
    try:
        body = await request.json()
    except ValueError:
        body = None
    if not isinstance(body, dict):
        return None, _no_store(_error_response(422, "invalid_input", "expected a JSON object"))
    return body, None


def _validate_new_password(password: Any) -> str | None:
    if not isinstance(password, str):
        return "password must be a string"
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"password must be at least {MIN_PASSWORD_LENGTH} characters"
    if len(password) > MAX_PASSWORD_LENGTH:
        return f"password must be at most {MAX_PASSWORD_LENGTH} characters"
    return None


def _workspace_body(
    request: Request, token: str, accounts: WorkspaceAccountStore | None
) -> dict[str, Any]:
    body: dict[str, Any] = {"link": _link(request, token)}
    if accounts is not None:
        email = accounts.get_account_email_by_workspace_key(workspace_key(token))
        if email is not None:
            body["account"] = {
                "email": email,
                "sign_in_methods": accounts.sign_in_methods(workspace_key(token)),
            }
    return body


def _workspace_changed() -> JSONResponse:
    return _error_response(
        409, "workspace_changed", "this browser now uses another workspace; reload and try again"
    )


def _named_workspace(request: Request, body: dict[str, Any]) -> str | JSONResponse:
    """The token of the workspace that both the cookie and the page mean, or a refusal.

    The page names the workspace it showed: another tab may have switched the cookie since.
    """
    token = request.cookies.get(COOKIE_NAME)
    if token is None or not is_valid_token(token):
        return _workspace_required()
    if body.get("token") != token:
        return _workspace_changed()
    return token


def _confirm_owner(
    accounts: WorkspaceAccountStore,
    google_verifier: GoogleTokenVerifier | None,
    key: str,
    password: str | None,
    credential: str | None,
) -> dict[str, str] | JSONResponse:
    """The proof that the account's owner is the one asking, or a refusal.

    A session left open is not enough: it takes the password or a new Google sign-in. A workspace
    without an account has no one else to ask, so the proof is empty.
    """
    password_account = accounts.get_password_by_workspace_key(key)
    google_account = accounts.get_by_workspace_key(key)
    if password_account is None and google_account is None:
        return {}
    if password and password_account is not None:
        verified = accounts.authenticate_password(password_account.email, password)
        if verified is None:
            return _invalid_credentials()
        return {"credential_version": verified.credential_version}
    if credential and google_account is not None and google_verifier is not None:
        try:
            identity = google_verifier.verify(credential)
        except InvalidGoogleTokenError as err:
            return _error_response(401, "invalid_google_token", str(err))
        if identity.sub != google_account.sub:
            return _error_response(
                403, "google_account_mismatch", "this workspace belongs to another Google account"
            )
        return {"google_sub": identity.sub}
    return _error_response(
        403, "confirmation_required", "confirm with the account's password or a new Google sign-in"
    )


async def _resolve_workspace_signin(
    request: Request,
    registry: WorkspaceRegistry,
    accounts: WorkspaceAccountStore,
    *,
    account_token: str | None,
    account_email: str,
    resolution: str,
    on_link: Callable[[str], None],
    on_switch: Callable[[str], None] | None = None,
) -> Response:
    current_token = request.cookies.get(COOKIE_NAME)
    if resolution == "use_account" and account_token is not None and account_token != current_token:
        if on_switch is not None:
            try:
                await run_in_threadpool(on_switch, account_token)
            except StaleCredentialsError:
                return _no_store(_invalid_credentials())
        response = JSONResponse(
            {
                "status": "switched",
                "link": _link(request, account_token),
                "account": {"email": account_email},
            }
        )
        return _no_store(_with_cookie(response, account_token, request))

    has_current = await run_in_threadpool(registry.exists, current_token)
    current_owned_by_other = False
    if has_current and current_token is not None:
        current_owner = await run_in_threadpool(
            accounts.get_account_email_by_workspace_key, workspace_key(current_token)
        )
        current_owned_by_other = (
            current_owner is not None
            and normalize_email(current_owner) != normalize_email(account_email)
        )

    if account_token is None or account_token == current_token or resolution == "link_current":
        if resolution == "link_current" and has_current and current_owned_by_other:
            return _no_store(
                _error_response(
                    409,
                    "workspace_already_linked",
                    "current workspace already belongs to another account",
                )
            )
        if not has_current or current_owned_by_other:
            current_token = await run_in_threadpool(registry.create)
        assert current_token is not None
        try:
            await run_in_threadpool(on_link, current_token)
        except StaleCredentialsError:
            return _no_store(_invalid_credentials())
        except PasswordConfirmationRequiredError as err:
            return _no_store(
                JSONResponse({"status": "password_required", "account": {"email": err.email}})
            )
        except WorkspaceAlreadyLinkedError:
            return _no_store(
                _error_response(
                    409,
                    "workspace_already_linked",
                    "current workspace already belongs to another account",
                )
            )
        response = JSONResponse(
            {
                "status": "linked",
                "link": _link(request, current_token),
                "account": {"email": account_email},
            }
        )
        return _no_store(_with_cookie(response, current_token, request))

    if (
        resolution == "use_account"
        or not has_current
        or current_owned_by_other
        or await run_in_threadpool(registry.is_empty, current_token)
    ):
        if on_switch is not None:
            try:
                await run_in_threadpool(on_switch, account_token)
            except StaleCredentialsError:
                return _no_store(_invalid_credentials())
        response = JSONResponse(
            {
                "status": "switched",
                "link": _link(request, account_token),
                "account": {"email": account_email},
            }
        )
        return _no_store(_with_cookie(response, account_token, request))

    assert current_token is not None
    return _no_store(
        JSONResponse(
            {
                "status": "conflict",
                "link": _link(request, current_token),
                "account": {"email": account_email},
            }
        )
    )


def install_workspace_routes(
    app: FastAPI,
    registry: WorkspaceRegistry,
    accounts: WorkspaceAccountStore | None = None,
    google_verifier: GoogleTokenVerifier | None = None,
    mailer: PasswordResetMailer | None = None,
    public_url: str | None = None,
    password_reset_window: float = PASSWORD_RESET_WINDOW,
) -> None:
    if accounts is not None:
        registry.set_revocation_check(accounts.is_workspace_revoked)

    @app.exception_handler(WorkspaceBusyError)
    async def _handle_workspace_busy(request: Request, exc: WorkspaceBusyError) -> Response:
        return _workspace_busy()

    @app.exception_handler(AccountStoreUnavailableError)
    async def _handle_account_store_unavailable(
        request: Request, exc: AccountStoreUnavailableError
    ) -> Response:
        return _workspace_unavailable()

    @app.exception_handler(WorkspaceRestoreError)
    async def _handle_workspace_restore_error(
        request: Request, exc: WorkspaceRestoreError
    ) -> Response:
        return _workspace_unavailable()

    @app.get("/workspace")
    def workspace(request: Request) -> Response:
        token = request.cookies.get(COOKIE_NAME)
        if not registry.exists(token):
            token = registry.create()
        assert token is not None
        response = JSONResponse(_workspace_body(request, token, accounts))
        return _no_store(_with_cookie(response, token, request))

    @app.get("/workspace/current")
    def current(request: Request) -> Response:
        token = request.cookies.get(COOKIE_NAME)
        if token is None or not registry.exists(token):
            return _no_store(_not_found())
        return _no_store(JSONResponse(_workspace_body(request, token, accounts)))

    @app.post("/workspace/claim")
    async def claim(request: Request) -> Response:
        # JSON only: a cross-site form or text/plain POST is refused here, and a cross-site
        # application/json POST needs a CORS preflight that this app never grants.
        if not _is_json(request):
            return _no_store(_unsupported_media_type())
        try:
            body = await request.json()
        except ValueError:
            body = None
        token = body.get("token") if isinstance(body, dict) else None
        if not isinstance(token, str) or not await run_in_threadpool(registry.exists, token):
            return _no_store(_not_found())
        payload = await run_in_threadpool(_workspace_body, request, token, accounts)
        response = JSONResponse(payload)
        return _no_store(_with_cookie(response, token, request))

    @app.post("/workspace/sign-up")
    async def sign_up(request: Request) -> Response:
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        if accounts is None:
            return _no_store(
                _error_response(404, "auth_unavailable", "accounts are not enabled on this server")
            )
        email_raw = body.get("email")
        if not isinstance(email_raw, str) or not is_valid_email(email_raw):
            return _no_store(_error_response(422, "invalid_input", "valid email is required"))
        pwd_error = _validate_new_password(body.get("password"))
        if pwd_error is not None:
            return _no_store(_error_response(422, "invalid_input", pwd_error))
        if body.get("terms_version") != TERMS_VERSION:
            return _no_store(
                _error_response(
                    422, "terms_required", "accept the current terms of use to create an account"
                )
            )
        password = str(body["password"])
        normalized = normalize_email(email_raw)

        current_token = request.cookies.get(COOKIE_NAME)
        has_current = await run_in_threadpool(registry.exists, current_token)
        target_token: str | None = None
        if has_current and current_token is not None:
            current_owner = await run_in_threadpool(
                accounts.get_account_email_by_workspace_key, workspace_key(current_token)
            )
            if current_owner is None or normalize_email(current_owner) == normalized:
                target_token = current_token

        # Pre-check before creating a new workspace so duplicate sign-ups never leave orphan DBs.
        existing_pwd = await run_in_threadpool(accounts.get_password_by_email, normalized)
        if existing_pwd is not None:
            return _no_store(
                _error_response(409, "email_in_use", "an account with this email already exists")
            )
        existing_google = await run_in_threadpool(accounts.get_google_by_email, normalized)
        if existing_google is not None and (
            target_token is None or existing_google.workspace_key != workspace_key(target_token)
        ):
            return _no_store(
                _error_response(409, "email_in_use", "an account with this email already exists")
            )

        if target_token is None:
            target_token = await run_in_threadpool(registry.create)

        try:
            created = await run_in_threadpool(
                accounts.create_password_account,
                normalized,
                password,
                target_token,
                terms_version=TERMS_VERSION,
            )
        except WorkspaceAlreadyLinkedError:
            # Another concurrent request claimed that anonymous workspace; allocate a clean one.
            fresh_token = await run_in_threadpool(registry.create)
            try:
                created = await run_in_threadpool(
                    accounts.create_password_account,
                    normalized,
                    password,
                    fresh_token,
                    terms_version=TERMS_VERSION,
                )
            except AccountEmailExistsError:
                return _no_store(
                    _error_response(409, "email_in_use", "an account with this email already exists")
                )
        except AccountEmailExistsError:
            return _no_store(
                _error_response(409, "email_in_use", "an account with this email already exists")
            )

        response = JSONResponse(
            {
                "status": "linked",
                "link": _link(request, created.token),
                "account": {"email": created.email},
            },
            status_code=201,
        )
        return _no_store(_with_cookie(response, created.token, request))

    @app.post("/workspace/sign-in")
    async def sign_in(request: Request) -> Response:
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        if accounts is None:
            return _no_store(
                _error_response(404, "auth_unavailable", "accounts are not enabled on this server")
            )
        email_raw = body.get("email")
        password_raw = body.get("password")
        if not isinstance(email_raw, str) or not email_raw.strip():
            return _no_store(_error_response(422, "invalid_input", "email must be a non-empty string"))
        if not isinstance(password_raw, str) or not password_raw:
            return _no_store(
                _error_response(422, "invalid_input", "password must be a non-empty string")
            )
        resolution = body.get("resolution", "auto")
        if resolution not in _RESOLUTIONS:
            return _no_store(
                _error_response(
                    422,
                    "invalid_input",
                    "resolution must be 'auto', 'use_account', or 'link_current'",
                )
            )

        account = await run_in_threadpool(accounts.authenticate_password, email_raw, password_raw)
        if account is None:
            return _no_store(_invalid_credentials())

        account_token = (
            account.token
            if await run_in_threadpool(registry.exists, account.token)
            else None
        )
        return await _resolve_workspace_signin(
            request,
            registry,
            accounts,
            account_token=account_token,
            account_email=account.email,
            resolution=resolution,
            on_link=lambda token: accounts.update_password_workspace(
                account.email,
                token,
                expected_credential_version=account.credential_version,
            ),
            on_switch=lambda token: accounts.assert_password_workspace_current(
                account.email,
                token,
                expected_credential_version=account.credential_version,
            ),
        )

    @app.post("/workspace/sign-out")
    async def sign_out(request: Request) -> Response:
        if not _is_json(request):
            return _no_store(_unsupported_media_type())
        response = JSONResponse({"status": "signed_out"})
        return _no_store(_clear_cookie(response, request))

    @app.post("/workspace/delete")
    async def delete_workspace(request: Request) -> Response:
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        password, credential = body.get("password"), body.get("credential")
        if not all(value is None or isinstance(value, str) for value in (password, credential)):
            return _no_store(
                _error_response(422, "invalid_input", "password and credential must be strings")
            )
        token = _named_workspace(request, body)
        if isinstance(token, JSONResponse):
            return _no_store(token)

        proof: dict[str, str] = {}
        if not registry.deletion_unfinished(token):
            if not await run_in_threadpool(registry.exists, token):
                return _no_store(_workspace_required())
            if accounts is not None:
                confirmed = await run_in_threadpool(
                    _confirm_owner, accounts, google_verifier, workspace_key(token), password, credential
                )
                if isinstance(confirmed, JSONResponse):
                    return _no_store(confirmed)
                proof = confirmed

        def revoke() -> None:
            if accounts is not None:
                accounts.delete_account(workspace_key(token), **proof)

        try:
            await run_in_threadpool(registry.delete, token, revoke)
        except (StaleCredentialsError, _WorkspaceRevokedError):
            return _no_store(_workspace_changed())
        except AccountStoreUnavailableError:
            return _no_store(
                _error_response(503, "delete_unavailable", "nothing was deleted; please try again")
            )
        except WorkspaceDeletionError:
            # The cookie stays, so the same request can finish the job.
            return _no_store(
                _error_response(
                    503,
                    "delete_incomplete",
                    "the workspace no longer opens, but a stored copy could not be deleted; "
                    "please try again",
                )
            )
        return _no_store(_clear_cookie(JSONResponse({"status": "deleted"}), request))

    @app.post("/workspace/password")
    async def set_password(request: Request) -> Response:
        """Change the password of the signed-in account, or create the first one."""
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        password, credential = body.get("password"), body.get("credential")
        if not all(value is None or isinstance(value, str) for value in (password, credential)):
            return _no_store(
                _error_response(422, "invalid_input", "password and credential must be strings")
            )
        pwd_error = _validate_new_password(body.get("new_password"))
        if pwd_error is not None:
            return _no_store(_error_response(422, "invalid_input", pwd_error))
        new_password = str(body["new_password"])
        token = _named_workspace(request, body)
        if isinstance(token, JSONResponse):
            return _no_store(token)
        if not await run_in_threadpool(registry.exists, token):
            return _no_store(_workspace_required())
        key = workspace_key(token)
        email = (
            await run_in_threadpool(accounts.get_account_email_by_workspace_key, key)
            if accounts is not None
            else None
        )
        if accounts is None or email is None:
            return _no_store(
                _error_response(409, "account_required", "this workspace has no account")
            )
        proof = await run_in_threadpool(
            _confirm_owner, accounts, google_verifier, key, password, credential
        )
        if isinstance(proof, JSONResponse):
            return _no_store(proof)

        has_password = await run_in_threadpool(accounts.get_password_by_workspace_key, key)
        try:
            if has_password is None:
                await run_in_threadpool(accounts.create_password_account, email, new_password, token)
            elif not await run_in_threadpool(
                _change_password,
                registry,
                accounts,
                has_password.email,
                new_password,
                proof.get("credential_version"),
            ):
                return _no_store(_workspace_changed())
        except (StaleCredentialsError, WorkspaceAlreadyLinkedError):
            return _no_store(_workspace_changed())
        except AccountEmailExistsError:
            return _no_store(
                _error_response(409, "email_in_use", "another account already uses this email")
            )
        except (
            WorkspaceRestoreError,
            WorkspaceBackupError,
            AccountStoreUnavailableError,
            WorkspaceBusyError,
        ):
            return _no_store(
                _error_response(
                    503, "password_unavailable", "the password was not changed; please try again"
                )
            )
        owner = await run_in_threadpool(accounts.get_password_by_email, email)
        if owner is None:
            return _no_store(_workspace_changed())
        payload = await run_in_threadpool(_workspace_body, request, owner.token, accounts)
        response = JSONResponse({"status": "created" if has_password is None else "changed", **payload})
        return _no_store(_with_cookie(response, owner.token, request))

    @app.post("/workspace/google/link")
    async def link_google(request: Request) -> Response:
        """Add Google as a second way into the signed-in account; it never opens another one."""
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        if google_verifier is None or accounts is None:
            return _no_store(
                _error_response(
                    404,
                    "google_auth_unavailable",
                    "Google sign-in is not configured on this server",
                )
            )
        password, credential = body.get("password"), body.get("credential")
        if not (isinstance(password, str) and password and isinstance(credential, str) and credential):
            return _no_store(
                _error_response(422, "invalid_input", "password and credential are required")
            )
        token = _named_workspace(request, body)
        if isinstance(token, JSONResponse):
            return _no_store(token)
        if not await run_in_threadpool(registry.exists, token):
            return _no_store(_workspace_required())
        account = await run_in_threadpool(
            accounts.get_password_by_workspace_key, workspace_key(token)
        )
        if account is None:
            return _no_store(_workspace_changed())
        verified = await run_in_threadpool(accounts.authenticate_password, account.email, password)
        if verified is None:
            return _no_store(_invalid_credentials())
        try:
            identity = await run_in_threadpool(google_verifier.verify, credential)
        except InvalidGoogleTokenError as invalid:
            return _no_store(_error_response(401, "invalid_google_token", str(invalid)))
        # One account has one email: a password reset moves the Google link by its email.
        if normalize_email(identity.email) != verified.email:
            return _no_store(
                _error_response(
                    409, "google_email_mismatch", "choose the Google account with the account's email"
                )
            )
        try:
            await run_in_threadpool(
                accounts.link_google_to_password_account,
                identity.sub,
                verified.email,
                token,
                expected_credential_version=verified.credential_version,
            )
        except (StaleCredentialsError, WorkspaceAlreadyLinkedError):
            return _no_store(_workspace_changed())
        payload = await run_in_threadpool(_workspace_body, request, token, accounts)
        return _no_store(JSONResponse({"status": "linked", **payload}))

    @app.post("/workspace/password-reset")
    async def request_password_reset(request: Request) -> Response:
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        if accounts is None:
            return _no_store(
                _error_response(404, "auth_unavailable", "accounts are not enabled on this server")
            )
        email_raw = body.get("email")
        if not isinstance(email_raw, str) or not is_valid_email(email_raw):
            return _no_store(_error_response(422, "invalid_input", "valid email is required"))
        normalized = normalize_email(email_raw)
        origin = _reset_origin(request, public_url)
        if mailer is None:
            logger.warning("password reset mailer is not configured; skipping delivery")
        else:
            # Unknown emails and slow or failed SMTP share the same response and timing.
            await _dispatch_within(
                password_reset_window,
                lambda: _dispatch_password_reset(accounts, normalized, origin, mailer),
            )
        return _no_store(JSONResponse({"status": "sent"}))

    @app.post("/workspace/password-reset/confirm")
    async def confirm_password_reset(request: Request) -> Response:
        body, err = await _read_json_object(request)
        if err is not None:
            return err
        assert body is not None
        if accounts is None:
            return _no_store(
                _error_response(404, "auth_unavailable", "accounts are not enabled on this server")
            )
        token_raw = body.get("token")
        if not isinstance(token_raw, str) or not token_raw.strip():
            return _no_store(_error_response(422, "invalid_input", "token must be a non-empty string"))
        pwd_error = _validate_new_password(body.get("password"))
        if pwd_error is not None:
            return _no_store(_error_response(422, "invalid_input", pwd_error))

        new_hash = await run_in_threadpool(hash_password, str(body["password"]))
        try:
            outcome, old_token = await run_in_threadpool(
                _confirm_reset_and_rotate, registry, accounts, token_raw.strip(), new_hash
            )
        except (
            WorkspaceRestoreError,
            WorkspaceBackupError,
            AccountStoreUnavailableError,
            WorkspaceBusyError,
        ):
            return _no_store(
                _error_response(
                    503,
                    "reset_unavailable",
                    "could not complete password reset right now; please try again",
                )
            )
        if outcome != "ok":
            return _no_store(
                _error_response(
                    400, "invalid_reset_token", "reset link is invalid or has expired"
                )
            )

        response: Response = JSONResponse({"status": "reset"})
        if old_token is not None and request.cookies.get(COOKIE_NAME) == old_token:
            response = _clear_cookie(response, request)
        return _no_store(response)

    @app.post("/workspace/google")
    async def google_sign_in(request: Request) -> Response:
        if not _is_json(request):
            return _no_store(_unsupported_media_type())
        if google_verifier is None or accounts is None:
            return _no_store(
                _error_response(
                    404,
                    "google_auth_unavailable",
                    "Google sign-in is not configured on this server",
                )
            )
        try:
            body = await request.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return _no_store(_error_response(422, "invalid_input", "expected a JSON object"))
        credential = body.get("credential")
        if not isinstance(credential, str) or not credential.strip():
            return _no_store(
                _error_response(422, "invalid_input", "credential must be a non-empty string")
            )
        resolution = body.get("resolution", "auto")
        if resolution not in _RESOLUTIONS:
            return _no_store(
                _error_response(
                    422,
                    "invalid_input",
                    "resolution must be 'auto', 'use_account', or 'link_current'",
                )
            )
        password = body.get("password")
        if password is not None and not isinstance(password, str):
            return _no_store(_error_response(422, "invalid_input", "password must be a string"))

        try:
            identity = await run_in_threadpool(google_verifier.verify, credential)
        except InvalidGoogleTokenError as err:
            return _no_store(_error_response(401, "invalid_google_token", str(err)))

        existing = await run_in_threadpool(accounts.get_by_sub, identity.sub)
        if existing is None:
            existing_pwd = await run_in_threadpool(accounts.get_password_by_email, identity.email)
            if existing_pwd is not None:
                if not password:
                    return _no_store(
                        JSONResponse(
                            {
                                "status": "password_required",
                                "account": {"email": existing_pwd.email},
                            }
                        )
                    )
                verified = await run_in_threadpool(
                    accounts.authenticate_password, existing_pwd.email, password
                )
                if verified is None:
                    return _no_store(_invalid_credentials())
                pwd_token = (
                    verified.token
                    if await run_in_threadpool(registry.exists, verified.token)
                    else None
                )
                return await _resolve_workspace_signin(
                    request,
                    registry,
                    accounts,
                    account_token=pwd_token,
                    account_email=verified.email,
                    resolution=resolution,
                    on_link=lambda token: accounts.link_google_to_password_account(
                        identity.sub,
                        verified.email,
                        token,
                        expected_credential_version=verified.credential_version,
                    ),
                    on_switch=lambda token: accounts.link_google_to_password_account(
                        identity.sub,
                        verified.email,
                        token,
                        expected_credential_version=verified.credential_version,
                    ),
                )

            if body.get("terms_version") != TERMS_VERSION:
                return _no_store(
                    JSONResponse(
                        {
                            "status": "terms_required",
                            "account": {"email": normalize_email(identity.email)},
                        }
                    )
                )

        if existing is not None and await run_in_threadpool(
            registry.exists, existing.token
        ):
            account_token: str | None = existing.token
        else:
            account_token = None

        return await _resolve_workspace_signin(
            request,
            registry,
            accounts,
            account_token=account_token,
            account_email=identity.email,
            resolution=resolution,
            on_link=lambda token: accounts.link(
                identity.sub,
                identity.email,
                token,
                allow_reassign=False,
                allow_unconfirmed_password_email=False,
                terms_version=TERMS_VERSION if existing is None else None,
            ),
        )

    @app.delete("/workspace/google")
    async def unlink_google(request: Request) -> Response:
        current_token = request.cookies.get(COOKIE_NAME)
        if not current_token or not await run_in_threadpool(registry.exists, current_token):
            return _no_store(_workspace_required())
        if accounts is not None:
            try:
                await run_in_threadpool(
                    accounts.unlink_by_workspace_key,
                    workspace_key(current_token),
                    needs_password=True,
                )
            except LastSignInMethodError:
                return _no_store(
                    _error_response(
                        409, "password_needed", "create a password before unlinking Google"
                    )
                )
        body = await run_in_threadpool(_workspace_body, request, current_token, accounts)
        return _no_store(JSONResponse({"account": None, **body}))


class WorkspaceDispatcher:
    """Sends data paths to the visitor's workspace app and everything else to the public app."""

    def __init__(
        self,
        public: ASGIApp,
        registry: WorkspaceRegistry,
        expire: Callable[[], None] | None = None,
    ):
        self.public = public
        self.registry = registry
        self.expire = expire

    def _uploading(self, lease: Lease, scope: Scope, receive: Receive, send: Send) -> Send:
        """A `send` that uploads a successful change before its answer is complete.

        The answer is held until then, so that a refused upload can be answered instead. A
        progress stream cannot wait: it gets a last error event.
        """
        held: list[Message] = []
        succeeded = streaming = saved = False

        async def relay(message: Message) -> None:
            nonlocal succeeded, streaming, saved
            if message["type"] == "http.response.start":
                succeeded = 200 <= message["status"] < 300
                content_type = Headers(raw=message.get("headers", [])).get("content-type", "")
                streaming = content_type.startswith("application/x-ndjson")
            if not succeeded or saved:
                await send(message)
                return
            last = message["type"] != "http.response.start" and not message.get("more_body", False)
            if not streaming:
                held.append(message)
            if last:
                saved = True
                try:
                    await run_in_threadpool(self.registry.backup_quietly, lease)
                except BackupConflictError:
                    if not streaming:
                        await _workspace_conflict()(scope, receive, send)
                        return
                    await send({**message, "more_body": True})
                    message = {"type": "http.response.body", "body": _conflict_event()}
                for earlier in held[:-1]:
                    await send(earlier)
                await send(message)
            elif streaming:
                await send(message)

        return relay

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self.expire is not None and scope["type"] == "http" and scope["path"] == "/warm-up":
            # Cloud Run only gives CPU while a request is open, and nobody waits for this one.
            await asyncio.gather(self.public(scope, receive, send), run_in_threadpool(self.expire))
            return
        if scope["type"] != "http" or scope["path"].lstrip("/").split("/", 1)[0] not in WORKSPACE_PREFIXES:
            await self.public(scope, receive, send)
            return
        token = Request(scope).cookies.get(COOKIE_NAME)
        try:
            lease = await run_in_threadpool(self.registry.acquire, token)
        except WorkspaceBusyError:
            await _workspace_busy()(scope, receive, send)
            return
        except (AccountStoreUnavailableError, WorkspaceRestoreError):
            await _workspace_unavailable()(scope, receive, send)
            return
        if lease is None:
            await _workspace_required()(scope, receive, send)
            return
        changes = scope["method"] not in _READS and scope["path"] not in _READ_ONLY_PATHS
        relay = self._uploading(lease, scope, receive, send) if changes else send

        try:
            await lease.workspace.app(scope, receive, relay)
        finally:
            # Synchronous on purpose: an awaited release would be skipped when the request is
            # cancelled, pinning the workspace open forever. It only takes a short lock.
            self.registry.release(lease)


def create_workspace_app(
    public: ApiDependencies,
    registry: WorkspaceRegistry,
    accounts: WorkspaceAccountStore | None = None,
    google_verifier: GoogleTokenVerifier | None = None,
    mailer: PasswordResetMailer | None = None,
    public_url: str | None = None,
    password_reset_window: float = PASSWORD_RESET_WINDOW,
    expire: Callable[[], None] | None = None,
) -> ASGIApp:
    """The public app (config, samples, web shell, workspace links) in front of the workspaces."""
    app = create_app(
        replace(public, workspaces=True),
        extra_routes=lambda app: install_workspace_routes(
            app,
            registry,
            accounts,
            google_verifier,
            mailer=mailer,
            public_url=public_url,
            password_reset_window=password_reset_window,
        ),
    )
    return WorkspaceDispatcher(app, registry, expire)
