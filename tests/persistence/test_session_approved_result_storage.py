"""SQLite stores `approved_result` once, apart from the session blob."""

import dataclasses
import json
from datetime import UTC, datetime
from itertools import count

import pytest

from pricor.importing.adapters import session_codec
from pricor.importing.adapters.sqlite_store import MIGRATIONS, SqliteDatabase

from .sessions import Flow

NOW = datetime(2026, 10, 15, 12, 0, tzinfo=UTC)


@pytest.fixture
def database(tmp_path):
    db = SqliteDatabase(tmp_path / "pricor.db")
    yield db
    db.close()


def _flow(database):
    ids = (f"s{n}" for n in count(1))
    return Flow(database.sessions, approvals=database, clock=lambda: NOW, id_factory=lambda: next(ids))


def _scalar(database, sql, *params):
    with database.transaction() as connection:
        row = connection.execute(sql, params).fetchone()
    return None if row is None else row[0]


def _stored(database, session_id):
    return _scalar(
        database, "select data from session_approved_results where session_id = ?", session_id
    )


def _blob_field(database, session_id, name):
    blob = json.loads(_scalar(database, "select data from sessions where id = ?", session_id))
    return blob["f"].get(name)  # a field at its default is left out of the blob


def test_approval_writes_one_row_and_the_blob_drops_the_result(database):
    approved = _flow(database).approved()
    assert approved.approved_result is not None
    assert _scalar(database, "select count(*) from session_approved_results") == 1
    assert _blob_field(database, approved.id, "approved_result") is None
    assert _blob_field(database, approved.id, "approved") is True


def test_a_later_save_does_not_rewrite_the_stored_result(database):
    approved = _flow(database).approved()
    before = _stored(database, approved.id)
    loaded = database.sessions.get(approved.id)
    loaded.ignored_rows.add(3)
    database.sessions.save(loaded)
    database.sessions.save(loaded)
    assert _stored(database, approved.id) == before
    assert database.sessions.get(approved.id).ignored_rows == {3}


def test_an_unapproved_session_has_no_row(database):
    session = _flow(database).ready()
    assert _stored(database, session.id) is None
    assert database.sessions.get(session.id).approved_result is None


def test_a_legacy_blob_with_its_result_loads_and_moves_it_out_on_save(database):
    approved = Flow().approved()
    with database.transaction() as connection:
        connection.execute(
            "insert into sessions (id, data, updated_at) values (?, ?, 'x')",
            (approved.id, session_codec.encode(approved)),
        )
    loaded = database.sessions.get(approved.id)
    assert loaded.approved_result == approved.approved_result
    assert repr(loaded.approved_result) == repr(approved.approved_result)
    assert _stored(database, approved.id) is None

    database.sessions.save(loaded)
    assert _blob_field(database, approved.id, "approved_result") is None
    assert session_codec.decode(_stored(database, approved.id)) == approved.approved_result


def test_a_fresh_database_object_loads_the_same_result(tmp_path):
    path = tmp_path / "pricor.db"
    first = SqliteDatabase(path)
    approved = _flow(first).approved()
    first.close()
    second = SqliteDatabase(path)
    try:
        loaded = second.sessions.get(approved.id)
        assert loaded.approved_result == approved.approved_result
        assert repr(loaded.approved_result) == repr(approved.approved_result)
    finally:
        second.close()


class _Boom(Exception):
    pass


class _FailingHistory:
    def record_import(self, *args, **kwargs):
        raise _Boom("disk full")


def test_approval_through_the_unit_of_work_writes_inside_its_transaction(database):
    """`approval()` hands out the database itself, so its sessions repository is ours."""
    flow = _flow(database)
    session = flow.ready()
    with database.approval() as transaction:
        assert transaction.sessions is database.sessions

    real_history = database.history
    database.history = _FailingHistory()
    with pytest.raises(_Boom):
        flow.use_case.approve(session.id)
    database.history = real_history
    assert _stored(database, session.id) is None
    assert database.sessions.get(session.id).approved_result is None

    approved = flow.use_case.approve(session.id)  # a retry stores it, once
    assert _stored(database, approved.id) is not None
    assert database.sessions.get(approved.id).approved_result == approved.approved_result


def test_the_cache_serves_the_same_immutable_result(database):
    approved = _flow(database).approved()
    first = database.sessions.get(approved.id)
    second = database.sessions.get(approved.id)
    assert first.approved_result is second.approved_result
    with pytest.raises(dataclasses.FrozenInstanceError):
        first.approved_result.accepted = ()


def test_add_of_an_approved_session_stores_it_and_a_replacement_clears_it(database):
    approved = Flow().approved()
    database.sessions.add(approved)
    assert _stored(database, approved.id) is not None
    assert database.sessions.get(approved.id).approved_result == approved.approved_result

    database.sessions.add(dataclasses.replace(approved, approved=False, approved_result=None))
    assert _stored(database, approved.id) is None
    assert database.sessions.get(approved.id).approved_result is None


def test_a_schema_7_database_upgrades_to_the_latest(tmp_path):
    path = tmp_path / "old.db"
    old = SqliteDatabase(path, migrations=MIGRATIONS[:7])
    approved = Flow().approved()
    with old.transaction() as connection:
        connection.execute(
            "insert into sessions (id, data, updated_at) values (?, ?, 'x')",
            (approved.id, session_codec.encode(approved)),
        )
    assert old.schema_version() == 7
    old.close()

    upgraded = SqliteDatabase(path)
    try:
        assert upgraded.schema_version() == MIGRATIONS[-1][0]
        loaded = upgraded.sessions.get(approved.id)
        assert repr(loaded.approved_result) == repr(approved.approved_result)
    finally:
        upgraded.close()
