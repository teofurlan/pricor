from datetime import UTC, datetime, timedelta
from decimal import Decimal

from pricor.domain.cheapest_change import cheapest_change, lists_around
from pricor.domain.contract import ContractRecord
from pricor.domain.fx import FxSnapshot
from pricor.domain.supplier_comparison import (
    ApprovedList,
    Blocker,
    ListRow,
    Presentation,
    Unit,
    compare_suppliers,
    find_cost,
)

D = Decimal
NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
CINTA = "Cinta aisladora 20 m"
RATE = FxSnapshot(D("1000"), "oficial", "venta", "dolarapi", NOW)


def price_list(cost, currency="ARS", description=CINTA, name="list", days_ago=1):
    """A list with one row, or without the product when `cost` is `None`."""
    rows = () if cost is None else (ListRow(2, ContractRecord("A1", description, D(cost), currency)),)
    return ApprovedList(name, None, NOW - timedelta(days=days_ago), rows)


OLD = {"name": "old", "days_ago": 9}


def change(old, new, others, rate=None):
    """The change made by a list of Beta that goes from `old` (`None`: its first) to `new`."""
    beta = Presentation("Beta", "A1", CINTA, D(1), Unit.PIECE)
    rest = [
        find_cost(Presentation(name, "A1", CINTA, D(1), Unit.PIECE), [item])
        for name, item in others.items()
    ]
    earlier = [] if old is None else [old]
    before = compare_suppliers([*rest, find_cost(beta, earlier)], NOW, rate)
    after = compare_suppliers([*rest, find_cost(beta, [*earlier, new])], NOW, rate)
    return cheapest_change("beta", before, after)


ALFA = {"Alfa": price_list("870")}


def test_a_lower_cost_can_make_the_supplier_the_cheapest():
    found = change(price_list("900", **OLD), price_list("855"), ALFA)
    assert (found.before, found.after.cheapest, found.lost) == (("Alfa",), ("Beta",), None)


def test_a_higher_cost_can_make_another_supplier_the_cheapest():
    found = change(price_list("855", **OLD), price_list("900"), ALFA)
    assert (found.before, found.after.cheapest, found.lost) == (("Beta",), ("Alfa",), None)


def test_a_new_cost_that_leaves_the_same_cheapest_is_not_a_change():
    assert change(price_list("855", **OLD), price_list("860"), ALFA) is None
    assert change(price_list("900", **OLD), price_list("880"), ALFA) is None


def test_reaching_a_tie_is_a_change():
    found = change(price_list("900", **OLD), price_list("870"), ALFA)
    assert found.after.tie


def test_a_product_missing_from_the_new_list_is_the_reason():
    others = {**ALFA, "Gama": price_list("880")}
    found = change(price_list("855", **OLD), price_list(None), others)
    assert found.after.cheapest == ("Alfa",)
    assert found.lost.presentation.supplier == "Beta"
    assert found.lost.blockers == (Blocker.MISSING_FROM_LATEST_LIST,)


def test_the_reason_is_given_even_when_nobody_is_the_cheapest_any_more():
    found = change(price_list("855", **OLD), price_list(None), ALFA)
    assert found.after.cheapest == ()
    assert found.lost.blockers == (Blocker.MISSING_FROM_LATEST_LIST,)


def test_a_pair_that_needs_review_is_the_reason():
    found = change(
        price_list("855", **OLD), price_list("500", description="Martillo de goma 500 g"), ALFA
    )
    assert found.lost.blockers == (Blocker.TO_REVIEW,)


def test_losing_a_supplier_that_was_not_the_cheapest_is_not_a_change():
    assert change(price_list("900", **OLD), price_list(None), ALFA) is None


def test_a_first_list_can_make_its_supplier_the_cheapest():
    found = change(None, price_list("855"), ALFA)
    assert (found.before, found.after.cheapest) == ((), ("Beta",))


def test_a_first_list_that_is_not_the_cheapest_is_not_a_change():
    assert change(None, price_list("900"), ALFA) is None


def test_an_earlier_row_of_another_product_is_not_held_against_the_new_one():
    earlier = price_list("900", description="Martillo de goma 500 g", **OLD)
    assert change(earlier, price_list("855"), ALFA) is None


def test_both_sides_use_the_same_rate():
    found = change(price_list("0.90", "USD", **OLD), price_list("0.86", "USD"), ALFA, RATE)
    assert (found.before, found.after.cheapest) == (("Alfa",), ("Beta",))


def test_a_missing_rate_is_never_attributed_to_the_list():
    others = {"Alfa": price_list("0.87", "USD"), "Gama": price_list("0.88", "USD")}
    assert change(price_list("0.80", "USD", **OLD), price_list("855"), others) is None


def test_the_lists_around_an_import_leave_out_the_later_ones():
    lists = [price_list("1", name=name) for name in ("a", "b", "c")]
    before, upto = lists_around(lists, "b")
    assert [item.import_id for item in before] == ["a"]
    assert [item.import_id for item in upto] == ["a", "b"]
