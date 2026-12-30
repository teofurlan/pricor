import logging

from fastapi.testclient import TestClient

from pricor.importing.adapters.gemma_price_list_classifier import GemmaPriceListClassifier
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.domain.roles import ColumnRole as R
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.shared.ports.model_errors import ModelTimeoutError

from ..adapters.gemma_fakes import FakeClient
from ..adapters.pdf_fixtures import pdf_bytes
from ..application.fakes import FakeClassifier

NOT_A_LIST = (
    "Persona;Empresa;Rol\n"
    "Ana Perez;Acme;Developer\n"
    "Luis Gomez;Globex;Designer\n"
    "Marta Diaz;Initech;Manager\n"
)
ROLES = {"Persona": (R.DESCRIPTION, 0.9), "Empresa": (R.IGNORE, 0.9), "Rol": (R.IGNORE, 0.9)}


def make_client(price_list_classifier=None) -> TestClient:
    use_case = ImportFirstTime(
        FileSpreadsheetReader(),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        price_list_classifier=price_list_classifier,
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


UNSURE_CSV = (
    "Aceite de girasol 1L;1520,50\n"
    "Arroz largo fino 1kg;1100,00\n"
    "Fideos secos 500g;890,00\n"
)


def test_unsure_csv_succeeds_when_model_classifies_it_as_price_list(caplog):
    caplog.set_level(logging.INFO, logger="pricor.events")
    fake_model = FakeClient({"verdict": "price_list"})
    client = make_client(price_list_classifier=GemmaPriceListClassifier(fake_model))

    response = upload(client, content=UNSURE_CSV, filename="lista_sin_encabezado.csv")

    assert response.status_code == 201
    assert len(fake_model.calls) == 1
    assert event_lines(caplog) == [
        "pricor_event event=price_list_check_model source=sheet deterministic=unsure "
        "reasons=no_codes model=price_list"
    ]


def test_unsure_csv_stays_422_when_model_rejects_or_times_out(caplog):
    caplog.set_level(logging.INFO, logger="pricor.events")
    client = make_client(
        price_list_classifier=GemmaPriceListClassifier(FakeClient({"verdict": "not_price_list"}))
    )

    response = upload(client, content=UNSURE_CSV, filename="notas.csv")

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "not_a_price_list"
    assert response.json()["error"]["details"]["verdict"] == "unsure"
    assert event_lines(caplog) == [
        "pricor_event event=price_list_check_model source=sheet deterministic=unsure "
        "reasons=no_codes model=not_price_list",
        "pricor_event event=not_a_price_list verdict=unsure reasons=no_codes",
    ]

    timeout_client = make_client(
        price_list_classifier=GemmaPriceListClassifier(
            FakeClient(error=ModelTimeoutError("timed out"))
        )
    )
    timeout_response = upload(timeout_client, content=UNSURE_CSV, filename="notas.csv")
    assert timeout_response.status_code == 422
    assert timeout_response.json()["error"]["code"] == "not_a_price_list"


def test_database_dependencies_wires_price_list_classifier(tmp_path):
    from pricor.entrypoints.wiring import SharedServices, database_dependencies
    from pricor.importing.adapters.sqlite_store import SqliteDatabase
    from pricor.memory.adapters.ollama_embedder import OllamaEmbedder

    fake_model = FakeClient({"verdict": "price_list"})
    shared = SharedServices(
        provider="ollama",
        client=fake_model,
        stages=[],
        embedder=OllamaEmbedder(),
        rate_type="oficial",
        fx_timeout=5.0,
        memory_top_k=3,
        demo=False,
        warm_up=None,
    )
    database = SqliteDatabase(tmp_path / "pricor.db")
    try:
        deps = database_dependencies(database, shared)
        assert isinstance(deps.use_case._price_list_classifier, GemmaPriceListClassifier)
        assert isinstance(
            deps.use_case._reader._pdf_reader._price_list_classifier, GemmaPriceListClassifier
        )
    finally:
        database.close()
