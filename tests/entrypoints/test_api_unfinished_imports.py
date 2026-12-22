"""`GET /imports`, `DELETE /imports/{id}` and the answered questions of a resumed import."""

import sqlite3

from ..session_clock import use_ticking_clock
from .test_api import answer, make_client, upload
from .test_workspaces import client_for, key_of, make_host, new_workspace


def listed(client, **params):
    response = client.get("/imports", params=params)
    assert response.status_code == 200
    return response.json()["imports"]


def approve(client):
    session_id = upload(client).json()["id"]
    answer(client, session_id, "price_includes_vat", "yes")
    answer(client, session_id, "currency", "ARS")
    assert client.post(f"/imports/{session_id}/approve").status_code == 200
    return session_id


def test_unfinished_imports_are_listed_newest_first(monkeypatch):
    use_ticking_clock(monkeypatch)
    client = make_client()
    first = upload(client).json()["id"]
    second = upload(client, supplier="Otro").json()["id"]
    approve(client)

    items = listed(client)

    assert [item["id"] for item in items] == [second, first]
    assert set(items[0]) == {
        "id", "supplier_name", "file_name", "sheet_name", "status", "mode", "updated_at"
    }
    assert items[0]["supplier_name"] == "Otro"
    assert items[0]["file_name"] == "lista.csv"
    assert items[0]["status"] == "questions_pending"
    assert items[0]["mode"] == "first_import"
    assert [item["id"] for item in listed(client, limit=1)] == [second]


def test_a_bad_limit_is_invalid_input():
    client = make_client()
    for limit in (0, 51):
        response = client.get("/imports", params={"limit": limit})
        assert response.status_code == 422
        assert response.json()["error"]["code"] == "invalid_input"


def test_a_discarded_import_is_gone():
    client = make_client()
    session_id = upload(client).json()["id"]

    response = client.delete(f"/imports/{session_id}")

    assert response.status_code == 204
    assert response.content == b""
    assert client.get(f"/imports/{session_id}").status_code == 404
    assert listed(client) == []
    assert client.delete(f"/imports/{session_id}").status_code == 404


def test_an_approved_import_cannot_be_discarded():
    client = make_client()
    session_id = approve(client)

    response = client.delete(f"/imports/{session_id}")

    assert response.status_code == 409
    assert client.get(f"/imports/{session_id}").json()["approved"] is True


def test_answered_questions_come_back_with_the_session():
    client = make_client()
    created = upload(client).json()
    assert created["answered_questions"] == []
    session_id = created["id"]
    asked = {question["id"]: question for question in created["questions"]}

    after = answer(client, session_id, "currency", "ARS").json()
    fetched = client.get(f"/imports/{session_id}").json()

    assert [q["id"] for q in after["answered_questions"]] == ["currency"]
    assert fetched["answered_questions"] == after["answered_questions"]
    resumed = fetched["answered_questions"][0]
    assert set(resumed) == set(asked["currency"])
    assert resumed["text"] == asked["currency"]["text"]
    assert [o["token"] for o in resumed["options"]] == [
        o["token"] for o in asked["currency"]["options"]
    ]


def test_one_workspace_cannot_list_or_discard_anothers_import(tmp_path):
    app, _, _ = make_host(tmp_path)
    alice, bob = client_for(app), client_for(app)
    new_workspace(alice)
    new_workspace(bob)
    session_id = upload(alice).json()["id"]

    assert listed(bob) == []
    assert bob.delete(f"/imports/{session_id}").status_code == 404
    assert [item["id"] for item in listed(alice)] == [session_id]


def test_a_discard_is_backed_up(tmp_path):
    app, _, backup = make_host(tmp_path)
    client = client_for(app)
    token = new_workspace(client)
    session_id = upload(client).json()["id"]
    before = len(backup.saves)

    assert client.delete(f"/imports/{session_id}").status_code == 204

    assert backup.saves[before:] == [key_of(token)]
    copy = tmp_path / "copy.sqlite"
    copy.write_bytes(backup.saved[key_of(token)])
    with sqlite3.connect(copy) as connection:
        assert connection.execute("select count(*) from sessions").fetchone()[0] == 0
