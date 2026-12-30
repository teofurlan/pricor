"""HTTP API tests for supplier management endpoints (issue #191)."""

from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import MagicMock

from fastapi.testclient import TestClient

from pricor.comparison.adapters.sqlite_comparison_store import SqliteComparedProductStore
from pricor.domain.contract import ContractRecord, TargetField
from pricor.domain.plan import (
    ColumnRef,
    Constant,
    ImportPlan,
    NormalizeText,
    ParseNumber,
    Rounding,
)
from pricor.domain.supplier_comparison import ComparedProduct, Presentation, Unit
from pricor.entrypoints.http.app import create_app
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.ports.plan_repository import ColumnFingerprint, SheetFingerprint
from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.memory.ports.memory import Memory
from pricor.price_report.application.recent_activity import RecentActivity
from pricor.shared.ports.output_format import OutputFormat, Pricing
from pricor.shared.ports.price_history import ImportedRecord
from pricor.suppliers.adapters.sqlite_supplier_store import SqliteSupplierStore
from pricor.suppliers.application.manage_suppliers import ManageSuppliers


def _plan(name: str) -> ImportPlan:
    return ImportPlan(
        contract_version="1",
        engine_version="1",
        supplier=name,
        steps=(
            NormalizeText(ColumnRef(0, "Codigo"), TargetField.SUPPLIER_CODE),
            NormalizeText(ColumnRef(1, "Descripcion"), TargetField.DESCRIPTION),
            ParseNumber(ColumnRef(2, "Precio"), ".", ","),
            Constant(TargetField.CURRENCY, "ARS"),
        ),
        rounding=Rounding(2, "half_up"),
    )


def _fingerprint() -> SheetFingerprint:
    return SheetFingerprint(
        sheet_name="Hoja1",
        header_row=0,
        columns=(ColumnFingerprint(0, "Codigo", "text"),),
    )


def _record(code: str, cost: str) -> ImportedRecord:
    return ImportedRecord(
        row_number=2,
        record=ContractRecord(code, f"Item {code}", Decimal(cost), "ARS"),
    )


def _client():
    db = SqliteDatabase(":memory:")
    memories = SqliteMemoryStore(db, embedding_model="test-embed")
    deps = ApiDependencies(
        use_case=MagicMock(),
        plans=db.plans,
        history=db.history,
        activity=RecentActivity(db.history),
        suppliers=ManageSuppliers(
            SqliteSupplierStore(db, forget_session=db.sessions.forget),
            db.output_format,
        ),
    )
    return TestClient(create_app(deps)), db, memories


def _seed(db: SqliteDatabase, memories: SqliteMemoryStore, name: str, import_id: str, at: datetime, *, markup: Decimal | None = None, note: str | None = None):
    db.plans.save(name, _plan(name), _fingerprint(), at)
    db.history.record_import(import_id, name, at, [_record("C1", "100")])
    if markup is not None:
        db.supplier_markups.save(name, markup)
    if note is not None:
        memories.add(Memory(f"m-{import_id}", note, name, "user_note", at, at), [0.1])


def test_list_rename_merge_delete_suppliers_over_http():
    client, db, memories = _client()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 8, 10, 0, tzinfo=UTC)
    db.output_format.save(OutputFormat("Base", "ready", (), pricing=Pricing(Decimal("40"))))
    _seed(db, memories, "Distribuidora A/B", "imp-1", t1, markup=Decimal("35"), note="Trae IVA")
    _seed(db, memories, "Distribuidora AB Dup", "imp-2", t2, markup=Decimal("50"), note="Otro dato")
    memories.add(Memory("m-gen", "Regla general", None, "user_note", t1, t1), [0.2])

    listed = client.get("/suppliers/details")
    assert listed.status_code == 200
    body = listed.json()
    assert body["store_markup_percent"] == "40"
    assert [s["name"] for s in body["suppliers"]] == ["Distribuidora A/B", "Distribuidora AB Dup"]
    assert body["suppliers"][0]["markup_percent"] == "35"
    assert [n["text"] for n in body["suppliers"][0]["notes"]] == ["Trae IVA"]

    # Rename supplier with a slash in its name
    renamed = client.post(
        "/suppliers/rename",
        json={"supplier": "Distribuidora A/B", "new_name": "Distribuidora Central"},
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Distribuidora Central"
    assert client.get("/suppliers").json()["suppliers"] == [
        "Distribuidora AB Dup",
        "Distribuidora Central",
    ]

    # Collision returns 409 supplier_already_exists
    collision = client.post(
        "/suppliers/rename",
        json={"supplier": "Distribuidora Central", "new_name": "Distribuidora AB Dup"},
    )
    assert collision.status_code == 409
    assert collision.json()["error"]["code"] == "supplier_already_exists"

    # Merge duplicate into Central (Central's 35% markup wins, both notes & lists preserved)
    merged = client.post(
        "/suppliers/merge",
        json={"source": "Distribuidora AB Dup", "target": "Distribuidora Central"},
    )
    assert merged.status_code == 200
    merged_body = merged.json()
    assert merged_body["name"] == "Distribuidora Central"
    assert merged_body["import_count"] == 2
    assert merged_body["markup_percent"] == "35"
    assert {n["text"] for n in merged_body["notes"]} == {"Trae IVA", "Otro dato"}
    assert client.get("/suppliers").json()["suppliers"] == ["Distribuidora Central"]

    # Self-merge returns 422
    self_merge = client.post(
        "/suppliers/merge",
        json={"source": "Distribuidora Central", "target": "distribuidora central"},
    )
    assert self_merge.status_code == 422
    assert self_merge.json()["error"]["code"] == "invalid_input"

    # Delete removes everything for the supplier and preserves general note
    deleted = client.delete("/suppliers", params={"supplier": "Distribuidora Central"})
    assert deleted.status_code == 204
    assert client.get("/suppliers/details").json()["suppliers"] == []
    assert client.get("/suppliers").json()["suppliers"] == []
    assert [m.id for m in memories.list()] == ["m-gen"]

    # Deleting again returns 404 supplier_not_found
    missing = client.delete("/suppliers", params={"supplier": "Distribuidora Central"})
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "supplier_not_found"


def test_supplier_endpoints_accept_names_with_slashes_on_delete():
    client, db, memories = _client()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    _seed(db, memories, "Hnos. A/B", "imp-1", t1)
    response = client.delete("/suppliers", params={"supplier": "Hnos. A/B"})
    assert response.status_code == 204
    assert client.get("/suppliers/details").json()["suppliers"] == []


def test_supplier_changes_say_how_many_compared_products_they_touch():
    client, db, memories = _client()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    _seed(db, memories, "Dup", "imp-1", t1)
    _seed(db, memories, "Main", "imp-2", t1)
    compared = SqliteComparedProductStore(db)

    def item(supplier: str) -> Presentation:
        return Presentation(supplier, "C1", "Item C1", Decimal("1"), Unit.PIECE)

    compared.add(ComparedProduct("shared", "Tornillo", (item("Dup"), item("Main"))))
    compared.add(ComparedProduct("moved", "Clavo", (item("Dup"),)))

    listed = client.get("/suppliers/details").json()["suppliers"]
    assert {s["name"]: s["compared_products_count"] for s in listed} == {"Dup": 2, "Main": 1}

    renamed = client.post("/suppliers/rename", json={"supplier": "Dup", "new_name": "Doble"}).json()
    assert renamed["compared_products_count"] == 2
    assert "compared_products_kept" not in renamed

    merged = client.post("/suppliers/merge", json={"source": "Doble", "target": "Main"}).json()
    assert merged["compared_products_count"] == 2
    assert merged["compared_products_kept"] == 1

    assert client.delete("/suppliers", params={"supplier": "Main"}).status_code == 204
    assert all(product.presentations == () for product in compared.list())
