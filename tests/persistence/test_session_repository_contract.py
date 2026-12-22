"""One contract, every adapter: sessions must come back exactly as they were saved.

The one exception is `result`, a recomputable cache that a store may drop (the SQLite
store does); it is normalized to None before comparing.
"""

import dataclasses
from datetime import datetime

import pytest

from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.session_codec import encode
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.domain.roles import ColumnRole as R
from pricor.shared.ports.import_session import SessionStatus
from pricor.importing.ports.import_session_repository import SessionNotFoundError
from pricor.shared.ports.plan_advisor import ParameterId

from ..application.test_fx_conversion import Harness
from ..session_clock import use_ticking_clock
from .sessions import HEADER, ROWS, Flow


def _stored(session):
    """The session as the contract promises it back: everything but the `result` cache."""
    return dataclasses.replace(session, result=None)


@pytest.fixture(params=["memory", "sqlite"])
def repository(request, tmp_path):
    if request.param == "memory":
        yield InMemoryImportSessionRepository()
        return
    database = SqliteDatabase(tmp_path / "pricor.db")
    yield database.sessions
    database.close()


def test_get_returns_what_the_use_case_added(repository):
    flow = Flow(repository)
    session = flow.start()
    loaded = repository.get(session.id)
    assert _stored(loaded) == _stored(session)
    assert repr(_stored(loaded)) == repr(_stored(session))


def test_unknown_sessions_are_reported(repository):
    with pytest.raises(SessionNotFoundError):
        repository.get("missing")
    flow = Flow()
    with pytest.raises(SessionNotFoundError):
        repository.save(flow.start())


def test_saved_changes_are_visible_to_the_next_get(repository):
    flow = Flow(repository)
    session = flow.start()
    flow.use_case.set_roles(session.id, {0: R.CODE})
    flow.use_case.answer(session.id, "currency", "USD")
    loaded = repository.get(session.id)
    assert loaded.decisions[0].decided_by == "user"
    assert loaded.answers == {ParameterId.CURRENCY: "USD"}
    assert _stored(loaded) == _stored(flow.use_case.get(session.id))


def test_a_full_flow_to_approval_survives_every_step(repository):
    flow = Flow(repository)
    approved = flow.approved()
    loaded = repository.get(approved.id)
    assert loaded.status is SessionStatus.APPROVED
    assert loaded.approved_result == approved.approved_result
    assert loaded.approved_plan == approved.approved_plan
    assert repr(loaded.approved_result) == repr(approved.approved_result)
    preview = flow.use_case.preview(approved.id)
    assert preview.totals["accepted"] == len(approved.approved_result.accepted)


def test_sessions_are_independent(repository):
    flow = Flow(repository)
    first, second = flow.start(), flow.headerless()
    assert repository.get(first.id).supplier_name != repository.get(second.id).supplier_name


def _ids(repository, limit=20):
    return [item.id for item in repository.list_unfinished(limit)]


def test_unfinished_sessions_are_listed_with_what_identifies_them(repository):
    session = Flow(repository).start()

    [item] = repository.list_unfinished(20)

    assert item.id == session.id
    assert item.supplier_name == "Ferreteria Ejemplo"
    assert item.file_name == "lista.xlsx"
    assert item.sheet_name == session.sheet_name
    assert item.status is SessionStatus.QUESTIONS_PENDING
    assert item.mode == "first_import"
    assert datetime.fromisoformat(item.updated_at).utcoffset().total_seconds() == 0


def test_the_most_recently_changed_session_comes_first(repository, monkeypatch):
    use_ticking_clock(monkeypatch)
    flow = Flow(repository)
    first, second, third = flow.start(), flow.start(), flow.start()
    assert _ids(repository) == [third.id, second.id, first.id]

    flow.use_case.answer(first.id, "currency", "ARS")

    assert _ids(repository) == [first.id, third.id, second.id]


def test_approved_sessions_are_not_listed_nor_counted_in_the_limit(repository, monkeypatch):
    use_ticking_clock(monkeypatch)
    flow = Flow(repository)
    older, newer = flow.start(), flow.start()
    flow.approved()

    assert _ids(repository) == [newer.id, older.id]
    assert _ids(repository, limit=1) == [newer.id]


def test_every_unfinished_status_is_reported(repository):
    flow = Flow(repository)
    header = flow.headerless()
    unknown_column = (*HEADER[:3], "Otra")
    roles = Flow(repository, rows=(ROWS[0], unknown_column, *ROWS[2:])).start()
    questions = flow.start()
    ready = flow.ready()
    harness = Harness(None)
    fx = harness.converted_session()
    repository.add(fx)

    listed = {item.id: item.status for item in repository.list_unfinished(20)}
    harness.database.close()

    assert listed == {
        header.id: SessionStatus.HEADER_CHOICE_REQUIRED,
        roles.id: SessionStatus.ROLE_CONFIRMATION_REQUIRED,
        questions.id: SessionStatus.QUESTIONS_PENDING,
        ready.id: SessionStatus.READY_FOR_PREVIEW,
        fx.id: SessionStatus.FX_RATE_REQUIRED,
    }


def test_deleting_an_unapproved_session_removes_it(repository):
    flow = Flow(repository)
    kept, dropped = flow.start(), flow.start()
    repository.get(dropped.id)

    assert repository.delete_unapproved(dropped.id) is True

    assert _ids(repository) == [kept.id]
    with pytest.raises(SessionNotFoundError):
        repository.get(dropped.id)
    with pytest.raises(SessionNotFoundError):
        repository.save(dropped)
    with pytest.raises(SessionNotFoundError):
        repository.delete_unapproved(dropped.id)


def test_an_approved_session_is_never_deleted(repository):
    approved = Flow(repository).approved()

    assert repository.delete_unapproved(approved.id) is False

    assert repository.get(approved.id).approved_result == approved.approved_result


def test_deleting_an_unknown_session_is_reported(repository):
    with pytest.raises(SessionNotFoundError):
        repository.delete_unapproved("missing")


def test_deleting_leaves_no_stored_rows(tmp_path):
    database = SqliteDatabase(tmp_path / "pricor.db")
    try:
        session = Flow(database.sessions).start()
        database.sessions.delete_unapproved(session.id)
        with database.transaction() as connection:
            assert connection.execute("select count(*) from session_rows").fetchone()[0] == 0
    finally:
        database.close()


def test_a_legacy_approved_blob_is_neither_listed_nor_deleted(tmp_path):
    database = SqliteDatabase(tmp_path / "pricor.db")
    try:
        flow = Flow(database.sessions)
        older = flow.start()
        legacy = flow.approved()
        # Before `session_approved_results`, the approval lived only in the blob.
        with database.transaction() as connection:
            connection.execute("delete from session_approved_results")
            connection.execute(
                "update sessions set data = ? where id = ?", (encode(legacy), legacy.id)
            )

        assert _ids(database.sessions, limit=1) == [older.id]
        assert database.sessions.delete_unapproved(legacy.id) is False
        assert database.sessions.get(legacy.id).approved
    finally:
        database.close()


def test_the_unfinished_list_survives_a_restart(tmp_path):
    path = tmp_path / "pricor.db"
    database = SqliteDatabase(path)
    session = Flow(database.sessions).start()
    before = database.sessions.list_unfinished(20)
    database.close()

    reopened = SqliteDatabase(path)
    try:
        assert reopened.sessions.list_unfinished(20) == before
        assert [item.id for item in before] == [session.id]
    finally:
        reopened.close()


def test_sqlite_sessions_survive_reopening_the_file(tmp_path):
    path = tmp_path / "pricor.db"
    database = SqliteDatabase(path)
    session = Flow(database.sessions).ready()
    database.close()

    reopened = SqliteDatabase(path)
    try:
        loaded = reopened.sessions.get(session.id)
        assert _stored(loaded) == _stored(session)
        assert repr(_stored(loaded)) == repr(_stored(session))
    finally:
        reopened.close()
