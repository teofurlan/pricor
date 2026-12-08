import pytest
from fastapi.testclient import TestClient

from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.entrypoints.api import ApiDependencies, create_app

from ..adapters.template_styles import styled_template
from ..persistence.sessions import Flow

SOURCES = ["field:supplier_code", "field:unit_cost_net", "field:description", "empty"]


@pytest.fixture
def client():
    db = SqliteDatabase(":memory:")
    manager = ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        style_reader=OpenpyxlTemplateStyleReader(),
    )
    yield TestClient(create_app(ApiDependencies(Flow().use_case, output_format=manager)))
    db.close()


def upload_xlsx(client, tmp_path):
    path = styled_template(tmp_path / "t.xlsx")
    return client.post("/output-format", files={"file": ("t.xlsx", path.read_bytes())})


def test_style_needs_a_saved_format(client):
    assert client.put("/output-format/style", json={"file_style": "standard"}).status_code == 404


def test_upload_exposes_availability_but_never_the_raw_style(client, tmp_path):
    body = upload_xlsx(client, tmp_path).json()
    assert body["file_style"] == "standard"
    assert body["template_style_available"] is False  # only proposed: nothing confirmed yet
    assert body["template_has_style"] is True  # captured, whatever the state
    assert "template_style" not in body
    assert all("template_index" not in column for column in body["columns"])
    confirmed = client.put("/output-format/mapping", json={"sources": SOURCES}).json()
    assert confirmed["template_style_available"] is True and "template_style" not in confirmed
    assert "Arial" not in client.get("/output-format").text


def test_template_has_style_is_false_without_a_captured_style(client):
    body = client.post("/output-format", files={"file": ("t.csv", b"SKU,Price\n001,12\n")}).json()
    assert body["template_has_style"] is False and body["template_style_available"] is False


def test_set_and_read_the_style_option(client, tmp_path):
    upload_xlsx(client, tmp_path)
    client.put("/output-format/mapping", json={"sources": SOURCES})
    response = client.put("/output-format/style", json={"file_style": "template"})
    assert response.status_code == 200
    assert response.json()["file_style"] == "template" and response.json()["fields"]
    assert client.get("/output-format").json()["file_style"] == "template"
    assert client.put("/output-format/style", json={"file_style": "standard"}).json()["file_style"] == "standard"


@pytest.mark.parametrize("body", [{"file_style": "fancy"}, {"file_style": ""}, {"file_style": 1}, {}, {"x": 1}])
def test_invalid_values_are_a_422(client, tmp_path, body):
    upload_xlsx(client, tmp_path)
    client.put("/output-format/mapping", json={"sources": SOURCES})
    response = client.put("/output-format/style", json=body)
    assert response.status_code == 422
    assert client.get("/output-format").json()["file_style"] == "standard"


def test_template_is_refused_without_a_captured_style(client):
    client.post("/output-format", files={"file": ("t.csv", b"SKU,Price\n001,12\n")})
    client.put("/output-format/mapping", json={"sources": ["field:supplier_code", "field:unit_cost_net"]})
    body = client.get("/output-format").json()
    assert body["template_style_available"] is False and body["file_style"] == "standard"
    response = client.put("/output-format/style", json={"file_style": "template"})
    assert response.status_code == 422 and response.json()["error"]["code"] == "invalid_input"


def test_a_new_csv_upload_resets_the_option(client, tmp_path):
    upload_xlsx(client, tmp_path)
    client.put("/output-format/mapping", json={"sources": SOURCES})
    client.put("/output-format/style", json={"file_style": "template"})
    again = client.post("/output-format", files={"file": ("t.csv", b"SKU,Price\n001,12\n")}).json()
    assert again["file_style"] == "standard" and again["template_style_available"] is False


def test_table_and_theme_are_never_leaked_by_the_api(client, tmp_path):
    from ..adapters.template_tables import custom_theme, table_template

    path = table_template(tmp_path / "t.xlsx", theme=custom_theme())
    body = client.post("/output-format", files={"file": ("t.xlsx", path.read_bytes())}).json()
    client.put("/output-format/mapping", json={"sources": SOURCES})
    text = client.get("/output-format").text
    assert body["template_has_style"] is True
    for leaked in ("TableStyle", "theme", "00AA55"):
        assert leaked not in text and leaked not in str(body)
