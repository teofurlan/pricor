import pytest
from fastapi.testclient import TestClient

from pricor.price_report.adapters.report_csv_exporter import ReportCsvExporter
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.price_report.application.recent_activity import RecentActivity
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.entrypoints.api import ApiDependencies, create_app

from ..application.fakes import FakeClassifier
from .test_api import ROLES, answer, upload
from .test_api_report import FIRST, SECOND


@pytest.fixture
def client():
    database = SqliteDatabase(":memory:")
    use_case = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        database.sessions,
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        plans=database.plans,
        approvals=database,
    )
    reports = ReportPriceChanges(use_case.get, database.history, ReportCsvExporter())
    app = create_app(
        ApiDependencies(use_case, reports=reports, activity=RecentActivity(database.history))
    )
    yield TestClient(app, raise_server_exceptions=False)
    database.close()


def approve(client, rows, supplier="Ferreteria Ejemplo"):
    state = upload(client, rows=rows, supplier=supplier).json()
    for question in state["questions"]:
        option = {"price_includes_vat": "yes", "currency": "ARS"}[question["id"]]
        answer(client, state["id"], question["id"], option)
    assert client.post(f"/imports/{state['id']}/approve").status_code == 200
    return state["id"]


def test_no_approved_imports_gives_an_empty_activity(client):
    response = client.get("/activity")

    assert response.status_code == 200
    assert response.json() == {"imports": [], "suppliers": []}


def test_a_pending_session_is_not_activity(client):
    upload(client, rows=FIRST)

    assert client.get("/activity").json() == {"imports": [], "suppliers": []}


def test_the_first_import_of_a_supplier_has_no_previous_import_and_no_changes(client):
    first = approve(client, FIRST)

    body = client.get("/activity").json()

    assert len(body["imports"]) == 1
    item = body["imports"][0]
    assert item["import_id"] == first
    assert item["supplier_name"] == "Ferreteria Ejemplo"
    assert item["product_count"] == 5
    assert item["approved_at"].startswith("20")
    assert item["previous_import"] is None
    assert item["changes"] is None
    assert body["suppliers"] == [
        {"supplier_name": "Ferreteria Ejemplo", "last_approved_at": item["approved_at"]}
    ]


def test_a_second_import_is_compared_with_the_previous_one_of_that_supplier(client):
    first = approve(client, FIRST)
    second = approve(client, SECOND)

    body = client.get("/activity").json()

    assert [item["import_id"] for item in body["imports"]] == [second, first]
    latest = body["imports"][0]
    assert latest["product_count"] == 5
    assert latest["previous_import"]["import_id"] == first
    assert latest["previous_import"]["product_count"] == 5
    changes = latest["changes"]
    assert {key: changes[key] for key in ("increases", "decreases", "new_products", "discontinued")} == {
        "increases": 2,
        "decreases": 1,
        "new_products": 1,
        "discontinued": 1,
    }
    assert [item["supplier_code"] for item in changes["top_increases"]] == ["A2", "A1"]
    assert changes["top_increases"][0] == {
        "supplier_code": "A2",
        "description": "Tuerca",
        "previous_cost": "800.00",
        "current_cost": "2400.00",
        "change_pct": "200.00",
    }
    assert body["imports"][1]["changes"] is None
    assert len(body["suppliers"]) == 1


def test_top_increases_are_at_most_five(client):
    header = ["Codigo", "Descripcion", "Precio lista", "IVA"]
    before = [header] + [[f"P{n}", f"Producto {n}", "100,00", "21%"] for n in range(7)]
    after = [header] + [[f"P{n}", f"Producto {n}", f"{110 + n},00", "21%"] for n in range(7)]
    approve(client, before)
    approve(client, after)

    changes = client.get("/activity").json()["imports"][0]["changes"]

    assert changes["increases"] == 7
    assert [item["supplier_code"] for item in changes["top_increases"]] == [
        "P6", "P5", "P4", "P3", "P2",
    ]


def test_two_suppliers_are_listed_newest_first_with_their_last_list_dates(client):
    a_first = approve(client, FIRST, supplier="Alfa")
    b_first = approve(client, FIRST, supplier="Beta")
    a_second = approve(client, SECOND, supplier="Alfa")

    body = client.get("/activity").json()

    assert [item["import_id"] for item in body["imports"]] == [a_second, b_first, a_first]
    assert body["imports"][1]["previous_import"] is None
    assert body["imports"][0]["previous_import"]["import_id"] == a_first
    by_name = {item["supplier_name"]: item for item in body["suppliers"]}
    assert set(by_name) == {"Alfa", "Beta"}
    assert by_name["Alfa"]["last_approved_at"] == body["imports"][0]["approved_at"]
    assert by_name["Beta"]["last_approved_at"] == body["imports"][1]["approved_at"]
    assert [item["supplier_name"] for item in body["suppliers"]] == ["Alfa", "Beta"]
