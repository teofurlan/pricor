"""End-to-end tests for email/password accounts, sign-out, password reset, and Google linking (#51)."""

import asyncio
import logging
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pricor.workspaces.adapters.password_reset_mailer import LogPasswordResetMailer, SmtpPasswordResetMailer
from pricor.entrypoints.rate_limit import RateLimitMiddleware
from pricor.entrypoints.wiring import (
    app_for_env,
    password_reset_mailer_from_env,
    public_url_from_env,
    workspace_app_from_env,
)
from pricor.entrypoints.workspace_accounts import WorkspaceAccountStore
from pricor.entrypoints.workspaces import (
    COOKIE_NAME,
    WorkspaceRegistry,
    _dispatch_within,
    create_workspace_app,
    workspace_key,
)
from pricor.workspaces.ports.google_auth import GoogleIdentity, InvalidGoogleTokenError
from pricor.workspaces.ports.password_reset_mailer import PasswordResetDeliveryError

from .test_api import upload
from .test_workspaces import (
    TOKEN,
    RecordingBackup,
    client_for,
    new_workspace,
    opener,
    public_dependencies,
)

RESET_LINK_RE = re.compile(r"https?://[^\s]+/ingresar#reset=([A-Za-z0-9_-]+)")


class MutableClock:
    def __init__(self) -> None:
        self.now = datetime(2026, 12, 3, 15, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


class FakeGoogleVerifier:
    def __init__(self, tokens: dict[str, tuple[str, str]]) -> None:
        self.tokens = tokens

    def verify(self, credential: str) -> GoogleIdentity:
        if credential not in self.tokens:
            raise InvalidGoogleTokenError("invalid token")
        sub, email = self.tokens[credential]
        return GoogleIdentity(sub=sub, email=email)


def wait_until(condition, timeout: float = 5.0) -> None:
    """Poll `condition` until it holds, failing after `timeout` seconds."""
    deadline = time.monotonic() + timeout
    while not condition():
        if time.monotonic() > deadline:
            pytest.fail(f"condition not met within {timeout} s")
        time.sleep(0.01)


class RecordingMailer:
    def __init__(self, *, fail: bool = False) -> None:
        self.sent: list[tuple[str, str]] = []
        self.fail = fail
        self.attempts = 0

    def send_password_reset(self, email: str, reset_url: str) -> None:
        try:
            if self.fail:
                raise PasswordResetDeliveryError("smtp down")
            self.sent.append((email, reset_url))
        finally:
            self.attempts += 1


def post_reset(client, email: str, *, until, headers: dict[str, str] | None = None):
    """Request a password reset and wait until `until()` holds, keeping the event loop alive.

    A reset request answers after `password_reset_window` even when its dispatch is still running
    in the threadpool (`_dispatch_within`). Outside `with client`, TestClient closes its event loop
    after every request, which cancels a dispatch that has not started yet, so on a slow runner the
    mail never left and the tests failed intermittently (#125).
    """
    with client:
        response = client.post("/workspace/password-reset", json={"email": email}, headers=headers)
        wait_until(until)
    return response


def request_reset(client, mailer: RecordingMailer, email: str, **kwargs):
    """Request a reset for an existing account and wait until the mailer has been called."""
    before = mailer.attempts
    return post_reset(client, email, until=lambda: mailer.attempts > before, **kwargs)


def make_auth_host(
    tmp_path: Path,
    *,
    google_tokens: dict[str, tuple[str, str]] | None = None,
    mailer=None,
    public_url: str | None = None,
    clock: MutableClock | None = None,
    password_reset_window: float = 0.05,
):
    backup = RecordingBackup()
    ws_dir = tmp_path / "workspaces"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    verifier = FakeGoogleVerifier(google_tokens) if google_tokens is not None else None
    app = create_workspace_app(
        public_dependencies(),
        registry,
        accounts=accounts,
        google_verifier=verifier,
        mailer=mailer if mailer is not None else LogPasswordResetMailer(),
        public_url=public_url,
        password_reset_window=password_reset_window,
    )
    return app, registry, accounts, backup


def test_sign_up_sign_in_and_sign_out_end_to_end(tmp_path: Path):
    app, _, _, _ = make_auth_host(tmp_path)
    phone = client_for(app)

    # Start anonymously, upload a list, then sign up: workspace and data stay attached
    ws_token = new_workspace(phone)
    imp = upload(phone)
    assert imp.status_code == 201
    import_id = imp.json()["id"]

    res = phone.post(
        "/workspace/sign-up",
        json={"email": "Ada@Example.com", "password": "mi-clave-super-segura"},
    )
    assert res.status_code == 201
    assert res.headers["cache-control"] == "no-store"
    assert res.json() == {
        "status": "linked",
        "link": f"http://testserver/app#w={ws_token}",
        "account": {"email": "ada@example.com"},
    }
    assert phone.cookies.get(COOKIE_NAME) == ws_token
    assert "HttpOnly" in res.headers["set-cookie"]

    # Current workspace reports the linked email
    assert phone.get("/workspace/current").json()["account"] == {
        "email": "ada@example.com",
        "sign_in_methods": ["password"],
    }

    # Sign out clears the cookie and requires JSON
    assert phone.post("/workspace/sign-out", data={}).status_code == 415
    out = phone.post("/workspace/sign-out", json={})
    assert out.status_code == 200
    assert out.headers["cache-control"] == "no-store"
    assert out.json() == {"status": "signed_out"}
    assert phone.get("/workspace/current").status_code == 404
    assert phone.get(f"/imports/{import_id}").status_code == 401

    # Signing back in from a fresh client switches to the saved workspace
    laptop = client_for(app)
    back = laptop.post(
        "/workspace/sign-in",
        json={"email": "ADA@example.com", "password": "mi-clave-super-segura"},
    )
    assert back.status_code == 200
    assert back.headers["cache-control"] == "no-store"
    assert back.json() == {
        "status": "switched",
        "link": f"http://testserver/app#w={ws_token}",
        "account": {"email": "ada@example.com"},
    }
    assert laptop.cookies.get(COOKIE_NAME) == ws_token
    assert laptop.get(f"/imports/{import_id}").status_code == 200


def test_duplicate_sign_up_and_second_account_do_not_hijack_or_leak_workspaces(tmp_path: Path):
    app, _, _, _ = make_auth_host(tmp_path)
    alice = client_for(app)
    r1 = alice.post("/workspace/sign-up", json={"email": "alice@example.com", "password": "password-one"})
    assert r1.status_code == 201
    alice_token = TOKEN.search(r1.json()["link"]).group(1)

    # Duplicate email from a new browser fails 409 without creating a new sqlite workspace
    before_files = set((tmp_path / "workspaces").glob("*.sqlite"))
    dup = client_for(app).post(
        "/workspace/sign-up", json={"email": "ALICE@example.com", "password": "password-two"}
    )
    assert dup.status_code == 409
    assert dup.json()["error"]["code"] == "email_in_use"
    assert set((tmp_path / "workspaces").glob("*.sqlite")) == before_files

    # Signing up a second user while holding Alice's cookie creates a separate workspace for Bob
    r2 = alice.post("/workspace/sign-up", json={"email": "bob@example.com", "password": "password-bob"})
    assert r2.status_code == 201
    bob_token = TOKEN.search(r2.json()["link"]).group(1)
    assert bob_token != alice_token

    # Alice still owns her original workspace
    alice_again = client_for(app).post(
        "/workspace/sign-in", json={"email": "alice@example.com", "password": "password-one"}
    )
    assert alice_again.status_code == 200
    assert TOKEN.search(alice_again.json()["link"]).group(1) == alice_token


def test_wrong_password_and_unknown_email_return_identical_generic_error_and_never_log_passwords(
    tmp_path: Path, caplog
):
    app, _, _, _ = make_auth_host(tmp_path)
    client = client_for(app)
    secret_pw = "SUPER-SECRET-PASSWORD-999"
    wrong_pw = "WRONG-SECRET-PASSWORD-888"

    with caplog.at_level(logging.DEBUG):
        assert (
            client.post(
                "/workspace/sign-up", json={"email": "ada@example.com", "password": secret_pw}
            ).status_code
            == 201
        )
        wrong = client_for(app).post(
            "/workspace/sign-in", json={"email": "ada@example.com", "password": wrong_pw}
        )
        short_wrong = client_for(app).post(
            "/workspace/sign-in", json={"email": "ada@example.com", "password": "abc"}
        )
        unknown = client_for(app).post(
            "/workspace/sign-in", json={"email": "nobody@example.com", "password": wrong_pw}
        )

    assert wrong.status_code == unknown.status_code == short_wrong.status_code == 401
    assert wrong.json() == unknown.json() == short_wrong.json()
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert wrong.headers["cache-control"] == "no-store"
    assert "set-cookie" not in wrong.headers
    assert "set-cookie" not in unknown.headers

    all_logs = "\n".join(rec.getMessage() for rec in caplog.records)
    assert secret_pw not in all_logs
    assert wrong_pw not in all_logs


def test_password_sign_in_conflict_resolution_and_cross_account_protection(tmp_path: Path):
    app, _, _, _ = make_auth_host(tmp_path)
    phone = client_for(app)
    r_phone = phone.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "clave-valida"})
    phone_token = TOKEN.search(r_phone.json()["link"]).group(1)
    phone_import = upload(phone).json()["id"]

    # Non-empty anonymous browser gets conflict on auto
    laptop = client_for(app)
    laptop_token = new_workspace(laptop)
    laptop_import = upload(laptop).json()["id"]

    conflict = laptop.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "clave-valida"})
    assert conflict.status_code == 200
    assert conflict.json() == {
        "status": "conflict",
        "link": f"http://testserver/app#w={laptop_token}",
        "account": {"email": "ada@example.com"},
    }
    assert laptop.cookies.get(COOKIE_NAME) == laptop_token

    # use_account switches to Ada's saved workspace
    use_acct = laptop.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "clave-valida", "resolution": "use_account"},
    )
    assert use_acct.status_code == 200
    assert use_acct.json()["status"] == "switched"
    assert laptop.cookies.get(COOKIE_NAME) == phone_token
    assert laptop.get(f"/imports/{phone_import}").status_code == 200

    # link_current on a non-empty anonymous browser moves Ada's account to that browser's workspace
    desktop = client_for(app)
    desktop_token = new_workspace(desktop)
    desktop_import = upload(desktop).json()["id"]
    relinked = desktop.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "clave-valida", "resolution": "link_current"},
    )
    assert relinked.status_code == 200
    assert relinked.json()["status"] == "linked"
    assert desktop.cookies.get(COOKIE_NAME) == desktop_token
    assert desktop.get(f"/imports/{desktop_import}").status_code == 200

    # Trying link_current while holding Bob's owned workspace is refused with 409
    bob = client_for(app)
    assert bob.post("/workspace/sign-up", json={"email": "bob@example.com", "password": "clave-de-bob"}).status_code == 201
    steal = bob.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "clave-valida", "resolution": "link_current"},
    )
    assert steal.status_code == 409
    assert steal.json()["error"]["code"] == "workspace_already_linked"
    assert laptop_import != desktop_import


def test_password_reset_logs_link_without_smtp_and_is_single_use_and_expiring(
    tmp_path: Path, caplog
):
    clock = MutableClock()
    app, _, _, _ = make_auth_host(tmp_path, clock=clock)
    client = client_for(app)
    assert (
        client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code
        == 201
    )

    # Unknown email returns the same 200 status and logs no link
    with caplog.at_level(logging.INFO, logger="pricor.workspaces.adapters.password_reset_mailer"):
        unknown = client.post("/workspace/password-reset", json={"email": "nobody@example.com"})
    assert unknown.status_code == 200
    assert unknown.json() == {"status": "sent"}
    assert not caplog.records

    # Known email logs the reset link and returns 200
    with caplog.at_level(logging.INFO, logger="pricor.workspaces.adapters.password_reset_mailer"):
        requested = post_reset(client, "ada@example.com", until=lambda: caplog.records)
    assert requested.status_code == 200
    assert requested.json() == {"status": "sent"}
    assert len(caplog.records) == 1
    match = RESET_LINK_RE.search(caplog.records[0].getMessage())
    assert match is not None
    reset_token = match.group(1)

    # Confirming with the token changes the password
    confirmed = client.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_token, "password": "new-password-123"},
    )
    assert confirmed.status_code == 200
    assert confirmed.json() == {"status": "reset"}

    # Token cannot be reused
    reused = client.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_token, "password": "another-password"},
    )
    assert reused.status_code == 400
    assert reused.json()["error"]["code"] == "invalid_reset_token"

    # Old password fails, new password succeeds
    assert (
        client_for(app)
        .post("/workspace/sign-in", json={"email": "ada@example.com", "password": "old-password"})
        .status_code
        == 401
    )
    assert (
        client_for(app)
        .post("/workspace/sign-in", json={"email": "ada@example.com", "password": "new-password-123"})
        .status_code
        == 200
    )

    # Expired token is rejected
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="pricor.workspaces.adapters.password_reset_mailer"):
        assert post_reset(client, "ada@example.com", until=lambda: caplog.records).status_code == 200
    expiring_token = RESET_LINK_RE.search(caplog.records[0].getMessage()).group(1)
    clock.advance(hours=2)
    expired = client.post(
        "/workspace/password-reset/confirm",
        json={"token": expiring_token, "password": "too-late-password"},
    )
    assert expired.status_code == 400
    assert expired.json()["error"]["code"] == "invalid_reset_token"


def test_password_reset_uses_public_url_over_host_header_and_hides_smtp_failure(
    tmp_path: Path, caplog
):
    mailer = RecordingMailer()
    app, _, _, _ = make_auth_host(tmp_path, mailer=mailer, public_url="https://pricor.app")
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "clave-segura"}).status_code == 201

    res = request_reset(
        client,
        mailer,
        "ada@example.com",
        headers={
            "Host": "evil.attacker.test",
            "X-Forwarded-Proto": "https://evil.attacker.test/steal?x=, https",
        },
    )
    assert res.status_code == 200
    assert res.json() == {"status": "sent"}
    assert len(mailer.sent) == 1
    assert mailer.sent[0][1].startswith("https://pricor.app/ingresar#reset=")

    # Without PRICOR_PUBLIC_URL, poisoned X-Forwarded-Proto is rejected and cannot inject an origin
    local_mailer = RecordingMailer()
    local_app, _, _, _ = make_auth_host(tmp_path / "local", mailer=local_mailer)
    local_client = client_for(local_app)
    assert local_client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "clave-segura"}).status_code == 201
    assert (
        request_reset(
            local_client,
            local_mailer,
            "ada@example.com",
            headers={"X-Forwarded-Proto": "https://evil.com/steal?x=, https"},
        ).status_code
        == 200
    )
    assert len(local_mailer.sent) == 1
    assert local_mailer.sent[0][1].startswith("https://testserver/ingresar#reset=")

    # SMTP failure returns the same 200 status (no account-enumeration oracle) and logs a warning
    mailer.fail = True
    with caplog.at_level(logging.WARNING, logger="pricor.entrypoints.workspaces"):
        failed = post_reset(
            client,
            "ada@example.com",
            until=lambda: any("delivery failed" in rec.getMessage().lower() for rec in caplog.records),
        )
    assert failed.status_code == 200
    assert failed.json() == {"status": "sent"}


def test_same_email_google_sign_in_requires_password_once_and_blocks_pre_hijacking(tmp_path: Path):
    app, _, _, _ = make_auth_host(
        tmp_path,
        google_tokens={"cred-ada": ("sub-ada", "ada@example.com")},
    )
    owner = client_for(app)
    r_up = owner.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "owner-password"})
    assert r_up.status_code == 201
    owner_token = TOKEN.search(r_up.json()["link"]).group(1)
    owner_import = upload(owner).json()["id"]

    # Same-email Google sign-in WITHOUT password cannot reach the password workspace
    google_visitor = client_for(app)
    probe = google_visitor.post("/workspace/google", json={"credential": "cred-ada"})
    assert probe.status_code == 200
    assert probe.headers["cache-control"] == "no-store"
    assert probe.json() == {"status": "password_required", "account": {"email": "ada@example.com"}}
    assert COOKIE_NAME not in google_visitor.cookies
    assert google_visitor.get(f"/imports/{owner_import}").status_code == 401

    # Wrong password still cannot link or reach the password workspace
    wrong = google_visitor.post(
        "/workspace/google", json={"credential": "cred-ada", "password": "wrong-password"}
    )
    assert wrong.status_code == 401
    assert wrong.json()["error"]["code"] == "invalid_credentials"
    assert COOKIE_NAME not in google_visitor.cookies
    assert google_visitor.get(f"/imports/{owner_import}").status_code == 401

    # Non-empty browser with correct password still respects conflict resolution before linking
    local_ws = client_for(app)
    local_token = new_workspace(local_ws)
    upload(local_ws)
    conflict = local_ws.post(
        "/workspace/google", json={"credential": "cred-ada", "password": "owner-password"}
    )
    assert conflict.status_code == 200
    assert conflict.json()["status"] == "conflict"
    assert local_ws.cookies.get(COOKIE_NAME) == local_token

    # Entering the right password once (with use_account) links Google and opens owner's workspace
    linked = local_ws.post(
        "/workspace/google",
        json={"credential": "cred-ada", "password": "owner-password", "resolution": "use_account"},
    )
    assert linked.status_code == 200
    assert linked.json() == {
        "status": "switched",
        "link": f"http://testserver/app#w={owner_token}",
        "account": {"email": "ada@example.com"},
    }
    assert local_ws.cookies.get(COOKIE_NAME) == owner_token
    assert local_ws.get(f"/imports/{owner_import}").status_code == 200

    # Future Google sign-ins succeed without asking for the password again
    later = client_for(app)
    again = later.post("/workspace/google", json={"credential": "cred-ada"})
    assert again.status_code == 200
    assert again.json()["status"] == "switched"
    assert later.cookies.get(COOKIE_NAME) == owner_token


def test_google_first_blocks_unlinked_password_signup_with_same_email(tmp_path: Path):
    app, _, _, _ = make_auth_host(
        tmp_path,
        google_tokens={"cred-ada": ("sub-ada", "ada@example.com")},
    )
    google_owner = client_for(app)
    assert google_owner.post("/workspace/google", json={"credential": "cred-ada"}).status_code == 200
    owner_import = upload(google_owner).json()["id"]

    attacker = client_for(app)
    res = attacker.post(
        "/workspace/sign-up", json={"email": "ada@example.com", "password": "attacker-password"}
    )
    assert res.status_code == 409
    assert res.json()["error"]["code"] == "email_in_use"
    assert COOKIE_NAME not in attacker.cookies
    assert attacker.get(f"/imports/{owner_import}").status_code == 401


def test_wiring_enables_password_auth_without_google_and_rate_limits_auth(tmp_path: Path):
    assert isinstance(password_reset_mailer_from_env({}), LogPasswordResetMailer)
    assert isinstance(
        password_reset_mailer_from_env(
            {"PRICOR_SMTP_HOST": "smtp.example.com", "PRICOR_SMTP_FROM": "no-reply@pricor.app"}
        ),
        SmtpPasswordResetMailer,
    )
    with pytest.raises(ValueError):
        password_reset_mailer_from_env({"PRICOR_SMTP_HOST": "smtp.example.com"})
    assert public_url_from_env({"PRICOR_PUBLIC_URL": "https://pricor.app/"}) == "https://pricor.app"
    assert public_url_from_env({"PRICOR_PUBLIC_URL": "http://localhost:8000/"}) == "http://localhost:8000"
    assert public_url_from_env({"PRICOR_PUBLIC_URL": "https://[::1]:8443/"}) == "https://[::1]:8443"
    for bad_url in (
        "ftp://pricor.app",
        "https://",
        "https://user:pass@pricor.app",
        "https://pricor.app/path",
        "https://pricor.app?x=1",
        "https://pricor.app#frag",
        "https://pricor.app:99999",
        "https://%zz.example.com",
        "https://bad_host.example.com",
    ):
        with pytest.raises(ValueError):
            public_url_from_env({"PRICOR_PUBLIC_URL": bad_url})

    with pytest.raises(ValueError):
        password_reset_mailer_from_env(
            {
                "PRICOR_SMTP_HOST": "smtp.example.com",
                "PRICOR_SMTP_FROM": "no-reply@pricor.app",
                "PRICOR_SMTP_TIMEOUT": "nan",
            }
        )

    # Email/password auth works even without PRICOR_GOOGLE_CLIENT_ID
    app = workspace_app_from_env({"PRICOR_MODEL_PROVIDER": "ollama"}, tmp_path / "ws1")
    c = client_for(app)
    assert c.post("/workspace/sign-up", json={"email": "a@b.com", "password": "password-123"}).status_code == 201

    # app_for_env applies RateLimitMiddleware heavy bucket to auth endpoints (deterministic clock)
    limited = app_for_env(
        {
            "PRICOR_MODEL_PROVIDER": "ollama",
            "PRICOR_WORKSPACES_DIR": str(tmp_path / "ws2"),
            "PRICOR_RATE_LIMIT_RPM": "10",
            "PRICOR_RATE_LIMIT_HEAVY_RPM": "2",
        }
    )
    assert isinstance(limited, RateLimitMiddleware)
    limited._clock = lambda: 1000.0
    lc = client_for(limited)
    headers = {"x-forwarded-for": "203.0.113.55"}
    assert lc.post("/workspace/sign-in", json={"email": "x@y.com", "password": "nope"}, headers=headers).status_code == 401
    assert lc.post("/workspace/sign-in", json={"email": "x@y.com", "password": "nope"}, headers=headers).status_code == 401
    third = lc.post("/workspace/sign-in", json={"email": "x@y.com", "password": "nope"}, headers=headers)
    assert third.status_code == 429
    assert third.json()["error"]["code"] == "rate_limited"

    # SMTP mode requires HTTPS PRICOR_PUBLIC_URL so emailed reset links never trust Host or HTTP
    with pytest.raises(ValueError, match="PRICOR_PUBLIC_URL"):
        workspace_app_from_env(
            {
                "PRICOR_MODEL_PROVIDER": "ollama",
                "PRICOR_SMTP_HOST": "smtp.example.com",
                "PRICOR_SMTP_FROM": "no-reply@pricor.app",
            },
            tmp_path / "ws3",
        )
    with pytest.raises(ValueError, match="https://"):
        workspace_app_from_env(
            {
                "PRICOR_MODEL_PROVIDER": "ollama",
                "PRICOR_SMTP_HOST": "smtp.example.com",
                "PRICOR_SMTP_FROM": "no-reply@pricor.app",
                "PRICOR_PUBLIC_URL": "http://pricor.app",
            },
            tmp_path / "ws4",
        )


def test_password_reset_rotates_and_revokes_pre_hijacked_workspace_across_restarts(tmp_path: Path):
    backup = RecordingBackup()
    mailer = RecordingMailer()

    def build(folder: Path):
        registry = WorkspaceRegistry(folder, opener(), backup)
        accounts = WorkspaceAccountStore(folder, backup)
        app = create_workspace_app(
            public_dependencies(),
            registry,
            accounts=accounts,
            mailer=mailer,
            public_url="https://pricor.app",
        )
        return app, registry, accounts

    app1, _, _ = build(tmp_path / "boot1")
    attacker = client_for(app1)
    r_up = attacker.post(
        "/workspace/sign-up", json={"email": "victim@example.com", "password": "attacker-password"}
    )
    assert r_up.status_code == 201
    hijacked_token = TOKEN.search(r_up.json()["link"]).group(1)
    existing_import = upload(attacker).json()["id"]

    # Victim resets the password via email
    assert request_reset(client_for(app1), mailer, "victim@example.com").status_code == 200
    reset_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)
    assert (
        client_for(app1)
        .post(
            "/workspace/password-reset/confirm",
            json={"token": reset_token, "password": "victim-new-password"},
        )
        .status_code
        == 200
    )

    # Attacker's pre-hijacked cookie and personal link are permanently revoked immediately
    assert attacker.get(f"/imports/{existing_import}").status_code == 401
    assert attacker.get("/workspace/current").status_code == 404
    assert client_for(app1).post("/workspace/claim", json={"token": hijacked_token}).status_code == 404

    # Victim signs in with the new password, gets a fresh workspace token, and keeps prior data
    victim = client_for(app1)
    signed = victim.post(
        "/workspace/sign-in", json={"email": "victim@example.com", "password": "victim-new-password"}
    )
    assert signed.status_code == 200
    rotated_token = TOKEN.search(signed.json()["link"]).group(1)
    assert rotated_token != hijacked_token
    assert victim.get(f"/imports/{existing_import}").status_code == 200
    victim_private_import = upload(victim).json()["id"]
    assert attacker.get(f"/imports/{victim_private_import}").status_code == 401

    # Even after a full server restart on an empty disk, attacker's old token stays revoked
    app2, _, _ = build(tmp_path / "boot2")
    attacker_after_restart = client_for(app2)
    assert attacker_after_restart.post("/workspace/claim", json={"token": hijacked_token}).status_code == 404
    attacker_after_restart.cookies.set(COOKIE_NAME, hijacked_token)
    assert attacker_after_restart.get(f"/imports/{existing_import}").status_code == 401


def test_concurrent_sign_ups_sharing_anonymous_cookie_never_share_a_workspace(tmp_path: Path):
    app, _, accounts, _ = make_auth_host(tmp_path)
    seed = client_for(app)
    anon_token = new_workspace(seed)

    def register(email: str):
        c = client_for(app)
        c.cookies.set(COOKIE_NAME, anon_token)
        return c.post("/workspace/sign-up", json={"email": email, "password": "password-123"})

    with ThreadPoolExecutor(max_workers=2) as pool:
        r_alice, r_bob = list(pool.map(register, ["alice@example.com", "bob@example.com"]))

    assert r_alice.status_code == 201
    assert r_bob.status_code == 201
    tok_alice = TOKEN.search(r_alice.json()["link"]).group(1)
    tok_bob = TOKEN.search(r_bob.json()["link"]).group(1)
    assert tok_alice != tok_bob
    assert accounts.get_password_by_email("alice@example.com").token == tok_alice
    assert accounts.get_password_by_email("bob@example.com").token == tok_bob


def test_google_link_current_moves_co_linked_password_account_too(tmp_path: Path):
    app, _, accounts, _ = make_auth_host(
        tmp_path,
        google_tokens={"cred-ada": ("sub-ada", "ada@example.com")},
    )
    first = client_for(app)
    assert first.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "owner-password"}).status_code == 201
    assert (
        first.post(
            "/workspace/google", json={"credential": "cred-ada", "password": "owner-password"}
        ).status_code
        == 200
    )

    second = client_for(app)
    second_token = new_workspace(second)
    upload(second)
    moved = second.post(
        "/workspace/google", json={"credential": "cred-ada", "resolution": "link_current"}
    )
    assert moved.status_code == 200
    assert moved.json()["status"] == "linked"
    assert accounts.get_by_sub("sub-ada").token == second_token
    assert accounts.get_password_by_email("ada@example.com").token == second_token


def test_failed_resend_keeps_earlier_reset_link_valid_and_backup_failure_preserves_token(
    tmp_path: Path,
):
    clock = MutableClock()
    backup = RecordingBackup()
    mailer = RecordingMailer()
    ws_dir = tmp_path / "ws"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    app = create_workspace_app(
        public_dependencies(),
        registry,
        accounts=accounts,
        mailer=mailer,
        public_url="https://pricor.app",
    )
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    imp = upload(client).json()["id"]

    # First reset email succeeds; second resend fails on SMTP -> first link MUST still work
    assert request_reset(client, mailer, "ada@example.com").status_code == 200
    first_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)
    mailer.fail = True
    assert request_reset(client, mailer, "ada@example.com").status_code == 200

    # If remote backup is down during confirm, return 503 WITHOUT consuming the token or losing data
    backup.fail = True
    failed_confirm = client.post(
        "/workspace/password-reset/confirm",
        json={"token": first_token, "password": "new-password-123"},
    )
    assert failed_confirm.status_code == 503
    assert failed_confirm.json()["error"]["code"] == "reset_unavailable"
    assert client.get(f"/imports/{imp}").status_code == 200

    # Once backup recovers, the exact same first_token succeeds and preserves the import
    backup.fail = False
    ok_confirm = client.post(
        "/workspace/password-reset/confirm",
        json={"token": first_token, "password": "new-password-123"},
    )
    assert ok_confirm.status_code == 200
    fresh = client_for(app)
    assert (
        fresh.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "new-password-123"}).status_code
        == 200
    )
    assert fresh.get(f"/imports/{imp}").status_code == 200


def test_reset_confirm_fails_503_when_restore_fails_instead_of_creating_empty_workspace(tmp_path: Path):
    class FlakyRestoreBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self.fail_restore = False

        def restore(self, key: str, target: Path) -> bool:
            if self.fail_restore and key != "_accounts":
                raise OSError("GCS temporarily unavailable")
            return super().restore(key, target)

    clock = MutableClock()
    backup = FlakyRestoreBackup()
    mailer = RecordingMailer()
    app1 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "boot1", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "boot1", backup, clock=clock),
        mailer=mailer,
        public_url="https://pricor.app",
    )
    c1 = client_for(app1)
    assert c1.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    imp = upload(c1).json()["id"]
    assert request_reset(c1, mailer, "ada@example.com").status_code == 200
    reset_tok = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    # Fresh disk where workspace restore throws: must return 503 and NOT replace with an empty workspace
    app2 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "boot2", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "boot2", backup, clock=clock),
        mailer=mailer,
        public_url="https://pricor.app",
    )
    backup.fail_restore = True
    c2 = client_for(app2)
    fail_res = c2.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_tok, "password": "new-password-123"},
    )
    assert fail_res.status_code == 503
    assert fail_res.json()["error"]["code"] == "reset_unavailable"

    # Once restore recovers, retrying the SAME reset token rotates and keeps the real import intact
    backup.fail_restore = False
    ok_res = c2.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_tok, "password": "new-password-123"},
    )
    assert ok_res.status_code == 200
    assert c2.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "new-password-123"}).status_code == 200
    assert c2.get(f"/imports/{imp}").status_code == 200


def test_concurrent_reset_confirm_returns_200_and_400_never_503(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import threading

    clock = MutableClock()
    backup = RecordingBackup()
    mailer = RecordingMailer()
    ws_dir = tmp_path / "ws"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    app = create_workspace_app(
        public_dependencies(),
        registry,
        accounts=accounts,
        mailer=mailer,
        public_url="https://pricor.app",
    )
    owner = client_for(app)
    assert owner.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    assert request_reset(owner, mailer, "ada@example.com").status_code == 200
    reset_tok = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    # Synchronize both concurrent confirmations right after `peek_password_reset_token`
    barrier = threading.Barrier(2, timeout=5.0)
    real_peek = accounts.peek_password_reset_token
    peek_calls = 0
    peek_lock = threading.Lock()

    def synced_peek(raw_token: str):
        nonlocal peek_calls
        result = real_peek(raw_token)
        with peek_lock:
            peek_calls += 1
            wait_here = peek_calls <= 2
        if wait_here:
            barrier.wait()
        return result

    monkeypatch.setattr(accounts, "peek_password_reset_token", synced_peek)

    def submit(pwd: str):
        c = client_for(app)
        return c.post("/workspace/password-reset/confirm", json={"token": reset_tok, "password": pwd})

    with ThreadPoolExecutor(max_workers=2) as pool:
        r1, r2 = [f.result() for f in (pool.submit(submit, "new-password-aaa"), pool.submit(submit, "new-password-bbb"))]

    assert {r1.status_code, r2.status_code} == {200, 400}
    failed = r1 if r1.status_code == 400 else r2
    assert failed.json()["error"]["code"] == "invalid_reset_token"


@pytest.mark.parametrize("delete_fails", [False, True])
def test_password_reset_deletes_the_backup_of_the_old_workspace(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, delete_fails: bool
):
    class DeletableBackup(RecordingBackup):
        def delete(self, key: str) -> None:
            if delete_fails:
                raise OSError(f"could not delete {key}")
            super().delete(key)

    backup = DeletableBackup()
    mailer = RecordingMailer()
    ws_dir = tmp_path / "ws"
    app = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(ws_dir, opener(), backup),
        accounts=WorkspaceAccountStore(ws_dir, backup, clock=MutableClock()),
        mailer=mailer,
        public_url="https://pricor.app",
    )
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    import_id = upload(client).json()["id"]
    old_key = workspace_key(client.cookies[COOKIE_NAME])
    assert old_key in backup.saved
    assert request_reset(client, mailer, "ada@example.com").status_code == 200
    reset_token = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    with caplog.at_level(logging.WARNING):
        confirmed = client.post(
            "/workspace/password-reset/confirm",
            json={"token": reset_token, "password": "new-password-123"},
        )

    # The new password already works, so a copy that cannot be deleted only leaves a warning.
    assert confirmed.status_code == 200
    assert (old_key in backup.saved) is delete_fails
    assert ("failed to delete" in caplog.text) is delete_fails
    assert old_key not in caplog.text
    signed_in = client_for(app)
    assert (
        signed_in.post(
            "/workspace/sign-in", json={"email": "ada@example.com", "password": "new-password-123"}
        ).status_code
        == 200
    )
    assert workspace_key(signed_in.cookies[COOKIE_NAME]) in backup.saved
    assert signed_in.get(f"/imports/{import_id}").status_code == 200


def test_discarded_clone_backup_is_deleted_unless_accounts_already_referenced_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import sqlite3
    import pricor.entrypoints.workspace_accounts as wa

    class FailAccountsSaveBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self.fail_accounts = False

        def save(self, key: str, source: Path) -> None:
            if self.fail_accounts and key == "_accounts":
                raise OSError("accounts upload failed")
            super().save(key, source)

    clock = MutableClock()
    backup = FailAccountsSaveBackup()
    mailer = RecordingMailer()
    ws_dir = tmp_path / "ws"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    app = create_workspace_app(
        public_dependencies(),
        registry,
        accounts=accounts,
        mailer=mailer,
        public_url="https://pricor.app",
    )
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    upload(client)
    assert request_reset(client, mailer, "ada@example.com").status_code == 200
    reset_tok = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    saved_before = set(backup.saved.keys())
    # Case 1: clone backup succeeds, then `_accounts` backup fails -> remote clone MUST be deleted
    backup.fail_accounts = True
    res = client.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_tok, "password": "new-password-123"},
    )
    assert res.status_code == 503
    assert set(backup.saved.keys()) == saved_before
    assert len(backup.deleted) == 1

    # Case 2: `_accounts` backup SUCCEEDS, then local SQLite install fails -> reset IS confirmed (200),
    # remote clone MUST stay, and the caller's revoked workspace cookie is cleared!
    backup.fail_accounts = False
    backup.deleted.clear()
    old_key = workspace_key(client.cookies[COOKIE_NAME])
    real_copy = wa._sqlite_copy

    def fail_local_install(src: Path, dst: Path) -> None:
        if dst == accounts._path:
            raise sqlite3.OperationalError("local disk write failed")
        real_copy(src, dst)

    monkeypatch.setattr(wa, "_sqlite_copy", fail_local_install)
    res2 = client.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_tok, "password": "new-password-123"},
    )
    assert res2.status_code == 200
    assert res2.json() == {"status": "reset"}
    assert backup.deleted == [old_key]
    assert not client.cookies.get(COOKIE_NAME)
    # Reconciling after local disk recovers keeps the published new workspace accessible
    monkeypatch.setattr(wa, "_sqlite_copy", real_copy)
    fresh = client_for(app)
    assert (
        fresh.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "new-password-123"}).status_code
        == 200
    )

    # Case 3: if removing `_pending_path` raises OSError after install, remote clone still stays intact
    assert request_reset(fresh, mailer, "ada@example.com").status_code == 200
    reset_tok2 = RESET_LINK_RE.search(mailer.sent[-1][1]).group(1)
    backup.deleted.clear()
    old_key = workspace_key(fresh.cookies[COOKIE_NAME])
    real_unlink = Path.unlink

    def fail_pending_unlink(self: Path, missing_ok: bool = False) -> None:
        if self == accounts._pending_path:
            raise OSError("pending file locked")
        real_unlink(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", fail_pending_unlink)
    res3 = fresh.post(
        "/workspace/password-reset/confirm",
        json={"token": reset_tok2, "password": "third-password-456"},
    )
    assert res3.status_code == 200
    assert backup.deleted == [old_key]
    # While unlink keeps failing on subsequent reconciliation, return 503 (never 500)
    still_locked = client_for(app).post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "third-password-456"},
    )
    assert still_locked.status_code == 503
    assert still_locked.json()["error"]["code"] == "workspace_unavailable"
    monkeypatch.setattr(Path, "unlink", real_unlink)
    fresh2 = client_for(app)
    assert (
        fresh2.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "third-password-456"}).status_code
        == 200
    )


def test_frozen_workspace_rejects_concurrent_requests_fast_with_503_workspace_busy(tmp_path: Path):
    import threading

    clock = MutableClock()
    backup = RecordingBackup()
    ws_dir = tmp_path / "ws"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    app = create_workspace_app(public_dependencies(), registry, accounts=accounts)
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    imp = upload(client).json()["id"]
    token = client.cookies.get(COOKIE_NAME)
    assert token is not None

    frozen = threading.Event()
    release = threading.Event()

    def hold_freeze() -> None:
        try:
            with registry.freeze_and_clone(token):
                frozen.set()
                release.wait()
                raise RuntimeError("abort test rotation")
        except RuntimeError:
            pass

    worker = threading.Thread(target=hold_freeze)
    worker.start()
    try:
        assert frozen.wait(timeout=5.0)
        with ThreadPoolExecutor(max_workers=1) as pool:
            try:
                busy_data = pool.submit(client.get, f"/imports/{imp}").result(timeout=5.0)
                busy_cur = pool.submit(client.get, "/workspace/current").result(timeout=5.0)
            finally:
                release.set()
        assert busy_data.status_code == 503
        assert busy_data.json()["error"]["code"] == "workspace_busy"
        assert busy_data.headers.get("retry-after") == "1"
        assert busy_cur.status_code == 503
        assert busy_cur.json()["error"]["code"] == "workspace_busy"
    finally:
        release.set()
        worker.join(timeout=5.0)


def test_signin_returns_503_on_workspace_restore_outage_instead_of_overwriting_link(tmp_path: Path):
    class OutageWorkspaceBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self.fail_workspace_restore = False

        def restore(self, key: str, target: Path) -> bool:
            if self.fail_workspace_restore and key != "_accounts":
                raise OSError("GCS read outage")
            return super().restore(key, target)

    clock = MutableClock()
    backup = OutageWorkspaceBackup()
    app1 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "b1", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "b1", backup, clock=clock),
    )
    c1 = client_for(app1)
    assert c1.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    imp = upload(c1).json()["id"]

    # Restart on fresh disk during a workspace-restore outage
    backup.fail_workspace_restore = True
    app2 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "b2", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "b2", backup, clock=clock),
    )
    c2 = client_for(app2)
    outage = c2.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "old-password"})
    assert outage.status_code == 503
    assert outage.json()["error"]["code"] == "workspace_unavailable"

    # Once GCS recovers, sign-in still points to the original workspace with Ada's import
    backup.fail_workspace_restore = False
    ok = c2.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "old-password"})
    assert ok.status_code == 200
    assert c2.get(f"/imports/{imp}").status_code == 200


def test_stale_password_signin_and_google_link_reject_401_after_concurrent_reset(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    clock = MutableClock()
    backup = RecordingBackup()
    mailer = RecordingMailer()
    ws_dir = tmp_path / "ws"
    registry = WorkspaceRegistry(ws_dir, opener(), backup)
    accounts = WorkspaceAccountStore(ws_dir, backup, clock=clock)
    app = create_workspace_app(
        public_dependencies(),
        registry,
        accounts=accounts,
        google_verifier=FakeGoogleVerifier({"cred-ada": ("sub-ada", "ada@example.com")}),
        mailer=mailer,
        public_url="https://pricor.app",
    )
    owner = client_for(app)
    assert owner.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    imp = upload(owner).json()["id"]
    assert request_reset(owner, mailer, "ada@example.com").status_code == 200
    reset_tok = RESET_LINK_RE.search(mailer.sent[0][1]).group(1)

    # Simulate a password sign-in that authenticated right before a concurrent reset rotated the password
    real_auth = accounts.authenticate_password
    triggered = {"done": False}

    def auth_then_reset(email: str, password: str):
        acct = real_auth(email, password)
        if acct is not None and not triggered["done"]:
            triggered["done"] = True
            r = client_for(app).post(
                "/workspace/password-reset/confirm",
                json={"token": reset_tok, "password": "brand-new-password"},
            )
            assert r.status_code == 200
        return acct

    monkeypatch.setattr(accounts, "authenticate_password", auth_then_reset)

    attacker = client_for(app)
    new_workspace(attacker)
    stale_signin = attacker.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "old-password"},
    )
    assert stale_signin.status_code == 401
    assert stale_signin.json()["error"]["code"] == "invalid_credentials"

    # Real owner signing in with the new password still has the original import untouched
    monkeypatch.setattr(accounts, "authenticate_password", real_auth)
    owner2 = client_for(app)
    assert owner2.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "brand-new-password"}).status_code == 200
    assert owner2.get(f"/imports/{imp}").status_code == 200

    # Also cover the `switched` branch: fresh browser verifies password + old workspace exists,
    # then a concurrent reset rotates it before the switch completes -> must return 401 and no cookie
    assert request_reset(owner2, mailer, "ada@example.com").status_code == 200
    reset_tok2 = RESET_LINK_RE.search(mailer.sent[-1][1]).group(1)
    real_exists_strict = registry.exists_strict
    switched_race = {"done": False}

    def exists_then_reset(token: str | None) -> bool:
        ok = real_exists_strict(token)
        if ok and not switched_race["done"]:
            switched_race["done"] = True
            r = client_for(app).post(
                "/workspace/password-reset/confirm",
                json={"token": reset_tok2, "password": "third-password-789"},
            )
            assert r.status_code == 200
        return ok

    monkeypatch.setattr(registry, "exists_strict", exists_then_reset)
    fresh_browser = client_for(app)
    stale_switch = fresh_browser.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "brand-new-password"},
    )
    assert stale_switch.status_code == 401
    assert stale_switch.json()["error"]["code"] == "invalid_credentials"
    assert not fresh_browser.cookies.get(COOKIE_NAME)


def test_link_current_returns_503_when_current_workspace_restore_fails(tmp_path: Path):
    from pricor.entrypoints.workspaces import workspace_key

    class SelectiveRestoreBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self.fail_key: str | None = None

        def restore(self, key: str, target: Path) -> bool:
            if self.fail_key is not None and key == self.fail_key:
                raise OSError("temporary restore outage")
            return super().restore(key, target)

    clock = MutableClock()
    backup = SelectiveRestoreBackup()
    app1 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "b1", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "b1", backup, clock=clock),
    )
    owner = client_for(app1)
    assert owner.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "old-password"}).status_code == 201
    account_imp = upload(owner).json()["id"]

    anon = client_for(app1)
    anon_token = new_workspace(anon)
    anon_imp = upload(anon).json()["id"]

    # Restart on fresh disk; fail restoring ONLY the anonymous current workspace during `link_current`
    backup.fail_key = workspace_key(anon_token)
    app2 = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "b2", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "b2", backup, clock=clock),
    )
    browser = client_for(app2)
    browser.cookies.set(COOKIE_NAME, anon_token)
    outage = browser.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "old-password", "resolution": "link_current"},
    )
    assert outage.status_code == 503
    assert outage.json()["error"]["code"] == "workspace_unavailable"

    # Meanwhile, `use_account` switches straight to Ada's workspace without restoring the broken cookie
    switch_browser = client_for(app2)
    switch_browser.cookies.set(COOKIE_NAME, anon_token)
    switched = switch_browser.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "old-password", "resolution": "use_account"},
    )
    assert switched.status_code == 200
    assert switched.json()["status"] == "switched"
    assert switch_browser.get(f"/imports/{account_imp}").status_code == 200

    # Original account workspace is preserved and `link_current` succeeds once restore recovers
    backup.fail_key = None
    verify = client_for(app2)
    assert verify.post("/workspace/sign-in", json={"email": "ada@example.com", "password": "old-password"}).status_code == 200
    assert verify.get(f"/imports/{account_imp}").status_code == 200

    ok_link = browser.post(
        "/workspace/sign-in",
        json={"email": "ada@example.com", "password": "old-password", "resolution": "link_current"},
    )
    assert ok_link.status_code == 200
    assert browser.get(f"/imports/{anon_imp}").status_code == 200


def test_concurrent_restores_for_same_key_never_overlap_even_after_initial_failure(tmp_path: Path):
    import threading

    class OverlapDetectingBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self._guard = threading.Lock()
            self.active_for_key = 0
            self.max_overlap = 0
            self.calls = 0
            self.first_entered = threading.Event()
            self.release_first = threading.Event()

        def restore(self, key: str, target: Path) -> bool:
            with self._guard:
                self.calls += 1
                call_num = self.calls
                self.active_for_key += 1
                self.max_overlap = max(self.max_overlap, self.active_for_key)
            try:
                if call_num == 1:
                    self.first_entered.set()
                    self.release_first.wait()
                    raise OSError("first restore failed")
                return super().restore(key, target)
            finally:
                with self._guard:
                    self.active_for_key -= 1

    backup = OverlapDetectingBackup()
    reg1 = WorkspaceRegistry(tmp_path / "r1", opener(), backup)
    token = reg1.create()

    reg2 = WorkspaceRegistry(tmp_path / "r2", opener(), backup)

    def acquire_once():
        lease = reg2.acquire(token)
        if lease is not None:
            reg2.release(lease)
            return True
        return False

    with ThreadPoolExecutor(max_workers=3) as pool:
        try:
            f1 = pool.submit(acquire_once)
            assert backup.first_entered.wait(timeout=5.0)
            f2 = pool.submit(acquire_once)
            f3 = pool.submit(acquire_once)
            # Wait until both waiters have queued behind the same `_RestoreSlot`
            for _ in range(500):
                with reg2._cond:
                    slot = next(iter(reg2._restoring.values()), None)
                    if slot is not None and slot.waiters >= 3:
                        break
                threading.Event().wait(0.01)
            with reg2._cond:
                slot = next(iter(reg2._restoring.values()), None)
                assert slot is not None and slot.waiters == 3
        finally:
            backup.release_first.set()
        results = [f1.result(timeout=5.0), f2.result(timeout=5.0), f3.result(timeout=5.0)]

    assert backup.max_overlap == 1
    assert results == [False, True, True]
    assert reg2._restoring == {}


class OrderRecordingApp:
    """Records, in `events`, the moment the response body leaves the app."""

    def __init__(self, app, events: list[str]) -> None:
        self.app = app
        self.events = events

    async def __call__(self, scope, receive, send) -> None:
        async def recording_send(message) -> None:
            if message["type"] == "http.response.body" and not message.get("more_body", False):
                self.events.append("response")
            await send(message)

        await self.app(scope, receive, recording_send)


class GatedMailer:
    """Sends only once `release` is set (at once when there is no gate), recording the order."""

    def __init__(self, events: list[str], release: threading.Event | None = None) -> None:
        self.events = events
        self.release = release
        self.delivered = threading.Event()

    def send_password_reset(self, email: str, reset_url: str) -> None:
        if self.release is not None:
            self.release.wait(timeout=10)
        self.events.append("mail")
        self.delivered.set()


def test_password_reset_mail_leaves_before_the_response(tmp_path: Path):
    # Cloud Run with request-based CPU only runs code while a request is open, so the reset email
    # must be sent before the response, not in a task that runs after it (#109).
    events: list[str] = []
    app, _, _, _ = make_auth_host(tmp_path, mailer=GatedMailer(events), password_reset_window=1.0)
    client = client_for(OrderRecordingApp(app, events))
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "clave-segura"}).status_code == 201
    events.clear()

    res = client.post("/workspace/password-reset", json={"email": "ada@example.com"})

    assert res.json() == {"status": "sent"}
    assert events == ["mail", "response"]


def test_password_reset_holds_unknown_emails_for_the_window_too(tmp_path: Path):
    # Only a lower bound: a slow machine can make a request longer, never shorter.
    window = 0.3
    app, _, _, _ = make_auth_host(tmp_path, mailer=GatedMailer([]), password_reset_window=window)
    client = client_for(app)

    started = time.monotonic()
    res = client.post("/workspace/password-reset", json={"email": "nobody@example.com"})

    assert res.json() == {"status": "sent"}
    assert time.monotonic() - started >= window * 0.9


def test_password_reset_answers_without_waiting_for_smtp_slower_than_the_window(tmp_path: Path):
    events: list[str] = []
    release = threading.Event()
    mailer = GatedMailer(events, release)
    app, _, _, _ = make_auth_host(tmp_path, mailer=mailer, password_reset_window=0.1)
    client = client_for(app)
    assert client.post("/workspace/sign-up", json={"email": "ada@example.com", "password": "clave-segura"}).status_code == 201

    res = client.post("/workspace/password-reset", json={"email": "ada@example.com"})

    assert res.json() == {"status": "sent"}
    assert events == []  # answered while the delivery was still blocked
    release.set()
    assert mailer.delivered.wait(timeout=5)


class FakeClock:
    def __init__(self, *readings: float) -> None:
        self.readings = list(readings)

    def __call__(self) -> float:
        return self.readings.pop(0)


def test_dispatch_within_sleeps_out_the_rest_of_the_window():
    slept: list[float] = []
    sent: list[str] = []

    async def record_sleep(seconds: float) -> None:
        slept.append(seconds)

    asyncio.run(
        _dispatch_within(3.0, lambda: sent.append("mail"), clock=FakeClock(10.0, 10.5), sleep=record_sleep)
    )

    assert sent == ["mail"]
    assert slept == [pytest.approx(2.5)]


def test_dispatch_within_does_not_sleep_once_the_window_has_passed():
    slept: list[float] = []

    async def record_sleep(seconds: float) -> None:
        slept.append(seconds)

    asyncio.run(_dispatch_within(3.0, lambda: None, clock=FakeClock(10.0, 13.2), sleep=record_sleep))

    assert slept == []
