"""Capture of the template style at upload, the file_style option and its persistence."""

import json
import zipfile
from decimal import Decimal

import pytest

from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.shared.application.errors import InvalidInputError
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.shared.ports.output_format import OutputFormatNotFoundError
from pricor.shared.ports.spreadsheet import Sheet

from ..adapters.template_styles import styled_template

SOURCES = ["field:supplier_code", "field:unit_cost_net", "field:description", "empty"]


class ExplodingStyleReader:
    def read(self, path, sheet, header_row, columns):
        raise RuntimeError("corrupt style")


def manager_for(db, style_reader=None):
    return ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        style_reader=style_reader or OpenpyxlTemplateStyleReader(),
    )


def csv_template(tmp_path):
    path = tmp_path / "t.csv"
    path.write_text("SKU,Price\n001,12\n", encoding="utf-8")
    return path


@pytest.fixture
def db():
    database = SqliteDatabase(":memory:")
    yield database
    database.close()


def test_xlsx_upload_captures_the_style_with_the_standard_option(db, tmp_path):
    uploaded = manager_for(db).upload(styled_template(tmp_path / "t.xlsx"))
    assert uploaded.file_style == "standard"
    assert uploaded.template_style.column(0).header.font_name == "Arial"
    assert [c.template_index for c in uploaded.columns] == [0, 1, 2, 3]
    assert db.output_format.get() == uploaded


def test_style_is_read_from_the_header_row_of_the_sheet_that_was_read(db, tmp_path):
    uploaded = manager_for(db).upload(styled_template(tmp_path / "t.xlsx", leading_blank_rows=2))
    assert uploaded.template_style.column(0).header.font_name == "Arial"
    assert uploaded.template_style.header_height == 33


def test_csv_template_has_no_captured_style(db, tmp_path):
    assert manager_for(db).upload(csv_template(tmp_path)).template_style is None


def test_pdf_template_has_no_captured_style(db, tmp_path):
    class FakePdf:
        def read_sheet(self, path, sheet=None, **_):
            return Sheet("pdf", (("SKU", "Price"), ("001", "12")))

    path = tmp_path / "t.pdf"
    path.write_bytes(b"%PDF-1.4")
    manager = ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        pdf_reader=FakePdf(), style_reader=ExplodingStyleReader(),
    )
    assert manager.upload(path).template_style is None


def test_a_style_that_cannot_be_read_does_not_fail_the_upload(db, tmp_path):
    uploaded = manager_for(db, ExplodingStyleReader()).upload(styled_template(tmp_path / "t.xlsx"))
    assert uploaded.template_style is None and len(uploaded.columns) == 4


def test_odd_styles_in_the_file_do_not_fail_the_upload(db, tmp_path):
    source = styled_template(tmp_path / "t.xlsx")
    broken = tmp_path / "broken.xlsx"
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(broken, "w") as zout:
        for item in zin.infolist():
            payload = zin.read(item.filename)
            if item.filename == "xl/styles.xml":
                payload = payload.replace(b'sz val="14"', b'sz val="9999999"')
            zout.writestr(item, payload)
    uploaded = manager_for(db).upload(broken)
    assert len(uploaded.columns) == 4  # the style is dropped or bounded, never an error
    if uploaded.template_style is not None:
        assert uploaded.template_style.column(0).header.font_size is None


def test_template_option_needs_a_captured_style_and_a_confirmed_template_column(db, tmp_path):
    manager = manager_for(db)
    with pytest.raises(OutputFormatNotFoundError):
        manager.set_file_style("template")
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    with pytest.raises(InvalidInputError):  # still only proposed
        manager.set_file_style("template")
    manager.confirm(SOURCES)
    assert manager.set_file_style("template").file_style == "template"
    assert db.output_format.get().file_style == "template"
    assert manager.set_file_style("standard").file_style == "standard"
    for bad in ("fancy", None, 1):
        with pytest.raises(InvalidInputError):
            manager.set_file_style(bad)


def test_template_option_is_refused_without_a_style(db, tmp_path):
    manager = manager_for(db)
    manager.upload(csv_template(tmp_path))
    manager.confirm(["field:supplier_code", "field:unit_cost_net"])
    with pytest.raises(InvalidInputError):
        manager.set_file_style("template")


def test_template_option_is_refused_when_no_column_comes_from_the_template(db, tmp_path):
    manager = manager_for(db)
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    manager.define([("Mine", "field:supplier_code", None)])
    stored = db.output_format.get()
    assert stored.template_style is None and stored.file_style == "standard"
    with pytest.raises(InvalidInputError):
        manager.set_file_style("template")


def test_define_keeps_the_style_and_links_columns_to_their_template_column(db, tmp_path):
    manager = manager_for(db)
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    manager.define([("Mine", "field:description", None), ("Price", "field:unit_cost_net", 1)])
    manager.set_file_style("template")
    again = manager.define([("Price", "field:unit_cost_net", 1), ("Extra", "empty", None)])
    assert again.file_style == "template" and again.template_style is not None
    assert [c.template_index for c in again.columns] == [1, None]


def test_new_upload_replaces_the_style_and_resets_the_option_when_it_has_none(db, tmp_path):
    manager = manager_for(db)
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    manager.confirm(SOURCES)
    manager.set_file_style("template")
    kept = manager.upload(styled_template(tmp_path / "again.xlsx"))
    assert kept.file_style == "template" and kept.template_style is not None
    plain = manager.upload(csv_template(tmp_path))
    assert plain.file_style == "standard" and plain.template_style is None


def test_style_option_survives_confirm_and_pricing_changes(db, tmp_path):
    manager = manager_for(db)
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    manager.confirm(SOURCES)
    manager.set_file_style("template")
    after = manager.set_pricing(Decimal("30"), None)
    assert after.file_style == "template" and after.template_style is not None


def test_style_round_trips_through_reopening_and_deleting_removes_it(tmp_path):
    path = tmp_path / "store.db"
    db = SqliteDatabase(path)
    manager = manager_for(db)
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    manager.confirm(SOURCES)
    saved = manager.set_file_style("template")
    db.close()
    db = SqliteDatabase(path)
    assert db.output_format.get() == saved
    assert db.output_format.get().template_style.column(1).width == 18.5
    db.output_format.delete()
    assert db.output_format.get() is None
    db.close()


def test_legacy_rows_read_as_no_style_and_the_standard_option(db):
    legacy = {
        "name": "old.csv", "state": "confirmed",
        "columns": [{
            "index": 0, "name": "SKU", "samples": ["1"],
            "proposal": {"source": "field:supplier_code", "proposed_by": "heuristic", "confidence": 0.9},
            "source": "field:supplier_code", "kind": "code",
        }],
    }
    with db.transaction() as connection:
        connection.execute("insert into output_format (id, data) values (1, ?)", (json.dumps(legacy),))
    stored = db.output_format.get()
    assert stored.file_style == "standard" and stored.template_style is None
    assert stored.columns[0].template_index is None


def test_tampered_stored_style_is_bounded_when_read_back(db):
    row = {
        "name": "x", "state": "confirmed", "file_style": "bogus", "columns": [],
        "template_style": {
            "columns": [{"index": 0, "width": 99999, "header": {"font_size": 99999, "fill_color": "zzz"}}],
        },
    }
    with db.transaction() as connection:
        connection.execute("insert into output_format (id, data) values (1, ?)", (json.dumps(row),))
    stored = db.output_format.get()
    assert stored.file_style == "standard"
    column = stored.template_style.column(0)
    assert column.width is None and column.header.font_size is None and column.header.fill_color is None
