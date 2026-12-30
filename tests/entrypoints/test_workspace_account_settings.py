"""End-to-end tests for what the settings page does to an account: password and Google link (#57)."""

from pathlib import Path

import pytest

from pricor.entrypoints.workspaces import COOKIE_NAME

from .test_workspace_auth import RESET_LINK_RE, RecordingMailer, make_auth_host, request_reset
from .test_workspace_deletion import (
    EMAIL,
    PASSWORD,
    cheap_password_hash,  # noqa: F401 (autouse fixture)
    code_of,
    failing_host,
    signed_up,
)
from .test_workspaces import TERMS, client_for, new_workspace

NEW_PASSWORD = "otra-clave-mas-larga"


def change(client, token: str, new_password: str = NEW_PASSWORD, **proof):
    return client.post("/workspace/password", json={"token": token, "new_password": new_password, **proof})


def link_google(client, token: str, credential: str = "ada-credential", password: str = PASSWORD):
    return client.post(
        "/workspace/google/link", json={"token": token, "credential": credential, "password": password}
    )


def google_only(app):
    client = client_for(app)
    token = new_workspace(client)
    assert client.post("/workspace/google", json={**TERMS, "credential": "ada-credential"}).status_code == 200
    return client, token


def sign_in(app, password: str):
    return client_for(app).post("/workspace/sign-in", json={"email": EMAIL, "password": password})


def test_changing_the_password_closes_every_other_session_and_keeps_the_work(tmp_path: Path):
    app, _, _ = failing_host(tmp_path)
    client, token, import_id = signed_up(app)
    phone = client_for(app)
    assert phone.post("/workspace/claim", json={"token": token}).status_code == 200

    response = change(client, token, password=PASSWORD)

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    new_token = client.cookies[COOKIE_NAME]
    assert new_token != token
    assert response.json() == {
        "status": "changed",
        "link": f"http://testserver/app#w={new_token}",
        "account": {"email": EMAIL, "sign_in_methods": ["password"]},
    }
    assert client.get(f"/imports/{import_id}").status_code == 200
    assert phone.get(f"/imports/{import_id}").status_code == 401
    assert code_of(sign_in(app, PASSWORD)) == "invalid_credentials"
    assert sign_in(app, NEW_PASSWORD).status_code == 200


def test_changing_the_password_keeps_google_linked_and_kills_reset_links(tmp_path: Path):
    mailer = RecordingMailer()
    app, _, _, _ = make_auth_host(tmp_path, mailer=mailer, google_tokens={"ada-credential": ("ada-sub", EMAIL)})
    client, token, _ = signed_up(app)
    assert link_google(client, token).status_code == 200
    request_reset(client, mailer, EMAIL)
    reset_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    # Google is as good a proof as the password.
    changed = change(client, token, credential="ada-credential")

    assert changed.json()["account"]["sign_in_methods"] == ["password", "google"]
    confirm = client.post("/workspace/password-reset/confirm", json={"token": reset_token, "password": PASSWORD})
    assert code_of(confirm) == "invalid_reset_token"


def test_an_account_with_only_google_creates_its_password(tmp_path: Path):
    app, _, _ = failing_host(tmp_path)
    client, token = google_only(app)

    # The open session is not enough: the personal link would otherwise be a way to take the account.
    assert code_of(change(client, token)) == "confirmation_required"
    response = change(client, token, credential="ada-credential")

    assert response.status_code == 200
    assert response.json()["status"] == "created"
    assert response.json()["account"] == {"email": EMAIL, "sign_in_methods": ["password", "google"]}
    assert client.cookies[COOKIE_NAME] == token
    assert sign_in(app, NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize(
    ("proof", "status", "code"),
    [
        ({}, 403, "confirmation_required"),
        ({"password": "no-es-la-clave"}, 401, "invalid_credentials"),
        ({"password": 7}, 422, "invalid_input"),
        ({"password": PASSWORD, "new_password": "corta"}, 422, "invalid_input"),
    ],
)
def test_a_refused_change_leaves_the_password_as_it_was(tmp_path: Path, proof, status, code):
    app, _, _ = failing_host(tmp_path)
    client, token, _ = signed_up(app)

    response = client.post(
        "/workspace/password", json={"token": token, "new_password": NEW_PASSWORD, **proof}
    )

    assert (response.status_code, code_of(response)) == (status, code)
    assert client.cookies[COOKIE_NAME] == token
    assert sign_in(app, PASSWORD).status_code == 200


def test_the_password_needs_an_account_and_the_workspace_the_page_showed(tmp_path: Path):
    app, _, _ = failing_host(tmp_path)
    visitor = client_for(app)
    assert code_of(change(visitor, "x" * 43)) == "workspace_required"
    token = new_workspace(visitor)
    assert code_of(change(visitor, token)) == "account_required"

    client, _, _ = signed_up(app)
    response = change(client, token, password=PASSWORD)
    assert (response.status_code, code_of(response)) == (409, "workspace_changed")


def test_a_change_that_cannot_be_saved_is_reported_and_changes_nothing(tmp_path: Path):
    app, _, backup = failing_host(tmp_path)
    client, token, import_id = signed_up(app)
    backup.fail_accounts = True

    response = change(client, token, password=PASSWORD)

    assert (response.status_code, code_of(response)) == (503, "password_unavailable")
    backup.fail_accounts = False
    assert client.get(f"/imports/{import_id}").status_code == 200
    assert sign_in(app, PASSWORD).status_code == 200


def test_linking_google_asks_for_the_password_and_then_opens_the_same_work(tmp_path: Path):
    app, _, _ = failing_host(tmp_path)
    client, token, import_id = signed_up(app)

    assert code_of(link_google(client, token, password="no-es-la-clave")) == "invalid_credentials"
    response = link_google(client, token)

    assert response.status_code == 200
    assert response.json()["account"] == {"email": EMAIL, "sign_in_methods": ["password", "google"]}
    laptop = client_for(app)
    assert laptop.post("/workspace/google", json={**TERMS, "credential": "ada-credential"}).status_code == 200
    assert laptop.get(f"/imports/{import_id}").status_code == 200


def test_linking_refuses_a_google_account_with_another_email(tmp_path: Path):
    app, accounts, _ = failing_host(tmp_path)
    client, token, _ = signed_up(app)

    response = link_google(client, token, credential="eve-credential")

    assert (response.status_code, code_of(response)) == (409, "google_email_mismatch")
    assert code_of(link_google(client, token, credential="forged")) == "invalid_google_token"
    assert accounts.get_by_sub("eve-sub") is None
    assert client.cookies[COOKIE_NAME] == token


def test_google_cannot_be_unlinked_while_it_is_the_only_way_in(tmp_path: Path):
    app, accounts, _ = failing_host(tmp_path)
    client, token = google_only(app)

    refused = client.delete("/workspace/google")

    assert (refused.status_code, code_of(refused)) == (409, "password_needed")
    assert accounts.get_by_sub("ada-sub") is not None

    assert change(client, token, credential="ada-credential").status_code == 200
    unlinked = client.delete("/workspace/google")
    assert unlinked.json()["account"] == {"email": EMAIL, "sign_in_methods": ["password"]}
    assert accounts.get_by_sub("ada-sub") is None
