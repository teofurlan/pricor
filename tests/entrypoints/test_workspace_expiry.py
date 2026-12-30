"""Anonymous workspaces expire after 90 days without use, end to end over an in-memory bucket."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pricor.entrypoints.workspace_accounts import WorkspaceAccountStore
from pricor.entrypoints.workspaces import (
    COOKIE_NAME,
    WorkspaceRegistry,
    create_workspace_app,
    workspace_key,
)
from pricor.workspaces.application.expire_anonymous_workspaces import ExpireAnonymousWorkspaces
from pricor.workspaces.ports.workspace_backup import StoredWorkspace

from .test_api import upload
from .test_workspaces import TERMS, RecordingBackup, client_for, opener, public_dependencies


class DatedBackup(RecordingBackup):
    """Keeps when each copy was saved or touched, like the objects of a real bucket."""

    def __init__(self, clock):
        super().__init__()
        self.clock = clock
        self.dated: dict[str, tuple[datetime, int]] = {}

    def _date(self, key: str) -> None:
        self.dated[key] = (self.clock(), self.dated.get(key, (None, 0))[1] + 1)

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        version = super().save(key, source, expected)
        self._date(key)
        return version

    def touch(self, key: str) -> bool:
        if not super().touch(key):
            return False
        self._date(key)
        return True

    def stored(self):
        return [
            StoredWorkspace(key, self.dated[key][0], (self.dated[key][1], 0))
            for key in self.saved
            if key != "_accounts"
        ]

    def delete_unchanged(self, stored: StoredWorkspace) -> bool:
        if stored.key not in self.saved or self.dated[stored.key][1] != stored.version[0]:
            return False
        self.delete(stored.key)
        return True


class Server:
    def __init__(self, tmp_path: Path):
        self.now = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
        self.backup = DatedBackup(lambda: self.now)
        self.directory = tmp_path / "ws"
        self.registry = WorkspaceRegistry(self.directory, opener(), self.backup, clock=lambda: self.now)
        self.accounts = WorkspaceAccountStore(self.directory, self.backup, clock=lambda: self.now)
        self.app = create_workspace_app(
            public_dependencies(),
            self.registry,
            accounts=self.accounts,
            expire=ExpireAnonymousWorkspaces(
                self.backup, self.accounts.linked_workspace_keys, self.registry.forget_local, clock=lambda: self.now
            ),
        )

    def visitor(self):
        client = client_for(self.app)
        assert client.get("/workspace").status_code == 200
        return client

    def with_account(self, email="ada@example.com"):
        client = self.visitor()
        signed_up = client.post("/workspace/sign-up", json={**TERMS, "email": email, "password": "a-long-password"})
        assert signed_up.status_code == 201
        return client

    def pass_days(self, days: int) -> None:
        self.now += timedelta(days=days)

    def sweep(self) -> None:
        assert client_for(self.app).post("/warm-up").status_code == 200


def key_of(client) -> str:
    return workspace_key(client.cookies[COOKIE_NAME])


@pytest.fixture
def server(tmp_path):
    return Server(tmp_path)


def test_an_unused_anonymous_workspace_is_deleted_and_the_visitor_gets_a_new_one(server):
    visitor, owner = server.visitor(), server.with_account()
    assert upload(visitor).status_code == 201
    old_key = key_of(visitor)

    server.pass_days(91)
    server.sweep()

    assert old_key not in server.backup.saved
    assert not (server.directory / f"{old_key}.sqlite").exists()
    assert key_of(owner) in server.backup.saved
    assert visitor.get("/workspace").status_code == 200
    assert key_of(visitor) != old_key


def test_opening_the_app_restarts_the_90_days_without_changing_anything(server):
    visitor = server.visitor()
    server.with_account()
    import_id = upload(visitor).json()["id"]

    server.pass_days(60)
    visitor.get("/workspace")
    server.pass_days(60)
    server.sweep()

    assert visitor.get(f"/imports/{import_id}").status_code == 200


def test_the_use_is_recorded_once_a_day(server):
    visitor = server.visitor()
    server.pass_days(1)

    for _ in range(3):
        visitor.get("/workspace")

    assert server.backup.touched == [key_of(visitor)]


def test_a_workspace_whose_copy_another_server_deleted_is_not_saved_again(server):
    visitor = server.visitor()
    key = key_of(visitor)
    server.pass_days(91)
    server.backup.delete(key)

    visitor.get("/workspace")

    assert key_of(visitor) != key
    assert key not in server.backup.saved


def test_nothing_expires_while_the_backup_has_no_account_store(server):
    visitor = server.visitor()
    server.pass_days(91)

    server.sweep()

    assert key_of(visitor) in server.backup.saved


def test_accounts_created_on_another_server_are_respected(server, tmp_path):
    server.with_account("first@example.com")
    other = WorkspaceAccountStore(tmp_path / "other", server.backup, clock=lambda: server.now)
    token = server.registry.create()
    other.create_password_account("grace@example.com", "a-long-password", token)

    server.pass_days(91)
    server.sweep()

    assert workspace_key(token) in server.backup.saved
