"""Excel table and theme of an XLSX template: capture at upload, recreation in XLSX exports."""

import base64
import io
import zipfile
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.shared.ports.template_style import (
    MAX_THEME_BYTES,
    TableStyle,
    template_style_from_data,
    theme_from_data,
)

from .exports import sample
from .template_styles import styled_template
from .template_tables import custom_theme, table_template


def read(path):
    return OpenpyxlTemplateStyleReader().read(path, "Lista", 1, 4)


def make_manager(path):
    db = SqliteDatabase(":memory:")
    manager = ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        style_reader=OpenpyxlTemplateStyleReader(),
    )
    manager.upload(path)
    return db, manager


@pytest.fixture
def table_manager(tmp_path):
    db, manager = make_manager(table_template(
        tmp_path / "t.xlsx", theme=custom_theme(), showRowStripes=True, showFirstColumn=True,
    ))
    yield manager
    db.close()


def define(manager, option="template"):
    manager.define([
        ("Code", "field:supplier_code", 0), ("Price", "field:unit_cost_net", 1),
        ("Hand", "field:description", None), ("Note", "field:currency", 2),
    ])
    return manager.set_file_style(option)


def sheet_of(content, name="Products"):
    return load_workbook(io.BytesIO(content))[name]


def parts(content):
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        return {n: archive.read(n) for n in archive.namelist() if n != "docProps/core.xml"}


# --- capture ---------------------------------------------------------------------------------

def test_built_in_table_style_and_options_are_captured(tmp_path):
    style = read(table_template(
        tmp_path / "t.xlsx", style="TableStyleLight15", showRowStripes=False, showColumnStripes=True,
        showFirstColumn=True, showLastColumn=True,
    ))
    assert style.table == TableStyle("TableStyleLight15", False, True, True, True, False)


def test_totals_row_is_recorded(tmp_path):
    path = table_template(tmp_path / "t.xlsx", ref="A1:D3")
    book = load_workbook(path)
    book["Lista"].tables["Lista1"].totalsRowCount = 1
    book.save(path)
    assert read(path).table.totals_row is True


@pytest.mark.parametrize(
    "name", ["MyCustomStyle", "TableStyleMedium29", "TableStyleLight22", "TableStyleDark12", "tablestylemedium9"]
)
def test_custom_or_out_of_range_style_names_are_ignored(tmp_path, name):
    style = read(table_template(tmp_path / "t.xlsx", style=name))
    assert style is not None and style.table is None


def test_table_without_style_info_is_ignored(tmp_path):
    assert read(table_template(tmp_path / "t.xlsx", style=None)).table is None


@pytest.mark.parametrize("ref", ["A2:D3", "B1:D2", "A1:C2"])
def test_misaligned_table_is_ignored(tmp_path, ref):
    assert read(table_template(tmp_path / "t.xlsx", ref=ref)).table is None


def test_template_without_a_table_captures_none(tmp_path):
    assert read(styled_template(tmp_path / "t.xlsx")).table is None


def test_theme_is_kept_as_base64(tmp_path):
    style = read(table_template(tmp_path / "t.xlsx", theme=custom_theme()))
    assert base64.b64decode(style.theme) == custom_theme()


BAD_THEMES = {
    "doctype": b'<!DOCTYPE x [<!ENTITY e "boom">]><a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"/>',
    "wrong root": b'<theme xmlns="urn:other"/>',
    "malformed": b"<a:theme",
    "oversize": b'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
    + b" " * MAX_THEME_BYTES + b"</a:theme>",
}


@pytest.mark.parametrize("theme", BAD_THEMES.values(), ids=BAD_THEMES.keys())
def test_unusable_theme_is_dropped_without_failing_the_upload(tmp_path, theme):
    db, manager = make_manager(table_template(tmp_path / "t.xlsx", theme=theme))
    try:
        style = manager.get().template_style
        assert style is not None and style.theme is None and style.table is not None
    finally:
        db.close()


def test_theme_validator_rejects_bad_input():
    assert theme_from_data("not base64!!") is None
    assert theme_from_data(None) is None
    assert theme_from_data(base64.b64encode(custom_theme()).decode()) is not None


def test_legacy_row_reads_as_no_table_and_no_theme():
    legacy = template_style_from_data({"columns": [{"index": 0}]})
    assert legacy.table is None and legacy.theme is None


def test_invalid_stored_table_and_theme_are_dropped_on_read():
    stored = template_style_from_data({
        "columns": [{"index": 0}], "table": {"name": 'Evil"/>'}, "theme": "AAAA",
    })
    assert stored.table is None and stored.theme is None


def test_table_and_theme_survive_the_store_round_trip(table_manager):
    style = table_manager.get().template_style
    assert style.table == TableStyle("TableStyleMedium9", True, False, True, False, False)
    assert base64.b64decode(style.theme) == custom_theme()


# --- export ----------------------------------------------------------------------------------

def test_template_export_recreates_the_table_and_theme(table_manager):
    fmt = define(table_manager)
    content = XlsxExporter().export_formatted(sample(), fmt)
    book = load_workbook(io.BytesIO(content))
    sheet = book["Products"]
    assert list(sheet.tables) == ["Products"]
    table = sheet.tables["Products"]
    assert table.ref == f"A1:D{1 + len(sample().accepted)}"
    info = table.tableStyleInfo
    assert (info.name, info.showRowStripes, info.showColumnStripes, info.showFirstColumn, info.showLastColumn) == (
        "TableStyleMedium9", True, False, True, False,
    )
    assert not sheet.auto_filter.ref
    assert sheet.freeze_panes == "A2"
    archive = parts(content)
    assert archive["xl/theme/theme1.xml"] == custom_theme()
    assert any(name.startswith("xl/tables/table") for name in archive)
    assert book.loaded_theme == custom_theme()
    # the rejected sheet keeps the standard look and has no table
    assert not book["Rejected rows"].tables and book["Rejected rows"].auto_filter.ref


def test_table_leaves_template_headers_styled_and_hand_added_columns_plain(table_manager):
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), define(table_manager)))
    assert sheet["A1"].font.name == "Arial" and sheet["A1"].fill.start_color.rgb == "FFFFCC00"
    hand = sheet["C1"]
    assert hand.fill.fill_type is None and hand.font.b is not True
    assert sheet["A2"].font.name == "Courier New" and sheet["B2"].number_format == '#,##0.00 "ARS"'


def test_standard_option_ignores_table_and_theme(table_manager):
    fmt = define(table_manager, "standard")
    content = XlsxExporter().export_formatted(sample(), fmt)
    sheet = sheet_of(content)
    assert not sheet.tables and sheet.auto_filter.ref and sheet["A1"].fill.start_color.rgb.endswith("F2F2F2")
    unstyled = replace(fmt, template_style=None)
    assert parts(XlsxExporter().export_formatted(sample(), unstyled)) == parts(content)
    assert b"00AA55" not in parts(content)["xl/theme/theme1.xml"]


def test_csv_is_unchanged_by_table_and_theme(table_manager):
    standard = define(table_manager, "standard")
    template = table_manager.set_file_style("template")
    assert CsvExporter().export_formatted(sample(), template) == CsvExporter().export_formatted(sample(), standard)


def test_combined_export_has_one_valid_table(table_manager):
    fmt = define(table_manager)
    sheet = sheet_of(XlsxExporter().export_combined([sample(), sample()], fmt))
    assert len(sheet.tables) == 1
    table = next(iter(sheet.tables.values()))
    assert table.displayName.isidentifier() and table.ref == f"A1:E{1 + 2 * len(sample().accepted)}"
    assert not sheet.auto_filter.ref
    assert sheet["A1"].fill.fill_type is None  # supplier column: no Pricor fill under a table


def test_combined_header_collision_with_the_supplier_column_skips_the_table(table_manager):
    table_manager.define([("Supplier", "field:supplier_code", 0), ("Price", "field:unit_cost_net", 1)])
    fmt = table_manager.set_file_style("template")
    sheet = sheet_of(XlsxExporter().export_combined([sample()], fmt))
    assert [c.value for c in sheet[1]][1] == "Supplier"
    assert not sheet.tables and sheet.auto_filter.ref


def test_export_without_data_rows_opens_cleanly(table_manager):
    fmt = define(table_manager)
    sheet = sheet_of(XlsxExporter().export_formatted(sample(accepted=[], rejected=[]), fmt))
    assert next(iter(sheet.tables.values())).ref == "A1:D2"
    assert [c.value for c in sheet[1]] == ["Code", "Price", "Hand", "Note"]


def test_ignored_errors_precede_table_parts(table_manager):
    content = XlsxExporter().export_formatted(sample(), define(table_manager))
    xml = parts(content)["xl/worksheets/sheet1.xml"].decode()
    assert xml.index("<ignoredErrors>") < xml.index("<tableParts")
