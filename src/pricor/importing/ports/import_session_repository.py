"""Port for storing first-import sessions between requests.

The in-memory adapter keeps live objects; a persistent adapter (SQLite) must
store and restore the same `ImportSession` state. The use case always calls
`save` after it changes a session and `get` before it reads one, so an adapter
may hand out copies.
"""

from dataclasses import dataclass
from typing import Protocol

from pricor.shared.ports.import_session import ImportSession, SessionStatus


class SessionNotFoundError(Exception):
    """No session with that id exists."""


@dataclass(frozen=True)
class UnfinishedImport:
    """What identifies an unapproved session in a list."""

    id: str
    supplier_name: str
    file_name: str
    sheet_name: str
    status: SessionStatus
    mode: str
    updated_at: str  # ISO 8601, UTC

    @classmethod
    def of(cls, session: ImportSession, updated_at: str) -> "UnfinishedImport":
        return cls(
            session.id,
            session.supplier_name,
            session.file_name,
            session.sheet_name,
            session.status,
            session.mode,
            updated_at,
        )


class ImportSessionRepository(Protocol):
    def add(self, session: ImportSession) -> None:
        """Store a new session."""
        ...

    def get(self, session_id: str) -> ImportSession:
        """Return the session or raise `SessionNotFoundError`."""
        ...

    def save(self, session: ImportSession) -> None:
        """Persist the changed state of an existing session."""
        ...

    def list_unfinished(self, limit: int) -> list[UnfinishedImport]:
        """Unapproved sessions, most recently changed first."""
        ...

    def delete_unapproved(self, session_id: str) -> bool:
        """Delete the session, or keep it and return False when it is approved.

        The check and the delete are atomic. Raises `SessionNotFoundError`.
        """
        ...
