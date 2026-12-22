"""`/suppliers/markup`: the markup of one supplier over HTTP."""

import pytest
from fastapi.testclient import TestClient

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup
from pricor.importing.adapters.sqlite_store import SqliteDatabase

from ..persistence.sessions import Flow

URL = "/suppliers/markup"


@pytest.fixture
def client():
    db = SqliteDatabase(":memory:")
    manager = ManageSupplierMarkup(db.supplier_markups, db.output_format)
    yield TestClient(create_app(ApiDependencies(Flow().use_case, supplier_markup=manager)))
    db.close()


def test_set_read_and_clear(client):
    name = "Norte / Sur & Cía"
    unset = {"supplier": name, "markup_percent": None, "store_markup_percent": None}
    assert client.get(URL, params={"supplier": name}).json() == unset
    saved = client.put(URL, json={"supplier": name, "markup_percent": "45,5"})
    assert (saved.status_code, saved.json()) == (200, {**unset, "markup_percent": "45.5"})
    assert client.get(URL, params={"supplier": name}).json()["markup_percent"] == "45.5"
    assert client.put(URL, json={"supplier": name, "markup_percent": None}).json() == unset


@pytest.mark.parametrize("body", [
    {"supplier": "A", "markup_percent": "0"}, {"supplier": "A", "markup_percent": "abc"},
    {"supplier": "", "markup_percent": "30"}, {"markup_percent": "30"}, {"supplier": "A"},
    {"supplier": "A", "markup_percent": "30", "other": 1},
])
def test_an_invalid_body_is_rejected(client, body):
    assert client.put(URL, json=body).status_code == 422
