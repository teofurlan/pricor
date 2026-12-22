from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.application.manage_output_format import ManageOutputFormat


def test_proposal_confirmation_replacement_and_deletion_survive_reopening(tmp_path):
    path = tmp_path / "store.db"
    template = tmp_path / "template.csv"
    template.write_text('SKU,Note\n001,"quoted, note"\n', encoding="utf-8")
    db = SqliteDatabase(path)
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())
    proposed = manager.upload(template)
    db.close()
    db = SqliteDatabase(path)
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())
    assert manager.get() == proposed
    confirmed = manager.confirm(["field:supplier_code", "constant:=do not execute"])
    db.close()
    db = SqliteDatabase(path)
    manager = ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())
    assert manager.get() == confirmed
    replacement = tmp_path / "other.csv"
    replacement.write_text("Other\nexample\n", encoding="utf-8")
    uploaded = manager.upload(replacement)
    assert uploaded.name == "other.csv" and uploaded.state == "proposed"
    assert len(uploaded.columns) == 1 and uploaded.columns[0].source is None
    db.close()
    db = SqliteDatabase(path)
    assert db.output_format.get() == uploaded
    db.output_format.delete()
    db.close()
    db = SqliteDatabase(path)
    assert db.output_format.get() is None
    db.close()


def test_pricing_round_trips_and_is_removed_with_the_format():
    from decimal import Decimal

    from pricor.shared.ports.output_format import OutputFormat, Pricing

    db = SqliteDatabase(":memory:")
    db.output_format.save(OutputFormat("t", "proposed", (), Pricing(Decimal("12.5"), 50)))
    assert db.output_format.get().pricing == Pricing(Decimal("12.5"), 50)
    db.output_format.delete()
    assert db.output_format.get() is None
    db.output_format.save(OutputFormat("t", "proposed", ()))
    assert db.output_format.get().pricing == Pricing()
    db.close()


def test_a_row_saved_before_pricing_existed_reads_as_unset():
    import json

    from pricor.shared.ports.output_format import Pricing

    db = SqliteDatabase(":memory:")
    legacy = {"name": "old", "state": "confirmed", "columns": [{
        "index": 0, "name": "SKU", "samples": [],
        "proposal": {"source": "empty", "proposed_by": "user", "confidence": 1.0},
        "source": "empty", "kind": "text",
    }]}
    with db.transaction() as connection:
        connection.execute("insert into output_format (id, data) values (1, ?)", (json.dumps(legacy),))
    result = db.output_format.get()
    assert result.pricing == Pricing()
    assert result.name == "old"
    db.close()


def test_the_vat_rate_round_trips_and_a_row_saved_before_it_reads_as_off():
    import json
    from decimal import Decimal

    from pricor.shared.ports.output_format import OutputFormat, Pricing

    db = SqliteDatabase(":memory:")
    saved = Pricing(Decimal("30"), 50, Decimal("10.5"))
    db.output_format.save(OutputFormat("t", "proposed", (), saved))
    assert db.output_format.get().pricing == saved
    legacy = {"name": "t", "state": "confirmed", "columns": [], "pricing": {"markup_percent": "30", "round_up_to": 50}}
    with db.transaction() as connection:
        connection.execute("update output_format set data = ? where id = 1", (json.dumps(legacy),))
    assert db.output_format.get().pricing == Pricing(Decimal("30"), 50, None)
    db.close()
