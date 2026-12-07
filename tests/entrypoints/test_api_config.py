import pytest
from fastapi.testclient import TestClient

from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.entrypoints.api import ApiDependencies, create_app


def make_client(model_provider: str = "ollama", demo: bool = False, **overrides):
    use_case = ImportFirstTime(
        FileSpreadsheetReader(), InMemoryImportSessionRepository(), []
    )
    deps = ApiDependencies(
        use_case,
        model_provider=model_provider,
        demo=demo,
        **overrides,
    )
    app = create_app(deps)
    return TestClient(app)


UPLOAD_LIMITS = {
    "extensions": [".csv", ".pdf", ".xls", ".xlsm", ".xlsx"],
    "max_upload_bytes": 20 * 1024 * 1024,
    "max_rows": 200_000,
    "max_vision_pages": 20,
}


def test_get_config_returns_provider_and_demo_flag():
    client = make_client(model_provider="gemini", demo=True)

    response = client.get("/config")
    assert response.status_code == 200
    assert response.json() == {
        "model_provider": "gemini",
        "demo": True,
        "workspaces": False,
        "upload_limits": UPLOAD_LIMITS,
    }


def test_get_config_defaults():
    client = make_client()

    response = client.get("/config")
    assert response.status_code == 200
    assert response.json() == {
        "model_provider": "ollama",
        "demo": False,
        "workspaces": False,
        "upload_limits": UPLOAD_LIMITS,
    }


@pytest.mark.parametrize(
    ("demo_env", "expected"),
    [
        ("1", True),
        ("true", True),
        ("TRUE", True),
        ("yes", True),
        ("Yes", True),
        ("0", False),
        ("false", False),
        ("no", False),
        ("", False),
    ],
)
def test_demo_flag_parsing_in_wiring(demo_env, expected):
    from pricor.entrypoints.wiring import demo_from_env

    assert demo_from_env({"PRICOR_DEMO": demo_env}) is expected


def test_config_exposes_only_the_provider_the_demo_flag_workspaces_and_upload_limits():
    response = make_client(model_provider="gemini", demo=True).get("/config")

    assert set(response.json()) == {"model_provider", "demo", "workspaces", "upload_limits"}


def test_config_upload_limits_follow_the_enforced_limit():
    response = make_client(max_upload_bytes=5 * 1024 * 1024).get("/config")

    assert response.json()["upload_limits"]["max_upload_bytes"] == 5 * 1024 * 1024


def test_config_row_limit_is_the_one_both_readers_enforce():
    from pricor.importing.adapters import pdf_price_list_reader, spreadsheet_reader

    assert pdf_price_list_reader._MAX_ROWS == spreadsheet_reader.MAX_ROWS
    assert make_client().get("/config").json()["upload_limits"]["max_rows"] == spreadsheet_reader.MAX_ROWS
