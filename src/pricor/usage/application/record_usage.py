"""Counts one usage event without ever failing the request that caused it."""

from collections.abc import Callable
from datetime import UTC, datetime
import logging

from pricor.domain.argentina_time import argentina_day
from pricor.usage.ports.usage_totals import UsageTotals

logger = logging.getLogger(__name__)


class RecordUsage:
    def __init__(self, totals: UsageTotals, clock: Callable[[], datetime] | None = None) -> None:
        self._totals = totals
        self._clock = clock or (lambda: datetime.now(UTC))

    def __call__(self, event: str) -> None:
        day = argentina_day(self._clock())
        try:
            self._totals.add(day, event)
        except Exception as error:
            logger.warning("usage total not saved (%s)", type(error).__name__)
