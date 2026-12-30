"""Two servers on one bucket: neither can undo an account change the other one stored."""

from pathlib import Path

import pytest

from pricor.entrypoints import workspace_accounts
from pricor.entrypoints.workspace_accounts import (
    ACCOUNT_BACKUP_KEY,
    AccountBackupError,
    AccountEmailExistsError,
    AccountStoreUnavailableError,
    WorkspaceAccountStore,
    hash_password,
)
from pricor.entrypoints.workspaces import COOKIE_NAME, WorkspaceRegistry, create_workspace_app, workspace_key
from pricor.workspaces.ports.workspace_backup import BackupConflictError
from tests.entrypoints.test_workspaces import (
    TERMS,
    RecordingBackup,
    client_for,
    opener,
    public_dependencies,
)

PASSWORD = "a-long-password"


@pytest.fixture(autouse=True)
def cheap_password_hash(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(workspace_accounts, "_SCRYPT_N", 2)
    monkeypatch.setattr(workspace_accounts, "_SCRYPT_P", 1)


class SharedBackup(RecordingBackup):
    """A bucket that can go away, refuse uploads or let another server write first."""

    down = False
    refuse = False
    always_conflict = False
    before_save = None
    after_lost_save = None  # the next upload is stored, this runs, and its answer is lost

    def version(self, key: str) -> int | None:
        if self.down:
            raise OSError("bucket unreachable")
        return super().version(key)

    def restore(self, key: str, target: Path) -> int | None:
        if self.down:
            raise OSError("bucket unreachable")
        return super().restore(key, target)

    def save(self, key: str, source: Path, expected: int | None) -> int | None:
        if self.down or (self.refuse and key == ACCOUNT_BACKUP_KEY):
            raise OSError("bucket unreachable")
        if self.always_conflict:
            raise BackupConflictError(key)
        hook, self.before_save = self.before_save, None
        if hook is not None:
            hook()
        version = super().save(key, source, expected)
        lost, self.after_lost_save = self.after_lost_save, None
        if lost is not None:
            lost()
            raise BackupConflictError(key)
        return version


def two_servers(tmp_path: Path, **options):
    """Two stores on one bucket, both holding a copy of the accounts already."""
    backup = SharedBackup()
    first = WorkspaceAccountStore(tmp_path / "a", backup, **options)
    second = WorkspaceAccountStore(tmp_path / "b", backup, **options)
    first.create_password_account("seed@example.com", PASSWORD, "tok-seed")
    for store in (first, second):
        assert store.authenticate_password("seed@example.com", PASSWORD) is not None
    return first, second, backup


def fresh_store(tmp_path: Path, backup) -> WorkspaceAccountStore:
    return WorkspaceAccountStore(tmp_path / "fresh", backup)


def test_an_account_deleted_on_one_server_stays_deleted_on_the_other(tmp_path):
    first, second, backup = two_servers(tmp_path)
    ada = first.create_password_account("ada@example.com", PASSWORD, "tok-ada")
    assert second.authenticate_password("ada@example.com", PASSWORD) is not None

    first.delete_account(ada.workspace_key, credential_version=ada.credential_version)

    assert second.authenticate_password("ada@example.com", PASSWORD) is None
    assert second.is_workspace_revoked(ada.workspace_key) is True
    second.create_password_account("bob@example.com", PASSWORD, "tok-bob")
    assert fresh_store(tmp_path, backup).get_password_by_email("ada@example.com") is None


def test_a_password_reset_on_one_server_refuses_the_old_password_on_the_other(tmp_path):
    first, second, _ = two_servers(tmp_path)
    ticket = first.create_password_reset_token("seed@example.com")
    first.complete_password_reset(
        ticket, hash_password("a-new-password"), expected_old_token="tok-seed", new_token="tok-new"
    )

    assert second.authenticate_password("seed@example.com", PASSWORD) is None
    assert second.authenticate_password("seed@example.com", "a-new-password") is not None


def test_accounts_created_on_both_servers_are_both_kept(tmp_path):
    first, second, backup = two_servers(tmp_path)

    first.create_password_account("ada@example.com", PASSWORD, "tok-ada")
    second.create_password_account("bob@example.com", PASSWORD, "tok-bob")

    restarted = fresh_store(tmp_path, backup)
    assert restarted.get_password_by_email("ada@example.com") is not None
    assert restarted.get_password_by_email("bob@example.com") is not None


def test_a_change_stored_between_the_check_and_the_upload_is_kept(tmp_path):
    counted: list[str] = []
    first, second, backup = two_servers(tmp_path, record_usage=counted.append)
    counted.clear()
    backup.before_save = lambda: first.create_password_account("ada@example.com", PASSWORD, "tok-ada")

    second.create_password_account("bob@example.com", PASSWORD, "tok-bob")

    restarted = fresh_store(tmp_path, backup)
    assert restarted.get_password_by_email("ada@example.com") is not None
    assert restarted.get_password_by_email("bob@example.com") is not None
    assert counted == ["account_created", "account_created"]


def test_a_password_reset_stored_without_an_answer_is_not_applied_twice(tmp_path):
    first, second, backup = two_servers(tmp_path)
    ticket = second.create_password_reset_token("seed@example.com")
    backup.after_lost_save = lambda: first.create_password_account("ada@example.com", PASSWORD, "tok-ada")

    account = second.complete_password_reset(
        ticket, hash_password("a-new-password"), expected_old_token="tok-seed", new_token="tok-new"
    )

    # None would make the caller delete the workspace that the account already points to.
    assert account is not None and account.token == "tok-new"
    restarted = fresh_store(tmp_path, backup)
    assert restarted.get_password_by_email("seed@example.com").token == "tok-new"
    assert restarted.get_password_by_email("ada@example.com") is not None


def test_a_sign_up_stored_without_an_answer_succeeds_and_counts_once(tmp_path):
    counted: list[str] = []
    first, second, backup = two_servers(tmp_path, record_usage=counted.append)
    counted.clear()
    backup.after_lost_save = lambda: first.create_password_reset_token("seed@example.com")

    assert second.create_password_account("ada@example.com", PASSWORD, "tok-ada").token == "tok-ada"
    assert counted == ["account_created"]


def test_a_failed_download_does_not_look_like_an_account_that_does_not_exist(tmp_path, monkeypatch):
    first, second, backup = two_servers(tmp_path)
    second.link("sub-ada", "ada@example.com", "tok-ada")

    def unreachable(key: str, target: Path) -> int | None:
        raise OSError("bucket unreachable")

    monkeypatch.setattr(backup, "restore", unreachable)

    # With None, signing in with Google would move the link to a new empty workspace.
    with pytest.raises(AccountStoreUnavailableError):
        first.get_by_sub("sub-ada")
    with pytest.raises(AccountStoreUnavailableError):
        first.get_by_workspace_key(workspace_key("tok-ada"))


def test_the_same_email_on_both_servers_gives_one_account(tmp_path):
    first, second, backup = two_servers(tmp_path)
    backup.before_save = lambda: first.create_password_account("ada@example.com", PASSWORD, "tok-a")

    with pytest.raises(AccountEmailExistsError):
        second.create_password_account("ada@example.com", PASSWORD, "tok-b")

    assert fresh_store(tmp_path, backup).get_password_by_email("ada@example.com").token == "tok-a"


def test_a_change_that_keeps_conflicting_is_reported(tmp_path):
    first, _, backup = two_servers(tmp_path)
    backup.saves.clear()
    backup.always_conflict = True

    with pytest.raises(AccountBackupError):
        first.create_password_account("ada@example.com", PASSWORD, "tok-ada")

    assert first.get_password_by_email("ada@example.com") is None


@pytest.mark.parametrize(
    "write",
    [
        lambda store: store.link("sub-ada", "ada@example.com", "tok-ada"),
        lambda store: store.create_password_account("ada@example.com", PASSWORD, "tok-ada"),
        lambda store: store.unlink_by_workspace_key(workspace_key("tok-eve")),
    ],
    ids=["link", "sign-up", "unlink"],
)
def test_a_change_that_cannot_be_uploaded_is_reported_and_changes_nothing(tmp_path, write):
    first, _, backup = two_servers(tmp_path)
    first.link("sub-eve", "eve@example.com", "tok-eve")
    backup.refuse = True

    with pytest.raises(AccountBackupError):
        write(first)

    assert first.get_by_sub("sub-ada") is None
    assert first.get_password_by_email("ada@example.com") is None
    assert first.get_by_sub("sub-eve") is not None


def test_sign_up_answers_503_without_a_cookie_when_the_accounts_cannot_be_uploaded(tmp_path):
    backup = SharedBackup()
    app = create_workspace_app(
        public_dependencies(),
        WorkspaceRegistry(tmp_path / "w", opener(), backup),
        accounts=WorkspaceAccountStore(tmp_path / "w", backup),
    )
    backup.refuse = True

    response = client_for(app).post(
        "/workspace/sign-up", json={**TERMS, "email": "ada@example.com", "password": PASSWORD}
    )

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "workspace_unavailable"
    assert COOKIE_NAME not in response.cookies


def test_an_unreachable_bucket_keeps_reads_working_and_refuses_writes(tmp_path):
    first, _, backup = two_servers(tmp_path)
    backup.down = True

    assert first.authenticate_password("seed@example.com", PASSWORD) is not None
    assert first.is_workspace_revoked(workspace_key("tok-seed")) is False
    with pytest.raises(AccountStoreUnavailableError):
        first.create_password_account("ada@example.com", PASSWORD, "tok-ada")
    with pytest.raises(AccountStoreUnavailableError):
        first.linked_workspace_keys()


def test_the_revocation_check_asks_the_bucket_nothing_once_the_accounts_are_loaded(tmp_path):
    first, _, backup = two_servers(tmp_path)
    backup.down = True

    assert first.is_workspace_revoked("f" * 64) is False


def test_a_server_does_not_trust_its_copy_when_the_stored_one_disappeared(tmp_path):
    first, _, backup = two_servers(tmp_path)
    backup.delete(ACCOUNT_BACKUP_KEY)

    with pytest.raises(AccountStoreUnavailableError):
        first.authenticate_password("seed@example.com", PASSWORD)
    with pytest.raises(AccountStoreUnavailableError):
        first.create_password_account("ada@example.com", PASSWORD, "tok-ada")
    assert backup.version(ACCOUNT_BACKUP_KEY) is None


def test_a_restarted_server_prefers_the_stored_accounts_to_the_file_on_its_disk(tmp_path):
    first, second, backup = two_servers(tmp_path)
    second.create_password_account("ada@example.com", PASSWORD, "tok-ada")

    restarted = WorkspaceAccountStore(tmp_path / "a", backup)

    assert restarted.get_password_by_email("ada@example.com") is not None
