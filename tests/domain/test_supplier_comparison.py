from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from pricor.domain.contract import ContractRecord
from pricor.domain.fx import FxSnapshot
from pricor.domain.supplier_comparison import (
    ApprovedList,
    Blocker,
    ListRow,
    Presentation,
    PresentationError,
    Unit,
    compare_suppliers,
    find_cost,
)

D = Decimal
NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
CINTA = "Cinta aisladora 20 m"


def presentation(supplier, quantity="1", unit=Unit.PIECE, code="A1", description=CINTA):
    return Presentation(supplier, code, description, D(quantity), unit)


def row(cost, currency="ARS", number=2, code="A1", description=CINTA):
    return ListRow(number, ContractRecord(code, description, D(cost), currency))


def price_list(*rows, days_ago=1, name="lista.xlsx"):
    return ApprovedList(f"import-{days_ago}", name, NOW - timedelta(days=days_ago), rows)


def usd_rate(value="1000"):
    return FxSnapshot(D(value), "oficial", "venta", "dolarapi", NOW)


def compare(*entries, rate=None):
    """`entries` are `(presentation, lists)` pairs, or `(presentation, row)` for a single list."""
    found = []
    for item, lists in entries:
        lists = [price_list(lists)] if isinstance(lists, ListRow) else lists
        found.append(find_cost(item, lists))
    return compare_suppliers(found, NOW, rate)


def blockers(result):
    return {line.presentation.supplier: line.blockers for line in result.suppliers}


# -- the units the user confirms --


@pytest.mark.parametrize("quantity", [None, D(0), D(-1), D("NaN"), D("Infinity")])
def test_a_presentation_without_confirmed_units_is_refused(quantity):
    with pytest.raises(PresentationError):
        Presentation("A", "A1", CINTA, quantity, Unit.PIECE)


@pytest.mark.parametrize("unit", [None, "piece"])
def test_a_presentation_without_a_known_unit_is_refused(unit):
    with pytest.raises(PresentationError):
        Presentation("A", "A1", CINTA, D(1), unit)


@pytest.mark.parametrize(("supplier", "code"), [(" ", "A1"), ("A", "")])
def test_a_presentation_needs_a_supplier_and_a_code(supplier, code):
    with pytest.raises(PresentationError):
        Presentation(supplier, code, CINTA, D(1), Unit.PIECE)


# -- where each cost comes from --


def test_the_cost_comes_from_the_latest_list_and_keeps_its_origin():
    lists = [
        price_list(row("90", number=5), days_ago=20, name="vieja.xlsx"),
        price_list(row("100", number=7, code=" a1 "), row("1", code="B2"), name="nueva.xlsx"),
    ]

    found = find_cost(presentation("A"), lists)

    assert found.cost.record.unit_cost_net == D(100)
    assert (found.cost.file_name, found.cost.row_number) == ("nueva.xlsx", 7)
    assert found.cost.listed_at == NOW - timedelta(days=1)
    assert found.blockers == ()


def test_the_latest_list_is_chosen_by_date_whatever_the_order():
    lists = [price_list(row("100"), days_ago=1), price_list(row("90"), days_ago=20)]
    assert find_cost(presentation("A"), lists).cost.record.unit_cost_net == D(100)


def test_of_two_lists_with_one_date_the_last_one_counts():
    lists = [price_list(row("90")), price_list(row("100"))]
    assert find_cost(presentation("A"), lists).cost.record.unit_cost_net == D(100)


# -- the cheapest supplier --


def test_the_cheapest_supplier_has_the_lowest_cost_per_unit():
    result = compare(
        (presentation("A", "10"), row("8700")), (presentation("B"), row("855"))
    )

    assert result.cheapest == ("B",)
    assert [line.comparable_cost for line in result.suppliers] == [D(870), D(855)]
    assert (result.currency, result.unit) == ("ARS", Unit.PIECE)
    assert result.rate is None


def test_units_of_the_same_kind_are_converted():
    result = compare(
        (presentation("A", "50", Unit.CENTIMETER), row("60")),
        (presentation("B", "20", Unit.METER), row("2000")),
    )

    assert result.cheapest == ("B",)
    assert [line.comparable_cost for line in result.suppliers] == [D(120), D(100)]
    assert result.unit is Unit.METER


def test_a_tie_is_reported_as_a_tie_and_does_not_depend_on_rounding():
    result = compare(
        (presentation("A", "3"), row("10")),
        (presentation("B", "6"), row("20")),
        (presentation("C"), row("4")),
    )
    assert result.cheapest == ("A", "B")
    assert result.tie


def test_one_supplier_alone_is_not_the_cheapest():
    result = compare((presentation("A"), row("100")))
    assert result.cheapest == ()
    assert not result.tie
    assert blockers(result) == {"A": ()}


def test_comparing_nothing_has_no_cheapest():
    result = compare()
    assert (result.suppliers, result.cheapest, result.unit) == ((), (), None)


# -- what stops a supplier from being the cheapest --


def test_units_that_cannot_be_converted_have_no_cheapest():
    result = compare(
        (presentation("A", unit=Unit.METER), row("1")),
        (presentation("B", unit=Unit.KILOGRAM), row("100")),
    )

    assert result.cheapest == ()
    assert set(blockers(result).values()) == {(Blocker.UNITS_NOT_CONVERTIBLE,)}
    assert [line.unit_cost for line in result.suppliers] == [D(1), D(100)]  # both are still shown


def test_a_supplier_with_other_units_does_not_stop_the_rest():
    result = compare(
        (presentation("A", unit=Unit.METER), row("90")),
        (presentation("B", unit=Unit.METER), row("80")),
        (presentation("C", unit=Unit.KILOGRAM), row("1")),
    )

    assert result.cheapest == ("B",)
    assert blockers(result) == {"A": (), "B": (), "C": (Blocker.UNITS_NOT_CONVERTIBLE,)}


def test_a_product_missing_from_the_latest_list_keeps_its_last_cost_but_cannot_win():
    missing = [
        price_list(row("1"), days_ago=20, name="vieja.xlsx"),
        price_list(row("5", code="B2"), days_ago=1),
    ]
    result = compare(
        (presentation("A"), missing), (presentation("B"), row("90")), (presentation("C"), row("80"))
    )

    assert result.cheapest == ("C",)
    line = result.suppliers[0]
    assert line.blockers == (Blocker.MISSING_FROM_LATEST_LIST,)
    assert (line.cost.file_name, line.cost.record.unit_cost_net) == ("vieja.xlsx", D(1))
    assert line.cost.listed_at == NOW - timedelta(days=20)


@pytest.mark.parametrize("lists", [[], [price_list(row("5", code="B2"))]])
def test_a_product_that_was_never_listed_has_no_cost(lists):
    result = compare((presentation("A"), lists), (presentation("B"), row("90")))
    line = result.suppliers[0]
    assert (line.cost, line.unit_cost, line.comparable_cost) == (None, None, None)
    assert line.blockers == (Blocker.MISSING_FROM_LATEST_LIST,)


def test_a_repeated_code_is_ambiguous_and_no_row_is_picked():
    repeated = [price_list(row("1", number=4), row("1", number=9))]
    result = compare(
        (presentation("A"), repeated), (presentation("B"), row("90")), (presentation("C"), row("80"))
    )

    assert result.cheapest == ("C",)
    line = result.suppliers[0]
    assert (line.cost, line.repeated_rows) == (None, (4, 9))
    assert line.blockers == (Blocker.AMBIGUOUS_CODE,)


def test_a_clearly_different_description_is_to_review():
    result = compare(
        (presentation("A"), row("1", description="Cinta aisladora 10 m")),
        (presentation("B"), row("90", description="CINTA AISLADORA 20M")),
        (presentation("C"), row("80")),
    )
    assert result.cheapest == ("C",)
    assert blockers(result) == {"A": (Blocker.TO_REVIEW,), "B": (), "C": ()}


def test_a_zero_cost_cannot_win():
    result = compare(
        (presentation("A"), row("0")), (presentation("B"), row("90")), (presentation("C"), row("80"))
    )
    assert result.cheapest == ("C",)
    assert result.suppliers[0].blockers == (Blocker.ZERO_COST,)


# -- how much is saved --


@pytest.mark.parametrize(
    ("costs", "percent"),
    [
        (["870", "855", "2000"], "1.7"),  # against the second cheapest
        (["1000", "987.5"], "1.3"),  # half up
        (["1000", "999.9"], "<0.1"),  # not a false zero
        (["1000", "999"], "0.1"),
        (["855", "855"], None),  # a tie
        (["855"], None),
    ],
)
def test_the_saving_is_measured_against_the_next_supplier(costs, percent):
    result = compare(*((presentation(f"S{i}"), row(cost)) for i, cost in enumerate(costs)))
    assert result.saving_percent == percent


def test_the_saving_leaves_out_the_suppliers_that_cannot_be_compared():
    changed = row("856", description="Martillo de goma")
    result = compare(
        (presentation("A"), row("870")), (presentation("B"), row("855")), (presentation("C"), changed)
    )
    assert result.saving_percent == "1.7"


# -- currencies --


def test_foreign_costs_are_converted_with_the_given_rate():
    result = compare(
        (presentation("A"), row("1", "USD")), (presentation("B"), row("900")), rate=usd_rate()
    )

    assert result.cheapest == ("B",)
    line = result.suppliers[0]
    assert (line.unit_cost, line.currency, line.comparable_cost) == (D(1), "USD", D(1000))
    assert line.cost.record.currency == "USD"
    assert (result.currency, result.rate) == ("ARS", usd_rate())


def test_two_foreign_lists_of_different_dates_use_the_same_rate():
    def imported_at_rate(cost, rate, days_ago):
        record = ContractRecord("A1", CINTA, D(cost), "USD", unit_cost_net_converted=D(cost) * D(rate))
        return [price_list(ListRow(2, record), days_ago=days_ago)]

    # With the rate saved with each import, A (10 x 900) would wrongly beat B (9 x 1100).
    result = compare(
        (presentation("A"), imported_at_rate("10", "900", 25)),
        (presentation("B"), imported_at_rate("9", "1100", 1)),
        rate=usd_rate("1200"),
    )

    assert result.cheapest == ("B",)
    assert [line.comparable_cost for line in result.suppliers] == [D(12000), D(10800)]


@pytest.mark.parametrize("rate", [None, usd_rate()])
def test_a_currency_without_a_rate_cannot_win(rate):
    result = compare(
        (presentation("A"), row("1", "EUR")),
        (presentation("B"), row("90")),
        (presentation("C"), row("80")),
        rate=rate,
    )
    assert result.cheapest == ("C",)
    line = result.suppliers[0]
    assert line.blockers == (Blocker.NO_EXCHANGE_RATE,)
    assert (line.unit_cost, line.currency, line.comparable_cost) == (D(1), "EUR", None)
    assert result.rate is None  # it converted nothing


def test_one_shared_foreign_currency_needs_no_rate():
    result = compare((presentation("A"), row("10", "USD")), (presentation("B"), row("9", "usd")))
    assert (result.cheapest, result.currency) == (("B",), "USD")


# -- old lists --


@pytest.mark.parametrize(("days_ago", "old"), [(30, False), (31, True)])
def test_a_list_older_than_thirty_days_warns_but_can_win(days_ago, old):
    result = compare(
        (presentation("A"), [price_list(row("80"), days_ago=days_ago)]), (presentation("B"), row("90"))
    )
    assert result.cheapest == ("A",)
    assert [line.old_list for line in result.suppliers] == [old, False]
