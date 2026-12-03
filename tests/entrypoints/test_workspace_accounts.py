"""Unit tests for password hashing, email/password account storage, and reset tokens."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pricor.entrypoints.workspace_accounts import (
    AccountEmailExistsError,
    WorkspaceAccountStore,
    WorkspaceAlreadyLinkedError,
    hash_password,
    is_valid_email,
    verify_password,
    verify_password_constant_time,
)
from tests.entrypoints.test_workspaces import RecordingBackup


class MutableClock:
    def __init__(self, start: datetime | None = None) -> None:
        self.now = start or datetime(2026, 12, 3, 12, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kwargs) -> None:
        self.now = self.now + timedelta(**kwargs)


def test_scrypt_password_hashing_uses_unique_salt_and_verifies():
    h1 = hash_password("correct-horse-battery")
    h2 = hash_password("correct-horse-battery")

    assert h1.startswith("scrypt$")
    assert h1 != h2
    assert "correct-horse-battery" not in h1
    assert verify_password("correct-horse-battery", h1) is True
    assert verify_password("wrong-password", h1) is False
    assert verify_password("correct-horse-battery", "not-a-valid-hash") is False
    assert verify_password_constant_time("anything", None) is False

    with pytest.raises(ValueError):
        hash_password("short77")
    with pytest.raises(ValueError):
        hash_password("x" * 129)


def test_email_validation():
    assert is_valid_email("Ada@Example.com") is True
    assert is_valid_email("user+tag@sub.domain.com.ar") is True
    assert is_valid_email("") is False
    assert is_valid_email("no-at-sign.com") is False
    assert is_valid_email("a@b") is False
    assert is_valid_email("a@b..com") is False
    assert is_valid_email("ada@example.com\r\n") is False
    assert is_valid_email("two words@example.com") is False
    assert is_valid_email("root,a@example.com") is False
    assert is_valid_email("a@example.com;evil@example.com") is False
    assert is_valid_email("<ada@example.com>") is False
    assert is_valid_email("a@bad_domain.com") is False


def test_password_account_lifecycle_and_backup_restore(tmp_path: Path):
    backup = RecordingBackup()
    clock = MutableClock()
    store = WorkspaceAccountStore(tmp_path / "one", backup, clock=clock)

    created = store.create_password_account("  Ada@Example.com ", "mi-clave-segura", "tok-1")
    assert created.email == "ada@example.com"
    assert created.token == "tok-1"
    assert not hasattr(created, "password_hash")
    assert store.get_account_email_by_workspace_key(created.workspace_key) == "ada@example.com"

    # Duplicate email fails regardless of casing
    with pytest.raises(AccountEmailExistsError):
        store.create_password_account("ADA@example.com", "otra-clave-segura", "tok-2")

    # Password stored hashed, never plaintext
    with sqlite3.connect(tmp_path / "one" / "_accounts.sqlite") as conn:
        raw_hash = conn.execute("SELECT password_hash FROM password_accounts WHERE email = ?", ("ada@example.com",)).fetchone()[0]
    assert raw_hash.startswith("scrypt$")
    assert "mi-clave-segura" not in raw_hash

    assert store.authenticate_password("ADA@example.com", "mi-clave-segura") == created
    assert store.authenticate_password("ada@example.com", "clave-incorrecta") is None
    assert store.authenticate_password("unknown@example.com", "mi-clave-segura") is None

    # Restores from backup on empty disk
    restored = WorkspaceAccountStore(tmp_path / "two", backup, clock=clock)
    assert restored.authenticate_password("ada@example.com", "mi-clave-segura") == created


def test_reset_tokens_are_hashed_single_use_and_expire(tmp_path: Path):
    backup = RecordingBackup()
    clock = MutableClock()
    store = WorkspaceAccountStore(tmp_path, backup, clock=clock)
    store.create_password_account("ada@example.com", "clave-inicial", "tok-1")

    # Unknown email creates no token
    assert store.create_password_reset_token("nobody@example.com") is None

    first_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    assert first_token is not None

    # Stored hashed, never plaintext
    with sqlite3.connect(tmp_path / "_accounts.sqlite") as conn:
        rows = conn.execute("SELECT token_hash, used_at FROM password_reset_tokens").fetchall()
    assert len(rows) == 1
    assert rows[0][0] != first_token
    assert len(rows[0][0]) == 64
    assert rows[0][1] is None

    # Issuing a newer token invalidates the older one
    second_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    assert second_token is not None and second_token != first_token
    assert store.consume_password_reset_token(first_token, "clave-nueva-1") is None

    # Expiring token cannot be consumed
    clock.advance(seconds=601)
    assert store.consume_password_reset_token(second_token, "clave-nueva-2") is None

    # Valid token updates password once and cannot be reused
    third_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    assert third_token is not None
    clock.advance(seconds=300)
    updated = store.consume_password_reset_token(third_token, "clave-nueva-3")
    assert updated is not None and updated.email == "ada@example.com"
    assert store.authenticate_password("ada@example.com", "clave-inicial") is None
    assert store.authenticate_password("ada@example.com", "clave-nueva-3") == updated
    assert store.consume_password_reset_token(third_token, "clave-nueva-4") is None


def test_google_same_email_blocks_unlinked_password_signup_and_syncs_workspace_move(tmp_path: Path):
    backup = RecordingBackup()
    store = WorkspaceAccountStore(tmp_path, backup)
    store.link("sub-ada", "Ada@Example.com", "tok-google")

    # Creating a password account on a DIFFERENT workspace for a Google email is blocked
    with pytest.raises(AccountEmailExistsError):
        store.create_password_account("ada@example.com", "clave-segura", "tok-other")

    # Creating a password account on the SAME Google workspace succeeds
    acct = store.create_password_account("ada@example.com", "clave-segura", "tok-google")
    assert acct.token == "tok-google"

    # Moving the password account workspace also moves the linked Google row
    moved = store.update_password_workspace("ada@example.com", "tok-new")
    assert moved is not None and moved.token == "tok-new"
    assert store.get_by_sub("sub-ada").token == "tok-new"

    # Symmetrically, moving the Google row moves the linked password account too
    store.link("sub-ada", "Ada@Example.com", "tok-newer", allow_reassign=False)
    assert store.get_password_by_email("ada@example.com").token == "tok-newer"

    # Store-level ownership guard prevents attaching another email to a workspace already owned by Ada
    with pytest.raises(WorkspaceAlreadyLinkedError):
        store.create_password_account("bob@example.com", "clave-de-bob", "tok-newer")
    with pytest.raises(WorkspaceAlreadyLinkedError):
        store.link("sub-bob", "bob@example.com", "tok-newer", allow_reassign=False)
