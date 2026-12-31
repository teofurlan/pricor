"""HTTP API tests for the notice that a new list changes the cheapest supplier (issue #255)."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.manage_compared_products import (
    ManageComparedProducts,
)
from pricor.comparison.application.report_cheapest_changes import ReportCheapestChanges
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan

from ..application.fakes import FakeClassifier
from .test_api import ROLES, answer, upload
from .test_api_compared_products import CINTA, FakeFx, item

START = datetime(2026, 12, 1, 12, tzinfo=UTC)
OTHER = ("B2", "Martillo de goma", "50,00")  # keeps a list valid when it lacks the product


class Shop:
    def __init__(self):
        self.now = START
        self.db = SqliteDatabase(":memory:")
        self.fx = FakeFx()
        clock = lambda: self.now
        use_case = ReuseSupplierPlan(
            FileSpreadsheetReader(),
            self.db.sessions,
            [ClassifierStage("heuristics", FakeClassifier(ROLES))],
            plans=self.db.plans,
            approvals=self.db,
            clock=clock,
        )
        store, lists = SqliteComparedProductStore(self.db), SqliteSupplierLists(self.db)
        comparison = CompareProducts(store, lists, self.fx, clock=clock)
        self.client = TestClient(
            create_app(
                ApiDependencies(
                    use_case,
                    compared_products=ManageComparedProducts(store, lists),
                    comparison=comparison,
                    cheapest_changes=ReportCheapestChanges(
                        store, lists, self.db.history, use_case.get, use_case.as_approved,
                        comparison, clock,
                    ),
                )
            )
        )  # fmt: skip

    def review(self, supplier, cost, currency="ARS", description=CINTA):
        """A list ready to sign, a day after the last one. Without the product if `cost` is `None`."""
        self.now += timedelta(days=1)
        products = [OTHER] if cost is None else [("A1", description, cost), OTHER]
        rows = [["Codigo", "Descripcion", "Precio lista", "IVA"]]
        rows += [[*product, "21%"] for product in products]
        state = upload(self.client, rows=rows, supplier=supplier).json()
        options = {"price_includes_vat": "no", "currency": currency, "fx_conversion": "keep"}
        while state["status"] == "questions_pending":  # an answer can bring another question
            question = next(item["id"] for item in state["questions"] if item["id"] in options)
            state = answer(self.client, state["id"], question, options.pop(question)).json()
        assert state["status"] == "ready_for_preview", state
        return state["id"]

    def sign(self, import_id):
        assert self.client.post(f"/imports/{import_id}/approve").status_code == 200
        return import_id

    def add_list(self, *args, **kwargs):
        return self.sign(self.review(*args, **kwargs))

    def compare(self, *suppliers):
        body = {"name": "Cinta", "presentations": [item(name) for name in suppliers]}
        response = self.client.post("/compared-products", json=body)
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def changes(self, import_id=None):
        path = "/compared-products/changes" if import_id is None else f"/imports/{import_id}/cheapest-changes"
        response = self.client.get(path)
        assert response.status_code == 200, response.text
        return response.json()


@pytest.fixture
def shop():
    shop = Shop()
    yield shop
    shop.db.close()


def told(body):
    return [
        (change["supplier"], change["previous_cheapest"], change["product"]["cheapest"])
        for change in body["changes"]
    ]


def alfa_and_beta(shop, beta="900,00"):
    shop.add_list("Alfa", "870,00")
    shop.add_list("Beta", beta)
    return shop.compare("Alfa", "Beta")


def test_a_list_under_review_says_what_it_would_change_without_saving(shop):
    product = alfa_and_beta(shop)
    draft = shop.review("Beta", "855,00")

    body = shop.changes(draft)

    assert body["exchange_rate"] is None
    (change,) = body["changes"]
    assert (change["import_id"], change["supplier"], change["lost"]) == (draft, "Beta", None)
    assert change["listed_at"] == shop.now.isoformat()
    assert change["previous_cheapest"] == ["Alfa"]
    assert (change["product"]["id"], change["product"]["cheapest"]) == (product, ["Beta"])
    assert change["product"]["suppliers"][1]["cost"]["import_id"] == draft

    table = shop.client.get("/compared-products").json()["products"]
    assert table[0]["cheapest"] == ["Alfa"]
    assert shop.client.get(f"/imports/{draft}").json()["status"] == "ready_for_preview"
    assert shop.changes()["changes"] == []


def test_the_notice_is_the_same_after_signing_and_after_later_lists(shop):
    alfa_and_beta(shop)
    draft = shop.review("Beta", "855,00")
    before = told(shop.changes(draft))
    shop.sign(draft)
    assert told(shop.changes(draft)) == before == [("Beta", ["Alfa"], ["Beta"])]

    later = shop.add_list("Alfa", "800,00")
    shop.add_list("Beta", "700,00")
    assert told(shop.changes(draft)) == before
    assert told(shop.changes(later)) == [("Alfa", ["Beta"], ["Alfa"])]


def test_nothing_is_told_when_the_cheapest_stays_or_nothing_is_compared(shop):
    assert shop.changes()["changes"] == []
    first = shop.add_list("Alfa", "870,00")
    assert shop.changes(first)["changes"] == []
    shop.add_list("Beta", "900,00")
    shop.compare("Alfa", "Beta")
    assert shop.changes(shop.review("Beta", "880,00"))["changes"] == []
    assert shop.changes(shop.review("Gama", "1,00"))["changes"] == []


def test_the_first_list_of_a_supplier_can_be_the_one_that_changes_it(shop):
    shop.add_list("Alfa", "870,00")
    shop.add_list("Gama", "880,00")
    first = shop.add_list("Beta", "855,00")
    shop.compare("Alfa", "Beta", "Gama")
    assert told(shop.changes(first)) == [("Beta", ["Alfa"], ["Beta"])]


@pytest.mark.parametrize(
    ("cost", "description", "blocker"),
    [
        (None, CINTA, "missing_from_latest_list"),
        ("500,00", "Martillo de goma 500 g", "to_review"),
    ],
)
def test_the_reason_is_given_when_the_cheapest_can_no_longer_be_compared(
    shop, cost, description, blocker
):
    alfa_and_beta(shop, beta="855,00")
    (change,) = shop.changes(shop.review("Beta", cost, description=description))["changes"]
    assert change["lost"] == {"supplier": "Beta", "blockers": [blocker]}
    assert change["product"]["cheapest"] == []


def test_a_new_rate_alone_is_not_a_change(shop):
    shop.add_list("Alfa", "870,00")
    shop.add_list("Beta", "0,80", currency="USD")
    shop.compare("Alfa", "Beta")
    shop.fx.asked.clear()
    shop.fx.rates["oficial"] = "2000"  # Beta was the cheapest at 1000

    body = shop.changes(shop.review("Beta", "0,80", currency="USD"))

    assert body["changes"] == []
    assert body["exchange_rate"]["snapshot"]["rate"] == "2000"
    assert len(shop.fx.asked) == 1


def test_without_a_rate_the_error_is_reported_and_nothing_is_claimed(shop):
    shop.add_list("Alfa", "870,00")
    shop.add_list("Beta", "0,90", currency="USD")
    shop.compare("Alfa", "Beta")
    shop.fx.fail = True
    body = shop.changes(shop.review("Beta", "0,80", currency="USD"))
    assert body["changes"] == []
    assert body["exchange_rate"]["error"]


def test_the_week_keeps_the_last_change_of_each_product(shop):
    alfa_and_beta(shop)
    shop.add_list("Beta", "855,00")
    last = shop.add_list("Alfa", "800,00")
    shop.add_list("Alfa", "790,00")  # still Alfa

    body = shop.changes()

    assert told(body) == [("Alfa", ["Beta"], ["Alfa"])]
    assert body["changes"][0]["import_id"] == last
    costs = [line["comparable_cost"] for line in body["changes"][0]["product"]["suppliers"]]
    assert costs == ["790", "855"]  # today's, as in the table


def test_a_change_older_than_a_week_is_left_out(shop):
    alfa_and_beta(shop)
    shop.add_list("Beta", "855,00")
    assert len(shop.changes()["changes"]) == 1
    shop.now += timedelta(days=8)
    assert shop.changes()["changes"] == []


def test_a_list_with_open_questions_or_unknown_is_refused(shop):
    pending = upload(shop.client, supplier="Alfa").json()
    refused = shop.client.get(f"/imports/{pending['id']}/cheapest-changes")
    assert refused.status_code == 409
    unknown = shop.client.get("/imports/nope/cheapest-changes")
    assert unknown.status_code == 404
