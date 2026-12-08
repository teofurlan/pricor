"""XLSX exports that reproduce the captured template style per column."""

import csv
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.domain.contract import ContractRecord
from pricor.shared.ports.exporter import ImportExport
from pricor.shared.ports.price_history import ImportedRecord

from .exports import sample
from .template_styles import styled_template


@pytest.fixture
def manager(tmp_path):
    db = SqliteDatabase(":memory:")
    manager = ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        style_reader=OpenpyxlTemplateStyleReader(),
    )
    manager.upload(styled_template(tmp_path / "t.xlsx"))
    yield manager
    db.close()


def products(content):
    return load_workbook(io.BytesIO(content))["Products"]


def define(manager, option):
    # template columns 0 (Code), 1 (Price), 2 (Note) and a hand-added column
    manager.define([
        ("Code", "field:supplier_code", 0), ("Price", "field:unit_cost_net", 1),
        ("Hand", "field:description", None), ("Note", "field:currency", 2),
    ])
    return manager.set_file_style(option) if option == "template" else manager.get()


def test_template_style_is_reproduced_per_column_for_the_standard_export_path(manager):
    fmt = define(manager, "template")
    sheet = products(XlsxExporter().export_formatted(sample(), fmt))
    head, first = sheet[1], sheet[2]
    assert (head[0].font.name, head[0].font.sz, head[0].font.b, head[0].font.i) == ("Arial", 14, True, True)
    assert head[0].font.u == "single" and head[0].font.color.rgb == "FF112233"
    assert head[0].fill.start_color.rgb == "FFFFCC00"
    assert head[0].border.bottom.style == "medium" and head[0].border.left.style == "thin"
    assert head[0].alignment.horizontal == "center" and head[0].alignment.wrap_text is True
    assert (first[0].font.name, first[0].font.sz) == ("Courier New", 9)
    assert first[0].font.color.rgb.endswith("FF0000")  # indexed red, resolved to RGB
    assert head[1].fill.start_color.rgb == "FF0000FF"
    assert first[1].fill.start_color.rgb == "FFEEEEEE" and first[1].alignment.horizontal == "right"
    assert first[1].number_format == '#,##0.00 "ARS"'
    assert sheet.column_dimensions["A"].width == 30 and sheet.column_dimensions["B"].width == 18.5
    assert sheet.row_dimensions[1].height == 33
    assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref.startswith("A1:")
    assert sheet.cell(row=3, column=2).fill.start_color.rgb == "FFEEEEEE"  # every data row


def test_hand_added_columns_keep_the_pricor_presentation(manager):
    sheet = products(XlsxExporter().export_formatted(sample(), define(manager, "template")))
    hand = sheet.cell(row=1, column=3)
    assert hand.font.b is True and hand.fill.start_color.rgb.endswith("F2F2F2")
    assert sheet.cell(row=2, column=3).font.name != "Courier New"


def test_theme_colour_of_the_template_is_applied_as_rgb(manager):
    sheet = products(XlsxExporter().export_formatted(sample(), define(manager, "template")))
    note = sheet.cell(row=1, column=4)
    assert note.font.b is True and note.font.color.type == "rgb" and note.font.color.rgb.endswith("000000")


def test_standard_option_is_exactly_the_pricor_presentation(manager):
    fmt = define(manager, "standard")
    plain = XlsxExporter().export_formatted(sample(), fmt)
    sheet = products(plain)
    assert sheet["A1"].font.name != "Arial" and sheet["A1"].fill.start_color.rgb.endswith("F2F2F2")
    assert sheet.row_dimensions[1].height is None
    assert sheet["B2"].number_format == "0.00"
    from dataclasses import replace

    unstyled = replace(fmt, template_style=None, file_style="standard")
    assert _content_parts(XlsxExporter().export_formatted(sample(), unstyled)) == _content_parts(plain)


def _content_parts(data: bytes) -> dict[str, bytes]:
    """Every part of the workbook except `docProps/core.xml`, which stamps the creation time."""
    import io
    import zipfile

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist() if name != "docProps/core.xml"}


def test_template_option_without_captured_style_falls_back_to_pricor(manager):
    from dataclasses import replace

    fmt = replace(define(manager, "template"), template_style=None)
    assert products(XlsxExporter().export_formatted(sample(), fmt))["A1"].font.name != "Arial"


def test_csv_is_unaffected_by_the_template_style(manager):
    standard = define(manager, "standard")
    template = manager.set_file_style("template")
    assert CsvExporter().export_formatted(sample(), template) == CsvExporter().export_formatted(sample(), standard)
    rows = list(csv.reader(io.StringIO(CsvExporter().export_formatted(sample(), template).decode("utf-8-sig"))))
    assert rows[0] == ["Code", "Price", "Hand", "Note"]


def test_combined_export_offsets_the_template_columns_by_the_supplier_column(manager):
    fmt = define(manager, "template")
    content = XlsxExporter().export_combined([sample(), sample()], fmt)
    sheet = products(content)
    assert sheet["A1"].fill.start_color.rgb.endswith("F2F2F2")  # supplier column: Pricor style
    assert sheet["B1"].font.name == "Arial" and sheet["B2"].font.name == "Courier New"
    assert sheet["C2"].fill.start_color.rgb == "FFEEEEEE"
    assert sheet.column_dimensions["B"].width == 30 and sheet.column_dimensions["C"].width == 18.5
    assert sheet.row_dimensions[1].height == 33


def test_standard_export_without_format_never_uses_the_template_style(manager):
    define(manager, "template")
    sheet = products(XlsxExporter().export(sample()))
    assert sheet["A1"].font.name != "Arial"


def test_rejected_sheet_keeps_the_pricor_style(manager):
    fmt = define(manager, "template")
    rejected = load_workbook(io.BytesIO(XlsxExporter().export_formatted(sample(), fmt)))["Rejected rows"]
    assert rejected["A1"].font.name != "Arial" and rejected["A1"].fill.start_color.rgb.endswith("F2F2F2")


def test_many_rows_share_style_objects(manager):
    fmt = define(manager, "template")
    records = [ImportedRecord(row, ContractRecord(f"C{row}", "x", Decimal("1.5"), "ARS")) for row in range(2, 3002)]
    data = ImportExport("Alfa", tuple(records), (), ("a",))
    book = load_workbook(io.BytesIO(XlsxExporter().export_formatted(data, fmt)))
    sheet = book["Products"]
    assert sheet.max_row == 3001
    assert sheet.cell(row=3001, column=2).fill.start_color.rgb == "FFEEEEEE"
    assert len(book._fonts) < 20 and len(book._fills) < 20
