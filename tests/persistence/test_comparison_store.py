from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.ports.compared_products import (
    ComparedProductNotFoundError,
    PresentationNotFoundError,
)
from pricor.domain.contract import ContractRecord
from pricor.domain.supplier_comparison import ComparedProduct, Presentation, Unit
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.ports.price_history import ImportedRecord

T0 = datetime(2026, 12, 1, 10, tzinfo=UTC)


@pytest.fixture
def database():
    database = SqliteDatabase(":memory:")
    yield database
    database.close()


@pytest.fixture
def store(database):
    return SqliteComparedProductStore(database)


def presentation(supplier, code="A1", quantity="1", unit=Unit.PIECE, equivalent=False):
    return Presentation(supplier, code, "Cinta 20 m", Decimal(quantity), unit, equivalent)


def add_list(database, import_id, supplier, days, *codes):
    records = [
        ImportedRecord(number, ContractRecord(code, f"Item {code}", Decimal("10.50"), "ARS"))
        for number, code in enumerate(codes, start=2)
    ]
    database.history.record_import(import_id, supplier, T0 + timedelta(days=days), records)


# -- compared products --


def test_a_product_comes_back_exactly_as_it_was_saved(store):
    product = ComparedProduct(
        "p1",
        "Cinta",
        (presentation("Zeta", "00123", "1.50", Unit.METER), presentation("Alfa", equivalent=True)),
    )
    store.add(product)

    assert store.get("p1") == product
    assert repr(store.get("p1")) == repr(product)  # 1.50 keeps its exponent
    assert store.list() == (product,)


def test_a_supplier_has_one_presentation_and_changing_it_keeps_its_place(store):
    store.add(ComparedProduct("p1", "Cinta", (presentation("Alfa"), presentation("Beta"))))

    store.put_presentation("p1", presentation(" ALFA ", "B2", "10"))

    first, second = store.get("p1").presentations
    assert (first.supplier_code, first.quantity) == ("B2", Decimal(10))
    assert second == presentation("Beta")


def test_removing_one_supplier_leaves_the_others(store):
    store.add(ComparedProduct("p1", "Cinta", (presentation("Alfa"), presentation("Beta"))))
    store.add(ComparedProduct("p2", "Otra", (presentation("Alfa"),)))

    store.remove_presentation("p1", "alfa")

    assert store.get("p1").presentations == (presentation("Beta"),)
    assert store.get("p2").presentations == (presentation("Alfa"),)
    with pytest.raises(PresentationNotFoundError):
        store.remove_presentation("p1", "alfa")


def test_deleting_a_product_deletes_its_presentations_only(store, database):
    store.add(ComparedProduct("p1", "Cinta", (presentation("Alfa"),)))
    store.add(ComparedProduct("p2", "Otra", (presentation("Alfa"),)))

    store.delete("p1")

    assert [item.id for item in store.list()] == ["p2"]
    with database.transaction() as connection:
        rows = connection.execute("select product_id from compared_presentations").fetchall()
    assert rows == [("p2",)]


@pytest.mark.parametrize(
    "action",
    [
        lambda store: store.get("no"),
        lambda store: store.rename("no", "x"),
        lambda store: store.put_presentation("no", presentation("Alfa")),
        lambda store: store.remove_presentation("no", "Alfa"),
        lambda store: store.delete("no"),
    ],
)
def test_an_unknown_product_is_not_found(store, action):
    with pytest.raises(ComparedProductNotFoundError):
        action(store)


# -- the lists of a supplier --


def test_each_code_gets_the_lists_from_the_latest_back_to_the_one_that_has_it(database):
    add_list(database, "old", "Alfa", 0, "A1", "B2", "C3")
    add_list(database, "mid", "Alfa", 7, "A1", "B2")
    add_list(database, "new", "Alfa", 14, "a1 ", "A1", "Z9")
    add_list(database, "other", "Beta", 20, "B2")

    found = SqliteSupplierLists(database).lists_with(" ALFA ", ["A1", "B2", "nope"])

    def shape(lists):
        return [(item.import_id, [row.row_number for row in item.rows]) for item in lists]

    assert shape(found["a1"]) == [("new", [2, 3])]
    assert shape(found["b2"]) == [("mid", [3]), ("new", [])]  # oldest first
    assert shape(found["nope"]) == [("old", []), ("mid", []), ("new", [])]
    row = found["b2"][0].rows[0]
    assert (row.record.unit_cost_net, row.record.description) == (Decimal("10.50"), "Item B2")
    assert found["b2"][0].listed_at == T0 + timedelta(days=7)


def test_the_lists_go_further_back_to_know_the_cost_from_a_date_on(database):
    add_list(database, "oldest", "Alfa", 0, "A1")
    add_list(database, "old", "Alfa", 7, "A1")
    add_list(database, "mid", "Alfa", 14, "B2")
    add_list(database, "new", "Alfa", 21, "A1")

    def ids(days):
        lists = SqliteSupplierLists(database)
        found = lists.lists_with("Alfa", ["A1"], since=T0 + timedelta(days=days))
        return [item.import_id for item in found["a1"]]

    assert ids(21) == ["old", "mid", "new"]  # the first one with the code before that date
    assert ids(22) == ["new"]


def test_a_supplier_without_lists_has_none(database):
    assert SqliteSupplierLists(database).lists_with("Alfa", ["A1"]) == {"a1": ()}


def test_a_saved_list_names_its_supplier(database):
    lists = SqliteSupplierLists(database)
    assert lists.supplier_name("alfa") is None
    add_list(database, "old", "Alfa", 0, "A1")
    add_list(database, "new", "ALFA S.A.", 1, "A1")
    add_list(database, "newer", "alfa", 2, "A1")
    assert lists.supplier_name(" Alfa") == "alfa"  # as the latest list writes it


def test_the_latest_list_of_every_other_supplier_has_all_its_rows(database):
    add_list(database, "alfa-1", "Alfa", 0, "A1")
    add_list(database, "beta-1", "Beta", 0, "B1", "B2")
    add_list(database, "beta-2", "BETA", 5, "B3", "B2")
    add_list(database, "gama-1", "Gama", 3, "G1")

    found = SqliteSupplierLists(database).latest_lists(excluding=" alfa ")

    assert [(item.supplier, item.latest.import_id) for item in found] == [
        ("BETA", "beta-2"),
        ("Gama", "gama-1"),
    ]
    assert [(row.row_number, row.record.supplier_code) for row in found[0].latest.rows] == [
        (2, "B3"),
        (3, "B2"),
    ]
    assert found[0].latest.listed_at == T0 + timedelta(days=5)


def test_the_latest_lists_can_be_those_of_all_suppliers_or_of_one(database):
    add_list(database, "alfa-1", "Alfa", 0, "A1")
    add_list(database, "beta-1", "Beta", 0, "B1")
    add_list(database, "beta-2", "Beta", 5, "B2")
    lists = SqliteSupplierLists(database)

    assert [item.latest.import_id for item in lists.latest_lists()] == ["alfa-1", "beta-2"]
    assert [item.latest.import_id for item in lists.latest_lists(only=" beta ")] == ["beta-2"]


def test_rows_keep_what_the_candidate_search_needs(database):
    record = ContractRecord(
        "A1", "Cinta", Decimal("10.50"), "USD", units_per_pack=Decimal(50), barcode="7790001000019"
    )
    database.history.record_import("alfa-1", "Alfa", T0, [ImportedRecord(2, record)])
    lists = SqliteSupplierLists(database)

    assert lists.latest_lists(excluding="Beta")[0].latest.rows[0].record == record
    ((price_list,),) = lists.lists_with("Alfa", ["A1"]).values()
    assert price_list.rows[0].record == record
