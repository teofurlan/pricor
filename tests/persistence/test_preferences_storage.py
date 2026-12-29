from pricor.importing.adapters.sqlite_store import MIGRATIONS, SqliteDatabase


def test_an_older_database_gains_the_preferences_and_keeps_them_after_reopening(tmp_path):
    path = tmp_path / "work.db"
    SqliteDatabase(path, migrations=MIGRATIONS[:10]).close()
    db = SqliteDatabase(path)
    assert db.preferences.csv_delimiter() is None
    db.preferences.save_csv_delimiter("semicolon")
    db.close()
    reopened = SqliteDatabase(path)
    assert reopened.preferences.csv_delimiter() == "semicolon"
    reopened.close()
