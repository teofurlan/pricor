import pytest

from pricor.entrypoints.wiring import admin_email_from_env
from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.entrypoints.web_app import install_web_app
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.usage.adapters.file_usage_totals import FileUsageTotals
from pricor.usage.application.read_usage import ReadUsage

from fastapi import FastAPI
from fastapi.testclient import TestClient

from .test_workspace_auth import FakeGoogleVerifier

TOKENS = {"admin-token": ("sub-1", "Owner@Example.com"), "other-token": ("sub-2", "ada@example.com")}


def client_with(totals) -> TestClient:
    reader = ReadUsage(totals, FakeGoogleVerifier(TOKENS), "owner@example.com")
    use_case = ImportFirstTime(FileSpreadsheetReader(), InMemoryImportSessionRepository(), [])
    return TestClient(create_app(ApiDependencies(use_case, read_usage=reader)))


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_the_administrator_reads_the_daily_totals(tmp_path):
    totals = FileUsageTotals(tmp_path / "usage.json")
    totals.add("2026-12-28", "visit")

    response = client_with(totals).get("/usage", headers=bearer("admin-token"))

    assert response.status_code == 200
    assert response.json() == {"days": {"2026-12-28": {"visit": 1}}}
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "headers, status, code",
    [
        ({}, 401, "sign_in_required"),
        ({"Authorization": "admin-token"}, 401, "sign_in_required"),
        (bearer("forged"), 401, "sign_in_required"),
        ({"Cookie": "pricor_workspace=admin-token"}, 401, "sign_in_required"),
        (bearer("other-token"), 403, "not_administrator"),
    ],
)
def test_nobody_else_reads_them(tmp_path, headers, status, code):
    response = client_with(FileUsageTotals(tmp_path / "usage.json")).get("/usage", headers=headers)

    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "days" not in response.json()


def test_unreadable_totals_are_reported_not_shown_as_empty():
    class Broken:
        def read(self):
            raise OSError("bucket unreachable")

    response = client_with(Broken()).get("/usage", headers=bearer("admin-token"))

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "usage_unavailable"


def test_without_an_administrator_the_path_does_not_exist(tmp_path):
    app = FastAPI()
    install_web_app(app, tmp_path)

    assert TestClient(app).get("/usage").status_code == 404


def test_admin_email_needs_google_sign_in():
    assert admin_email_from_env({}, None) is None
    assert admin_email_from_env({"PRICOR_ADMIN_EMAIL": " owner@example.com "}, "client") == "owner@example.com"
    with pytest.raises(ValueError, match="PRICOR_GOOGLE_CLIENT_ID"):
        admin_email_from_env({"PRICOR_ADMIN_EMAIL": "owner@example.com"}, None)


def test_usage_is_rate_limited():
    from pricor.entrypoints.rate_limit import classify_request

    assert classify_request("GET", "/usage") == "general"
