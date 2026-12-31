"""HTTP API tests for the suggested rows of other suppliers (issue #252)."""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import SqliteSupplierLists
from pricor.comparison.application.comment_candidates import CommentCandidates
from pricor.comparison.application.suggest_candidates import SuggestCandidates
from pricor.comparison.ports.difference_reader import Difference, DifferenceKind
from pricor.domain.contract import ContractRecord
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.ports.model_errors import ModelSchemaError
from pricor.shared.ports.price_history import ImportedRecord

NOW = datetime(2026, 12, 30, 12, tzinfo=UTC)
EAN = "7790001000019"
FILLER = ("Martillo carpintero", "Pintura latex blanca 4 l", "Llana dentada", "Candado bronce 40 mm")


class Api:
    def __init__(self):
        self.db = SqliteDatabase(":memory:")
        self.client = self.serve(SuggestCandidates(SqliteSupplierLists(self.db)))

    @staticmethod
    def serve(candidates):
        dependencies = ApiDependencies(use_case=MagicMock(), candidates=candidates)
        return TestClient(create_app(dependencies))

    def add_list(self, supplier, *rows, days_ago=1):
        records = [
            ImportedRecord(number, ContractRecord(code, text, Decimal("870.50"), "ARS", **more))
            for number, (code, text, more) in enumerate(rows, start=2)
        ]
        self.db.history.record_import(
            f"{supplier}-{days_ago}", supplier, NOW - timedelta(days=days_ago), records
        )

    def ask(self, supplier="Alfa", code="A1"):
        params = {"supplier": supplier, "supplier_code": code}
        return self.client.get("/compared-products/candidates", params=params)


def row(code, text, **more):
    return code, text, more


def filler():
    return [row(f"F{n}", text) for n, text in enumerate(FILLER)]


@pytest.fixture
def api():
    api = Api()
    yield api
    api.db.close()


def test_suggests_the_rows_of_the_other_suppliers_with_their_reason(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m caja x50"), row("A2", "Cinta aisladora Acme 20 m"))
    api.add_list("Beta", *filler(), row("B1", "CINTA AISLADORA ACME 20 MTS"))

    response = api.ask()

    assert response.status_code == 200, response.text
    body = response.json()
    assert body.pop("version") == api.ask().json()["version"]
    assert body == {
        "product": {
            "supplier": "Alfa",
            "supplier_code": "A1",
            "cost": {
                "import_id": "Alfa-1",
                "file_name": None,
                "row_number": 2,
                "listed_at": (NOW - timedelta(days=1)).isoformat(),
                "description": "Cinta aisladora Acme 20 m caja x50",
                "unit_cost_net": "870.50",
                "currency": "ARS",
            },
            "proposed": {"quantity": "50", "unit": "piece"},
        },
        "candidates": [
            {
                "supplier": "Beta",
                "supplier_code": "B1",
                "cost": {
                    "import_id": "Beta-1",
                    "file_name": None,
                    "row_number": 6,
                    "listed_at": (NOW - timedelta(days=1)).isoformat(),
                    "description": "CINTA AISLADORA ACME 20 MTS",
                    "unit_cost_net": "870.50",
                    "currency": "ARS",
                },
                "proposed": None,
                "reasons": ["text"],
                "differences": {"product": ["50 u"], "candidate": []},
            }
        ],
    }


def test_a_shared_barcode_is_the_first_reason(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m", barcode=EAN))
    api.add_list("Beta", *filler(), row("B1", "CTA NGRA", barcode=EAN))

    (candidate,) = api.ask().json()["candidates"]

    assert (candidate["supplier_code"], candidate["reasons"]) == ("B1", ["barcode"])


def test_only_the_latest_list_of_each_supplier_is_searched(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m"))
    api.add_list("Beta", *filler(), row("B1", "Cinta aisladora Acme 20 m"), days_ago=9)
    api.add_list("Beta", *filler())

    assert api.ask().json()["candidates"] == []


def test_a_product_that_left_the_latest_list_is_still_looked_for(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m"), days_ago=9)
    api.add_list("Alfa", row("A2", "Martillo"))
    api.add_list("Beta", *filler(), row("B1", "Cinta aisladora Acme 20 m"))

    body = api.ask().json()

    assert body["product"]["cost"]["import_id"] == "Alfa-9"
    assert [item["supplier_code"] for item in body["candidates"]] == ["B1"]


def test_nothing_is_saved(api):
    api.add_list("Alfa", row("A1", "Cinta", barcode=EAN))
    api.add_list("Beta", row("B1", "Cinta", barcode=EAN))

    assert api.ask().json()["candidates"]

    with api.db.transaction() as connection:
        assert connection.execute("select count(*) from compared_products").fetchone() == (0,)


@pytest.mark.parametrize(("supplier", "code"), [("Nadie", "A1"), ("Alfa", "ZZ"), ("", "A1"), ("Alfa", " ")])
def test_an_unknown_product_is_refused(api, supplier, code):
    api.add_list("Alfa", row("A1", "Cinta"))

    response = api.ask(supplier, code)

    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_input")


def test_a_code_repeated_in_the_list_is_refused_instead_of_picking_one(api):
    api.add_list("Alfa", row("A1", "Cinta 10 m"), row("A1", "Cinta 20 m"))

    response = api.ask()

    assert response.status_code == 422
    assert "repeated" in response.json()["error"]["message"]


def test_without_configuration_it_says_so(api):
    response = Api.serve(None).get(
        "/compared-products/candidates", params={"supplier": "Alfa", "supplier_code": "A1"}
    )
    assert response.status_code == 409


class Reader:
    def __init__(self, result):
        self.result = result

    def read(self, product, candidates):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def comments(api, result, body=None):
    suggest = SuggestCandidates(SqliteSupplierLists(api.db))
    dependencies = ApiDependencies(
        use_case=MagicMock(), candidates=suggest, candidate_comments=CommentCandidates(suggest, Reader(result))
    )
    body = body or {"supplier": "Alfa", "supplier_code": "A1"}
    return TestClient(create_app(dependencies)).post("/compared-products/candidates/comments", json=body)


def test_the_comments_say_which_row_they_are_about(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m"))
    api.add_list("Beta", *filler(), row("B1", "Cinta aisladora Otra 20 m"))

    response = comments(api, ((Difference(DifferenceKind.BRAND, "Acme", "Otra"),),))

    assert response.status_code == 200, response.text
    assert response.json() == {
        "comments": [
            {
                "import_id": "Beta-1",
                "row_number": 6,
                "differences": [{"kind": "brand", "product": "Acme", "candidate": "Otra"}],
            }
        ]
    }


def test_a_model_that_fails_is_a_503_and_the_candidates_still_work(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m"))
    api.add_list("Beta", *filler(), row("B1", "Cinta aisladora Otra 20 m"))

    response = comments(api, ModelSchemaError("it named a row that was not sent"))

    assert (response.status_code, response.json()["error"]["code"]) == (503, "model_unavailable")
    assert len(api.ask().json()["candidates"]) == 1


def test_comments_need_a_known_product_and_a_configured_feature(api):
    api.add_list("Alfa", row("A1", "Cinta aisladora Acme 20 m"))

    assert comments(api, (), {"supplier": "Alfa", "supplier_code": "X"}).status_code == 422
    assert comments(api, (), {"supplier": "Alfa"}).status_code == 422
    unconfigured = api.client.post(
        "/compared-products/candidates/comments", json={"supplier": "Alfa", "supplier_code": "A1"}
    )
    assert unconfigured.status_code == 409
