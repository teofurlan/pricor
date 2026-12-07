"""Title block of an XLSX template: the rows above the header, copied above the exported table."""

import pytest
from openpyxl import load_workbook

from pricor.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.ports.template_style import (
    MAX_TITLE_CELLS,
    MAX_TITLE_MERGES,
    MAX_TITLE_ROWS,
    MAX_TITLE_TEXT,
    CellStyle,
    MergedRange,
    TitleBlock,
    TitleCell,
    template_style_from_data,
    title_block_from_data,
)

from .template_styles import styled_template, titled_template
from .test_template_table_theme import make_manager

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
