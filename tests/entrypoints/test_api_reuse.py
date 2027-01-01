import csv
import io

import pytest
from fastapi.testclient import TestClient

from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.entrypoints.api import ApiDependencies, create_app

from ..application.fakes import FakeClassifier
from .test_api import ROLES, ROWS, answer, upload

CLEAN = [row for row in ROWS if row[0] not in ("LISTA OCTUBRE", "TOTAL", "", "A6")]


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
    yield TestClient(create_app(ApiDependencies(use_case)), raise_server_exceptions=False)
    database.close()


def approved_first_import(client, rows=CLEAN):
    state = upload(client, rows=rows).json()
    assert state["mode"] == "first_import"
    for question in state["questions"]:
        option = {"price_includes_vat": "yes", "currency": "ARS"}[question["id"]]
        assert answer(client, state["id"], question["id"], option).status_code == 200
    assert client.post(f"/imports/{state['id']}/approve").status_code == 200
    return state["id"]


def test_a_first_import_reports_no_reuse(client):
    state = upload(client, rows=CLEAN).json()

    assert state["mode"] == "first_import"
    assert state["based_on_plan_version"] is None
    assert state["changes"] == []


def test_a_known_supplier_reuses_its_plan_and_goes_straight_to_ready(client):
    approved_first_import(client)

    state = upload(client, rows=CLEAN).json()

    assert state["mode"] == "reuse"
    assert state["based_on_plan_version"] == 1
    assert state["changes"] == []
    assert state["status"] == "ready_for_preview"
    assert state["questions"] == []
    assert {column["decided_by"] for column in state["columns"]} == {"saved_plan"}
    assert state["answers"] == {"price_includes_vat": "yes", "currency": "ARS"}


def test_the_state_says_which_answers_come_from_the_previous_list(client):
    first = approved_first_import(client)
    assert client.get(f"/imports/{first}").json()["reused_answers"] == []

    state = upload(client, rows=CLEAN).json()

    assert state["reused_answers"] == ["price_includes_vat", "currency"]
    assert [item["id"] for item in state["answered_questions"]] == ["price_includes_vat", "currency"]

    changed = answer(client, state["id"], "price_includes_vat", "no").json()
    assert changed["reused_answers"] == ["currency"]
    assert client.get(f"/imports/{state['id']}").json()["reused_answers"] == ["currency"]


def test_a_reused_plan_shows_the_original_file_name(client):
    approved_first_import(client)

    state = upload(client, rows=CLEAN, filename="Lista (2) & más.csv").json()

    assert state["mode"] == "reuse"
    assert state["file_name"] == "Lista (2) & más.csv"


def test_a_moved_column_appears_in_the_structured_change_list(client):
    approved_first_import(client)
    swapped = [[row[1], row[0], row[2], row[3]] for row in CLEAN]

    state = upload(client, rows=swapped).json()

    assert state["status"] == "ready_for_preview"
    assert state["changes"] == [
        {
            "kind": "moved",
            "header": "codigo",
            "old_index": 0,
            "new_index": 1,
            "old_type": "code",
            "new_type": "code",
            "used_by_plan": False,
            "role": "code",
            "old_value": None,
            "new_value": None,
        },
        {
            "kind": "moved",
            "header": "descripcion",
            "old_index": 1,
            "new_index": 0,
            "old_type": "text",
            "new_type": "text",
            "used_by_plan": False,
            "role": "description",
            "old_value": None,
            "new_value": None,
        },
    ]
    preview = client.get(f"/imports/{state['id']}/preview").json()
    assert preview["items"][0]["record"]["supplier_code"] == "A1"


def test_a_new_column_needs_the_user_before_the_preview(client):
    approved_first_import(client)
    wider = [[*row, "Stock" if n == 0 else "5"] for n, row in enumerate(CLEAN)]

    state = upload(client, rows=wider).json()

    assert state["status"] == "role_confirmation_required"
    assert [(c["kind"], c["header"]) for c in state["changes"]] == [("new", "stock")]
    stock = state["columns"][4]
    assert (stock["role"], stock["decided_by"]) == (None, None)


def test_a_fresh_import_can_be_forced(client):
    approved_first_import(client)

    state = upload(client, rows=CLEAN, force_first_import="true").json()

    assert state["mode"] == "first_import"
    assert state["based_on_plan_version"] is None
    assert state["status"] == "questions_pending"


def test_approving_a_reused_import_adds_a_plan_version(client):
    approved_first_import(client)
    state = upload(client, rows=CLEAN).json()

    approved = client.post(f"/imports/{state['id']}/approve").json()
    again = upload(client, rows=CLEAN).json()

    assert approved["approved"] is True
    assert again["based_on_plan_version"] == 2


def test_the_wired_app_reuses_plans(tmp_path):
    from pricor.entrypoints.wiring import dependencies_from_env

    dependencies = dependencies_from_env({"PRICOR_DB": str(tmp_path / "pricor.db")})

    assert isinstance(dependencies.use_case, ReuseSupplierPlan)


def test_get_suppliers_lists_distinct_approved_suppliers_sorted(client):
    assert client.get("/suppliers").json() == {"suppliers": []}

    # Unapproved import must not appear in saved suppliers.
    unapproved = upload(client, rows=CLEAN, supplier="Sin Aprobar")
    assert unapproved.status_code == 201
    assert client.get("/suppliers").json() == {"suppliers": []}

    # Approve two suppliers (with multiple versions for one of them).
    approved_first_import(client)
    second = upload(client, rows=CLEAN, supplier="Distribuidora Norte").json()
    for question in second["questions"]:
        option = {"price_includes_vat": "yes", "currency": "ARS"}[question["id"]]
        assert answer(client, second["id"], question["id"], option).status_code == 200
    assert client.post(f"/imports/{second['id']}/approve").status_code == 200

    reused = upload(client, rows=CLEAN, supplier="Ferreteria Ejemplo").json()
    assert client.post(f"/imports/{reused['id']}/approve").status_code == 200

    response = client.get("/suppliers")
    assert response.status_code == 200
    assert response.json() == {"suppliers": ["Distribuidora Norte", "Ferreteria Ejemplo"]}


# -- suggested retail price (#148) --

RETAIL_ROWS = [
    ["Codigo", "Descripcion", "Precio lista", "Precio venta"],
    ["A1", "Tornillo", "1.210,00", "1.999,90"],
    ["A2", "Tuerca", "968,00", "1.500,50"],
    ["A3", "Arandela", "121,00", "200,00"],
    ["A4", "Clavo", "60,50", ""],
]


def exported(client, session_id):
    response = client.get(f"/imports/{session_id}/export", params={"format": "csv"})
    assert response.status_code == 200
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"), newline="")))


def test_a_confirmed_retail_price_is_exported_and_kept_on_the_next_list(client):
    state = upload(client, rows=RETAIL_ROWS).json()
    assert state["columns"][3]["role"] != "retail_price"  # a model never decides this role
    state = client.put(
        f"/imports/{state['id']}/roles", json={"roles": {"3": "retail_price"}}
    ).json()
    answer(client, state["id"], "price_includes_vat", "no")
    answer(client, state["id"], "currency", "ARS")
    assert client.post(f"/imports/{state['id']}/approve").status_code == 200

    rows = exported(client, state["id"])
    assert [row["suggested_retail_price"] for row in rows] == ["1999.90", "1500.50", "200.00", ""]
    assert [row["unit_cost_net"] for row in rows] == ["1210.00", "968.00", "121.00", "60.50"]

    moved = [[row[3], row[0], row[1], row[2]] for row in RETAIL_ROWS]
    reused = upload(client, rows=moved).json()

    assert reused["mode"] == "reuse"
    assert reused["status"] == "ready_for_preview"
    assert [column["role"] for column in reused["columns"]] == [
        "retail_price",
        "code",
        "description",
        "cost_price",
    ]
    assert client.post(f"/imports/{reused['id']}/approve").status_code == 200
    assert [row["suggested_retail_price"] for row in exported(client, reused["id"])] == [
        "1999.90",
        "1500.50",
        "200.00",
        "",
    ]
