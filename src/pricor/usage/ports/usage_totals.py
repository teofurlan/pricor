"""Where the daily usage totals are kept: counts per day and event, nothing about who."""

from typing import Protocol

DailyTotals = dict[str, dict[str, int]]


class UsageTotals(Protocol):
    def add(self, day: str, event: str) -> None:
        """Add one to `event` on `day` (ISO date)."""

    def read(self) -> DailyTotals:
        """Every day recorded so far."""


def count(totals: DailyTotals, day: str, event: str, times: int = 1) -> DailyTotals:
    events = totals.setdefault(day, {})
    events[event] = events.get(event, 0) + times
    return totals
