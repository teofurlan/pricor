"""A clock for the session repositories that only moves forward, one second per write."""

from datetime import UTC, datetime, timedelta
from itertools import count

from pricor.importing.adapters import memory_session_repository, sqlite_store


def use_ticking_clock(monkeypatch) -> None:
    """Order by last change must not depend on the system clock, which can step back."""
    seconds = count()
    start = datetime(2026, 1, 1, tzinfo=UTC)

    def now() -> str:
        return (start + timedelta(seconds=next(seconds))).isoformat()

    monkeypatch.setattr(memory_session_repository, "_now", now)
    monkeypatch.setattr(sqlite_store, "_now", now)
