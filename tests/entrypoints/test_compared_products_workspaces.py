"""Compared products belong to one private workspace and are deleted with it (issue #251)."""

from pathlib import Path

from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.manage_compared_products import ManageComparedProducts
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.entrypoints.rate_limit import RateLimitConfig, RateLimitMiddleware
from pricor.entrypoints.workspaces import OpenWorkspace, WorkspaceRegistry, create_workspace_app
from pricor.importing.adapters.dolarapi_provider import DolarApiProvider
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan

from ..application.fakes import FakeClassifier
from .test_api import ROLES, answer, upload
from .test_workspace_deletion import local_copy
from .test_workspaces import RecordingBackup, client_for, new_workspace, public_dependencies

TORNILLO = {"supplier_code": "A1", "description": "Tornillo", "quantity": 1, "unit": "piece"}


def open_workspace(path: Path) -> OpenWorkspace:
    database = SqliteDatabase(path)
    use_case = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        database.sessions,
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        plans=database.plans,
        approvals=database,
    )
    store, lists = SqliteComparedProductStore(database), SqliteSupplierLists(database)
    dependencies = ApiDependencies(
        use_case,
        compared_products=ManageComparedProducts(store, lists),
        comparison=CompareProducts(store, lists, DolarApiProvider()),
    )
    return OpenWorkspace(create_app(dependencies), database.close)


def make_app(tmp_path):
    backup = RecordingBackup()
    registry = WorkspaceRegistry(tmp_path / "workspaces", open_workspace, backup)
    return create_workspace_app(public_dependencies(), registry), registry, backup


def approve_list(client, supplier):
    session_id = upload(client, supplier=supplier, filename=f"{supplier}.csv").json()["id"]
    answer(client, session_id, "price_includes_vat", "yes")
    answer(client, session_id, "currency", "ARS")
    assert client.post(f"/imports/{session_id}/approve").json()["status"] == "approved"


def test_compared_products_are_private_and_deleted_with_the_workspace(tmp_path):
    app, _, backup = make_app(tmp_path)
    alice, bob, visitor = client_for(app), client_for(app), client_for(app)
    token = new_workspace(alice)
    new_workspace(bob)
    for supplier in ("Alfa", "Beta"):
        approve_list(alice, supplier)
    body = {
        "name": "Tornillo",
        "presentations": [{**TORNILLO, "supplier": "Alfa"}, {**TORNILLO, "supplier": "Beta", "quantity": 2}],
    }

    created = alice.post("/compared-products", json=body)

    assert created.status_code == 201, created.text
    url = f"/compared-products/{created.json()['id']}"
    product = alice.get(url).json()["product"]
    assert product["cheapest"] == ["Beta"]
    first = product["suppliers"][0]["cost"]
    # From a real import: net of VAT, with the file and the row it comes from.
    assert (first["file_name"], first["row_number"], first["unit_cost_net"]) == ("Alfa.csv", 3, "1000.00")

    assert bob.get(url).status_code == 404
    assert bob.get("/compared-products").json()["products"] == []
    assert bob.post("/compared-products", json=body).status_code == 422  # Alice's lists are not his
    assert visitor.get("/compared-products").json()["error"]["code"] == "workspace_required"

    assert any(b"compared_products" in copy for copy in backup.saved.values())
    assert alice.post("/workspace/delete", json={"token": token}).status_code == 200
    assert not local_copy(tmp_path, token).exists()
    assert alice.get("/compared-products").status_code == 401


def test_a_workspace_with_only_a_compared_product_is_not_empty(tmp_path):
    app, registry, _ = make_app(tmp_path)
    client = client_for(app)
    token = new_workspace(client)
    assert registry.is_empty(token) is True
    database = SqliteDatabase(local_copy(tmp_path, token))
    with database.transaction() as connection:
        connection.execute("insert into compared_products values ('p1', 'Cinta', '2026-12-30')")
    database.close()
    assert registry.is_empty(token) is False


def test_compared_products_are_rate_limited(tmp_path):
    app, _, _ = make_app(tmp_path)
    client = TestClient(RateLimitMiddleware(app, RateLimitConfig(general_rpm=1, heavy_rpm=1)))
    assert client.get("/compared-products").status_code == 401
    assert client.get("/compared-products").status_code == 429
