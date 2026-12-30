"""HTTP API tests for the search of products in the approved lists (issue #253)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import SqliteSupplierLists
from pricor.comparison.application.search_products import SearchProducts
from pricor.domain.contract import ContractRecord
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.ports.price_history import ImportedRecord

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)


def serve(search):
    return TestClient(create_app(ApiDependencies(use_case=MagicMock(), product_search=search)))


class Api:
    def __init__(self):
        self.db = SqliteDatabase(":memory:")
        self.client = serve(SearchProducts(SqliteSupplierLists(self.db)))

    def add_list(self, supplier, *rows, days_ago=1):
        records = [
            ImportedRecord(number, ContractRecord(code, text, Decimal("870.50"), "ARS"))
            for number, (code, text) in enumerate(rows, start=2)
        ]
        self.db.history.record_import(
            f"{supplier}-{days_ago}", supplier, NOW - timedelta(days=days_ago), records
        )

    def ask(self, q, **more):
        return self.client.get("/compared-products/search", params={"q": q, **more})

    def codes(self, q, **more):
        return [item["supplier_code"] for item in self.ask(q, **more).json()["products"]]


@pytest.fixture
def api():
    api = Api()
    yield api
    api.db.close()


def test_returns_the_rows_with_their_list_and_the_total(api):
    api.add_list("Alfa", ("A1", "Cinta aisladora caja x50"), ("A2", "Martillo"))

    response = api.ask("cinta")

    assert response.status_code == 200, response.text
    assert response.json() == {
        "total": 1,
        "products": [
            {
                "supplier": "Alfa",
                "supplier_code": "A1",
                "cost": {
                    "import_id": "Alfa-1",
                    "file_name": None,
                    "row_number": 2,
                    "listed_at": (NOW - timedelta(days=1)).isoformat(),
                    "description": "Cinta aisladora caja x50",
                    "unit_cost_net": "870.50",
                    "currency": "ARS",
                },
                "proposed": {"quantity": "50", "unit": "piece"},
                "repeated_code": False,
            }
        ],
    }


def test_searches_the_latest_list_of_every_supplier(api):
    api.add_list("Alfa", ("OLD", "Cinta vieja"), days_ago=9)
    api.add_list("Alfa", ("A1", "Cinta"))
    api.add_list("Beta", ("B1", "Cinta"))

    assert api.codes("cinta") == ["A1", "B1"]


def test_can_search_one_supplier(api):
    api.add_list("Alfa", ("A1", "Cinta"))
    api.add_list("Beta", ("B1", "Cinta"))

    assert api.codes("cinta", supplier=" beta ") == ["B1"]


def test_the_limit_does_not_change_the_total(api):
    api.add_list("Alfa", *((f"A{n}", "Cinta") for n in range(30)))

    assert (len(api.codes("cinta")), api.ask("cinta").json()["total"]) == (20, 30)
    assert len(api.codes("cinta", limit=5)) == 5


def test_an_unknown_supplier_is_refused(api):
    response = api.ask("cinta", supplier="Nadie")
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_input")


@pytest.mark.parametrize("params", [{"limit": 0}, {"limit": 51}, {"q": "x" * 201}])
def test_a_query_out_of_range_is_refused(api, params):
    assert api.ask(**({"q": "cinta"} | params)).status_code == 422


def test_nothing_to_look_for_finds_nothing(api):
    api.add_list("Alfa", ("A1", "Cinta"))
    assert api.ask("  ").json() == {"total": 0, "products": []}


def test_without_configuration_it_says_so():
    assert serve(None).get("/compared-products/search", params={"q": "cinta"}).status_code == 409
