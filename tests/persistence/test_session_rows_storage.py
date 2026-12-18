"""SQLite keeps a session's rows apart from its blob and writes them once."""

import dataclasses
import json
import sqlite3
from datetime import date, datetime
from decimal import Decimal

import pytest

from pricor.importing.adapters import session_codec
from pricor.importing.adapters.sqlite_store import MIGRATIONS, SqliteDatabase
from pricor.domain.roles import ColumnRole as R

from .sessions import Flow


@pytest.fixture
def database(tmp_path):
    db = SqliteDatabase(tmp_path / "pricor.db")
    yield db
    db.close()


def _scalar(database, sql, *params):
    with database.transaction() as connection:
        row = connection.execute(sql, params).fetchone()
    return None if row is None else row[0]


def _blob(database, session_id):
    return json.loads(_scalar(database, "select data from sessions where id = ?", session_id))


def _stored_rows(database, session_id):
    return _scalar(database, "select data from session_rows where session_id = ?", session_id)


def _field(node, name):
    return node["f"].get(name)  # a field at its default is left out of the blob


def test_the_blob_carries_neither_rows_nor_result(database):
    flow = Flow(database.sessions)
    session = flow.ready()
    flow.use_case.preview(session.id)  # computes and stores the result cache
    for _ in range(2):  # after add, then after a save
        blob = _blob(database, session.id)
        assert _field(blob, "rows") == {"$t": "tuple", "v": []}
        assert _field(blob, "result") is None
        flow.use_case.set_roles(session.id, {0: R.CODE})
    assert _stored_rows(database, session.id)


def test_the_caller_object_is_not_mutated(database):
    session = Flow().start()
    rows, result = session.rows, session.result
    database.sessions.add(session)
    database.sessions.save(session)
    assert session.rows is rows and session.result is result


def test_rows_are_written_once(database):
    flow = Flow(database.sessions)
    session = flow.start()
    before = _stored_rows(database, session.id)
    flow.use_case.set_roles(session.id, {0: R.CODE})
    flow.use_case.answer(session.id, "currency", "USD")
    assert _stored_rows(database, session.id) == before
    assert database.sessions.get(session.id).rows == session.rows


def test_a_legacy_blob_loads_with_its_rows_and_moves_them_out_on_save(database):
    flow = Flow()
    session = flow.start()
    with database.transaction() as connection:
        connection.execute(
            "insert into sessions (id, data, updated_at) values (?, ?, 'x')",
            (session.id, session_codec.encode(session)),
        )
    assert _stored_rows(database, session.id) is None

    loaded = database.sessions.get(session.id)
    assert loaded.rows == session.rows
    assert repr(loaded.rows) == repr(session.rows)

    database.sessions.save(loaded)
    assert _field(_blob(database, session.id), "rows") == {"$t": "tuple", "v": []}
    assert session_codec.decode_rows(_stored_rows(database, session.id)) == session.rows
    again = database.sessions.get(session.id)
    assert again.rows == session.rows and repr(again.rows) == repr(session.rows)


def test_a_fresh_repository_reads_rows_from_the_table(tmp_path):
    path = tmp_path / "pricor.db"
    first = SqliteDatabase(path)
    session = Flow(first.sessions).start()
    first.close()
    second = SqliteDatabase(path)
    try:
        assert repr(second.sessions.get(session.id).rows) == repr(session.rows)
    finally:
        second.close()


ODD_ROWS = (
    ("00123", None, True, False, 0, -7, 2**70, 1.5, 0.1 + 0.2, 1e300, "  x  ", ""),
    (Decimal("1E+2"), Decimal("855.00"), Decimal("-0.000"), date(2026, 10, 2)),
    (datetime(2026, 10, 1, 8, 30), datetime(2026, 10, 1, 8, 30, 15, 123456)),
    (float("inf"), -float("inf"), "$t", "dict"),
    (),
)


def _round_trip(tmp_path, rows):
    """Store rows, then read them through a fresh connection so no cache is involved."""
    path = tmp_path / "trip.db"
    writer = SqliteDatabase(path)
    writer.sessions.add(dataclasses.replace(Flow().start(), id="trip", rows=rows))
    writer.close()
    reader = SqliteDatabase(path)
    try:
        return reader.sessions.get("trip").rows
    finally:
        reader.close()


def test_cell_types_round_trip_exactly(tmp_path):
    loaded = _round_trip(tmp_path, ODD_ROWS)
    assert loaded == ODD_ROWS
    assert repr(loaded) == repr(ODD_ROWS)
    assert [type(c) for row in loaded for c in row] == [type(c) for row in ODD_ROWS for c in row]


def test_nan_cells_survive(tmp_path):
    assert repr(_round_trip(tmp_path, ((float("nan"),),))) == "((nan,),)"


def test_list_rows_and_list_containers_keep_their_kind():
    for rows in (([1, "a"], (2, Decimal("1.0"))), [(1, "a")], ((1, [2, 3]),)):
        restored = session_codec.decode_rows(session_codec.encode_rows(rows))
        assert repr(restored) == repr(rows)


def test_rows_never_rebuild_foreign_types():
    hostile = '[[{"$t": "dc", "c": "os.path", "f": {}}]]'
    with pytest.raises(session_codec.SessionCodecError):
        session_codec.decode_rows(hostile)


def test_a_schema_6_database_upgrades_to_latest(tmp_path):
    path = tmp_path / "old.db"
    old = SqliteDatabase(path, migrations=MIGRATIONS[:6])
    session = Flow().start()
    with old.transaction() as connection:
        connection.execute(
            "insert into sessions (id, data, updated_at) values (?, ?, 'x')",
            (session.id, session_codec.encode(session)),
        )
    assert old.schema_version() == 6
    old.close()

    upgraded = SqliteDatabase(path)
    try:
        assert upgraded.schema_version() == MIGRATIONS[-1][0]
        assert repr(upgraded.sessions.get(session.id).rows) == repr(session.rows)
    finally:
        upgraded.close()
    with sqlite3.connect(path) as connection:
        assert {row[1] for row in connection.execute("pragma table_info(session_rows)")} == {
            "session_id",
            "data",
        }


def test_add_with_the_same_id_replaces_rows_and_cache(database):
    repository = database.sessions
    base = Flow().start()
    first = dataclasses.replace(base, rows=(("a", 1),))
    second = dataclasses.replace(base, rows=(("b", Decimal("2.50")), ("c", None)))
    repository.add(first)
    assert repository.get(base.id).rows == first.rows
    repository.add(second)
    loaded = repository.get(base.id)
    assert repr(loaded.rows) == repr(second.rows)
    assert _scalar(database, "select count(*) from session_rows") == 1
    # the table agrees with the cache, so a fresh repository sees the same rows
    assert session_codec.decode_rows(_stored_rows(database, base.id)) == second.rows


def test_the_rows_cache_is_bounded(database):
    repository = database.sessions
    base = Flow().start()
    for index in range(6):
        repository.add(dataclasses.replace(base, id=f"s{index}", rows=((index,),)))
    assert len(repository._rows_cache) == 4
    assert repository.get("s0").rows == ((0,),)  # evicted, still readable from the table


def test_a_replacement_rolled_back_inside_an_approval_leaves_the_cached_rows_intact(database):
    flow = Flow(database.sessions)
    session = flow.start()
    original_rows = database.sessions.get(session.id).rows
    replacement = dataclasses.replace(session, rows=(("other", "rows"),))

    with pytest.raises(RuntimeError):
        with database.approval() as transaction:
            transaction.sessions.add(replacement)
            raise RuntimeError("approval failed after the session was replaced")

    assert database.sessions.get(session.id).rows == original_rows


def test_rows_read_inside_a_rolled_back_transaction_are_not_cached(database):
    flow = Flow(database.sessions)
    session = flow.start()
    replacement = dataclasses.replace(session, rows=(("other", "rows"),))

    with pytest.raises(RuntimeError):
        with database.approval() as transaction:
            transaction.sessions.add(replacement)
            assert transaction.sessions.get(session.id).rows == (("other", "rows"),)
            raise RuntimeError("rolled back")

    assert database.sessions.get(session.id).rows == session.rows
