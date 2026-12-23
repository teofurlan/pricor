"""Links made by hand between a supplier's codes and the store's products."""

import pytest

from pricor.domain.store_match import StoreLink
from pricor.importing.adapters.sqlite_store import MIGRATIONS, SqliteDatabase

S, L = (("Talle", "S"),), (("Talle", "L"),)


@pytest.fixture
def db():
    database = SqliteDatabase(":memory:")
    yield database
    database.close()


def test_links_are_kept_per_supplier_and_survive_a_restart(tmp_path):
    path = tmp_path / "pricor.db"
    database = SqliteDatabase(path)
    database.store_links.replace("Acme  SA", "00123", [("remera", S), ("pinza", ())])
    database.store_links.replace("Otro", "00123", [("remera", S)])
    database.close()

    database = SqliteDatabase(path)
    assert set(database.store_links.list("acme sa")) == {
        StoreLink("00123", "remera", S), StoreLink("00123", "pinza", ()),
    }  # fmt: skip
    assert database.store_links.list("Otro") == (StoreLink("00123", "remera", S),)
    assert database.store_links.list("Nadie") == ()
    database.close()


def test_replacing_changes_only_that_code_and_nothing_left_removes_it(db):
    db.store_links.replace("Acme", "A1", [("remera", S)])
    db.store_links.replace("Acme", "B1", [("pinza", ())])
    db.store_links.replace("Acme", "a1", [("remera", L)])
    assert set(db.store_links.list("Acme")) == {StoreLink("a1", "remera", L), StoreLink("B1", "pinza", ())}

    db.store_links.replace("Acme", "A1", [])
    assert db.store_links.list("Acme") == (StoreLink("B1", "pinza", ()),)


def test_an_item_has_one_code_so_linking_it_again_moves_it(db):
    db.store_links.replace("Acme", "A1", [("remera", S), ("remera", L)])
    db.store_links.replace("Acme", "B1", [("remera", S)])

    assert set(db.store_links.list("Acme")) == {StoreLink("A1", "remera", L), StoreLink("B1", "remera", S)}


def test_a_database_from_before_the_links_is_upgraded(tmp_path):
    path = tmp_path / "pricor.db"
    SqliteDatabase(path, [entry for entry in MIGRATIONS if entry[0] < 10]).close()
    database = SqliteDatabase(path)
    database.store_links.replace("Acme", "A1", [("pinza", ())])

    assert database.store_links.list("Acme") == (StoreLink("A1", "pinza", ()),)
    database.close()
