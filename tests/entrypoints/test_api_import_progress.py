import json
from io import BytesIO

from fastapi.testclient import TestClient

from pricor.domain.roles import ColumnRole
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime

from ..application.fakes import FakeClassifier

CSV_VALID = (
    b"Codigo;Descripcion;Precio\n"
    b"A-1;Tornillo 10mm;100,00\n"
    b"A-2;Tuerca 10mm;200,00\n"
    b"A-3;Arandela 10mm;50,00\n"
)

CSV_NOT_A_PRICE_LIST = (
    b"Nombre;Ciudad;Pais\n"
    b"Ana;Cordoba;Argentina\n"
    b"Luis;Rosario;Argentina\n"
    b"Marta;Mendoza;Argentina\n"
)


def _client() -> TestClient:
    classifier = FakeClassifier(
        {
            "Codigo": (ColumnRole.CODE, 0.99),
            "Descripcion": (ColumnRole.DESCRIPTION, 0.99),
            "Precio": (ColumnRole.COST_PRICE, 0.99),
        }
    )
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("laya", classifier, threshold=0.95, threshold_calibrated=True)],
    )
    return TestClient(create_app(ApiDependencies(use_case)))


def _parse_ndjson(text: str) -> list[dict]:
    return [json.loads(line) for line in text.splitlines() if line.strip()]


def test_post_imports_streams_ndjson_stages_and_session_when_accepted():
    client = _client()
    response = client.post(
        "/imports",
        files={"file": ("lista.csv", BytesIO(CSV_VALID), "text/csv")},
        data={"supplier_name": "Acme", "language": "es"},
        headers={"Accept": "application/x-ndjson"},
    )

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    assert response.headers.get("cache-control") == "no-cache"

    events = _parse_ndjson(response.text)
    stages = [e["stage"] for e in events if e.get("type") == "stage"]
    assert stages == ["reading", "profiling", "classifying", "building_plan"]

    assert events[-1]["type"] == "result"
    session = events[-1]["session"]
    assert session["supplier_name"] == "Acme"
    assert session["status"] == "questions_pending"
    assert len(session["columns"]) == 3


def test_post_imports_without_ndjson_accept_keeps_201_json_contract():
    client = _client()
    response = client.post(
        "/imports",
        files={"file": ("lista.csv", BytesIO(CSV_VALID), "text/csv")},
        data={"supplier_name": "Acme", "language": "es"},
    )

    assert response.status_code == 201
    assert response.headers["content-type"].startswith("application/json")
    body = response.json()
    assert body["supplier_name"] == "Acme"
    assert body["status"] == "questions_pending"


def test_post_imports_stream_emits_normalized_error_event_for_not_a_price_list():
    client = _client()
    response = client.post(
        "/imports",
        files={"file": ("personas.csv", BytesIO(CSV_NOT_A_PRICE_LIST), "text/csv")},
        data={"supplier_name": "Acme", "language": "es"},
        headers={"Accept": "application/x-ndjson"},
    )

    assert response.status_code == 200
    events = _parse_ndjson(response.text)
    stages = [e["stage"] for e in events if e.get("type") == "stage"]
    assert stages == ["reading", "profiling"]
    assert events[-1]["type"] == "error"
    assert events[-1]["status"] == 422
    assert events[-1]["error"]["code"] == "not_a_price_list"
    assert "details" in events[-1]["error"]
    assert "reasons" in events[-1]["error"]["details"]


def test_post_imports_stream_rejects_invalid_language_synchronously():
    client = _client()
    response = client.post(
        "/imports",
        files={"file": ("lista.csv", BytesIO(CSV_VALID), "text/csv")},
        data={"supplier_name": "Acme", "language": "fr"},
        headers={"Accept": "application/x-ndjson"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_input"
