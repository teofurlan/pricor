"""Counts one usage event without ever failing the request that caused it."""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta, timezone
import logging

from pricor.usage.ports.usage_totals import UsageTotals

logger = logging.getLogger(__name__)

# Argentina has no daylight saving time, so a fixed offset is enough.
ARGENTINA = timezone(timedelta(hours=-3))


class RecordUsage:
    def __init__(self, totals: UsageTotals, clock: Callable[[], datetime] | None = None) -> None:
        self._totals = totals
        self._clock = clock or (lambda: datetime.now(UTC))

    def __call__(self, event: str) -> None:
        day = self._clock().astimezone(ARGENTINA).date().isoformat()
        try:
            self._totals.add(day, event)
        except Exception as error:
            logger.warning("usage total not saved (%s)", type(error).__name__)
