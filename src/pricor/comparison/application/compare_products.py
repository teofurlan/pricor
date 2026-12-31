"""`CompareProducts`: the cost of each compared product by supplier, and who is the cheapest."""

from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from itertools import chain

from pricor.comparison.ports.compared_products import ComparedProductStore, SupplierLists
from pricor.domain.fx import (
    DEFAULT_SIDE,
    MANUAL,
    MARKET_RATE_TYPES,
    SIDES,
    TARGET_CURRENCY,
    FxInvalidRateError,
    FxSnapshot,
    manual_snapshot,
)
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import (
    ApprovedList,
    ComparedProduct,
    Comparison,
    FoundCost,
    compare_suppliers,
    find_cost,
)
from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.fx_rates import FxError, FxRateProvider

FOREIGN_CURRENCY = "USD"  # the only one with a rate


@dataclass(frozen=True)
class RateChoice:
    """The rate the user wants: a published one, or one typed by hand (`rate`)."""

    rate_type: str | None = None  # `None` for Pricor's default
    side: str | None = None
    rate: str | None = None


@dataclass(frozen=True)
class TableRate:
    """The one rate of the whole table. Without a snapshot, `error` says why."""

    rate_type: str
    side: str
    snapshot: FxSnapshot | None
    error: str | None = None


@dataclass(frozen=True)
class ComparisonTable:
    rate: TableRate | None  # `None` when no cost needs it
    products: tuple[tuple[ComparedProduct, Comparison], ...]


def read_lists(
    lists: SupplierLists, products: Sequence[ComparedProduct], since: datetime | None = None
) -> dict[tuple[str, str], tuple[ApprovedList, ...]]:
    """By supplier and code. Each supplier's lists are read once, whatever it takes part in."""
    codes: dict[str, set[str]] = {}
    for product in products:
        for item in product.presentations:
            codes.setdefault(lookup_key(item.supplier), set()).add(lookup_key(item.supplier_code))
    return {
        (supplier, code): found
        for supplier, wanted in codes.items()
        for code, found in lists.lists_with(supplier, sorted(wanted), since).items()
    }


def needs_rate(costs: Iterable[FoundCost]) -> bool:
    return any(item.cost is not None and item.cost.currency == FOREIGN_CURRENCY for item in costs)


class CompareProducts:
    def __init__(
        self,
        store: ComparedProductStore,
        lists: SupplierLists,
        rates: FxRateProvider,
        default_rate_type: str = "oficial",
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._store = store
        self._lists = lists
        self._rates = rates
        self._default_rate_type = default_rate_type
        self._clock = clock

    def all(self, choice: RateChoice = RateChoice()) -> ComparisonTable:
        self._check(choice)
        return self._compare(self._store.list(), choice)

    def one(self, product_id: str, choice: RateChoice = RateChoice()) -> ComparisonTable:
        self._check(choice)
        return self._compare([self._store.get(product_id)], choice)

    def _compare(self, products: Sequence[ComparedProduct], choice: RateChoice) -> ComparisonTable:
        lists = read_lists(self._lists, products)
        found = [
            [
                find_cost(item, lists[lookup_key(item.supplier), lookup_key(item.supplier_code)])
                for item in product.presentations
            ]
            for product in products
        ]
        rate = self.rate(choice) if needs_rate(chain.from_iterable(found)) else None
        snapshot = None if rate is None else rate.snapshot
        now = self._clock()
        return ComparisonTable(
            rate,
            tuple(
                (product, compare_suppliers(items, now, snapshot))
                for product, items in zip(products, found, strict=True)
            ),
        )

    # -- the exchange rate -----------------------------------------------------------

    def _check(self, choice: RateChoice) -> None:
        if choice.side is not None and choice.side not in SIDES:
            raise InvalidInputError(f"side must be one of: {', '.join(SIDES)}")
        if choice.rate is not None:
            if choice.rate_type not in (None, MANUAL):
                raise InvalidInputError("send either rate or rate_type")
            self._manual(choice.rate, choice.side)
        elif choice.rate_type is not None and choice.rate_type not in MARKET_RATE_TYPES:
            raise InvalidInputError(f"rate_type must be one of: {', '.join(MARKET_RATE_TYPES)}")

    def _manual(self, rate: str, side: str | None) -> FxSnapshot:
        try:
            return manual_snapshot(
                rate, FOREIGN_CURRENCY, TARGET_CURRENCY, side or DEFAULT_SIDE, self._clock()
            )
        except FxInvalidRateError as error:
            raise InvalidInputError(str(error)) from error

    def rate(self, choice: RateChoice = RateChoice()) -> TableRate:
        """The rate of a whole table; one that cannot be read is an `error`, not an exception."""
        side = choice.side or DEFAULT_SIDE
        if choice.rate is not None:
            return TableRate(MANUAL, side, self._manual(choice.rate, side))
        rate_type = choice.rate_type or self._default_rate_type
        try:
            snapshot = self._rates.snapshot(FOREIGN_CURRENCY, TARGET_CURRENCY, rate_type, side)
        except FxError as error:  # the costs are still worth showing without a rate
            return TableRate(rate_type, side, None, str(error))
        return TableRate(rate_type, side, snapshot)
