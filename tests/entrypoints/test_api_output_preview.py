"""`GET /imports/{id}/output-preview`: the first rows of the products file, before and after signing."""

import io

import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.export.application.manage_standard_columns import ManageStandardColumns
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup

from ..application.fakes import FakeClassifier
from .test_api import ROLES, ROWS, answer, upload
from .test_api_export import csv_rows

BARCODE = "7791234567898"
ROWS_WITH_LATE_BARCODE = [
    ["Codigo", "Descripcion", "Precio lista", "IVA", "Codigo de barras"],
    *[[f"00{n}", f"Tornillo {n}", "1.210,00", "21%", None] for n in range(1, 13)],
    ["0099", "=Tuerca", "968,00", "21%", BARCODE],
]
ANSWERS = {"number_format": "decimal_comma", "price_includes_vat": "yes", "currency": "ARS"}
OWN_COLUMNS = [
    {"name": "Costo", "source": "field:unit_cost_net"},
    {"name": "SKU", "source": "field:supplier_code"},
    {"name": "Deposito", "source": "constant:Central"},
    {"name": "Vacia", "source": "empty"},
]


@pytest.fixture
def client():
    db = SqliteDatabase(":memory:")
    reader = FileSpreadsheetReader()
    use_case = ImportFirstTime(
        reader, InMemoryImportSessionRepository(), [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        output_formats=db.output_format, supplier_markups=db.supplier_markups,
        standard_columns=db.standard_columns,
    )
    yield TestClient(create_app(ApiDependencies(
        use_case,
        output_format=ManageOutputFormat(reader, db.output_format, HeuristicOutputFormat()),
        supplier_markup=ManageSupplierMarkup(db.supplier_markups, db.output_format),
        standard_columns=ManageStandardColumns(db.standard_columns),
    )))
    db.close()


def ready_import(client, rows=ROWS):
    state = upload(client, rows=rows).json()
    undecided = {str(column["index"]): "barcode" for column in state["columns"] if column["role"] is None}
    if undecided:
        state = client.put(f"/imports/{state['id']}/roles", json={"roles": undecided}).json()
    while state["questions"]:
        question = state["questions"][0]["id"]
        state = answer(client, state["id"], question, ANSWERS[question]).json()
    assert state["status"] == "ready_for_preview", state
    return state["id"]


def output_preview(client, session_id, **params):
    response = client.get(f"/imports/{session_id}/output-preview", params=params)
    assert response.status_code == 200, response.text
    return response.json()


def xlsx_rows(response):
    """The products sheet as text, with numbers written the way their number format shows them."""

    def text(cell):
        if cell.value is None:
            return ""
        if cell.data_type == "n":
            return f"{cell.value:.{len(cell.number_format.partition('.')[2])}f}"
        return str(cell.value)

    sheet = load_workbook(io.BytesIO(response.content)).worksheets[0]
    return [[text(cell) for cell in row] for row in sheet.iter_rows()]


@pytest.mark.parametrize("columns", [None, OWN_COLUMNS], ids=["standard", "own format"])
def test_the_preview_before_signing_is_the_file_downloaded_after(client, columns):
    if columns:
        assert client.put("/output-format", json={"columns": columns}).status_code == 200
    session_id = ready_import(client)
    before = output_preview(client, session_id, limit=50)

    assert client.post(f"/imports/{session_id}/approve").status_code == 200
    csv_file = csv_rows(client.get(f"/imports/{session_id}/export", params={"format": "csv"}))
    xlsx_file = xlsx_rows(client.get(f"/imports/{session_id}/export", params={"format": "xlsx"}))
    assert [before["header"], *before["rows"]] == csv_file == xlsx_file
    assert before["total"] == len(csv_file) - 1
    assert output_preview(client, session_id, limit=50) == before


def test_the_columns_come_from_every_row_not_only_from_the_ones_shown(client):
    session_id = ready_import(client, ROWS_WITH_LATE_BARCODE)
    preview = output_preview(client, session_id)
    assert (len(preview["rows"]), preview["total"]) == (10, 13)
    assert "barcode" in preview["header"]
    assert all(BARCODE not in row for row in preview["rows"])


def test_the_supplier_markup_in_force_prices_the_preview(client):
    client.put("/output-format", json={"columns": [{"name": "Costo", "source": "field:unit_cost_net"}]})
    client.put("/output-format/pricing", json={"markup_percent": "10", "round_up_to": None})
    priced = [{"name": "Costo", "source": "field:unit_cost_net"}, {"name": "Venta", "source": "field:selling_price"}]
    assert client.put("/output-format", json={"columns": priced}).status_code == 200
    session_id = ready_import(client)
    at_store_markup = output_preview(client, session_id)["rows"][0]
    supplier = client.get(f"/imports/{session_id}").json()["supplier_name"]
    assert client.put("/suppliers/markup", json={"supplier": supplier, "markup_percent": "100"}).status_code == 200
    cost, price = output_preview(client, session_id)["rows"][0]
    assert at_store_markup[1] != price
    assert float(price) == pytest.approx(float(cost) * 2)


def test_previewing_changes_nothing(client):
    session_id = ready_import(client)
    state = client.get(f"/imports/{session_id}").json()
    output_preview(client, session_id)
    assert client.get(f"/imports/{session_id}").json() == state
    assert client.get(f"/imports/{session_id}/export").status_code == 409


def test_a_list_with_open_questions_has_no_file_yet(client):
    session_id = upload(client).json()["id"]
    response = client.get(f"/imports/{session_id}/output-preview")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "invalid_operation"


@pytest.mark.parametrize("limit", [0, 51])
def test_the_limit_is_bounded(client, limit):
    session_id = ready_import(client)
    response = client.get(f"/imports/{session_id}/output-preview", params={"limit": limit})
    assert response.status_code == 422


def test_an_unknown_import_is_a_404(client):
    assert client.get("/imports/nope/output-preview").status_code == 404
