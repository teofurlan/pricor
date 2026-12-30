"""Where private workspaces are copied so they survive a restart of the server."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Protocol

# Passed as `expected` to replace whatever is stored, without checking it.
ANY_VERSION: Final = -1


class BackupConflictError(Exception):
    """The stored copy is not the one the caller last saw."""


@dataclass(frozen=True)
class StoredWorkspace:
    """A stored copy as it was when listed; `version` changes with every save or touch."""

    key: str
    last_used: datetime
    version: tuple[int, int]


class WorkspaceBackup(Protocol):
    """Stores one SQLite file per workspace under an opaque key (never the visitor's token)."""

    def version(self, key: str) -> int | None:
        """The version of the copy stored under `key`, or None when there is none."""

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        """Replace the copy stored under `key` with the file at `source` and return its version.

        Only when the stored version is `expected` (None: there is no copy yet), unless it is
        `ANY_VERSION`. Raises `BackupConflictError` otherwise, and stores nothing.
        """

    def restore(self, key: str, target: Path) -> int | None:
        """Write the copy stored under `key` to `target` and return the version of those bytes;
        None when there is none."""

    def delete(self, key: str) -> None:
        """Delete the copy stored under `key`, if there is one."""

    def touch(self, key: str) -> bool:
        """Record that the workspace was used now; False when there is no copy of it."""

    def stored(self) -> Iterable[StoredWorkspace]:
        """Every visitor's workspace with a copy; the account store is not one of them."""

    def delete_unchanged(self, stored: StoredWorkspace) -> bool:
        """Delete the copy unless it was saved, touched or deleted after `stored` was read."""


class NoWorkspaceBackup:
    """Keeps nothing: workspaces live only on the local disk."""

    def version(self, key: str) -> int | None:
        return None

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        return None

    def restore(self, key: str, target: Path) -> int | None:
        return None

    def delete(self, key: str) -> None:
        return None

    def touch(self, key: str) -> bool:
        return True

    def stored(self) -> Iterable[StoredWorkspace]:
        return ()

    def delete_unchanged(self, stored: StoredWorkspace) -> bool:
        return False
