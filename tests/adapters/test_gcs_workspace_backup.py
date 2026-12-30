import base64
from contextlib import closing
from datetime import UTC, datetime
import hashlib
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import MagicMock

from google.api_core.exceptions import NotFound, PreconditionFailed
import pytest

from pricor.workspaces.adapters.gcs_workspace_backup import GcsWorkspaceBackup
from pricor.entrypoints.wiring import workspace_backup_from_env
from pricor.workspaces.ports.workspace_backup import (
    ANY_VERSION,
    BackupConflictError,
    NoWorkspaceBackup,
    StoredWorkspace,
)


def _write_valid_sqlite(path: Path) -> bytes:
    with closing(sqlite3.connect(path)) as conn:
        with conn:
            conn.execute("CREATE TABLE t (id INTEGER PRIMARY KEY)")
            conn.execute("INSERT INTO t (id) VALUES (1)")
    return path.read_bytes()


def test_bucket_name_must_not_be_empty():
    with pytest.raises(ValueError, match="bucket_name"):
        GcsWorkspaceBackup("   ")


def _backup_with_blob():
    client, blob = MagicMock(), MagicMock()
    client.bucket.return_value.blob.return_value = blob
    return GcsWorkspaceBackup("my-bucket", client=client), client, blob


def _md5(data: bytes) -> str:
    return base64.b64encode(hashlib.md5(data).digest()).decode("ascii")


@pytest.mark.parametrize("expected, sent", [(None, 0), (7, 7)])
def test_save_uploads_only_over_the_expected_version(tmp_path, expected, sent):
    source = tmp_path / "test.sqlite"
    source.write_bytes(b"sqlite-data")
    backup, client, blob = _backup_with_blob()
    blob.generation = 8

    assert backup.save("test-key", source, expected) == 8

    client.bucket.assert_called_once_with("my-bucket")
    client.bucket.return_value.blob.assert_called_once_with("workspaces/test-key.sqlite")
    blob.upload_from_filename.assert_called_once_with(str(source), if_generation_match=sent)


def test_save_of_any_version_sends_no_precondition(tmp_path):
    source = tmp_path / "test.sqlite"
    source.write_bytes(b"sqlite-data")
    backup, _, blob = _backup_with_blob()

    backup.save("test-key", source, ANY_VERSION)

    blob.upload_from_filename.assert_called_once_with(str(source))


@pytest.mark.parametrize("stored", [None, SimpleNamespace(md5_hash=_md5(b"other"), generation=9)])
def test_save_over_a_copy_that_changed_or_is_gone_is_a_conflict(tmp_path, stored):
    source = tmp_path / "test.sqlite"
    source.write_bytes(b"mine")
    backup, client, blob = _backup_with_blob()
    blob.upload_from_filename.side_effect = PreconditionFailed("changed")
    client.bucket.return_value.get_blob.return_value = stored

    with pytest.raises(BackupConflictError):
        backup.save("test-key", source, 7)


def test_save_recognises_its_own_write_after_a_retried_upload(tmp_path):
    source = tmp_path / "test.sqlite"
    source.write_bytes(b"mine")
    backup, client, blob = _backup_with_blob()
    blob.upload_from_filename.side_effect = PreconditionFailed("already there")
    client.bucket.return_value.get_blob.return_value = SimpleNamespace(md5_hash=_md5(b"mine"), generation=8)

    assert backup.save("test-key", source, 7) == 8


def test_version_is_the_generation_of_the_stored_copy():
    backup, client, _ = _backup_with_blob()
    client.bucket.return_value.get_blob.return_value = SimpleNamespace(generation=7)

    assert backup.version("test-key") == 7
    client.bucket.return_value.get_blob.assert_called_once_with("workspaces/test-key.sqlite")
    client.bucket.return_value.get_blob.return_value = None
    assert backup.version("test-key") is None


def _stored_blob(generation: int, download=None):
    blob = MagicMock(generation=generation)
    blob.download_to_filename.side_effect = download or (
        lambda filename, **_: _write_valid_sqlite(Path(filename))
    )
    return blob


def test_restore_returns_none_when_blob_does_not_exist(tmp_path):
    target = tmp_path / "restored.sqlite"
    backup, client, _ = _backup_with_blob()
    client.bucket.return_value.get_blob.return_value = None

    assert backup.restore("missing-key", target) is None
    assert not target.exists()


def test_restore_returns_the_generation_it_downloaded(tmp_path):
    target = tmp_path / "ws" / "target.sqlite"
    backup, client, _ = _backup_with_blob()
    blob = _stored_blob(7)
    client.bucket.return_value.get_blob.return_value = blob

    assert backup.restore("good-key", target) == 7

    assert blob.download_to_filename.call_args.kwargs == {"if_generation_match": 7}
    assert target.is_file()
    assert list((tmp_path / "ws").glob("*.tmp")) == []


@pytest.mark.parametrize("error", [NotFound("replaced"), PreconditionFailed("replaced")])
def test_restore_tries_again_when_the_copy_is_replaced_meanwhile(tmp_path, error):
    target = tmp_path / "ws" / "target.sqlite"
    backup, client, _ = _backup_with_blob()

    def replaced(filename, **_):
        raise error

    client.bucket.return_value.get_blob.side_effect = [_stored_blob(7, replaced), _stored_blob(8)]

    assert backup.restore("good-key", target) == 8
    assert list((tmp_path / "ws").glob("*.tmp")) == []


def test_restore_gives_up_on_a_copy_that_keeps_being_replaced(tmp_path):
    target = tmp_path / "ws" / "target.sqlite"
    backup, client, _ = _backup_with_blob()

    def replaced(filename, **_):
        raise NotFound("replaced")

    client.bucket.return_value.get_blob.return_value = _stored_blob(7, replaced)

    with pytest.raises(BackupConflictError):
        backup.restore("good-key", target)
    assert not target.exists()


def test_restore_rejects_corrupt_sqlite_and_leaves_no_target_or_temp_file(tmp_path):
    target = tmp_path / "ws" / "corrupt.sqlite"
    backup, client, _ = _backup_with_blob()
    client.bucket.return_value.get_blob.return_value = _stored_blob(
        7, lambda filename, **_: Path(filename).write_bytes(b"corrupt-not-sqlite-header")
    )

    with pytest.raises(sqlite3.DatabaseError):
        backup.restore("bad-key", target)

    assert not target.exists()
    assert list((tmp_path / "ws").glob("*.tmp")) == []


def test_wiring_returns_gcs_backup_when_bucket_configured():
    backup = workspace_backup_from_env({"PRICOR_WORKSPACES_BUCKET": "demo-bucket"})
    assert isinstance(backup, GcsWorkspaceBackup)
    assert backup._bucket_name == "demo-bucket"


def test_wiring_returns_no_backup_when_bucket_not_configured():
    assert isinstance(workspace_backup_from_env({}), NoWorkspaceBackup)
    assert isinstance(workspace_backup_from_env({"PRICOR_WORKSPACES_BUCKET": ""}), NoWorkspaceBackup)


def test_delete_removes_existing_blob_and_skips_missing():
    fake_client = MagicMock()
    fake_bucket = MagicMock()
    existing_blob = MagicMock()
    existing_blob.exists.return_value = True
    missing_blob = MagicMock()
    missing_blob.exists.return_value = False
    fake_client.bucket.return_value = fake_bucket
    fake_bucket.blob.side_effect = lambda name: (
        existing_blob if name == "workspaces/present.sqlite" else missing_blob
    )

    backup = GcsWorkspaceBackup("my-bucket", client=fake_client)
    backup.delete("present")
    backup.delete("absent")

    existing_blob.delete.assert_called_once_with()
    missing_blob.delete.assert_not_called()


KEY = "a" * 64


def test_touch_changes_the_metadata_and_tells_when_there_is_no_copy():
    backup, client, blob = _backup_with_blob()

    assert backup.touch(KEY) is True
    client.bucket.return_value.blob.assert_called_once_with(f"workspaces/{KEY}.sqlite")
    assert "last_used" in blob.metadata
    blob.patch.assert_called_once_with()

    blob.patch.side_effect = NotFound("gone")
    assert backup.touch(KEY) is False


def test_stored_lists_workspaces_but_never_the_account_store():
    backup, client, _ = _backup_with_blob()
    used = datetime(2026, 12, 1, tzinfo=UTC)
    client.list_blobs.return_value = [
        SimpleNamespace(name=name, updated=used, generation=7, metageneration=2)
        for name in ("workspaces/_accounts.sqlite", f"workspaces/{KEY}.sqlite", f"workspaces/x/{KEY}.sqlite", "workspaces/")
    ]

    assert list(backup.stored()) == [StoredWorkspace(KEY, used, (7, 2))]
    client.list_blobs.assert_called_once_with("my-bucket", prefix="workspaces/")


def test_delete_unchanged_only_deletes_the_listed_version():
    backup, _, blob = _backup_with_blob()
    listed = StoredWorkspace(KEY, datetime(2026, 9, 1, tzinfo=UTC), (7, 2))

    assert backup.delete_unchanged(listed) is True
    blob.delete.assert_called_once_with(if_generation_match=7, if_metageneration_match=2)

    for error in (PreconditionFailed("changed"), NotFound("gone")):
        blob.delete.side_effect = error
        assert backup.delete_unchanged(listed) is False


@pytest.mark.parametrize("stored_anyway", [True, False])
def test_an_upload_that_fails_after_being_stored_is_not_reported_as_failed(tmp_path, stored_anyway):
    source = tmp_path / "copy.sqlite"
    source.write_bytes(b"mine")
    backup, client, blob = _backup_with_blob()
    blob.upload_from_filename.side_effect = ConnectionError("the answer was lost")
    digest = _md5(b"mine" if stored_anyway else b"before")
    client.bucket.return_value.get_blob.return_value = SimpleNamespace(generation=8, md5_hash=digest)

    if stored_anyway:
        assert backup.save(KEY, source, 7) == 8
    else:
        with pytest.raises(ConnectionError):
            backup.save(KEY, source, 7)


def test_an_upload_error_is_kept_when_the_bucket_cannot_be_asked(tmp_path):
    source = tmp_path / "copy.sqlite"
    source.write_bytes(b"mine")
    backup, client, blob = _backup_with_blob()
    blob.upload_from_filename.side_effect = ConnectionError("the answer was lost")
    client.bucket.return_value.get_blob.side_effect = TimeoutError("unreachable")

    with pytest.raises(ConnectionError):
        backup.save(KEY, source, 7)
