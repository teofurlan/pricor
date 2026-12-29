"""`/preferences`: the choices that follow the account to every browser."""

import pytest
from fastapi.testclient import TestClient

from pricor.entrypoints.api import ApiDependencies, create_app
from pricor.export.application.manage_preferences import ManagePreferences
from pricor.importing.adapters.sqlite_store import SqliteDatabase

from ..persistence.sessions import Flow

URL = "/preferences"


@pytest.fixture
def client():
    db = SqliteDatabase(":memory:")
    yield TestClient(create_app(ApiDependencies(Flow().use_case, preferences=ManagePreferences(db.preferences))))
    db.close()


def test_nothing_is_chosen_until_the_user_chooses(client):
    assert client.get(URL).json() == {"csv_delimiter": None}


def test_the_choice_is_kept_and_can_change(client):
    saved = client.put(URL, json={"csv_delimiter": "semicolon"})
    assert (saved.status_code, saved.json()) == (200, {"csv_delimiter": "semicolon"})
    assert client.get(URL).json() == {"csv_delimiter": "semicolon"}
    client.put(URL, json={"csv_delimiter": "comma"})
    assert client.get(URL).json() == {"csv_delimiter": "comma"}


@pytest.mark.parametrize("body", [
    {}, {"csv_delimiter": "tab"}, {"csv_delimiter": None}, {"csv_delimiter": 1},
    {"csv_delimiter": "comma", "other": 1},
])
def test_an_invalid_body_is_rejected_and_changes_nothing(client, body):
    client.put(URL, json={"csv_delimiter": "semicolon"})
    assert client.put(URL, json=body).status_code == 422
    assert client.get(URL).json() == {"csv_delimiter": "semicolon"}
