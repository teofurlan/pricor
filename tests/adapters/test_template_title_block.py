"""Title block of an XLSX template: the rows above the header, copied above the exported table."""

import io
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.shared.ports.template_style import (
    MAX_TITLE_CELLS,
    MAX_TITLE_MERGES,
    MAX_TITLE_ROWS,
    MAX_TITLE_TEXT,
    CellStyle,
    ConditionalRule,
    DxfStyle,
    MergedRange,
    TableStyle,
    TitleBlock,
    TitleCell,
    template_style_from_data,
    title_block_from_data,
)

from .exports import sample
from .template_styles import styled_template, titled_template
from .test_template_table_theme import define, make_manager, parts, sheet_of

BOLD = {"bold": True, "font_size": 16}


def block(**overrides):
    data = {
        "rows": 2,
        "cells": [
            {"row": 1, "column": 1, "value": "Ferreteria Ejemplo", "style": BOLD},
            {"row": 2, "column": 1, "value": 2026},
            {"row": 2, "column": 3, "style": {"fill_color": "FFCC00"}},
        ],
        "merges": [{"first_row": 1, "first_column": 1, "last_row": 1, "last_column": 4}],
        "heights": [30, None],
    }
    return {**data, **overrides}


# --- port: validation of untrusted data --------------------------------------------------------

def test_valid_block_is_built():
    title = title_block_from_data(block())
    assert title == TitleBlock(
        2,
        (
            TitleCell(1, 1, "Ferreteria Ejemplo", CellStyle(bold=True, font_size=16.0)),
            TitleCell(2, 1, 2026),
            TitleCell(2, 3, None, CellStyle(fill_color="FFCC00")),
        ),
        (MergedRange(1, 1, 1, 4),),
        (30.0, None),
    )


@pytest.mark.parametrize("rows", [0, MAX_TITLE_ROWS + 1, True, "2", None, 1.5])
def test_rows_out_of_range_give_no_block(rows):
    assert title_block_from_data(block(rows=rows)) is None


def test_block_without_cells_or_merges_is_none():
    assert title_block_from_data(block(cells=[], merges=[])) is None
    assert title_block_from_data(block(cells=[{"row": 1, "column": 1}], merges=[])) is None


def test_merge_alone_keeps_the_block():
    title = title_block_from_data(block(cells=[]))
    assert title is not None and title.merges == (MergedRange(1, 1, 1, 4),)


@pytest.mark.parametrize(
    "cell",
    [
        {"row": 0, "column": 1, "value": "x"},
        {"row": 3, "column": 1, "value": "x"},  # below the block
        {"row": 1, "column": 0, "value": "x"},
        {"row": 1, "column": 201, "value": "x"},
        {"row": True, "column": 1, "value": "x"},
        "x",
    ],
)
def test_cells_outside_the_block_are_dropped(cell):
    title = title_block_from_data(block(cells=[cell, {"row": 1, "column": 2, "value": "kept"}]))
    assert [c.value for c in title.cells] == ["kept"]


@pytest.mark.parametrize(
    "value",
    [True, float("nan"), float("inf"), 10 ** 15, "", "a" * (MAX_TITLE_TEXT + 1), "bad\x00text", ["x"], {"a": 1}],
)
def test_unusable_values_are_dropped_but_the_style_stays(value):
    title = title_block_from_data(block(cells=[{"row": 1, "column": 1, "value": value, "style": BOLD}]))
    assert title.cells == (TitleCell(1, 1, None, CellStyle(bold=True, font_size=16.0)),)


def test_text_keeps_line_breaks_and_numbers_keep_their_type():
    cells = [
        {"row": 1, "column": 1, "value": "Lista\nDiciembre"},
        {"row": 1, "column": 2, "value": 12.5},
        {"row": 1, "column": 3, "value": -3},
    ]
    title = title_block_from_data(block(cells=cells))
    assert [c.value for c in title.cells] == ["Lista\nDiciembre", 12.5, -3]
    assert isinstance(title.cells[2].value, int)


def test_text_that_looks_like_a_formula_is_kept_as_plain_text():
    title = title_block_from_data(block(cells=[{"row": 1, "column": 1, "value": "=HYPERLINK(\"x\")"}]))
    assert title.cells[0].value == '=HYPERLINK("x")'  # the exporter writes it as a text cell


def test_duplicate_cells_keep_the_first():
    cells = [{"row": 1, "column": 1, "value": "first"}, {"row": 1, "column": 1, "value": "second"}]
    assert [c.value for c in title_block_from_data(block(cells=cells)).cells] == ["first"]


def test_cells_are_capped():
    cells = [{"row": 1, "column": (i % 200) + 1, "value": str(i)} for i in range(MAX_TITLE_CELLS + 50)]
    title = title_block_from_data(block(rows=MAX_TITLE_ROWS, cells=cells))
    assert len(title.cells) == 200  # one row holds at most 200 distinct columns
    cells = [{"row": r, "column": c, "value": "x"} for r in range(1, 11) for c in range(1, 51)]
    assert len(title_block_from_data(block(rows=MAX_TITLE_ROWS, cells=cells)).cells) == MAX_TITLE_CELLS


@pytest.mark.parametrize(
    "merge",
    [
        {"first_row": 1, "first_column": 1, "last_row": 1, "last_column": 1},  # a single cell
        {"first_row": 2, "first_column": 1, "last_row": 1, "last_column": 3},  # reversed
        {"first_row": 1, "first_column": 1, "last_row": 3, "last_column": 2},  # into the header
        {"first_row": 1, "first_column": 1, "last_row": 1, "last_column": 201},
        {"first_row": 0, "first_column": 1, "last_row": 1, "last_column": 2},
        {"first_row": 1, "first_column": True, "last_row": 1, "last_column": 2},
        "A1:B1",
    ],
)
def test_invalid_merges_are_dropped(merge):
    assert title_block_from_data(block(merges=[merge])).merges == ()


def test_overlapping_merges_keep_the_first():
    merges = [
        {"first_row": 1, "first_column": 1, "last_row": 1, "last_column": 4},
        {"first_row": 1, "first_column": 3, "last_row": 2, "last_column": 5},  # overlaps C1:D1
        {"first_row": 2, "first_column": 1, "last_row": 2, "last_column": 2},
    ]
    assert title_block_from_data(block(merges=merges)).merges == (MergedRange(1, 1, 1, 4), MergedRange(2, 1, 2, 2))


def test_merges_are_capped():
    merges = [{"first_row": 1, "first_column": 2 * i + 1, "last_row": 1, "last_column": 2 * i + 2} for i in range(80)]
    assert len(title_block_from_data(block(merges=merges)).merges) == MAX_TITLE_MERGES


def test_heights_are_bounded_and_padded_to_the_rows():
    assert title_block_from_data(block(rows=3, heights=[500, -1])).heights == (None, None, None)
    assert title_block_from_data(block(rows=2, heights=[20, 25, 30])).heights == (20.0, 25.0)
    assert title_block_from_data(block(heights="x")).heights == (None, None)


def test_template_style_carries_the_title_and_legacy_rows_have_none():
    columns = [{"index": 0, "header": {"bold": True}}]
    assert template_style_from_data({"columns": columns, "title": block()}).title == title_block_from_data(block())
    assert template_style_from_data({"columns": columns}).title is None
    assert template_style_from_data({"columns": columns, "title": "junk"}).title is None


# --- capture ---------------------------------------------------------------------------------

def read(path, header_row=4):
    return OpenpyxlTemplateStyleReader().read(path, "Lista", header_row, 4)


def test_rows_above_the_header_are_captured(tmp_path):
    style = read(titled_template(tmp_path / "t.xlsx"))
    title = style.title
    assert title.rows == 3 and title.heights == (30.0, None, None)
    assert title.merges == (MergedRange(1, 1, 1, 4),)
    store = next(c for c in title.cells if (c.row, c.column) == (1, 1))
    assert store.value == "Ferreteria Ejemplo"
    assert store.style.bold and store.style.font_size == 16 and store.style.fill_color == "FFFF00"
    values = {(c.row, c.column): c.value for c in title.cells}
    assert values[(2, 1)] == "Lista de precios\nDiciembre" and values[(2, 2)] == 2026
    assert values.get((2, 3)) is None and values.get((2, 4)) is None  # formula and date: no value
    # the header and data styles are still read from row 4 and 5
    assert style.column(0).header.font_name == "Arial" and style.column(0).data.font_name == "Courier New"


def test_merged_cells_keep_their_own_style(tmp_path):
    title = read(titled_template(tmp_path / "t.xlsx")).title
    covered = next(c for c in title.cells if (c.row, c.column) == (1, 4))
    assert covered.value is None and covered.style.right.style == "thick"


def test_header_on_the_first_row_has_no_title(tmp_path):
    assert read(styled_template(tmp_path / "t.xlsx"), header_row=1).title is None


def test_leading_blank_rows_are_not_a_title(tmp_path):
    assert read(styled_template(tmp_path / "t.xlsx", leading_blank_rows=3)).title is None


def test_header_too_far_down_has_no_title(tmp_path):
    path = styled_template(tmp_path / "t.xlsx", leading_blank_rows=MAX_TITLE_ROWS + 1)
    book = load_workbook(path)
    book["Lista"]["A1"] = "Far away"
    book.save(path)
    style = read(path, header_row=MAX_TITLE_ROWS + 2)
    assert style.title is None and style.column(0).header.font_name == "Arial"


def test_merge_reaching_the_header_is_not_captured(tmp_path):
    path = titled_template(tmp_path / "t.xlsx")
    book = load_workbook(path)
    book["Lista"].merge_cells("E2:E4")
    book.save(path)
    assert read(path).title.merges == (MergedRange(1, 1, 1, 4),)


def test_title_and_its_merges_survive_the_store_round_trip(tmp_path):
    path = titled_template(tmp_path / "t.xlsx", values=False)
    db, manager = make_manager(path)
    try:
        uploaded = manager.get()
        assert [column.name for column in uploaded.columns] == ["Code", "Price", "Note", "Plain"]
        assert uploaded.template_style.title == read(path).title
        assert uploaded.template_style.title.merges == (MergedRange(1, 1, 1, 4),)
    finally:
        db.close()


def test_hidden_rows_and_columns_above_the_header_are_not_captured(tmp_path):
    path = titled_template(tmp_path / "t.xlsx", values=False)
    book = load_workbook(path)
    sheet = book["Lista"]
    sheet["A3"] = "internal note"
    sheet.row_dimensions[3].hidden = True
    sheet["F2"] = "secret margin"
    sheet.column_dimensions["F"].hidden = True
    sheet.merge_cells("B3:C3")
    book.save(path)
    title = read(path).title
    values = {(c.row, c.column): c.value for c in title.cells}
    assert (3, 1) not in values and (2, 6) not in values
    assert values[(1, 1)] == "Ferreteria Ejemplo" and title.rows == 3
    assert title.merges == (MergedRange(1, 1, 1, 4),)


# --- export ----------------------------------------------------------------------------------

@pytest.fixture
def titled(tmp_path):
    db, manager = make_manager(titled_template(tmp_path / "t.xlsx", values=False))
    yield define(manager)
    db.close()


def with_style(fmt, **changes):
    return replace(fmt, template_style=replace(fmt.template_style, **changes))


def rows_of(sheet, row):
    return [cell.value for cell in sheet[row]]


def test_title_block_is_written_above_the_header(titled):
    content = XlsxExporter().export_formatted(sample(), titled)
    sheet = sheet_of(content)
    assert sheet["A1"].value == "Ferreteria Ejemplo" and sheet["A1"].font.b and sheet["A1"].font.sz == 16
    assert sheet["A1"].fill.start_color.rgb == "FFFFFF00"
    assert [str(merged) for merged in sheet.merged_cells.ranges] == ["A1:D1"]
    assert sheet.row_dimensions[1].height == 30
    assert sheet["A2"].value == "Lista de precios\nDiciembre" and sheet["A2"].font.i
    assert rows_of(sheet, 4) == ["Code", "Price", "Hand", "Note"]
    assert sheet["A4"].font.name == "Arial" and sheet.row_dimensions[4].height == 33
    assert sheet["A5"].value == "00123" and sheet["A5"].font.name == "Courier New"
    assert sheet["B5"].number_format == '#,##0.00 "ARS"'
    assert sheet.freeze_panes == "A5"
    assert sheet.auto_filter.ref == "A4:D6"
    xml = parts(content)["xl/worksheets/sheet1.xml"].decode()
    assert '<ignoredError sqref="A5:D6"' in xml


def test_rejected_sheet_keeps_its_header_on_the_first_row(titled):
    book = load_workbook(io.BytesIO(XlsxExporter().export_formatted(sample(), titled)))
    rejected = book["Rejected rows"]
    assert rejected.freeze_panes == "A2" and rejected["A2"].value == 5 and not rejected.merged_cells.ranges


def test_title_text_does_not_widen_the_columns(titled):
    long = TitleCell(1, 3, "Una nota muy larga que ocupa toda la fila del titulo y mucho mas todavia")
    fmt = with_style(titled, title=replace(titled.template_style.title, cells=(long,), merges=()))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), fmt))
    untitled = sheet_of(XlsxExporter().export_formatted(sample(), with_style(titled, title=None)))
    assert sheet["C1"].value == long.value
    assert sheet.column_dimensions["C"].width == untitled.column_dimensions["C"].width


def test_title_values_are_plain_text_or_numbers(titled):
    cells = (TitleCell(1, 1, '=HYPERLINK("http://x")'), TitleCell(1, 2, 12.5, CellStyle(number_format="0.000")))
    fmt = with_style(titled, title=TitleBlock(1, cells, (), (None,)))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), fmt))
    assert sheet["A1"].data_type == "s" and sheet["A1"].value == '=HYPERLINK("http://x")'
    assert sheet["B1"].value == 12.5 and sheet["B1"].number_format == "0.000"
    assert rows_of(sheet, 2) == ["Code", "Price", "Hand", "Note"] and sheet.freeze_panes == "A3"


def test_table_starts_at_the_header_below_the_title(titled):
    fmt = with_style(titled, table=TableStyle("TableStyleMedium9"))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), fmt))
    assert next(iter(sheet.tables.values())).ref == "A4:D6"
    assert not sheet.auto_filter.ref and sheet.freeze_panes == "A5"
    assert sheet["A1"].value == "Ferreteria Ejemplo"


def test_table_without_data_rows_spans_the_header_and_one_row(titled):
    fmt = with_style(titled, table=TableStyle("TableStyleMedium9"))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(accepted=[], rejected=[]), fmt))
    assert next(iter(sheet.tables.values())).ref == "A4:D5"


def test_conditional_formatting_covers_the_data_rows_below_the_title(titled):
    rule = ConditionalRule("cellIs", (1,), operator="greaterThan", operands=("0",), format=DxfStyle(bold=True))
    fmt = with_style(titled, rules=(rule,))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), fmt))
    assert [str(formatting.sqref) for formatting in sheet.conditional_formatting] == ["B5:B6"]
    empty = sheet_of(XlsxExporter().export_formatted(sample(accepted=[], rejected=[]), fmt))
    assert not list(empty.conditional_formatting)


def test_combined_export_puts_the_title_above_the_supplier_column(titled):
    sheet = sheet_of(XlsxExporter().export_combined([sample(), sample()], titled))
    assert sheet["A1"].value == "Ferreteria Ejemplo" and rows_of(sheet, 4)[1:] == ["Code", "Price", "Hand", "Note"]
    assert sheet.freeze_panes == "A5" and sheet.auto_filter.ref == f"A4:E{4 + 2 * len(sample().accepted)}"


def test_standard_option_and_csv_ignore_the_title(titled):
    standard = replace(titled, file_style="standard")
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), standard))
    assert rows_of(sheet, 1) == ["Code", "Price", "Hand", "Note"] and not sheet.merged_cells.ranges
    assert CsvExporter().export_formatted(sample(), titled) == CsvExporter().export_formatted(sample(), standard)


def test_a_title_cell_without_value_keeps_its_number_format(titled):
    cells = (TitleCell(1, 1, None, CellStyle(number_format="dd/mm/yyyy", bold=True)), TitleCell(1, 2, "Fecha"))
    fmt = with_style(titled, title=TitleBlock(1, cells, (), (None,)))
    sheet = sheet_of(XlsxExporter().export_formatted(sample(), fmt))
    assert sheet["A1"].value is None and sheet["A1"].number_format == "dd/mm/yyyy" and sheet["A1"].font.b
    assert sheet["B1"].number_format == "General"
