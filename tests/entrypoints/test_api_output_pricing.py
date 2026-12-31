import pytest
from fastapi.testclient import TestClient

from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.entrypoints.api import ApiDependencies, create_app

from ..persistence.sessions import Flow

UNSET = {"markup_percent": None, "round_up_to": None, "vat_percent": None}


@pytest.fixture
def client():
    db = SqliteDatabase(":memory:")
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())
    yield TestClient(create_app(ApiDependencies(Flow().use_case, output_format=manager)))
    db.close()


def upload(client, header="SKU,Precio venta\n"):
    return client.post("/output-format", files={"file": ("t.csv", (header + "001,12\n").encode())})


def test_pricing_needs_a_saved_format(client):
    assert client.put("/output-format/pricing", json={"markup_percent": "30"}).status_code == 404


def test_set_read_and_clear_pricing(client):
    upload(client)
    response = client.put("/output-format/pricing", json={"markup_percent": "30,5", "round_up_to": 10})
    assert response.status_code == 200
    assert response.json()["pricing"] == {"markup_percent": "30.5", "round_up_to": 10, "vat_percent": None}
    assert client.get("/output-format").json()["pricing"] == {"markup_percent": "30.5", "round_up_to": 10, "vat_percent": None}
    cleared = client.put("/output-format/pricing", json=UNSET)
    assert cleared.json()["pricing"] == UNSET


def test_vat_is_set_read_and_turned_off(client):
    upload(client)
    body = {"markup_percent": "30", "round_up_to": None, "vat_percent": "10,5"}
    assert client.put("/output-format/pricing", json=body).json()["pricing"]["vat_percent"] == "10.5"
    assert client.get("/output-format").json()["pricing"]["vat_percent"] == "10.5"
    off = client.put("/output-format/pricing", json={**body, "vat_percent": None})
    assert off.json()["pricing"] == {"markup_percent": "30", "round_up_to": None, "vat_percent": None}


def test_markup_accepts_a_json_integer(client):
    upload(client)
    assert client.put("/output-format/pricing", json={"markup_percent": 30}).json()["pricing"]["markup_percent"] == "30"


@pytest.mark.parametrize("body", [
    {"markup_percent": "0"}, {"markup_percent": "-3"}, {"markup_percent": "1001"},
    {"markup_percent": "abc"}, {"markup_percent": "1e3"}, {"markup_percent": "30", "round_up_to": 5},
    {"markup_percent": None, "round_up_to": 10}, {"markup_percent": "30", "round_up_to": True},
    {"markup_percent": None, "vat_percent": "21"}, {"markup_percent": "30", "vat_percent": "0"},
    {"markup_percent": "30", "vat_percent": "101"}, {"markup_percent": "30", "vat_percent": "x"},
    {"markup_percent": "30", "round_up_to": "10"}, {"markup_percent": True}, {"other": 1},
])
def test_invalid_pricing_is_a_4xx_and_changes_nothing(client, body):
    upload(client)
    assert 400 <= client.put("/output-format/pricing", json=body).status_code < 500
    assert client.get("/output-format").json()["pricing"] == UNSET


def test_the_source_is_rejected_without_markup(client):
    upload(client)
    mapping = client.put("/output-format/mapping", json={"sources": ["field:supplier_code", "field:selling_price"]})
    assert mapping.status_code == 422
    assert mapping.json()["error"]["code"] == "invalid_input"
    columns = {"columns": [{"name": "PVP", "source": "field:selling_price", "template_index": None}]}
    assert client.put("/output-format", json=columns).status_code == 422
    assert client.get("/output-format").json()["state"] == "proposed"


def test_the_source_is_accepted_with_markup_and_blocks_clearing(client):
    upload(client)
    client.put("/output-format/pricing", json={"markup_percent": "30"})
    confirmed = client.put("/output-format/mapping", json={"sources": ["field:supplier_code", "field:selling_price"]})
    assert confirmed.status_code == 200
    assert confirmed.json()["columns"][1]["kind"] == "price"
    assert client.put("/output-format/pricing", json={"markup_percent": None}).status_code == 422
    assert client.get("/output-format").json()["pricing"]["markup_percent"] == "30"


def test_the_currency_of_the_selling_price_follows_the_same_rules(client):
    columns = {"columns": [{"name": "Moneda", "source": "field:selling_price_currency", "template_index": None}]}
    upload(client)
    assert client.put("/output-format", json=columns).status_code == 422
    client.put("/output-format/pricing", json={"markup_percent": "30"})
    saved = client.put("/output-format", json=columns)
    assert saved.status_code == 200
    assert saved.json()["columns"][0]["kind"] == "text"
    assert client.put("/output-format/pricing", json={"markup_percent": None}).status_code == 422


def test_pricing_survives_a_new_template_and_goes_with_delete(client):
    upload(client)
    client.put("/output-format/pricing", json={"markup_percent": "30", "round_up_to": 50, "vat_percent": "21"})
    assert upload(client, "A,B\n").json()["pricing"] == {"markup_percent": "30", "round_up_to": 50, "vat_percent": "21"}
    client.delete("/output-format")
    upload(client)
    assert client.get("/output-format").json()["pricing"] == UNSET


def test_price_like_headers_are_not_proposed_the_selling_price(client):
    columns = upload(client, "SKU,Precio de venta,PVP,Selling price\n").json()["columns"]
    assert all(c["proposal"]["source"] != "field:selling_price" for c in columns)
