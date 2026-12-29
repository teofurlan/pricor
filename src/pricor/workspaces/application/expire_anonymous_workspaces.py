"""Deletes the workspaces without an account that nobody has used for 90 days.

The deletion is final, so every doubt keeps the workspace: when the accounts cannot be read nothing
is deleted, and a copy that changed after it was listed stays.
"""

from collections.abc import Callable, Set
from datetime import UTC, datetime, timedelta
import logging
import threading

from pricor.workspaces.ports.workspace_backup import WorkspaceBackup

logger = logging.getLogger(__name__)

# The app tells visitors this period (`nudge.anonymousLine`): change both together.
RETENTION = timedelta(days=90)
SWEEP_EVERY = timedelta(hours=24)
# Keeps one sweep short; what is left goes with the next one.
MAX_DELETIONS = 100


class ExpireAnonymousWorkspaces:
    def __init__(
        self,
        backup: WorkspaceBackup,
        linked_keys: Callable[[], Set[str] | None],
        forget_local: Callable[[str], None],
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        """`linked_keys` returns the workspaces that belong to an account, or None if unknown;
        `forget_local` drops this server's copy of a deleted workspace."""
        self._backup = backup
        self._linked_keys = linked_keys
        self._forget_local = forget_local
        self._clock = clock or (lambda: datetime.now(UTC))
        self._lock = threading.Lock()
        self._last_sweep: datetime | None = None

    def __call__(self) -> None:
        """Sweep if the last one on this server was a day ago or more. Never raises."""
        now = self._clock()
        with self._lock:
            if self._last_sweep is not None and now - self._last_sweep < SWEEP_EVERY:
                return
            self._last_sweep = now
        try:
            deleted = self._sweep(now - RETENTION)
        except Exception as error:
            logger.warning("expired workspaces not deleted (%s)", type(error).__name__)
            return
        if deleted:
            logger.info("deleted %d expired workspaces", deleted)

    def _sweep(self, cutoff: datetime) -> int:
        idle = [stored for stored in self._backup.stored() if stored.last_used < cutoff]
        if not idle:
            return 0
        # Read after listing, so an account created meanwhile is already here.
        linked = self._linked_keys()
        if linked is None:
            logger.warning("expired workspaces not deleted (the accounts could not be read)")
            return 0
        deleted = 0
        for stored in idle:
            if deleted == MAX_DELETIONS:
                break
            if stored.key not in linked and self._backup.delete_unchanged(stored):
                self._forget_local(stored.key)
                deleted += 1
        return deleted
