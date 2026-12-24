"""`POST /imports/{id}/store-update`: the file with the prices the user approved."""

import json
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.store_update.adapters.tiendanube_export_reader import TiendanubeExportReader
from pricor.store_update.adapters.tiendanube_update_writer import TiendanubeUpdateWriter
from pricor.store_update.application.match_store_export import MatchStoreExport
from pricor.store_update.application.prepare_store_update import PrepareStoreUpdate

from ..persistence.sessions import Flow
from .test_api_store_match import EXPORT, HEADER, send

SUPPLIER = "Ferreteria Ejemplo"
SCREW = {"2": "1250.00"}  # row of the store's file -> the price the review showed


@pytest.fixture
def flow():
    return Flow()


@pytest.fixture
def database():
    database = SqliteDatabase(":memory:")
    database.supplier_markups.save(SUPPLIER, Decimal("25"))
    yield database
    database.close()


@pytest.fixture
def client(flow, database, tmp_path):
    matcher = MatchStoreExport(
        flow.use_case.get, TiendanubeExportReader(), database.output_format, database.supplier_markups
    )
    app = create_app(ApiDependencies(
        flow.use_case, store_match=matcher, upload_dir=tmp_path,
        store_update=PrepareStoreUpdate(matcher, TiendanubeUpdateWriter()),
    ))  # fmt: skip
    return TestClient(app, raise_server_exceptions=False)


def update(client, session_id, prices, content=EXPORT):
    return client.post(
        f"/imports/{session_id}/store-update",
        files={"file": ("productos.csv", content.encode("cp1252"), "text/csv")},
        data={"prices": prices if isinstance(prices, str) else json.dumps(prices)},
    )


def refusal(response):
    return response.status_code, response.json()["error"]["code"]


def test_the_approved_price_is_written_into_the_export(flow, client, tmp_path):
    session_id = flow.approved().id
    [pair] = send(client, session_id).json()["matched"]
    response = update(client, session_id, {pair["item"]["row_number"]: pair["new_price"]})

    assert response.status_code == 200
    assert response.content.decode("cp1252") == (
        f"{HEADER}\ntornillo;Tornillo cabeza plana;;;1250.00;1,200.00;00123;7790001;900.00\n"
    )
    assert response.headers["content-disposition"] == (
        f'attachment; filename="pricor-ferreteria-ejemplo-{session_id[:8]}-tiendanube.csv"'
    )
    assert list(tmp_path.iterdir()) == []  # neither file is kept


def test_a_price_that_is_no_longer_the_reviewed_one_is_refused(flow, client, database):
    session_id = flow.approved().id
    database.supplier_markups.save(SUPPLIER, Decimal("30"))

    assert refusal(update(client, session_id, SCREW)) == (409, "store_review_changed")


@pytest.mark.parametrize("row", ["5", "99"])
def test_a_row_without_a_reviewed_price_is_refused(flow, client, row):
    assert refusal(update(client, flow.approved().id, {**SCREW, row: "1250.00"})) == (409, "store_review_changed")


def test_a_price_that_stays_the_same_is_not_a_change(flow, client):
    content = EXPORT.replace("1,500.00", "1,250.00")

    assert refusal(update(client, flow.approved().id, SCREW, content)) == (409, "store_review_changed")


@pytest.mark.parametrize(
    "prices", [{}, [], "no", {"two": "1.00"}, {"2": "NaN"}, {"2": "x"}, {"2": None}, {"2": 1250.0}]
)
def test_a_list_of_prices_that_makes_no_sense_is_refused(flow, client, prices):
    assert refusal(update(client, flow.approved().id, prices)) == (422, "invalid_input")


def test_the_list_must_be_approved_first(flow, client):
    assert refusal(update(client, flow.ready().id, SCREW)) == (409, "invalid_operation")
