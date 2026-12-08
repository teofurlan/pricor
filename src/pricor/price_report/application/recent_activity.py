"""`RecentActivity`: the approved imports for the home screen.

Each import is compared with the *same supplier's* previous approved import. The first
import of a supplier has nothing to compare with: it carries no changes, never invented ones.
"""

from dataclasses import dataclass
from datetime import datetime

from pricor.domain.price_report import PriceChange, compare_price_lists
from pricor.shared.ports.price_history import ImportSummary, PriceHistory

TOP_INCREASES = 5


@dataclass(frozen=True)
class ActivityChanges:
    increases: int
    decreases: int
    new_products: int
    discontinued: int
    top_increases: tuple[PriceChange, ...]


@dataclass(frozen=True)
class ActivityImport:
    current: ImportSummary
    previous: ImportSummary | None
    changes: ActivityChanges | None  # None exactly when there is no previous import


@dataclass(frozen=True)
class Activity:
    imports: tuple[ActivityImport, ...]  # newest first
    suppliers: tuple[tuple[str, datetime], ...]  # (name, last approved list), by name


class RecentActivity:
    def __init__(self, history: PriceHistory):
        self._history = history

    def summary(self) -> Activity:
        ordered = self._history.all_imports()  # oldest first
        previous_of: dict[str, ImportSummary] = {}
        items: list[ActivityImport] = []
        for current in ordered:
            previous = previous_of.get(current.supplier_key)
            items.append(ActivityImport(current, previous, self._changes(previous, current)))
            previous_of[current.supplier_key] = current
        latest = {
            summary.supplier_key: (summary.supplier_name, summary.imported_at)
            for summary in ordered
        }
        suppliers = tuple(sorted(latest.values(), key=lambda pair: pair[0].casefold()))
        return Activity(tuple(reversed(items)), suppliers)

    def _changes(
        self, previous: ImportSummary | None, current: ImportSummary
    ) -> ActivityChanges | None:
        if previous is None:
            return None
        report = compare_price_lists(
            [item.record for item in self._history.records_of(previous.import_id)],
            [item.record for item in self._history.records_of(current.import_id)],
        )
        totals = report.summary
        return ActivityChanges(
            totals.increases,
            totals.decreases,
            totals.new_products,
            totals.discontinued,
            report.increases[:TOP_INCREASES],
        )
