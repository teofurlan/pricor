"""`ReportCheapestChanges`: the compared products whose cheapest supplier a new list changes.

Nothing is stored. A list is compared as of its own date: the other suppliers count with the lists
they had then, so its report keeps saying the same later on. The home screen is about today, so it
leaves out what a later list has already changed again.
"""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from itertools import chain

from pricor.comparison.application.compare_products import (
    CompareProducts,
    TableRate,
    needs_rate,
    read_lists,
)
from pricor.comparison.ports.compared_products import (
    ComparedProductStore,
    SupplierLists,
)
from pricor.domain.cheapest_change import CheapestChange, cheapest_change, lists_around
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import (
    ApprovedList,
    ComparedProduct,
    FoundCost,
    ListRow,
    Presentation,
    compare_suppliers,
    find_cost,
)
from pricor.shared.application.errors import InvalidOperationError
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.price_history import PriceHistory

RECENT = timedelta(days=7)  # the week the home screen sums up

_Lists = Mapping[tuple[str, str], Sequence[ApprovedList]]


@dataclass(frozen=True)
class NewList:
    import_id: str
    supplier: str
    listed_at: datetime


@dataclass(frozen=True)
class ProductChange:
    source: NewList
    product: ComparedProduct
    change: CheapestChange


@dataclass(frozen=True)
class CheapestChanges:
    rate: TableRate | None  # `None` when no cost needs it
    changes: tuple[ProductChange, ...]


@dataclass(frozen=True)
class _Pair:
    """The costs of one product without a list and with it."""

    source: NewList
    product: ComparedProduct
    before: list[FoundCost]
    after: list[FoundCost]


class ReportCheapestChanges:
    def __init__(
        self,
        store: ComparedProductStore,
        lists: SupplierLists,
        history: PriceHistory,
        get_session: Callable[[str], ImportSession],
        as_approved: Callable[[str], ImportSession],
        comparison: CompareProducts,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._store = store
        self._lists = lists
        self._history = history
        self._get_session = get_session
        self._as_approved = as_approved  # a list under review, as signing it would leave it
        self._comparison = comparison
        self._clock = clock

    def of_import(self, session_id: str) -> CheapestChanges:
        """What one list changes, approved or under review. Nothing is saved."""
        session = self._get_session(session_id)
        products = _with_supplier(self._store.list(), session.supplier_name)
        if session.approved:
            source = self._saved(session)
            lists = read_lists(self._lists, products, since=source.listed_at)
        else:
            draft = self._as_approved(session_id)
            source = NewList(session.id, session.supplier_name, self._clock())
            lists = _with_draft(read_lists(self._lists, products), source, draft)
        return self._changes(_pairs(source, products, lists))

    def _saved(self, session: ImportSession) -> NewList:
        for item in self._history.imports_for(session.supplier_name):
            if item.import_id == session.id:
                return NewList(session.id, session.supplier_name, item.imported_at)
        raise InvalidOperationError("this import is not in the price history")

    def recent(self) -> CheapestChanges:
        """The last change of each product made by a list of this week, while it still holds."""
        oldest = self._clock() - RECENT
        sources = [
            NewList(item.import_id, item.supplier_name, item.imported_at)
            for item in reversed(self._history.all_imports())
            if item.imported_at >= oldest
        ]
        products = self._store.list()
        if not sources or not products:
            return CheapestChanges(None, ())
        lists = read_lists(self._lists, products, since=min(item.listed_at for item in sources))
        pairs = [pair for source in sources for pair in _pairs(source, products, lists)]
        found = self._changes(pairs)
        last: dict[str, ProductChange] = {}
        for item in found.changes:
            last.setdefault(item.product.id, item)
        snapshot = None if found.rate is None else found.rate.snapshot
        now = self._clock()
        current = {
            key: compare_suppliers(
                [find_cost(item, lists[_key(item)]) for item in change.product.presentations],
                now,
                snapshot,
            )
            for key, change in last.items()
        }
        return CheapestChanges(
            found.rate,
            tuple(
                replace(item, change=replace(item.change, after=current[key]))
                for key, item in last.items()
                if set(item.change.after.cheapest) == set(current[key].cheapest)
            ),
        )

    def _changes(self, pairs: Sequence[_Pair]) -> CheapestChanges:
        costs = chain.from_iterable((*pair.before, *pair.after) for pair in pairs)
        rate = self._comparison.rate() if needs_rate(costs) else None
        snapshot = None if rate is None else rate.snapshot
        now = self._clock()
        changes = []
        for pair in pairs:
            change = cheapest_change(
                pair.source.supplier,
                compare_suppliers(pair.before, now, snapshot),
                compare_suppliers(pair.after, now, snapshot),
            )
            if change is not None:
                changes.append(ProductChange(pair.source, pair.product, change))
        return CheapestChanges(rate, tuple(changes))


def _key(item: Presentation) -> tuple[str, str]:
    return lookup_key(item.supplier), lookup_key(item.supplier_code)


def _with_supplier(
    products: Sequence[ComparedProduct], supplier: str
) -> tuple[ComparedProduct, ...]:
    own = lookup_key(supplier)
    return tuple(
        product
        for product in products
        if any(lookup_key(item.supplier) == own for item in product.presentations)
    )


def _with_draft(lists: _Lists, source: NewList, draft: ImportSession) -> _Lists:
    """The saved lists, plus the one under review as the latest of its supplier."""
    own = lookup_key(source.supplier)
    rows: dict[str, list[ListRow]] = {}
    for item in draft.approved_result.accepted:
        rows.setdefault(lookup_key(item.record.supplier_code), []).append(
            ListRow(item.row_number, item.record)
        )
    return {
        (supplier, code): (
            *found,
            ApprovedList(
                source.import_id, draft.file_name, source.listed_at, tuple(rows.get(code, ()))
            ),
        )
        if supplier == own
        else found
        for (supplier, code), found in lists.items()
    }


def _pairs(source: NewList, products: Sequence[ComparedProduct], lists: _Lists) -> list[_Pair]:
    own = lookup_key(source.supplier)
    pairs = []
    for product in _with_supplier(products, source.supplier):
        before, after = [], []
        for item in product.presentations:
            found = lists[_key(item)]
            if lookup_key(item.supplier) == own:
                earlier, upto = lists_around(found, source.import_id)
                before.append(find_cost(item, earlier))
                after.append(find_cost(item, upto))
            else:
                cost = find_cost(
                    item, [one for one in found if one.listed_at <= source.listed_at]
                )
                before.append(cost)
                after.append(cost)
        pairs.append(_Pair(source, product, before, after))
    return pairs
