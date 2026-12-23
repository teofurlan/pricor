"""`POST /imports/{id}/store-match`: an approved list against the store's products export."""

from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.application.match_store_export import MatchStoreExport

from ..persistence.sessions import Flow

HEADER = (
    "Identificador de URL;Nombre;Nombre de propiedad 1;Valor de propiedad 1;"
    "Precio;Precio promocional;SKU;Código de barras;Costo"
)
EXPORT = "\n".join([
    HEADER,
    "tornillo;Tornillo cabeza plana;;;1,500.00;1,200.00;00123;7790001;900.00",
    "arandela;Arandela;Medida;Chica;10.00;;A3;;",
    "arandela;;Medida;Grande;12.00;;A3;;",
    "pinza;Pinza;;;9,000.00;;;;",
    "sierra;Sierra;;;8,000.00;;S-1;;",
])  # fmt: skip


@pytest.fixture
def flow():
    return Flow()


@pytest.fixture
def client(flow, tmp_path):
    matcher = MatchStoreExport(flow.use_case.get, TiendanubeExportReader())
    app = create_app(ApiDependencies(flow.use_case, store_match=matcher, upload_dir=tmp_path))
    return TestClient(app, raise_server_exceptions=False)


def send(client, session_id, content=EXPORT, name="productos.csv"):
    return client.post(
        f"/imports/{session_id}/store-match", files={"file": (name, content.encode("cp1252"), "text/csv")}
    )


def test_an_approved_list_is_matched_with_the_store(flow, client, tmp_path):
    response = send(client, flow.approved().id)
    body = response.json()

    assert response.status_code == 200
    assert body["supplier_name"] == "Ferreteria Ejemplo"
    assert body["summary"] == {
        "matched": 1, "unmatched_rows": len(body["unmatched_rows"]), "unmatched_items": 4,
        "up": 0, "down": 0, "same": 0, "new": 0, "no_price": 1,
        "large_changes": 0, "promotions": 1, "promotions_below_cost": 0,
    }  # fmt: skip
    assert body["pricing"] == {
        "markup_percent": None, "markup_from": None, "round_up_to": None, "vat_percent": None, "frozen": False,
    }  # fmt: skip
    assert body["matched"] == [{
        "row": {
            "row_number": 3, "supplier_code": "00123", "description": "Tornillo", "barcode": None,
            "unit_cost_net": "1000.00", "currency": "ARS",
        },
        "item": {
            "row_number": 2, "url_id": "tornillo", "name": "Tornillo cabeza plana", "variant": [],
            "sku": "00123", "barcode": "7790001", "price": "1500.00", "promotional_price": "1200.00",
            "cost": "900.00",
        },
        "matched_by": ["sku"],
        "barcode_differs": False,
        "status": "no_price", "new_price": None, "cost": "1000.00", "change_pct": None,
        "large_change": False, "promotion": "active", "no_price_reason": "no_markup",
    }]  # fmt: skip
    reasons = {entry["row"]["supplier_code"]: entry for entry in body["unmatched_rows"]}
    assert (reasons["A2"]["reason"], reasons["A2"]["candidates"]) == ("not_in_store", [])
    assert reasons["A3"]["reason"] == "several_store_items"
    assert [item["variant"] for item in reasons["A3"]["candidates"]] == [
        [{"property": "Medida", "value": "Chica"}], [{"property": "Medida", "value": "Grande"}],
    ]  # fmt: skip
    assert [(entry["item"]["url_id"], entry["reason"]) for entry in body["unmatched_items"]] == [
        ("arandela", "ambiguous"), ("arandela", "ambiguous"), ("pinza", "no_code"), ("sierra", "no_supplier_row"),
    ]  # fmt: skip
    assert list(tmp_path.iterdir()) == []  # the store's file is not kept


def test_with_a_markup_every_pair_carries_its_new_price(flow, tmp_path):
    database = SqliteDatabase(":memory:")
    database.supplier_markups.save("Ferreteria Ejemplo", Decimal("25"))
    matcher = MatchStoreExport(
        flow.use_case.get, TiendanubeExportReader(), database.output_format, database.supplier_markups
    )
    app = create_app(ApiDependencies(flow.use_case, store_match=matcher, upload_dir=tmp_path))
    body = send(TestClient(app), flow.approved().id).json()
    database.close()

    assert body["pricing"]["markup_percent"] == "25"
    assert body["pricing"]["markup_from"] == "supplier"
    assert (body["summary"]["down"], body["summary"]["no_price"]) == (1, 0)
    [pair] = body["matched"]
    assert (pair["status"], pair["new_price"], pair["change_pct"]) == ("down", "1250.00", "-16.67")
    assert (pair["large_change"], pair["promotion"], pair["no_price_reason"]) == (False, "active", None)


def test_the_list_must_be_approved_first(flow, client):
    response = send(client, flow.ready().id)

    assert (response.status_code, response.json()["error"]["code"]) == (409, "invalid_operation")


def test_an_unknown_import_is_a_404(client):
    assert send(client, "nothing").status_code == 404


@pytest.mark.parametrize(
    ("content", "name", "status", "code"),
    [
        ("Codigo;Precio\nA1;10\n", "lista.csv", 422, "not_a_store_export"),
        (EXPORT.replace("1,500.00", "1.500"), "productos.csv", 422, "unreadable_file"),
        (EXPORT, "productos.xlsx", 415, "unsupported_format"),
    ],
)
def test_a_file_that_cannot_be_trusted_is_refused(flow, client, tmp_path, content, name, status, code):
    response = send(client, flow.approved().id, content, name)

    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert list(tmp_path.iterdir()) == []


def test_without_the_feature_wired_it_says_so(flow):
    app = create_app(ApiDependencies(flow.use_case))

    assert send(TestClient(app), flow.approved().id).status_code == 409


def test_the_wired_app_offers_it(tmp_path):
    from pricor.entrypoints.wiring import dependencies_from_env

    dependencies = dependencies_from_env({"PRICOR_DB": str(tmp_path / "pricor.db")})
    assert isinstance(dependencies.store_match, MatchStoreExport)
