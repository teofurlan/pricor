"""A new account stores which version of the terms it accepted, and when (#206)."""

import re
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from pricor.entrypoints.workspace_accounts import TERMS_VERSION, WorkspaceAccountStore
from pricor.entrypoints.workspaces import COOKIE_NAME

from .test_workspace_auth import MutableClock, make_auth_host
from .test_workspaces import client_for

EMAIL = "ada@example.com"
PASSWORD = "clave-segura"
GOOGLE = {"cred-ada": ("sub-ada", EMAIL), "cred-ada-moved": ("sub-ada", "ada@nueva.example")}
NOW = datetime(2027, 1, 5, 12, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[2]
MONTHS = (
    "enero febrero marzo abril mayo junio julio agosto septiembre octubre noviembre diciembre"
).split()


def make_host(tmp_path):
    clock = MutableClock()
    clock.now = NOW
    app, _, accounts, _ = make_auth_host(tmp_path, google_tokens=GOOGLE, clock=clock)
    return app, accounts


def acceptances(tmp_path) -> list[tuple[str, str, str]]:
    with closing(sqlite3.connect(tmp_path / "workspaces" / "_accounts.sqlite")) as conn:
        return conn.execute("SELECT email, version, accepted_at FROM terms_acceptances").fetchall()


def sign_up(client, **extra):
    return client.post("/workspace/sign-up", json={"email": EMAIL, "password": PASSWORD, **extra})


@pytest.mark.parametrize("extra", [{}, {"terms_version": "2020-01-01"}, {"terms_version": True}])
def test_sign_up_is_refused_without_the_current_terms(tmp_path, extra):
    app, accounts = make_host(tmp_path)
    client = client_for(app)

    refused = sign_up(client, **extra)

    assert (refused.status_code, refused.json()["error"]["code"]) == (422, "terms_required")
    assert accounts.get_password_by_email(EMAIL) is None
    assert COOKIE_NAME not in client.cookies


def test_sign_up_stores_the_accepted_version_and_date(tmp_path):
    app, _ = make_host(tmp_path)

    assert sign_up(client_for(app), terms_version=TERMS_VERSION).status_code == 201

    assert acceptances(tmp_path) == [(EMAIL, TERMS_VERSION, NOW.isoformat())]


@pytest.mark.parametrize("extra", [{}, {"terms_version": "2020-01-01"}])
def test_a_new_google_account_asks_for_the_terms_first(tmp_path, extra):
    app, accounts = make_host(tmp_path)
    client = client_for(app)

    asked = client.post("/workspace/google", json={"credential": "cred-ada", **extra})

    assert asked.status_code == 200
    assert asked.json() == {"status": "terms_required", "account": {"email": EMAIL}}
    assert accounts.get_by_sub("sub-ada") is None
    assert COOKIE_NAME not in client.cookies


def test_a_new_google_account_stores_them_and_is_not_asked_again(tmp_path):
    app, _ = make_host(tmp_path)
    body = {"credential": "cred-ada", "terms_version": TERMS_VERSION}

    assert client_for(app).post("/workspace/google", json=body).json()["status"] == "linked"
    assert acceptances(tmp_path) == [(EMAIL, TERMS_VERSION, NOW.isoformat())]

    again = client_for(app).post("/workspace/google", json={"credential": "cred-ada"})
    assert again.json()["status"] == "switched"


def test_linking_google_to_a_password_account_does_not_ask(tmp_path):
    app, _ = make_host(tmp_path)
    sign_up(client_for(app), terms_version=TERMS_VERSION)

    laptop = client_for(app)
    assert laptop.post("/workspace/google", json={"credential": "cred-ada"}).json()["status"] == "password_required"
    linked = laptop.post("/workspace/google", json={"credential": "cred-ada", "password": PASSWORD})

    assert linked.json()["status"] == "switched"
    assert len(acceptances(tmp_path)) == 1


def test_an_account_from_before_the_terms_still_signs_in(tmp_path):
    app, accounts = make_host(tmp_path)
    accounts.link("sub-ada", EMAIL, "a" * 43)

    assert client_for(app).post("/workspace/google", json={"credential": "cred-ada"}).json()["status"] == "linked"
    assert acceptances(tmp_path) == []


def test_the_acceptance_follows_a_google_account_that_changes_its_email(tmp_path):
    accounts = WorkspaceAccountStore(tmp_path / "workspaces", make_auth_host(tmp_path)[3])
    accounts.link("sub-ada", EMAIL, "token-a", terms_version=TERMS_VERSION)

    accounts.link("sub-ada", "ada@nueva.example", "token-a")

    assert [row[0] for row in acceptances(tmp_path)] == ["ada@nueva.example"]


@pytest.mark.parametrize("way", ["password", "google"])
def test_deleting_the_account_deletes_the_acceptance(tmp_path, way):
    app, _ = make_host(tmp_path)
    client = client_for(app)
    if way == "password":
        sign_up(client, terms_version=TERMS_VERSION)
        proof = {"password": PASSWORD}
    else:
        client.post("/workspace/google", json={"credential": "cred-ada", "terms_version": TERMS_VERSION})
        proof = {"credential": "cred-ada"}
    assert len(acceptances(tmp_path)) == 1

    deleted = client.post("/workspace/delete", json={"token": client.cookies[COOKIE_NAME], **proof})

    assert deleted.json() == {"status": "deleted"}
    assert acceptances(tmp_path) == []


def test_the_version_is_the_one_the_web_shows():
    """One version covers the terms and the privacy policy: the date of the newest text."""
    web = (ROOT / "web/src/shared/terms.ts").read_text(encoding="utf-8")
    assert re.search(r'TERMS_VERSION = "([\d-]+)"', web).group(1) == TERMS_VERSION

    copy = (ROOT / "web/src/shared/i18n/es.ts").read_text(encoding="utf-8")
    dates = [
        date(int(year), MONTHS.index(month) + 1, int(day))
        for key in ("terms.lede", "privacy.lede")
        for day, month, year in re.findall(
            rf'"{re.escape(key)}": ".*Última actualización: (\d+) de (\w+) de (\d+)', copy
        )
    ]
    assert len(dates) == 2
    assert max(dates).isoformat() == TERMS_VERSION
