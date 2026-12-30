"""The changes to the standard columns survive a restart, in the store and in a signed import."""

import sqlite3

from pricor.importing.adapters.session_codec import decode, encode
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.ports.standard_columns import ColumnChoice, StandardColumns

from .sessions import Flow

CHANGED = StandardColumns().with_choices([
    ColumnChoice("description", True),
    ColumnChoice("supplier_code", True, "Código, año"),
    ColumnChoice("source_row", False),
])


def reopened(db, path):
    db.close()
    return SqliteDatabase(path)


def test_changes_survive_reopening_until_they_are_undone(tmp_path):
    path = tmp_path / "store.db"
    db = SqliteDatabase(path)
    assert db.standard_columns.get() == StandardColumns()
    db.standard_columns.save(CHANGED)
    db = reopened(db, path)
    assert db.standard_columns.get() == CHANGED

    db.standard_columns.save(StandardColumns())
    db = reopened(db, path)
    assert db.standard_columns.get() == StandardColumns()
    db.close()
    with sqlite3.connect(path) as connection:
        assert connection.execute("select count(*) from standard_columns").fetchone() == (0,)


def test_a_signed_import_keeps_the_changes_and_one_without_them_is_stored_as_before():
    session = Flow().approved()
    assert "approved_standard_columns" not in encode(session)  # readable by the previous release
    session.approved_standard_columns = CHANGED
    assert decode(encode(session)).approved_standard_columns == CHANGED
