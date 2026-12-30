"""Unit tests for password hashing, email/password account storage, and reset tokens."""

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from pricor.entrypoints.workspace_accounts import (
    AccountBackupError,
    AccountEmailExistsError,
    AccountStoreUnavailableError,
    PasswordConfirmationRequiredError,
    StaleCredentialsError,
    WorkspaceAccountStore,
    WorkspaceAlreadyLinkedError,
    WorkspaceMovedError,
    hash_password,
    is_valid_email,
    verify_password,
    verify_password_constant_time,
)
from pricor.entrypoints.workspaces import workspace_key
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

    # Issuing a newer token keeps the earlier delivered link usable until a reset completes,
    # and revoking a failed second token still leaves the first link intact
    second_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    assert second_token is not None and second_token != first_token
    store.revoke_password_reset_token(second_token)
    assert store.peek_password_reset_token(second_token) is None
    assert store.peek_password_reset_token(first_token) is not None

    # Expiring token cannot be consumed
    clock.advance(seconds=601)
    assert store.consume_password_reset_token(first_token, "clave-nueva-2") is None

    # Valid token updates password once and invalidates all outstanding tokens for the account
    third_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    fourth_token = store.create_password_reset_token("ada@example.com", ttl_seconds=600)
    assert third_token is not None and fourth_token is not None
    clock.advance(seconds=300)
    updated = store.consume_password_reset_token(third_token, "clave-nueva-3")
    assert updated is not None and updated.email == "ada@example.com"
    assert store.authenticate_password("ada@example.com", "clave-inicial") is None
    assert store.authenticate_password("ada@example.com", "clave-nueva-3") == updated
    assert store.consume_password_reset_token(third_token, "clave-nueva-4") is None
    assert store.consume_password_reset_token(fourth_token, "clave-nueva-4") is None


def test_no_account_can_be_left_on_a_deleted_workspace(tmp_path: Path):
    # The deletion of one tab can finish while another tab's sign-up is still hashing its password.
    store = WorkspaceAccountStore(tmp_path, RecordingBackup())
    store.create_password_account("bob@example.com", "clave-de-bob", "tok-bob")
    store.delete_account(workspace_key("tok-deleted"))

    for write in (
        lambda: store.create_password_account("ada@example.com", "clave-segura", "tok-deleted"),
        lambda: store.link("sub-ada", "ada@example.com", "tok-deleted"),
        lambda: store.link("sub-ada", "ada@example.com", "tok-deleted", allow_reassign=False),
        lambda: store.link_google_to_password_account("sub-bob", "bob@example.com", "tok-deleted"),
        lambda: store.update_password_workspace("bob@example.com", "tok-deleted"),
    ):
        with pytest.raises(WorkspaceAlreadyLinkedError):
            write()

    assert store.get_password_by_email("ada@example.com") is None
    assert store.get_by_sub("sub-ada") is None and store.get_by_sub("sub-bob") is None
    assert store.get_password_by_email("bob@example.com").token == "tok-bob"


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

    # Atomic check blocks unconfirmed Google link when password account already exists for same email
    store.create_password_account("carla@example.com", "clave-carla", "tok-carla")
    with pytest.raises(PasswordConfirmationRequiredError):
        store.link(
            "sub-carla",
            "carla@example.com",
            "tok-carla",
            allow_reassign=False,
            allow_unconfirmed_password_email=False,
        )

    # complete_password_reset verifies workspace_key and preserves state when durable backup fails
    reset_tok = store.create_password_reset_token("carla@example.com")
    assert reset_tok is not None
    new_hash = hash_password("clave-carla-nueva")
    with pytest.raises(WorkspaceMovedError) as moved:
        store.complete_password_reset(
            reset_tok, new_hash, expected_old_token="tok-stale", new_token="tok-rot-1"
        )
    assert moved.value.current_token == "tok-carla"

    backup.fail = True
    with pytest.raises(AccountBackupError):
        store.complete_password_reset(
            reset_tok, new_hash, expected_old_token="tok-carla", new_token="tok-rot-1"
        )
    # Token and old password remain untouched when durable backup fails
    assert store.peek_password_reset_token(reset_tok) is not None
    assert store.authenticate_password("carla@example.com", "clave-carla") is not None
    backup.fail = False
    done = store.complete_password_reset(
        reset_tok, new_hash, expected_old_token="tok-carla", new_token="tok-rot-1"
    )
    assert done is not None and done.token == "tok-rot-1"
    assert store.authenticate_password("carla@example.com", "clave-carla-nueva") == done


def test_revocation_check_fails_closed_on_restore_error_and_recovers(tmp_path: Path):
    class FlakyAccountBackup(RecordingBackup):
        def __init__(self) -> None:
            super().__init__()
            self.fail_restore = False

        def restore(self, key: str, target: Path) -> int | None:
            if self.fail_restore:
                raise OSError("backup temporarily unreachable")
            return super().restore(key, target)

    clock = MutableClock()
    backup = FlakyAccountBackup()
    store1 = WorkspaceAccountStore(tmp_path / "boot1", backup, clock=clock)
    acct = store1.create_password_account("ada@example.com", "old-password", "tok-old")
    reset_tok = store1.create_password_reset_token("ada@example.com")
    assert reset_tok is not None
    store1.complete_password_reset(
        reset_tok,
        hash_password("new-password"),
        expected_old_token="tok-old",
        new_token="tok-new",
    )

    # Fresh disk where `_accounts` restore fails: must fail closed and NOT initialize empty DB
    backup.fail_restore = True
    store2 = WorkspaceAccountStore(tmp_path / "boot2", backup, clock=clock)
    with pytest.raises(AccountStoreUnavailableError):
        store2.is_workspace_revoked(acct.workspace_key)
    assert not (tmp_path / "boot2" / "_accounts.sqlite").exists()

    # Once backup recovers, the next check retries restoration and enforces the revoked key
    backup.fail_restore = False
    assert store2.is_workspace_revoked(acct.workspace_key) is True


def test_local_install_failure_after_durable_backup_reconciles_before_next_access(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    import pricor.entrypoints.workspace_accounts as wa

    clock = MutableClock()
    backup = RecordingBackup()
    store = WorkspaceAccountStore(tmp_path / "ws", backup, clock=clock)
    acct = store.create_password_account("ada@example.com", "old-password", "tok-old")
    reset_tok = store.create_password_reset_token("ada@example.com")
    assert reset_tok is not None

    real_copy = wa._sqlite_copy
    fail_install = {"active": True}

    def flaky_copy(src: Path, dst: Path) -> None:
        if fail_install["active"] and dst == store._path:
            raise sqlite3.OperationalError("disk temporarily locked")
        real_copy(src, dst)

    monkeypatch.setattr(wa, "_sqlite_copy", flaky_copy)

    # The change is stored, so it is done even though this server could not install it
    done = store.complete_password_reset(
        reset_tok,
        hash_password("new-password"),
        expected_old_token="tok-old",
        new_token="tok-new",
    )
    assert done is not None and done.token == "tok-new"
    assert store.is_workspace_revoked(acct.workspace_key) is True

    # While local install is still broken, strict access fails closed instead of using stale local state
    with pytest.raises(AccountStoreUnavailableError):
        store.authenticate_password("ada@example.com", "old-password")

    # Once local disk recovers, the store reconciles from the published remote backup automatically
    fail_install["active"] = False
    assert store.is_workspace_revoked(acct.workspace_key) is True
    assert store.authenticate_password("ada@example.com", "old-password") is None
    authed = store.authenticate_password("ada@example.com", "new-password")
    assert authed is not None and authed.token == "tok-new"
    assert store.peek_password_reset_token(reset_tok) is None


def test_stale_credential_version_rejects_workspace_update_and_google_link(tmp_path: Path):
    clock = MutableClock()
    backup = RecordingBackup()
    store = WorkspaceAccountStore(tmp_path / "ws", backup, clock=clock)
    initial = store.create_password_account("ada@example.com", "old-password", "tok-1")
    stale_version = initial.credential_version
    assert stale_version

    reset_tok = store.create_password_reset_token("ada@example.com")
    assert reset_tok is not None
    rotated = store.complete_password_reset(
        reset_tok,
        hash_password("new-password"),
        expected_old_token="tok-1",
        new_token="tok-2",
    )
    assert rotated is not None
    assert rotated.credential_version != stale_version

    with pytest.raises(StaleCredentialsError):
        store.update_password_workspace(
            "ada@example.com", "tok-attacker", expected_credential_version=stale_version
        )
    with pytest.raises(StaleCredentialsError):
        store.link_google_to_password_account(
            "sub-ada", "ada@example.com", "tok-attacker", expected_credential_version=stale_version
        )
    # Current credential_version still works
    linked = store.link_google_to_password_account(
        "sub-ada", "ada@example.com", "tok-2", expected_credential_version=rotated.credential_version
    )
    assert linked.token == "tok-2"
