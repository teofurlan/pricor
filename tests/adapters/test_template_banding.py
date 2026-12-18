"""Manual banding: data-row styles of the template repeat cyclically down the exported rows."""

import io
import time
from dataclasses import replace

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.shared.ports.price_history import ImportedRecord
from pricor.shared.ports.template_style import template_style_from_data

from .exports import FULL, sample
from .test_template_table_theme import parts

A, B, C = "FFFFFF", "DDDDDD", "99CCFF"


def banded(path, fills, *, table=False, blank_gap=False):
    """Header Code/Price, then one data row per fill (None: no fill); a fill of `x` makes a noisy row."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Lista"
    sheet.append(["Code", "Price"])
    for number, fill in enumerate(fills, start=2):
        if blank_gap and number == 4:
            sheet.append([None, None])
            continue
        sheet.append(["001", 12.5])
        for column in (1, 2):
            cell = sheet.cell(number, column)
            if fill is not None:
                cell.fill = PatternFill("solid", start_color="FF" + fill, end_color="FF" + fill)
            cell.font = Font(bold=fill == C)
    if table:
        sheet.add_table(Table(
            displayName="T1", ref=f"A1:B{len(fills) + 1}",
            tableStyleInfo=TableStyleInfo(name="TableStyleMedium9", showRowStripes=True),
        ))
    book.save(path)
    return path


def read(path):
    return OpenpyxlTemplateStyleReader().read(path, "Lista", 1, 2)


def fills(style, column=0):
    return [None if s is None else s.fill_color for s in style.column(column).data_band]


@pytest.mark.parametrize(
    ("rows", "expected"),
    [
        ([A], [A]),  # a single data row
        ([A, A, A, A], [A]),  # uniform: period 1
        ([A, B, A, B], [A, B]),
        ([A, B, A], [A, B]),
        ([A, B], [A, B]),  # the usual two sample rows
        ([A, B, C, A, B, C], [A, B, C]),
        ([A, B, C, A], [A, B, C]),
        ([A, B, C], [A]),  # three distinct rows prove no repetition
        ([A, B, A, C], [A]),  # noisy: no period fits
        ([A, B, C, B], [A]),
        ([A, B, A, B, A, B, A, B], [A, B]),  # only six rows are read
    ],
)
def test_period_detection(tmp_path, rows, expected):
    assert fills(read(banded(tmp_path / "t.xlsx", rows))) == expected


def test_band_keeps_columns_in_phase_and_data_is_the_first_row(tmp_path):
    style = read(banded(tmp_path / "t.xlsx", [A, B, A, B]))
    for column in (0, 1):
        assert fills(style, column) == [A, B]
        assert style.column(column).data.fill_color == A


def test_a_blank_row_ends_the_sample(tmp_path):
    # rows 2 and 3 are banded, row 4 is empty, so only two rows are sampled (p = 2)
    assert fills(read(banded(tmp_path / "t.xlsx", [A, B, A, B], blank_gap=True))) == [A, B]


def test_template_without_data_rows_keeps_the_single_empty_row_style(tmp_path):
    style = read(banded(tmp_path / "t.xlsx", []))
    assert len(style.column(0).data_band) == 1


def test_legacy_row_reads_as_a_band_of_one():
    style = template_style_from_data({"columns": [{"index": 0, "data": {"fill_color": "ABCDEF"}}]})
    column = style.column(0)
    assert column.band == () and [s.fill_color for s in column.data_band] == ["ABCDEF"]


def test_stored_band_is_bounded_and_revalidated():
    cell = {"fill_color": "ABCDEF"}
    data = {"index": 0, "band": [cell, {"fill_color": "not-a-colour"}, cell, cell, cell]}
    column = template_style_from_data({"columns": [data]}).column(0)
    assert len(column.data_band) == 3 and column.data.fill_color == "ABCDEF"
    assert [s.fill_color for s in column.data_band] == ["ABCDEF", None, "ABCDEF"]


@pytest.fixture
def make_manager():
    dbs = []

    def build(path):
        db = SqliteDatabase(":memory:")
        dbs.append(db)
        manager = ManageOutputFormat(
            FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
            style_reader=OpenpyxlTemplateStyleReader(),
        )
        manager.upload(path)
        manager.define([("Code", "field:supplier_code", 0), ("Hand", "field:description", None),
                        ("Price", "field:unit_cost_net", 1)])
        return manager

    yield build
    for db in dbs:
        db.close()


def many(count):
    return sample(accepted=[ImportedRecord(n + 2, FULL) for n in range(count)], rejected=[])


def export_sheet(manager, count=7, option="template"):
    fmt = manager.set_file_style(option)
    return load_workbook(io.BytesIO(XlsxExporter().export_formatted(many(count), fmt)))["Products"]


@pytest.mark.parametrize(("rows", "cycle"), [([A, B, A, B], [A, B]), ([A, B, C, A, B, C], [A, B, C])])
def test_export_applies_the_band_on_every_row(make_manager, tmp_path, rows, cycle):
    sheet = export_sheet(make_manager(banded(tmp_path / "t.xlsx", rows)))
    for k in range(7):
        expected = "FF" + cycle[k % len(cycle)]
        assert sheet.cell(row=k + 2, column=1).fill.start_color.rgb == expected  # Code
        assert sheet.cell(row=k + 2, column=3).fill.start_color.rgb == expected  # Price: in phase
        assert sheet.cell(row=k + 2, column=2).fill.fill_type is None  # hand-added column unaffected


def test_uniform_template_keeps_todays_single_style(make_manager, tmp_path):
    sheet = export_sheet(make_manager(banded(tmp_path / "t.xlsx", [A, A, A])), count=4)
    assert {sheet.cell(row=k, column=1).fill.start_color.rgb for k in range(2, 6)} == {"FF" + A}


def test_table_and_banding_combine(make_manager, tmp_path):
    sheet = export_sheet(make_manager(banded(tmp_path / "t.xlsx", [A, B, A, B], table=True)))
    assert len(sheet.tables) == 1 and not sheet.auto_filter.ref
    assert [sheet.cell(row=k + 2, column=1).fill.start_color.rgb for k in range(4)] == [
        "FF" + A, "FF" + B, "FF" + A, "FF" + B,
    ]


def test_template_without_cell_fills_adds_none_under_a_table(make_manager, tmp_path):
    sheet = export_sheet(make_manager(banded(tmp_path / "t.xlsx", [None, None, None], table=True)), count=3)
    assert all(sheet.cell(row=k, column=1).fill.fill_type is None for k in range(2, 5))


def test_standard_option_and_csv_are_unchanged(make_manager, tmp_path):
    manager = make_manager(banded(tmp_path / "t.xlsx", [A, B, A, B]))
    standard = manager.set_file_style("standard")
    content = XlsxExporter().export_formatted(many(5), standard)
    assert parts(XlsxExporter().export_formatted(many(5), replace(standard, template_style=None))) == parts(content)
    template = manager.set_file_style("template")
    assert CsvExporter().export_formatted(many(5), template) == CsvExporter().export_formatted(many(5), standard)


def test_banded_export_of_10k_rows_is_fast_and_shares_style_objects(make_manager, tmp_path):
    manager = make_manager(banded(tmp_path / "t.xlsx", [A, B, A, B]))
    fmt = manager.set_file_style("template")
    started = time.perf_counter()
    content = XlsxExporter().export_formatted(many(10_000), fmt)
    elapsed = time.perf_counter() - started
    assert elapsed < 60  # generous bound; the real figure is a few seconds
    book = load_workbook(io.BytesIO(content))
    styles = book._cell_styles  # band slots, not one style per cell
    assert len(styles) < 40
