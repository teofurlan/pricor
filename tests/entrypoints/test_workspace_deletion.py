"""End-to-end tests for deleting a workspace and its account from the app (#231)."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import pricor.entrypoints.workspace_accounts as workspace_accounts
from pricor.entrypoints.workspace_accounts import ACCOUNT_BACKUP_KEY, WorkspaceAccountStore
from pricor.entrypoints.workspaces import COOKIE_NAME, WorkspaceRegistry, create_workspace_app, workspace_key

from .test_api import upload
from .test_workspace_auth import (
    RESET_LINK_RE,
    FakeGoogleVerifier,
    RecordingMailer,
    make_auth_host,
    request_reset,
    wait_until,
)
from .test_workspaces import (
    TERMS,
    RecordingBackup,
    client_for,
    make_host,
    new_workspace,
    opener,
    public_dependencies,
)

EMAIL = "ada@example.com"
PASSWORD = "mi-clave-super-segura"
GOOGLE = {"ada-credential": ("ada-sub", EMAIL), "eve-credential": ("eve-sub", "eve@example.com")}


@pytest.fixture(autouse=True)
def cheap_password_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    """The strength of the hash is tested elsewhere; here it would only take most of the time."""
    monkeypatch.setattr(workspace_accounts, "_SCRYPT_N", 2)
    monkeypatch.setattr(workspace_accounts, "_SCRYPT_P", 1)
    cheap = workspace_accounts.hash_password("a dummy password", salt=b"0" * 16)
    monkeypatch.setattr(workspace_accounts, "_DUMMY_PASSWORD_HASH", cheap)


class FailingBackup(RecordingBackup):
    """Fails to save the accounts, or to delete a workspace, while told to."""

    fail_accounts = False
    fail_delete = False

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        if self.fail_accounts and key == ACCOUNT_BACKUP_KEY:
            raise OSError("bucket unreachable")
        return super().save(key, source, expected)

    def delete(self, key: str) -> None:
        if self.fail_delete:
            raise OSError(f"could not delete {key}")
        super().delete(key)


def failing_host(tmp_path: Path):
    backup = FailingBackup()
    directory = tmp_path / "workspaces"
    registry = WorkspaceRegistry(directory, opener(), backup)
    accounts = WorkspaceAccountStore(directory, backup)
    app = create_workspace_app(
        public_dependencies(), registry, accounts=accounts, google_verifier=FakeGoogleVerifier(GOOGLE)
    )
    return app, accounts, backup


def signed_up(app, email: str = EMAIL):
    """A browser signed in with a password, with one import; its client, token and import id."""
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={**TERMS, "email": email, "password": PASSWORD}).status_code == 201
    return client, client.cookies[COOKIE_NAME], upload(client).json()["id"]


def delete(client, token: str, **proof):
    return client.post("/workspace/delete", json={"token": token, **proof})


def code_of(response) -> str:
    return response.json()["error"]["code"]


def local_copy(tmp_path: Path, token: str) -> Path:
    return tmp_path / "workspaces" / f"{workspace_key(token)}.sqlite"


def test_deleting_an_account_removes_every_copy_and_every_row(tmp_path: Path):
    mailer = RecordingMailer()
    app, _, accounts, backup = make_auth_host(tmp_path, mailer=mailer)
    client, token, import_id = signed_up(app)
    phone = client_for(app)
    assert phone.post("/workspace/claim", json={"token": token}).status_code == 200
    request_reset(client, mailer, EMAIL)
    reset_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)
    assert EMAIL.encode() in backup.saved[ACCOUNT_BACKUP_KEY]

    response = delete(client, token, password=PASSWORD)

    assert response.status_code == 200
    assert response.json() == {"status": "deleted"}
    assert response.headers["cache-control"] == "no-store"
    assert COOKIE_NAME not in client.cookies
    assert not local_copy(tmp_path, token).exists()
    assert set(backup.saved) == {ACCOUNT_BACKUP_KEY}
    # Not even in the free pages of the stored file.
    for stored in (backup.saved[ACCOUNT_BACKUP_KEY], accounts._path.read_bytes()):
        assert EMAIL.encode() not in stored
        assert token.encode() not in stored
    # The other device, the personal link, the password and the reset link all stop working.
    assert phone.get(f"/imports/{import_id}").status_code == 401
    assert client_for(app).post("/workspace/claim", json={"token": token}).status_code == 404
    signed_in = client_for(app).post("/workspace/sign-in", json={"email": EMAIL, "password": PASSWORD})
    assert code_of(signed_in) == "invalid_credentials"
    reset = client_for(app).post(
        "/workspace/password-reset/confirm", json={"token": reset_token, "password": "another-password"}
    )
    assert code_of(reset) == "invalid_reset_token"


def test_signing_up_again_with_the_same_email_starts_empty(tmp_path: Path):
    app, _, _, _ = make_auth_host(tmp_path)
    client, token, import_id = signed_up(app)
    assert delete(client, token, password=PASSWORD).status_code == 200

    again = client.post("/workspace/sign-up", json={**TERMS, "email": EMAIL, "password": PASSWORD})

    assert again.status_code == 201
    assert client.cookies[COOKIE_NAME] != token
    assert client.get("/imports").json() == {"imports": []}
    assert client.get(f"/imports/{import_id}").status_code == 404


def test_deleting_one_account_leaves_the_others_alone(tmp_path: Path):
    app, _, _, backup = make_auth_host(tmp_path)
    client, token, _ = signed_up(app)
    other, other_token, other_import = signed_up(app, "bob@example.com")

    assert delete(client, token, password=PASSWORD).status_code == 200

    assert other.get(f"/imports/{other_import}").status_code == 200
    assert workspace_key(other_token) in backup.saved
    signed_in = client_for(app).post(
        "/workspace/sign-in", json={"email": "bob@example.com", "password": PASSWORD}
    )
    assert signed_in.status_code == 200


@pytest.mark.parametrize("with_accounts", [True, False])
def test_a_workspace_without_an_account_is_deleted_without_a_password(tmp_path: Path, with_accounts: bool):
    if with_accounts:
        app, _, _, backup = make_auth_host(tmp_path)
    else:
        app, _, backup = make_host(tmp_path)
    client = client_for(app)
    token = new_workspace(client)
    upload(client)

    assert delete(client, token).status_code == 200

    assert workspace_key(token) not in backup.saved
    assert not local_copy(tmp_path, token).exists()
    assert client_for(app).post("/workspace/claim", json={"token": token}).status_code == 404
    assert new_workspace(client) != token
    assert client.get("/imports").json() == {"imports": []}


@pytest.mark.parametrize(
    ("proof", "status", "code"),
    [
        ({}, 403, "confirmation_required"),
        ({"password": ""}, 403, "confirmation_required"),
        ({"password": "not-the-password"}, 401, "invalid_credentials"),
        # This account never linked Google, so not even its own email there is a proof.
        ({"credential": "ada-credential"}, 403, "confirmation_required"),
        ({"password": 1}, 422, "invalid_input"),
    ],
)
def test_an_open_session_is_not_enough_to_delete_an_account(tmp_path: Path, proof, status, code):
    app, _, _, backup = make_auth_host(tmp_path, google_tokens=GOOGLE)
    client, token, import_id = signed_up(app)

    response = delete(client, token, **proof)

    assert (response.status_code, code_of(response)) == (status, code)
    assert client.get(f"/imports/{import_id}").status_code == 200
    assert workspace_key(token) in backup.saved


@pytest.mark.parametrize(
    ("proof", "status", "code"),
    [
        ({"credential": "ada-credential"}, 200, None),
        ({"credential": "eve-credential"}, 403, "google_account_mismatch"),
        ({"credential": "forged"}, 401, "invalid_google_token"),
        ({"password": PASSWORD}, 403, "confirmation_required"),
    ],
)
def test_a_google_account_is_deleted_with_a_new_sign_in_of_that_account(tmp_path: Path, proof, status, code):
    app, _, accounts, _ = make_auth_host(tmp_path, google_tokens=GOOGLE)
    client = client_for(app)
    assert client.post("/workspace/google", json={**TERMS, "credential": "ada-credential"}).status_code == 200
    token = client.cookies[COOKIE_NAME]
    assert client.get("/workspace/current").json()["account"]["sign_in_methods"] == ["google"]

    response = delete(client, token, **proof)

    assert response.status_code == status
    if code is not None:
        assert code_of(response) == code
    assert (accounts.get_by_sub("ada-sub") is None) is (status == 200)


@pytest.mark.parametrize("proof", [{"password": PASSWORD}, {"credential": "ada-credential"}])
def test_an_account_with_both_sign_ins_needs_only_one_and_loses_both(tmp_path: Path, proof):
    app, _, accounts, _ = make_auth_host(tmp_path, google_tokens=GOOGLE)
    client, token, _ = signed_up(app)
    linked = client.post("/workspace/google", json={**TERMS, "credential": "ada-credential", "password": PASSWORD})
    assert linked.status_code == 200
    assert client.get("/workspace/current").json()["account"]["sign_in_methods"] == ["password", "google"]

    assert delete(client, token, **proof).status_code == 200

    assert accounts.get_by_sub("ada-sub") is None
    assert accounts.get_password_by_email(EMAIL) is None


def test_a_stale_page_cannot_delete_the_workspace_another_tab_switched_to(tmp_path: Path):
    app, _, _, backup = make_auth_host(tmp_path)
    client = client_for(app)
    shown = new_workspace(client)
    client.cookies.clear()
    current = new_workspace(client)

    for body in ({"token": shown}, {}):
        response = client.post("/workspace/delete", json=body)
        assert (response.status_code, code_of(response)) == (409, "workspace_changed")

    assert {workspace_key(shown), workspace_key(current)} <= set(backup.saved)


def test_it_needs_a_json_body_and_a_workspace(tmp_path: Path):
    app, _, _, _ = make_auth_host(tmp_path)
    client = client_for(app)
    assert client.post("/workspace/delete", data={"token": "x"}).status_code == 415
    assert code_of(delete(client, "x")) == "workspace_required"
    unknown = "a" * 43
    client.cookies.set(COOKIE_NAME, unknown)
    assert code_of(delete(client, unknown)) == "workspace_required"


def test_an_old_cookie_left_by_a_password_reset_does_not_report_a_deleted_account(tmp_path: Path):
    mailer = RecordingMailer()
    app, _, accounts, _ = make_auth_host(tmp_path, mailer=mailer)
    client, token, _ = signed_up(app)
    request_reset(client, mailer, EMAIL)
    reset_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)
    confirmed = client_for(app).post(
        "/workspace/password-reset/confirm", json={"token": reset_token, "password": "another-password"}
    )
    assert confirmed.status_code == 200

    response = delete(client, token, password="another-password")

    assert (response.status_code, code_of(response)) == (401, "workspace_required")
    assert accounts.get_password_by_email(EMAIL) is not None


def test_nothing_is_lost_when_the_accounts_cannot_be_saved(tmp_path: Path):
    app, accounts, backup = failing_host(tmp_path)
    client, token, import_id = signed_up(app)
    backup.fail_accounts = True

    failed = delete(client, token, password=PASSWORD)

    assert (failed.status_code, code_of(failed)) == (503, "delete_unavailable")
    assert client.cookies[COOKIE_NAME] == token
    assert client.get(f"/imports/{import_id}").status_code == 200
    assert accounts.get_password_by_email(EMAIL) is not None
    assert workspace_key(token) in backup.saved

    backup.fail_accounts = False
    assert delete(client, token, password=PASSWORD).status_code == 200


def test_a_copy_that_cannot_be_deleted_is_reported_and_can_be_retried(tmp_path: Path, caplog):
    app, accounts, backup = failing_host(tmp_path)
    client, token, import_id = signed_up(app)
    backup.fail_delete = True

    failed = delete(client, token, password=PASSWORD)

    assert (failed.status_code, code_of(failed)) == (503, "delete_incomplete")
    assert client.cookies[COOKIE_NAME] == token
    assert client.get(f"/imports/{import_id}").status_code == 401
    assert accounts.get_password_by_email(EMAIL) is None
    assert workspace_key(token) in backup.saved
    assert workspace_key(token) not in caplog.text

    backup.fail_delete = False
    retried = delete(client, token)
    assert retried.status_code == 200
    assert COOKIE_NAME not in client.cookies
    assert workspace_key(token) not in backup.saved


def test_it_is_deleted_even_if_this_server_cannot_install_the_published_accounts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    app, _, accounts, backup = make_auth_host(tmp_path)
    client, token, _ = signed_up(app)
    real_copy = workspace_accounts._sqlite_copy

    def fail_local_install(source: Path, target: Path) -> None:
        if target == accounts._path:
            raise sqlite3.OperationalError("local disk write failed")
        real_copy(source, target)

    monkeypatch.setattr(workspace_accounts, "_sqlite_copy", fail_local_install)
    assert delete(client, token, password=PASSWORD).status_code == 200
    assert workspace_key(token) not in backup.saved
    monkeypatch.setattr(workspace_accounts, "_sqlite_copy", real_copy)
    assert accounts.get_password_by_email(EMAIL) is None
    assert accounts.is_workspace_revoked(workspace_key(token))


def test_the_deletion_survives_a_restart_with_an_empty_disk(tmp_path: Path):
    app, _, _, backup = make_auth_host(tmp_path)
    client, token, _ = signed_up(app)
    assert delete(client, token, password=PASSWORD).status_code == 200

    directory = tmp_path / "restarted"
    restarted = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(directory, opener(), backup),
        accounts=WorkspaceAccountStore(directory, backup),
    )
    fresh = client_for(restarted)
    assert fresh.post("/workspace/claim", json={"token": token}).status_code == 404
    signed_in = fresh.post("/workspace/sign-in", json={"email": EMAIL, "password": PASSWORD})
    assert code_of(signed_in) == "invalid_credentials"


def test_it_waits_for_a_request_in_progress_so_its_backup_cannot_come_back(tmp_path: Path):
    app, registry, _, backup = make_auth_host(tmp_path)
    client = client_for(app)
    token = new_workspace(client)
    lease = registry.acquire(token)
    assert lease is not None

    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(delete, client, token)
        wait_until(lambda: workspace_key(token) in registry._freezing)
        assert not pending.done()
        registry.save(lease)
        registry.release(lease)
        assert pending.result(10).status_code == 200

    assert workspace_key(token) not in backup.saved
    assert not local_copy(tmp_path, token).exists()
