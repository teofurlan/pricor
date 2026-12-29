"""Where private workspaces are copied so they survive a restart of the server."""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class StoredWorkspace:
    """A stored copy as it was when listed; `version` changes with every save or touch."""

    key: str
    last_used: datetime
    version: tuple[int, int]


class WorkspaceBackup(Protocol):
    """Stores one SQLite file per workspace under an opaque key (never the visitor's token)."""

    def save(self, key: str, source: Path) -> None:
        """Replace the copy stored under `key` with the file at `source`."""

    def restore(self, key: str, target: Path) -> bool:
        """Write the copy stored under `key` to `target`; False when there is none."""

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

    def save(self, key: str, source: Path) -> None:
        return None

    def restore(self, key: str, target: Path) -> bool:
        return False

    def delete(self, key: str) -> None:
        return None

    def touch(self, key: str) -> bool:
        return True

    def stored(self) -> Iterable[StoredWorkspace]:
        return ()

    def delete_unchanged(self, stored: StoredWorkspace) -> bool:
        return False
