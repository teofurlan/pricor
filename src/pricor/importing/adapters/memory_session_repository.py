"""In-memory `ImportSessionRepository` (sessions live as long as the process)."""

import threading
from datetime import UTC, datetime

from pricor.shared.ports.import_session import ImportSession
from pricor.importing.ports.import_session_repository import SessionNotFoundError, UnfinishedImport


def _now() -> str:
    return datetime.now(UTC).isoformat()


class InMemoryImportSessionRepository:
    def __init__(self) -> None:
        self._sessions: dict[str, ImportSession] = {}
        self._updated: dict[str, str] = {}  # kept in write order, which breaks timestamp ties
        self._lock = threading.Lock()

    def add(self, session: ImportSession) -> None:
        with self._lock:
            self._store(session)

    def _store(self, session: ImportSession) -> None:
        self._sessions[session.id] = session
        self._updated.pop(session.id, None)
        self._updated[session.id] = _now()

    def get(self, session_id: str) -> ImportSession:
        try:
            return self._sessions[session_id]
        except KeyError:
            raise SessionNotFoundError(f"no import session {session_id!r}") from None

    def save(self, session: ImportSession) -> None:
        with self._lock:
            self.get(session.id)
            self._store(session)

    def list_unfinished(self, limit: int) -> list[UnfinishedImport]:
        with self._lock:
            newest = sorted(reversed(self._updated.items()), key=lambda item: item[1], reverse=True)
            return [
                UnfinishedImport.of(self._sessions[session_id], updated_at)
                for session_id, updated_at in newest
                if not self._sessions[session_id].approved
            ][:limit]

    def delete_unapproved(self, session_id: str) -> bool:
        with self._lock:
            if self.get(session_id).approved:
                return False
            del self._sessions[session_id], self._updated[session_id]
            return True
