"""HTTP API tests for compared products and the cheapest supplier (issue #251)."""

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.manage_compared_products import ManageComparedProducts
from pricor.domain.contract import ContractRecord
from pricor.domain.fx import FxSnapshot
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.ports.fx_rates import FxUnavailableError
from pricor.shared.ports.price_history import ImportedRecord

NOW = datetime(2026, 12, 29, 12, tzinfo=UTC)
CINTA = "Cinta aisladora 20 m"


class FakeFx:
    def __init__(self):
        self.rates = {"oficial": "1000", "blue": "1200"}
        self.asked = []
        self.fail = False

    def snapshot(self, from_currency, to_currency, rate_type, side):
        self.asked.append((from_currency, to_currency, rate_type, side))
        if self.fail:
            raise FxUnavailableError("cannot reach the source")
        return FxSnapshot(Decimal(self.rates[rate_type]), rate_type, side, "dolarapi", NOW)


class Api:
    def __init__(self, assistant=None):
        self.db = SqliteDatabase(":memory:")
        self.fx = FakeFx()
        store, lists = SqliteComparedProductStore(self.db), SqliteSupplierLists(self.db)
        dependencies = ApiDependencies(
            use_case=MagicMock(),
            compared_products=ManageComparedProducts(store, lists),
            comparison=CompareProducts(store, lists, self.fx, clock=lambda: NOW),
            assistant=assistant,
        )
        self.client = TestClient(create_app(dependencies))

    def add_list(self, supplier, cost, currency="ARS", days_ago=1, code="A1", description=CINTA, copies=1):
        import_id = f"{supplier}-{days_ago}"
        record = ContractRecord(code, description, Decimal(cost), currency)
        rows = [ImportedRecord(number, record) for number in range(2, 2 + copies)]
        self.db.history.record_import(import_id, supplier, NOW - timedelta(days=days_ago), rows)
        with self.db.transaction() as connection:
            blob = json.dumps({"f": {"file_name": f"{import_id}.xlsx", "supplier_name": supplier}})
            connection.execute("insert into sessions values (?, ?, ?)", (import_id, blob, ""))

    def create(self, *suppliers, **changes):
        body = {"name": "Cinta", "presentations": [item(name, **changes) for name in suppliers]}
        response = self.client.post("/compared-products", json=body)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def compared(self, product_id, **params):
        response = self.client.get(f"/compared-products/{product_id}", params=params)
        assert response.status_code == 200, response.text
        return response.json()


def item(supplier, **changes):
    return {
        "supplier": supplier,
        "supplier_code": "A1",
        "description": CINTA,
        "quantity": "1",
        "unit": "piece",
        **changes,
    }


@pytest.fixture
def api():
    api = Api()
    yield api
    api.db.close()


def error_of(response):
    return response.status_code, response.json()["error"]["code"]


# -- create, read, edit, delete --


def test_a_product_is_created_and_compared(api):
    api.add_list("Alfa", "8700.00")
    api.add_list("Beta", "855.00")
    created = api.client.post(
        "/compared-products",
        json={
            "name": "  Cinta  ",
            "presentations": [item(" alfa", quantity="10"), item("Beta", equivalent=True)],
        },
    )
    assert created.status_code == 201
    assert created.json() == {
        "id": created.json()["id"],
        "name": "Cinta",
        "presentations": [
            {**item("Alfa", quantity="10"), "equivalent": False},
            {**item("Beta"), "equivalent": True},
        ],
    }

    body = api.compared(created.json()["id"])

    assert body["exchange_rate"] is None
    product = body["product"]
    assert (product["cheapest"], product["tie"]) == (["Beta"], False)
    assert product["saving_percent"] == "1.7"
    assert (product["currency"], product["unit"]) == ("ARS", "piece")
    assert product["suppliers"][0] == {
        "presentation": {**item("Alfa", quantity="10"), "equivalent": False},
        "cost": {
            "import_id": "Alfa-1",
            "file_name": "Alfa-1.xlsx",
            "row_number": 2,
            "listed_at": (NOW - timedelta(days=1)).isoformat(),
            "description": CINTA,
            "unit_cost_net": "8700.00",
            "currency": "ARS",
        },
        "repeated_rows": [],
        "unit_cost": "870",
        "currency": "ARS",
        "comparable_cost": "870",
        "old_list": False,
        "blockers": [],
    }


def test_a_product_can_be_renamed_and_deleted(api):
    api.add_list("Alfa", "1")
    product_id = api.create("Alfa")

    renamed = api.client.patch(f"/compared-products/{product_id}", json={"name": " Cinta PVC "})
    assert (renamed.status_code, renamed.json()["name"]) == (200, "Cinta PVC")
    assert api.client.get("/compared-products").json()["products"][0]["name"] == "Cinta PVC"

    assert api.client.delete(f"/compared-products/{product_id}").status_code == 204
    assert api.client.get("/compared-products").json() == {"exchange_rate": None, "products": []}


def test_a_supplier_is_added_changed_and_removed_without_touching_the_others(api):
    for supplier in ("Alfa", "Hnos. A/B"):
        api.add_list(supplier, "100")
    product_id = api.create("Alfa")
    url = f"/compared-products/{product_id}/presentation"

    assert api.client.put(url, json=item("Hnos. A/B")).status_code == 200
    changed = api.client.put(url, json=item("hnos. a/b", quantity=5, unit="kg"))
    assert [(p["supplier"], p["quantity"], p["unit"]) for p in changed.json()["presentations"]] == [
        ("Alfa", "1", "piece"),
        ("Hnos. A/B", "5", "kg"),
    ]

    removed = api.client.delete(url, params={"supplier": "Hnos. A/B"})
    assert [p["supplier"] for p in removed.json()["presentations"]] == ["Alfa"]
    missing = api.client.delete(url, params={"supplier": "Hnos. A/B"})
    assert error_of(missing) == (404, "presentation_not_found")


@pytest.mark.parametrize(
    ("method", "path", "body"),
    [
        ("GET", "", None),
        ("PATCH", "", {"name": "x"}),
        ("DELETE", "", None),
        ("PUT", "/presentation", item("Alfa")),
        ("DELETE", "/presentation?supplier=Alfa", None),
    ],
)
def test_an_unknown_product_is_a_404(api, method, path, body):
    api.add_list("Alfa", "1")
    response = api.client.request(method, f"/compared-products/nope{path}", json=body)
    assert error_of(response) == (404, "compared_product_not_found")


# -- refused writes --


@pytest.mark.parametrize(
    "changes",
    [
        {"quantity": None},
        {"quantity": ""},
        {"quantity": "0"},
        {"quantity": "-1"},
        {"quantity": "docena"},
        {"unit": None},
        {"unit": "bulto"},
        {"supplier_code": " "},
        {"supplier_code": "ZZZ"},  # not in any list of the supplier
        {"supplier": "Nadie"},
        {"description": " "},
    ],
)
def test_a_write_without_confirmed_units_or_a_known_row_is_refused(api, changes):
    api.add_list("Alfa", "1")
    api.add_list("Beta", "1")
    product_id = api.create("Alfa")

    body = {"name": "Otra", "presentations": [item("Beta") | changes]}
    assert api.client.post("/compared-products", json=body).status_code == 422
    url = f"/compared-products/{product_id}/presentation"
    assert api.client.put(url, json=item("Beta") | changes).status_code == 422

    (product,) = api.client.get("/compared-products").json()["products"]
    assert [line["presentation"]["supplier"] for line in product["suppliers"]] == ["Alfa"]


@pytest.mark.parametrize("field", ["quantity", "unit"])
def test_units_are_never_assumed(api, field):
    api.add_list("Alfa", "1")
    presentation = item("Alfa")
    del presentation[field]
    body = {"name": "Cinta", "presentations": [presentation]}
    assert api.client.post("/compared-products", json=body).status_code == 422


def test_a_supplier_cannot_be_twice_in_a_product(api):
    api.add_list("Alfa", "1")
    body = {"name": "Cinta", "presentations": [item("Alfa"), item("ALFA")]}
    assert error_of(api.client.post("/compared-products", json=body)) == (422, "invalid_input")


def test_a_product_needs_a_name(api):
    api.add_list("Alfa", "1")
    body = {"name": " ", "presentations": [item("Alfa")]}
    assert api.client.post("/compared-products", json=body).status_code == 422
    product_id = api.create("Alfa")
    response = api.client.patch(f"/compared-products/{product_id}", json={"name": ""})
    assert response.status_code == 422


# -- what the comparison reports --


def test_a_repeated_code_is_reported_as_ambiguous(api):
    api.add_list("Alfa", "1", copies=2)
    api.add_list("Beta", "90")
    product = api.compared(api.create("Alfa", "Beta"))["product"]
    line = product["suppliers"][0]
    assert (line["cost"], line["repeated_rows"], line["blockers"]) == (None, [2, 3], ["ambiguous_code"])
    assert product["cheapest"] == []


def test_a_changed_description_is_to_review_until_it_is_confirmed_again(api):
    api.add_list("Alfa", "80", days_ago=9)
    api.add_list("Beta", "90")
    product_id = api.create("Alfa", "Beta")
    api.add_list("Alfa", "50", description="Cinta aisladora 10 m")

    product = api.compared(product_id)["product"]
    assert product["suppliers"][0]["blockers"] == ["to_review"]
    assert product["cheapest"] == []

    confirmed = item("Alfa", description="Cinta aisladora 10 m")
    api.client.put(f"/compared-products/{product_id}/presentation", json=confirmed)
    assert api.compared(product_id)["product"]["cheapest"] == ["Alfa"]


def test_a_product_missing_from_the_latest_list_keeps_its_last_cost(api):
    api.add_list("Alfa", "80", days_ago=40)
    api.add_list("Beta", "90")
    product_id = api.create("Alfa", "Beta")
    api.add_list("Alfa", "5", code="B2")

    line = api.compared(product_id)["product"]["suppliers"][0]
    assert line["blockers"] == ["missing_from_latest_list"]
    assert (line["cost"]["file_name"], line["cost"]["unit_cost_net"]) == ("Alfa-40.xlsx", "80")
    assert line["old_list"] is True


# -- one exchange rate for the whole table --


def test_the_whole_table_uses_one_rate_asked_once(api):
    api.add_list("Alfa", "10", "USD", days_ago=25)
    api.add_list("Beta", "9", "USD")
    api.add_list("Gama", "9500")
    api.create("Alfa", "Beta")
    api.create("Beta", "Gama")

    body = api.client.get("/compared-products").json()

    assert api.fx.asked == [("USD", "ARS", "oficial", "venta")]
    assert body["exchange_rate"] == {
        "from": "USD",
        "to": "ARS",
        "rate_type": "oficial",
        "side": "venta",
        "error": None,
        "snapshot": {
            "rate": "1000",
            "rate_type": "oficial",
            "side": "venta",
            "source": "dolarapi",
            "quoted_at": NOW.isoformat(),
            "date": "2026-12-29",
            "stale": False,
        },
    }
    assert [product["cheapest"] for product in body["products"]] == [["Beta"], ["Beta"]]
    line = body["products"][0]["suppliers"][0]
    assert (line["unit_cost"], line["currency"], line["comparable_cost"]) == ("10", "USD", "10000")


def test_another_rate_can_be_chosen(api):
    api.add_list("Alfa", "1", "USD")
    api.add_list("Beta", "1100")
    product_id = api.create("Alfa", "Beta")

    assert api.compared(product_id)["product"]["cheapest"] == ["Alfa"]
    blue = api.compared(product_id, rate_type="blue", side="compra")
    assert blue["product"]["cheapest"] == ["Beta"]
    assert (blue["exchange_rate"]["rate_type"], blue["exchange_rate"]["side"]) == ("blue", "compra")

    asked = len(api.fx.asked)
    manual = api.compared(product_id, rate="1.099,50")
    assert manual["product"]["cheapest"] == ["Alfa"]
    assert manual["exchange_rate"]["snapshot"]["rate"] == "1099.50"
    assert manual["exchange_rate"]["rate_type"] == "manual"
    assert len(api.fx.asked) == asked


@pytest.mark.parametrize(
    "params",
    [{"rate_type": "nope"}, {"side": "nope"}, {"rate": "0"}, {"rate": "x"}, {"rate": "1", "rate_type": "blue"}],
)
def test_an_invalid_rate_is_refused(api, params):
    response = api.client.get("/compared-products", params=params)
    assert error_of(response) == (422, "invalid_input")


def test_without_a_rate_the_foreign_cost_is_shown_but_cannot_win(api):
    api.add_list("Alfa", "1", "USD")
    api.add_list("Beta", "1100")
    api.fx.fail = True

    body = api.compared(api.create("Alfa", "Beta"))

    assert body["exchange_rate"]["snapshot"] is None
    assert body["exchange_rate"]["error"] == "cannot reach the source"
    line = body["product"]["suppliers"][0]
    assert (line["unit_cost"], line["comparable_cost"]) == ("1", None)
    assert line["blockers"] == ["no_exchange_rate"]
    assert body["product"]["cheapest"] == []


def test_the_source_is_not_asked_when_every_cost_is_in_pesos(api):
    api.add_list("Alfa", "1")
    api.compared(api.create("Alfa"))
    assert api.fx.asked == []
