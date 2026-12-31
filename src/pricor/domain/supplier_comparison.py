"""Who is the cheapest supplier of one product, from the rows the user said are that product.

Each supplier takes part with one *presentation*: a supplier code and how many units its cost
covers, both confirmed by the user. Costs are net, as saved by the import. Nothing here guesses:
a cost that cannot be compared stays visible with the reasons (`Blocker`) and cannot win.

Rules worth knowing:

* The cost comes from the supplier's latest approved list. A product missing there keeps its last
  known cost, for display only. A code repeated within the list has no cost at all.
* One rate converts every foreign cost; the rate saved with each import is ignored. When every
  comparable cost is already in one currency that the rate does not cover, no rate is needed.
* Costs are compared per base unit (metre, kilogram, litre, square metre, piece). If the units
  are of several kinds, the kind most suppliers use is compared and the rest are left out. When
  no kind has a majority over the others, nobody can win.
* Fewer than two comparable suppliers have no cheapest, and equal costs are a tie. Costs are
  compared as exact fractions, so rounding never decides.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, localcontext
from enum import StrEnum
from fractions import Fraction

from .contract import ContractRecord
from .description_change import is_clearly_different
from .fx import TARGET_CURRENCY, FxSnapshot
from .parsing import lookup_key
from .store_match import ListRow

__all__ = [
    "OLD_LIST_AGE",
    "ApprovedList",
    "Blocker",
    "ComparedProduct",
    "Comparison",
    "FoundCost",
    "ListRow",
    "Presentation",
    "PresentationError",
    "SavedCost",
    "SupplierCost",
    "Unit",
    "compare_suppliers",
    "find_cost",
]

OLD_LIST_AGE = timedelta(days=30)  # an older list warns, but still counts
_PRECISION = 60  # digits of a cost that does not divide exactly
_SMALLEST_PERCENT = Decimal("0.1")


class Unit(StrEnum):
    PIECE = "piece"
    METER = "m"
    CENTIMETER = "cm"
    MILLIMETER = "mm"
    SQUARE_METER = "m2"
    KILOGRAM = "kg"
    GRAM = "g"
    LITER = "l"
    MILLILITER = "ml"


# Units that are a part of another one. The rest are their own base.
_PARTS = {
    Unit.CENTIMETER: (Unit.METER, 100),
    Unit.MILLIMETER: (Unit.METER, 1000),
    Unit.GRAM: (Unit.KILOGRAM, 1000),
    Unit.MILLILITER: (Unit.LITER, 1000),
}


class PresentationError(ValueError):
    """A presentation lacks something the user must confirm."""


@dataclass(frozen=True)
class Presentation:
    """What the store buys from one supplier, as the user confirmed it."""

    supplier: str
    supplier_code: str
    description: str  # what the user read when confirming; a different one must be confirmed again
    quantity: Decimal  # how much the saved cost covers, in `unit`
    unit: Unit
    equivalent: bool = False  # not the same product, but the user accepts it instead

    def __post_init__(self) -> None:
        if not lookup_key(self.supplier) or not lookup_key(self.supplier_code):
            raise PresentationError("a presentation needs a supplier and a supplier code")
        if not isinstance(self.quantity, Decimal) or not (
            self.quantity.is_finite() and self.quantity > 0
        ):
            raise PresentationError("the units covered by the cost must be a positive number")
        if not isinstance(self.unit, Unit):
            raise PresentationError(f"unknown unit {self.unit!r}")


@dataclass(frozen=True)
class ComparedProduct:
    """One product of the store, with at most one presentation per supplier.

    Showing several could mark as cheapest a box the store does not intend to buy.
    """

    id: str
    name: str
    presentations: tuple[Presentation, ...]

    def __post_init__(self) -> None:
        suppliers = [lookup_key(item.supplier) for item in self.presentations]
        if len(suppliers) != len(set(suppliers)):
            raise PresentationError("a supplier can take part in a product only once")


@dataclass(frozen=True)
class ApprovedList:
    """One approved import. `rows` may hold only those with the code that is looked up."""

    import_id: str
    file_name: str | None  # `None` when the import's session is gone
    listed_at: datetime
    rows: Sequence[ListRow]


@dataclass(frozen=True)
class SavedCost:
    """The row a cost comes from, with the supplier's own values."""

    import_id: str
    file_name: str | None
    listed_at: datetime
    row_number: int
    record: ContractRecord

    @property
    def currency(self) -> str:
        return self.record.currency.strip().upper()


class Blocker(StrEnum):
    """Why a supplier cannot be the cheapest."""

    MISSING_FROM_LATEST_LIST = "missing_from_latest_list"
    AMBIGUOUS_CODE = "ambiguous_code"  # the code is repeated within the list
    TO_REVIEW = "to_review"  # the code now brings a clearly different description
    ZERO_COST = "zero_cost"  # a placeholder, not a price
    NO_EXCHANGE_RATE = "no_exchange_rate"
    UNITS_NOT_CONVERTIBLE = "units_not_convertible"


@dataclass(frozen=True)
class FoundCost:
    presentation: Presentation
    cost: SavedCost | None
    blockers: tuple[Blocker, ...] = ()
    repeated_rows: tuple[int, ...] = ()  # row numbers of an ambiguous code


@dataclass(frozen=True)
class SupplierCost:
    presentation: Presentation
    cost: SavedCost | None
    repeated_rows: tuple[int, ...]
    currency: str | None  # of `unit_cost`, as the supplier lists it
    unit_cost: Decimal | None  # per base unit
    comparable_cost: Decimal | None  # `unit_cost` in the currency of the comparison
    old_list: bool
    blockers: tuple[Blocker, ...]


@dataclass(frozen=True)
class Comparison:
    suppliers: tuple[SupplierCost, ...]
    currency: str  # of every `comparable_cost`
    unit: Unit | None  # base unit of the compared costs, `None` when none can be compared
    rate: FxSnapshot | None  # `None` when it converted nothing
    cheapest: tuple[str, ...]  # suppliers; several in a tie, none when there is no cheapest

    @property
    def tie(self) -> bool:
        return len(self.cheapest) > 1

    @property
    def saving_percent(self) -> str | None:
        """How much less the only cheapest supplier costs than the next one, to show as it is.

        One decimal, and `<0.1` instead of a false zero. `None` in a tie or without a cheapest.
        """
        if len(self.cheapest) != 1:
            return None
        lowest, following = sorted(
            Fraction(line.comparable_cost)
            for line in self.suppliers
            if line.comparable_cost is not None and not line.blockers
        )[:2]
        percent = _decimal((following - lowest) / following * 100)
        if percent < _SMALLEST_PERCENT:
            return f"<{_SMALLEST_PERCENT}"
        return str(percent.quantize(_SMALLEST_PERCENT, rounding=ROUND_HALF_UP))


def find_cost(presentation: Presentation, lists: Sequence[ApprovedList]) -> FoundCost:
    """The presentation's cost in the lists of its supplier; of two with one date, the last wins."""
    code = lookup_key(presentation.supplier_code)
    newest_first = sorted(reversed(lists), key=lambda item: item.listed_at, reverse=True)
    for age, price_list in enumerate(newest_first):
        rows = [row for row in price_list.rows if lookup_key(row.record.supplier_code) == code]
        if not rows:
            continue
        blockers = [Blocker.MISSING_FROM_LATEST_LIST] if age else []
        if len(rows) > 1:
            numbers = tuple(row.row_number for row in rows)
            return FoundCost(presentation, None, (*blockers, Blocker.AMBIGUOUS_CODE), numbers)
        (row,) = rows
        if is_clearly_different(presentation.description, row.record.description):
            blockers.append(Blocker.TO_REVIEW)
        if row.record.unit_cost_net == 0:
            blockers.append(Blocker.ZERO_COST)
        cost = SavedCost(
            price_list.import_id,
            price_list.file_name,
            price_list.listed_at,
            row.row_number,
            row.record,
        )
        return FoundCost(presentation, cost, tuple(blockers))
    return FoundCost(presentation, None, (Blocker.MISSING_FROM_LATEST_LIST,))


def _base(unit: Unit) -> Unit:
    return _PARTS[unit][0] if unit in _PARTS else unit


def _exact_unit_cost(presentation: Presentation, cost: SavedCost) -> Fraction:
    parts = _PARTS[presentation.unit][1] if presentation.unit in _PARTS else 1
    return Fraction(cost.record.unit_cost_net) * parts / Fraction(presentation.quantity)


def _decimal(value: Fraction) -> Decimal:
    with localcontext() as context:
        context.prec = _PRECISION
        return Decimal(value.numerator) / Decimal(value.denominator)


def _comparison_currency(found: Sequence[FoundCost], rate: FxSnapshot | None) -> str:
    """The rate's target, unless the costs share a currency that the rate does not convert."""
    shared = {item.cost.currency for item in found if item.cost and not item.blockers}
    if len(shared) == 1 and (rate is None or rate.from_currency not in shared):
        return shared.pop()
    return TARGET_CURRENCY if rate is None else rate.to_currency


def _compared_unit(units: Sequence[Unit]) -> Unit | None:
    """The base unit most suppliers use, `None` when there is no single one."""
    ranking = Counter(units).most_common(2)
    if not ranking or (len(ranking) == 2 and ranking[0][1] == ranking[1][1]):
        return None
    return ranking[0][0]


def compare_suppliers(
    found: Sequence[FoundCost], now: datetime, rate: FxSnapshot | None = None
) -> Comparison:
    """Compare one product across suppliers, each with a single presentation."""
    currency = _comparison_currency(found, rate)
    exact: dict[int, Fraction] = {}  # per position, the cost in `currency`
    converted = False
    lines: list[SupplierCost] = []
    for position, item in enumerate(found):
        cost, blockers = item.cost, item.blockers
        own_currency = unit_cost = None
        if cost is not None:
            own_currency = cost.currency
            own_cost = _exact_unit_cost(item.presentation, cost)
            unit_cost = _decimal(own_cost)
            if own_currency == currency:
                exact[position] = own_cost
            elif rate and (rate.from_currency, rate.to_currency) == (own_currency, currency):
                exact[position] = own_cost * Fraction(rate.rate)
                converted = True
            else:
                blockers = (*blockers, Blocker.NO_EXCHANGE_RATE)
        lines.append(
            SupplierCost(
                item.presentation,
                cost,
                item.repeated_rows,
                own_currency,
                unit_cost,
                _decimal(exact[position]) if position in exact else None,
                cost is not None and now - cost.listed_at > OLD_LIST_AGE,
                blockers,
            )
        )

    comparable = [position for position, line in enumerate(lines) if not line.blockers]
    unit = _compared_unit([_base(lines[i].presentation.unit) for i in comparable])
    for position in comparable:
        if _base(lines[position].presentation.unit) != unit:
            lines[position] = replace(
                lines[position], blockers=(Blocker.UNITS_NOT_CONVERTIBLE,)
            )
    candidates = [position for position in comparable if not lines[position].blockers]
    cheapest: tuple[str, ...] = ()
    if len(candidates) > 1:
        lowest = min(exact[position] for position in candidates)
        cheapest = tuple(
            lines[position].presentation.supplier
            for position in candidates
            if exact[position] == lowest
        )
    return Comparison(tuple(lines), currency, unit, rate if converted else None, cheapest)
