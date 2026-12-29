"""Persistent mapping between Google / email-password accounts and private workspaces."""

import base64
import contextlib
import hashlib
import hmac
import logging
import re
import secrets
import sqlite3
import tempfile
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pricor.workspaces.ports.workspace_backup import NoWorkspaceBackup, WorkspaceBackup

logger = logging.getLogger(__name__)
events_logger = logging.getLogger("pricor.events")

ACCOUNT_BACKUP_KEY = "_accounts"

MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
RESET_TOKEN_TTL_SECONDS = 3600
_RESET_TOKEN_RETENTION_SECONDS = 24 * 3600

# OWASP-aligned interactive scrypt parameters fitting within 16 MiB RAM per hash.
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 5
_SCRYPT_DKLEN = 32
_SCRYPT_MAXMEM = 64 * 1024 * 1024

_FORBIDDEN_EMAIL_CHARS = frozenset(',;<>"()\\:[]')
_DOMAIN_LABEL_RE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class AccountEmailExistsError(Exception):
    """Raised when registering an email that already belongs to an existing account."""


class WorkspaceAlreadyLinkedError(Exception):
    """Raised when attaching a workspace that was deleted or that a different account owns."""


class LastSignInMethodError(Exception):
    """Raised when unlinking Google would leave an account without a way in."""


class PasswordConfirmationRequiredError(Exception):
    """Raised when linking an unlinked Google subject to an email with a password account."""

    def __init__(self, email: str) -> None:
        super().__init__("password confirmation required before linking Google")
        self.email = email


class WorkspaceMovedError(Exception):
    """Raised when an account moved to a different workspace before rotation completed."""

    def __init__(self, current_token: str) -> None:
        super().__init__("account workspace changed concurrently")
        self.current_token = current_token


class AccountBackupError(Exception):
    """Raised when durable persistence of a security-critical account change fails."""


class AccountLocalInstallError(AccountBackupError):
    """Raised when remote backup already published an update but local SQLite install failed."""


class AccountStoreUnavailableError(Exception):
    """Raised when account/revocation state cannot be restored or reconciled with backup."""


class StaleCredentialsError(Exception):
    """Raised when a password changed concurrently after authentication but before linking."""


@dataclass(frozen=True)
class LinkedAccount:
    """A Google account linked to a private workspace."""

    sub: str
    email: str
    token: str
    workspace_key: str


@dataclass(frozen=True)
class PasswordAccount:
    """An email/password account linked to a private workspace (never carries a password hash)."""

    email: str
    token: str
    workspace_key: str
    credential_version: str = ""


def normalize_email(raw: str) -> str:
    return raw.strip().lower()


def is_valid_email(raw: str) -> bool:
    if not isinstance(raw, str):
        return False
    if any(ord(ch) < 32 or ord(ch) == 127 for ch in raw):
        return False
    email = normalize_email(raw)
    if not email or len(email) > 254:
        return False
    if any(ch.isspace() or ch in _FORBIDDEN_EMAIL_CHARS for ch in email):
        return False
    if email.count("@") != 1:
        return False
    local, domain = email.split("@", 1)
    if not local or len(local) > 64 or not domain or "." not in domain:
        return False
    labels = domain.split(".")
    return len(labels) >= 2 and all(_DOMAIN_LABEL_RE.fullmatch(label) is not None for label in labels)


def hash_password(password: str, *, salt: bytes | None = None) -> str:
    """Hash a password with stdlib `hashlib.scrypt` in a self-describing format."""
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError(f"password must be at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > MAX_PASSWORD_LENGTH:
        raise ValueError(f"password must be at most {MAX_PASSWORD_LENGTH} characters")
    salt_bytes = salt if salt is not None else secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=_SCRYPT_N,
        r=_SCRYPT_R,
        p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM,
        dklen=_SCRYPT_DKLEN,
    )
    salt_b64 = base64.b64encode(salt_bytes).decode("ascii")
    dk_b64 = base64.b64encode(derived).decode("ascii")
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${salt_b64}${dk_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify `password` against an encoded `scrypt` hash in constant time."""
    if not isinstance(password, str) or not isinstance(stored_hash, str):
        return False
    if len(password) > MAX_PASSWORD_LENGTH:
        return False
    parts = stored_hash.split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    try:
        n = int(parts[1])
        r = int(parts[2])
        p = int(parts[3])
        salt_bytes = base64.b64decode(parts[4].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[5].encode("ascii"), validate=True)
    except (ValueError, TypeError):
        return False
    if n < 2 or r < 1 or p < 1 or not salt_bytes or not expected:
        return False
    try:
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt_bytes,
            n=n,
            r=r,
            p=p,
            maxmem=_SCRYPT_MAXMEM,
            dklen=len(expected),
        )
    except ValueError:
        return False
    return hmac.compare_digest(derived, expected)


# Precomputed dummy hash so unknown-email sign-ins spend the same scrypt work as wrong passwords.
_DUMMY_PASSWORD_HASH = hash_password("pricor-dummy-password-for-timing-equalization", salt=b"0" * 16)


def verify_password_constant_time(password: str, stored_hash: str | None) -> bool:
    if stored_hash is None:
        verify_password(password, _DUMMY_PASSWORD_HASH)
        return False
    return verify_password(password, stored_hash)


def _workspace_key(token: str) -> str:
    return hashlib.sha256(token.encode("ascii")).hexdigest()


def _reset_token_hash(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def _credential_version(password_hash: str) -> str:
    return hashlib.sha256(password_hash.encode("utf-8")).hexdigest()


def _was_unlinked(conn: sqlite3.Connection, key: str) -> bool:
    row = conn.execute("SELECT 1 FROM unlinked_workspaces WHERE workspace_key = ?", (key,)).fetchone()
    return row is not None


def _sqlite_copy(source_path: Path, target_path: Path) -> None:
    with (
        contextlib.closing(sqlite3.connect(source_path)) as source,
        contextlib.closing(sqlite3.connect(target_path)) as target,
    ):
        source.backup(target)


class WorkspaceAccountStore:
    """Stores Google and email/password account links in `_accounts.sqlite` via `WorkspaceBackup`."""

    def __init__(
        self,
        directory: Path,
        backup: WorkspaceBackup,
        *,
        clock: Callable[[], datetime] | None = None,
        record_usage: Callable[[str], None] | None = None,
    ) -> None:
        self._record_usage = record_usage
        self._directory = Path(directory)
        self._path = self._directory / "_accounts.sqlite"
        self._pending_path = self._directory / "_accounts.pending.sqlite"
        self._backup = backup
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._initialized = False
        self._restore_failed = False
        self._needs_reconcile = False
        self._revoked_keys: set[str] = set()

    def _record_account_created(self) -> None:
        """Count a sign-up in the usage record, with nothing that identifies the account."""
        events_logger.info("pricor_event event=account_created group=-")
        if self._record_usage is not None:
            self._record_usage("account_created")

    def _restore(self, *, strict: bool = False) -> bool:
        """Restore `_accounts.sqlite` from backup; distinguishes absent (False) from error."""
        with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
            staged = Path(scratch) / "restored.sqlite"
            try:
                restored = self._backup.restore(ACCOUNT_BACKUP_KEY, staged)
            except Exception as error:
                logger.warning("account store restore failed (%s)", type(error).__name__)
                self._restore_failed = True
                if strict:
                    raise AccountStoreUnavailableError(
                        "could not restore account state from backup"
                    ) from error
                return False
            if restored and staged.is_file():
                try:
                    _sqlite_copy(staged, self._path)
                except Exception as error:
                    logger.warning("account store local restore install failed (%s)", type(error).__name__)
                    self._restore_failed = True
                    if strict:
                        raise AccountStoreUnavailableError(
                            "could not install restored account state locally"
                        ) from error
                    return False
                try:
                    self._pending_path.unlink(missing_ok=True)
                except OSError as error:
                    logger.warning(
                        "account store pending marker cleanup failed (%s)",
                        type(error).__name__,
                    )
                    self._restore_failed = True
                    self._needs_reconcile = True
                    if strict:
                        raise AccountStoreUnavailableError(
                            "could not clear pending account state marker"
                        ) from error
                    return False
                self._needs_reconcile = False
                self._restore_failed = False
                return True
            if self._pending_path.is_file():
                try:
                    _sqlite_copy(self._pending_path, self._path)
                except Exception as error:
                    logger.warning(
                        "account store pending reconciliation install failed (%s)",
                        type(error).__name__,
                    )
                    self._restore_failed = True
                    if strict:
                        raise AccountStoreUnavailableError(
                            "could not reconcile pending account state locally"
                        ) from error
                    return False
                try:
                    self._pending_path.unlink(missing_ok=True)
                except OSError as error:
                    logger.warning(
                        "account store pending marker cleanup failed (%s)",
                        type(error).__name__,
                    )
                    self._restore_failed = True
                    self._needs_reconcile = True
                    if strict:
                        raise AccountStoreUnavailableError(
                            "could not clear pending account state marker"
                        ) from error
                    return False
                self._needs_reconcile = False
                self._restore_failed = False
                return True
            if self._needs_reconcile:
                self._restore_failed = True
                if strict:
                    raise AccountStoreUnavailableError("published account backup is missing")
                return False
            self._restore_failed = False
            return False

    def _ensure_ready(self, *, strict: bool = False) -> None:
        pending_exists = self._pending_path.is_file()
        if (
            self._initialized
            and not self._restore_failed
            and not self._needs_reconcile
            and not pending_exists
            and self._path.is_file()
        ):
            return
        self._directory.mkdir(parents=True, exist_ok=True)
        if self._needs_reconcile or self._restore_failed or pending_exists or not self._path.is_file():
            self._restore(strict=strict)
            if self._restore_failed or self._needs_reconcile:
                # Non-strict callers (e.g. read-only Google lookup) see an empty read without
                # freezing `_initialized = True` so later calls retry restoration.
                return
        with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workspace_accounts (
                    google_sub TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    token TEXT NOT NULL,
                    workspace_key TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_workspace_accounts_key ON workspace_accounts(workspace_key)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS password_accounts (
                    email TEXT PRIMARY KEY,
                    password_hash TEXT NOT NULL,
                    token TEXT NOT NULL,
                    workspace_key TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS idx_password_accounts_key_unique ON password_accounts(workspace_key)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    token_hash TEXT PRIMARY KEY,
                    email TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_password_reset_email ON password_reset_tokens(email)"
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS revoked_workspaces (
                    workspace_key TEXT PRIMARY KEY,
                    revoked_at TEXT NOT NULL
                )
                """
            )
            # Workspaces whose Google account was unlinked: signing in there again is not a sign-up.
            conn.execute("CREATE TABLE IF NOT EXISTS unlinked_workspaces (workspace_key TEXT PRIMARY KEY)")
            self._revoked_keys = {
                str(row[0])
                for row in conn.execute("SELECT workspace_key FROM revoked_workspaces").fetchall()
            }
        self._initialized = True

    def _backup_quietly(self) -> None:
        if self._restore_failed or self._needs_reconcile or self._pending_path.is_file():
            return
        try:
            with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
                copy = Path(scratch) / "copy.sqlite"
                _sqlite_copy(self._path, copy)
                self._backup.save(ACCOUNT_BACKUP_KEY, copy)
        except Exception as error:
            logger.warning(
                "account store backup failed (%s); the change is kept on this server only",
                type(error).__name__,
            )

    def _assert_workspace_available(
        self,
        conn: sqlite3.Connection,
        key: str,
        owner_email: str,
        *,
        allow_google_reassign: bool = False,
    ) -> None:
        """Ensure inside the active SQLite transaction that `key` was not deleted or replaced and
        that no *other* account owns it.
        """
        if conn.execute("SELECT 1 FROM revoked_workspaces WHERE workspace_key = ?", (key,)).fetchone():
            raise WorkspaceAlreadyLinkedError("workspace no longer exists")
        pwd_owner = conn.execute(
            "SELECT email FROM password_accounts WHERE workspace_key = ?",
            (key,),
        ).fetchone()
        if pwd_owner is not None and normalize_email(str(pwd_owner[0])) != owner_email:
            raise WorkspaceAlreadyLinkedError("workspace already belongs to another account")
        if not allow_google_reassign:
            google_owner = conn.execute(
                "SELECT email FROM workspace_accounts WHERE workspace_key = ?",
                (key,),
            ).fetchone()
            if google_owner is not None and normalize_email(str(google_owner[0])) != owner_email:
                raise WorkspaceAlreadyLinkedError("workspace already belongs to another account")

    def is_workspace_revoked(self, key: str) -> bool:
        with self._lock:
            self._ensure_ready(strict=True)
            return key in self._revoked_keys

    def linked_workspace_keys(self) -> frozenset[str] | None:
        """The workspaces that belong to an account, or None when the backup has no accounts.

        Reads the shared backup as well as the local file: another server may have created an
        account that this one has not seen. Raises when either cannot be read.
        """
        with self._lock:
            self._ensure_ready(strict=True)
            with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
                shared = Path(scratch) / "accounts.sqlite"
                if not self._backup.restore(ACCOUNT_BACKUP_KEY, shared):
                    return None
                keys: set[str] = set()
                for path in (shared, self._path):
                    with contextlib.closing(sqlite3.connect(path)) as conn:
                        keys.update(
                            str(row[0])
                            for row in conn.execute(
                                "SELECT workspace_key FROM password_accounts "
                                "UNION SELECT workspace_key FROM workspace_accounts"
                            )
                        )
        return frozenset(keys)

    def get_by_sub(self, sub: str) -> LinkedAccount | None:
        with self._lock:
            self._ensure_ready()
            if self._restore_failed or self._needs_reconcile or not self._path.is_file():
                return None
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT google_sub, email, token, workspace_key FROM workspace_accounts WHERE google_sub = ?",
                    (sub,),
                ).fetchone()
        if row is None:
            return None
        return LinkedAccount(sub=row[0], email=row[1], token=row[2], workspace_key=row[3])

    def get_by_workspace_key(self, key: str) -> LinkedAccount | None:
        with self._lock:
            self._ensure_ready()
            if self._restore_failed or self._needs_reconcile or not self._path.is_file():
                return None
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT google_sub, email, token, workspace_key FROM workspace_accounts WHERE workspace_key = ?",
                    (key,),
                ).fetchone()
        if row is None:
            return None
        return LinkedAccount(sub=row[0], email=row[1], token=row[2], workspace_key=row[3])

    def get_account_email_by_workspace_key(self, key: str) -> str | None:
        """Return the email of whichever account (password or Google) owns `key`, if any."""
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT email FROM password_accounts WHERE workspace_key = ?",
                    (key,),
                ).fetchone()
                if row is not None:
                    return str(row[0])
                row = conn.execute(
                    "SELECT email FROM workspace_accounts WHERE workspace_key = ?",
                    (key,),
                ).fetchone()
        if row is None:
            return None
        return str(row[0])

    def sign_in_methods(self, key: str) -> list[str]:
        """How the owner of workspace `key` can prove who they are: "password", "google" or both."""
        password = self.get_password_by_workspace_key(key)
        google = self.get_by_workspace_key(key)
        return [
            name for name, account in (("password", password), ("google", google)) if account is not None
        ]

    def get_google_by_email(self, email: str) -> LinkedAccount | None:
        normalized = normalize_email(email)
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT google_sub, email, token, workspace_key FROM workspace_accounts WHERE LOWER(email) = ?",
                    (normalized,),
                ).fetchone()
        if row is None:
            return None
        return LinkedAccount(sub=row[0], email=row[1], token=row[2], workspace_key=row[3])

    def get_password_by_email(self, email: str) -> PasswordAccount | None:
        normalized = normalize_email(email)
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT email, password_hash, token, workspace_key FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
        if row is None:
            return None
        return PasswordAccount(
            email=str(row[0]),
            token=str(row[2]),
            workspace_key=str(row[3]),
            credential_version=_credential_version(str(row[1])),
        )

    def get_password_by_workspace_key(self, key: str) -> PasswordAccount | None:
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT email, password_hash, token, workspace_key FROM password_accounts WHERE workspace_key = ?",
                    (key,),
                ).fetchone()
        if row is None:
            return None
        return PasswordAccount(
            email=str(row[0]),
            token=str(row[2]),
            workspace_key=str(row[3]),
            credential_version=_credential_version(str(row[1])),
        )

    def link(
        self,
        sub: str,
        email: str,
        token: str,
        *,
        allow_reassign: bool = True,
        allow_unconfirmed_password_email: bool = True,
    ) -> LinkedAccount:
        normalized = normalize_email(email)
        key = _workspace_key(token)
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock().isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                prev = conn.execute(
                    "SELECT workspace_key FROM workspace_accounts WHERE google_sub = ?",
                    (sub,),
                ).fetchone()
                pwd_exists = conn.execute(
                    "SELECT 1 FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
                if prev is None and pwd_exists is not None and not allow_unconfirmed_password_email:
                    raise PasswordConfirmationRequiredError(normalized)

                self._assert_workspace_available(
                    conn, key, normalized, allow_google_reassign=allow_reassign
                )
                old_key = str(prev[0]) if prev is not None else None
                is_new = prev is None and pwd_exists is None and not _was_unlinked(conn, key)

                conn.execute(
                    "DELETE FROM workspace_accounts WHERE workspace_key = ? AND google_sub != ?",
                    (key, sub),
                )
                conn.execute(
                    """
                    INSERT INTO workspace_accounts (google_sub, email, token, workspace_key, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(google_sub) DO UPDATE SET
                        email = excluded.email,
                        token = excluded.token,
                        workspace_key = excluded.workspace_key,
                        updated_at = excluded.updated_at
                    """,
                    (sub, normalized, token, key, now),
                )
                # Keep any co-linked password account moving in lockstep with Google.
                if old_key is not None and old_key != key:
                    conn.execute(
                        """
                        UPDATE password_accounts
                        SET token = ?, workspace_key = ?, updated_at = ?
                        WHERE workspace_key = ? AND email = ?
                        """,
                        (token, key, now, old_key, normalized),
                    )
            self._backup_quietly()
        if is_new:
            self._record_account_created()
        return LinkedAccount(sub=sub, email=normalized, token=token, workspace_key=key)

    def link_google_to_password_account(
        self,
        sub: str,
        email: str,
        token: str,
        *,
        expected_credential_version: str | None = None,
    ) -> LinkedAccount:
        """Link a verified Google subject to the workspace of a confirmed password account."""
        normalized = normalize_email(email)
        key = _workspace_key(token)
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock().isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                pwd_row = conn.execute(
                    "SELECT password_hash FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
                if pwd_row is None:
                    raise StaleCredentialsError("password account no longer exists")
                if (
                    expected_credential_version is not None
                    and _credential_version(str(pwd_row[0])) != expected_credential_version
                ):
                    raise StaleCredentialsError("password changed concurrently")
                self._assert_workspace_available(conn, key, normalized, allow_google_reassign=False)
                conn.execute(
                    "DELETE FROM workspace_accounts WHERE workspace_key = ? AND google_sub != ?",
                    (key, sub),
                )
                conn.execute(
                    """
                    INSERT INTO workspace_accounts (google_sub, email, token, workspace_key, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    ON CONFLICT(google_sub) DO UPDATE SET
                        email = excluded.email,
                        token = excluded.token,
                        workspace_key = excluded.workspace_key,
                        updated_at = excluded.updated_at
                    """,
                    (sub, normalized, token, key, now),
                )
                conn.execute(
                    """
                    UPDATE password_accounts
                    SET token = ?, workspace_key = ?, updated_at = ?
                    WHERE email = ?
                    """,
                    (token, key, now, normalized),
                )
            self._backup_quietly()
        return LinkedAccount(sub=sub, email=normalized, token=token, workspace_key=key)

    def unlink_by_workspace_key(self, key: str, *, needs_password: bool = False) -> bool:
        """Remove the Google link of workspace `key`; whether there was one.

        With `needs_password`, raises `LastSignInMethodError` when the account has no password:
        without either, its workspace would belong to nobody and expire.
        """
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                if needs_password and conn.execute(
                    "SELECT (SELECT COUNT(*) FROM workspace_accounts WHERE workspace_key = :key)"
                    " > (SELECT COUNT(*) FROM password_accounts WHERE workspace_key = :key)",
                    {"key": key},
                ).fetchone()[0]:
                    raise LastSignInMethodError("Google is the only way into this account")
                cursor = conn.execute(
                    "DELETE FROM workspace_accounts WHERE workspace_key = ?",
                    (key,),
                )
                deleted = cursor.rowcount > 0
                if deleted:
                    conn.execute("INSERT OR IGNORE INTO unlinked_workspaces VALUES (?)", (key,))
            if deleted:
                self._backup_quietly()
        return deleted

    def create_password_account(self, email: str, password: str, token: str) -> PasswordAccount:
        normalized = normalize_email(email)
        if not is_valid_email(normalized):
            raise ValueError("invalid email address")
        password_hash = hash_password(password)
        key = _workspace_key(token)
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock().isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                existing_pwd = conn.execute(
                    "SELECT 1 FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
                if existing_pwd is not None:
                    raise AccountEmailExistsError("an account with this email already exists")

                existing_google = conn.execute(
                    "SELECT workspace_key FROM workspace_accounts WHERE LOWER(email) = ?",
                    (normalized,),
                ).fetchone()
                if existing_google is not None and existing_google[0] != key:
                    raise AccountEmailExistsError("an account with this email already exists")

                self._assert_workspace_available(conn, key, normalized, allow_google_reassign=False)
                is_new = existing_google is None and not _was_unlinked(conn, key)

                conn.execute(
                    """
                    INSERT INTO password_accounts (email, password_hash, token, workspace_key, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (normalized, password_hash, token, key, now, now),
                )
            self._backup_quietly()
        if is_new:
            self._record_account_created()
        return PasswordAccount(
            email=normalized,
            token=token,
            workspace_key=key,
            credential_version=_credential_version(password_hash),
        )

    def authenticate_password(self, email: str, password: str) -> PasswordAccount | None:
        normalized = normalize_email(email)
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT email, password_hash, token, workspace_key FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
        stored_hash = str(row[1]) if row is not None else None
        if not verify_password_constant_time(password, stored_hash) or row is None:
            return None
        return PasswordAccount(
            email=str(row[0]),
            token=str(row[2]),
            workspace_key=str(row[3]),
            credential_version=_credential_version(str(row[1])),
        )

    def assert_password_workspace_current(
        self,
        email: str,
        token: str,
        *,
        expected_credential_version: str,
    ) -> None:
        """Verify `email` still owns `token` and its password hash matches the verified proof."""
        normalized = normalize_email(email)
        expected_key = _workspace_key(token)
        with self._lock:
            self._ensure_ready(strict=True)
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT password_hash, workspace_key FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
        if (
            row is None
            or _credential_version(str(row[0])) != expected_credential_version
            or str(row[1]) != expected_key
        ):
            raise StaleCredentialsError("password or workspace changed concurrently")

    def update_password_workspace(
        self,
        email: str,
        token: str,
        *,
        expected_credential_version: str | None = None,
    ) -> PasswordAccount | None:
        """Move a password account (and any same-email Google link on its old workspace) to `token`."""
        normalized = normalize_email(email)
        new_key = _workspace_key(token)
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock().isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                row = conn.execute(
                    "SELECT password_hash, workspace_key FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
                if row is None:
                    return None
                current_version = _credential_version(str(row[0]))
                if (
                    expected_credential_version is not None
                    and current_version != expected_credential_version
                ):
                    raise StaleCredentialsError("password changed concurrently")
                self._assert_workspace_available(
                    conn, new_key, normalized, allow_google_reassign=False
                )
                old_key = str(row[1])
                conn.execute(
                    """
                    UPDATE password_accounts
                    SET token = ?, workspace_key = ?, updated_at = ?
                    WHERE email = ?
                    """,
                    (token, new_key, now, normalized),
                )
                conn.execute(
                    """
                    UPDATE workspace_accounts
                    SET token = ?, workspace_key = ?, updated_at = ?
                    WHERE workspace_key = ? AND LOWER(email) = ?
                    """,
                    (token, new_key, now, old_key, normalized),
                )
            self._backup_quietly()
        return PasswordAccount(
            email=normalized,
            token=token,
            workspace_key=new_key,
            credential_version=current_version,
        )

    def create_password_reset_token(
        self,
        email: str,
        *,
        ttl_seconds: int = RESET_TOKEN_TTL_SECONDS,
        expected_credential_version: str | None = None,
    ) -> str | None:
        """Create a single-use short-lived reset token for an existing password account, stored hashed.

        Previously delivered unused links remain valid until a reset actually completes (or this
        token is explicitly revoked on failed delivery), so a failed resend never breaks a working
        link already in the user's inbox. With `expected_credential_version`, raises
        `StaleCredentialsError` when the password is no longer the one that was verified.
        """
        normalized = normalize_email(email)
        raw_token = secrets.token_urlsafe(32)
        token_hash = _reset_token_hash(raw_token)
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock()
            expires = now + timedelta(seconds=ttl_seconds)
            cutoff = (now - timedelta(seconds=_RESET_TOKEN_RETENTION_SECONDS)).isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                stored = conn.execute(
                    "SELECT password_hash FROM password_accounts WHERE email = ?",
                    (normalized,),
                ).fetchone()
                if stored is None:
                    return None
                if (
                    expected_credential_version is not None
                    and _credential_version(str(stored[0])) != expected_credential_version
                ):
                    raise StaleCredentialsError("password changed concurrently")
                conn.execute(
                    "DELETE FROM password_reset_tokens WHERE (used_at IS NOT NULL OR expires_at <= ?) AND created_at < ?",
                    (now.isoformat(), cutoff),
                )
                conn.execute(
                    """
                    INSERT INTO password_reset_tokens (token_hash, email, expires_at, used_at, created_at)
                    VALUES (?, ?, ?, NULL, ?)
                    """,
                    (token_hash, normalized, expires.isoformat(), now.isoformat()),
                )
            self._backup_quietly()
        return raw_token

    def revoke_password_reset_token(self, raw_token: str) -> None:
        """Invalidate a single undelivered reset token without touching any earlier active link."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            return
        token_hash = _reset_token_hash(raw_token.strip())
        with self._lock:
            self._ensure_ready(strict=True)
            now_iso = self._clock().isoformat()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                cursor = conn.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE token_hash = ? AND used_at IS NULL",
                    (now_iso, token_hash),
                )
                changed = cursor.rowcount > 0
            if changed:
                self._backup_quietly()

    def peek_password_reset_token(self, raw_token: str) -> PasswordAccount | None:
        """Verify an unused, unexpired reset token without consuming it and return the account."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            return None
        token_hash = _reset_token_hash(raw_token.strip())
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock()
            with contextlib.closing(sqlite3.connect(self._path)) as conn:
                row = conn.execute(
                    "SELECT email, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row is None or row[2] is not None or datetime.fromisoformat(str(row[1])) <= now:
                    return None
                email = str(row[0])
                acct = conn.execute(
                    "SELECT password_hash, token, workspace_key FROM password_accounts WHERE email = ?",
                    (email,),
                ).fetchone()
        if acct is None:
            return None
        return PasswordAccount(
            email=email,
            token=str(acct[1]),
            workspace_key=str(acct[2]),
            credential_version=_credential_version(str(acct[0])),
        )

    def _stage(self, candidate: Path) -> None:
        """Copy the account store to `candidate`, to change it there and `_publish` it."""
        try:
            _sqlite_copy(self._path, candidate)
        except Exception as error:
            logger.warning("failed to stage candidate account store (%s)", type(error).__name__)
            raise AccountBackupError("could not prepare account store for the change") from error

    def _publish(self, candidate: Path, *, revoked_key: str) -> None:
        """Replace the account store with `candidate`, durably backed up BEFORE it is used locally.

        Raises `AccountBackupError` when nothing changed, or `AccountLocalInstallError` when the
        backup already has the change but this server could not install it.
        """
        if isinstance(self._backup, NoWorkspaceBackup):
            try:
                _sqlite_copy(candidate, self._path)
            except Exception as error:
                logger.warning(
                    "local account store install failed (%s)",
                    type(error).__name__,
                )
                raise AccountBackupError(
                    "could not install updated account store locally"
                ) from error
            self._revoked_keys.add(revoked_key)
        else:
            try:
                candidate.replace(self._pending_path)
            except OSError as error:
                logger.warning(
                    "failed to write pending account store marker (%s)",
                    type(error).__name__,
                )
                raise AccountBackupError(
                    "could not stage account store for durable backup"
                ) from error
            try:
                self._backup.save(ACCOUNT_BACKUP_KEY, self._pending_path)
            except Exception as error:
                self._pending_path.unlink(missing_ok=True)
                logger.warning(
                    "durable account backup failed (%s)",
                    type(error).__name__,
                )
                raise AccountBackupError(
                    "could not persist the account change durably"
                ) from error
            try:
                _sqlite_copy(self._pending_path, self._path)
            except Exception as error:
                # Remote backup already published the change & revocation; keep the staged
                # pending file and force reconciliation before any read, write, or backup.
                self._initialized = False
                self._needs_reconcile = True
                self._revoked_keys.add(revoked_key)
                logger.warning(
                    "local account store install failed after durable backup (%s)",
                    type(error).__name__,
                )
                raise AccountLocalInstallError(
                    "could not install updated account store locally"
                ) from error
            self._revoked_keys.add(revoked_key)
            try:
                self._pending_path.unlink(missing_ok=True)
            except OSError as error:
                self._initialized = False
                self._needs_reconcile = True
                logger.warning(
                    "failed to remove pending account store marker after install (%s)",
                    type(error).__name__,
                )
                raise AccountLocalInstallError(
                    "could not clean up pending account store marker"
                ) from error

    def delete_account(
        self,
        key: str,
        *,
        credential_version: str | None = None,
        google_sub: str | None = None,
    ) -> None:
        """Durably delete the account that owns workspace `key`, if any, and revoke the workspace.

        An account needs one proof that its owner confirmed: the version of the password just
        checked or the Google subject just verified. Raises `StaleCredentialsError` when neither
        matches the account as it is now, and the errors of `_publish`.
        """
        with self._lock:
            self._ensure_ready(strict=True)
            with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
                candidate = Path(scratch) / "candidate.sqlite"
                self._stage(candidate)
                with contextlib.closing(sqlite3.connect(candidate)) as conn:
                    with conn:
                        password = conn.execute(
                            "SELECT email, password_hash FROM password_accounts WHERE workspace_key = ?",
                            (key,),
                        ).fetchone()
                        google = conn.execute(
                            "SELECT google_sub FROM workspace_accounts WHERE workspace_key = ?",
                            (key,),
                        ).fetchone()
                        confirmed = (
                            password is not None
                            and credential_version == _credential_version(str(password[1]))
                        ) or (google is not None and google_sub == str(google[0]))
                        if (password is not None or google is not None) and not confirmed:
                            raise StaleCredentialsError("the account changed before it was deleted")
                        if password is not None:
                            conn.execute(
                                "DELETE FROM password_reset_tokens WHERE email = ?", (str(password[0]),)
                            )
                        for table in ("password_accounts", "workspace_accounts", "unlinked_workspaces"):
                            conn.execute(f"DELETE FROM {table} WHERE workspace_key = ?", (key,))
                        conn.execute(
                            "INSERT OR IGNORE INTO revoked_workspaces (workspace_key, revoked_at) VALUES (?, ?)",
                            (key, self._clock().isoformat()),
                        )
                    # Deleted rows stay readable in the file's free pages until it is rewritten.
                    conn.execute("VACUUM")
                self._publish(candidate, revoked_key=key)

    def complete_password_reset(
        self,
        raw_token: str,
        new_password_hash: str,
        *,
        expected_old_token: str,
        new_token: str,
    ) -> PasswordAccount | None:
        """Atomically consume the reset token, update password, rotate workspace, revoke old key,
        and durably persist `_accounts` to `WorkspaceBackup` BEFORE committing locally.

        Raises `WorkspaceMovedError` if the account moved concurrently, `AccountBackupError`
        if durable backup fails before publishing (leaving the local DB and reset token untouched
        for retry), or `AccountLocalInstallError` if remote backup already published the reset
        but installing locally failed (forcing reconciliation before any further access or backup).
        """
        if not isinstance(raw_token, str) or not raw_token.strip():
            return None
        token_hash = _reset_token_hash(raw_token.strip())
        expected_old_key = _workspace_key(expected_old_token)
        new_key = _workspace_key(new_token)
        with self._lock:
            self._ensure_ready(strict=True)
            with tempfile.TemporaryDirectory(dir=self._directory) as scratch:
                candidate = Path(scratch) / "candidate.sqlite"
                self._stage(candidate)
                now = self._clock()
                now_iso = now.isoformat()
                with contextlib.closing(sqlite3.connect(candidate)) as conn, conn:
                    row = conn.execute(
                        "SELECT email, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
                        (token_hash,),
                    ).fetchone()
                    if row is None or row[2] is not None or datetime.fromisoformat(str(row[1])) <= now:
                        return None
                    email = str(row[0])
                    acct = conn.execute(
                        "SELECT token, workspace_key FROM password_accounts WHERE email = ?",
                        (email,),
                    ).fetchone()
                    if acct is None:
                        return None
                    current_token, current_key = str(acct[0]), str(acct[1])
                    if current_key != expected_old_key:
                        raise WorkspaceMovedError(current_token)

                    conn.execute(
                        """
                        UPDATE password_accounts
                        SET password_hash = ?, token = ?, workspace_key = ?, updated_at = ?
                        WHERE email = ?
                        """,
                        (new_password_hash, new_token, new_key, now_iso, email),
                    )
                    conn.execute(
                        """
                        UPDATE workspace_accounts
                        SET token = ?, workspace_key = ?, updated_at = ?
                        WHERE workspace_key = ? AND LOWER(email) = ?
                        """,
                        (new_token, new_key, now_iso, current_key, email),
                    )
                    conn.execute(
                        "INSERT OR IGNORE INTO revoked_workspaces (workspace_key, revoked_at) VALUES (?, ?)",
                        (current_key, now_iso),
                    )
                    conn.execute(
                        "UPDATE password_reset_tokens SET used_at = ? WHERE email = ? AND used_at IS NULL",
                        (now_iso, email),
                    )
                self._publish(candidate, revoked_key=current_key)
        return PasswordAccount(
            email=email,
            token=new_token,
            workspace_key=new_key,
            credential_version=_credential_version(new_password_hash),
        )

    def consume_password_reset_token(self, raw_token: str, new_password: str) -> PasswordAccount | None:
        """Atomically verify, consume, and apply a password reset token (without workspace rotation)."""
        if not isinstance(raw_token, str) or not raw_token.strip():
            return None
        new_hash = hash_password(new_password)
        token_hash = _reset_token_hash(raw_token.strip())
        with self._lock:
            self._ensure_ready(strict=True)
            now = self._clock()
            with contextlib.closing(sqlite3.connect(self._path)) as conn, conn:
                row = conn.execute(
                    "SELECT email, expires_at, used_at FROM password_reset_tokens WHERE token_hash = ?",
                    (token_hash,),
                ).fetchone()
                if row is None:
                    return None
                email, expires_raw, used_at = str(row[0]), str(row[1]), row[2]
                if used_at is not None or datetime.fromisoformat(expires_raw) <= now:
                    return None
                acct = conn.execute(
                    "SELECT token, workspace_key FROM password_accounts WHERE email = ?",
                    (email,),
                ).fetchone()
                if acct is None:
                    return None
                now_iso = now.isoformat()
                conn.execute(
                    "UPDATE password_accounts SET password_hash = ?, updated_at = ? WHERE email = ?",
                    (new_hash, now_iso, email),
                )
                conn.execute(
                    "UPDATE password_reset_tokens SET used_at = ? WHERE email = ? AND used_at IS NULL",
                    (now_iso, email),
                )
            self._backup_quietly()
        return PasswordAccount(
            email=email,
            token=str(acct[0]),
            workspace_key=str(acct[1]),
            credential_version=_credential_version(new_hash),
        )
