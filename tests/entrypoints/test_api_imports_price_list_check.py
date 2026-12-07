import logging

from fastapi.testclient import TestClient

from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.domain.roles import ColumnRole as R
from pricor.entrypoints.api import ApiDependencies, create_app

from ..adapters.pdf_fixtures import pdf_bytes
from ..application.fakes import FakeClassifier

NOT_A_LIST = (
    "Persona;Empresa;Rol\n"
    "Ana Perez;Acme;Developer\n"
    "Luis Gomez;Globex;Designer\n"
    "Marta Diaz;Initech;Manager\n"
)
ROLES = {"Persona": (R.DESCRIPTION, 0.9), "Empresa": (R.IGNORE, 0.9), "Rol": (R.IGNORE, 0.9)}


def make_client() -> TestClient:
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
    )
    return TestClient(create_app(ApiDependencies(use_case)), raise_server_exceptions=False)


def upload(client, content=NOT_A_LIST, filename="datos.csv", **form):
    return client.post(
        "/imports",
        files={"file": (filename, content, "application/octet-stream")},
        data={"supplier_name": "Proveedor", **form},
    )


def event_lines(caplog) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "pricor.events"]


def test_a_file_that_is_not_a_price_list_is_a_422_with_details(caplog):
    caplog.set_level(logging.INFO, logger="pricor.events")

    response = upload(make_client())

    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "not_a_price_list"
    assert error["message"]
    assert error["details"]["verdict"] == "not_price_list"
    assert "no_prices" in error["details"]["reasons"]
    assert event_lines(caplog) == [
        "pricor_event event=not_a_price_list verdict=not_price_list reasons="
        + ",".join(error["details"]["reasons"])
    ]


def test_other_spreadsheet_errors_keep_their_envelope_without_details():
    response = upload(make_client(), filename="lista.exe")

    assert response.status_code == 415
    assert set(response.json()["error"]) == {"code", "message"}


def test_continue_anyway_imports_the_file_and_logs_the_override(caplog):
    caplog.set_level(logging.INFO, logger="pricor.events")

    response = upload(make_client(), continue_anyway="true")

    assert response.status_code == 201
    assert response.json()["file_name"] == "datos.csv"
    assert event_lines(caplog) == ["pricor_event event=price_list_check_overridden"]


def test_continue_anyway_false_still_checks_the_file():
    assert upload(make_client(), continue_anyway="false").status_code == 422


def test_a_text_only_pdf_without_a_vision_model_reports_the_missing_model():
    pdf = pdf_bytes(
        [
            [
                "Curriculum Vitae",
                "Experience in backend development and cloud infrastructure",
                "Studied computer science at a public university",
            ]
        ]
    )

    response = upload(make_client(), content=pdf, filename="cv.pdf")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "unreadable_file"
