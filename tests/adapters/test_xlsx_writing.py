"""The fast workbook writer must produce the parts openpyxl itself would write."""

import io
import re
import zipfile
from collections.abc import Callable
from datetime import datetime
from decimal import Decimal

import pytest
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font
from openpyxl.worksheet.table import Table

from pricor.shared.adapters.xlsx_writing import _fit_sheet, workbook_bytes, write_table

_IGNORED = re.compile(r"<ignoredErrors>.*?</ignoredErrors>")
TEXTS = [
    "00123", "=1+1", "", " ", "\n", " lead", "trail ", "a\nb", 'q"uo\'te', "<b>&amp;</b>", "ñ€😀", "<sheetData />", "\ttab",
]
NUMBERS = [0, -5, 10**15, Decimal("12.50"), Decimal("0.0000001"), Decimal("1E+3"), Decimal("1234567890123.4567")]


def _parts(content: bytes) -> dict[str, str]:
    """Every part of the workbook. On Windows openpyxl writes `\\n` as `\\r\\n`; XML reads both the same."""
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(set(archive.namelist()))
        return {
            name: _IGNORED.sub("", archive.read(name).decode("utf-8")).replace("\r\n", "\n")
            for name in archive.namelist() if name != "docProps/core.xml"  # the save time
        }


def _assert_same_as_openpyxl(build: Callable[[], Workbook]) -> None:
    """Compare both serializations of the same book; `build` runs twice because saving changes it."""
    reference = build()
    for sheet in reference.worksheets:
        _fit_sheet(sheet)
    slow = io.BytesIO()
    reference.save(slow)
    assert _parts(workbook_bytes(build())) == _parts(slow.getvalue())


def _table_book(rows) -> Workbook:
    book = Workbook()
    write_table(book.active, ["Código", "Precio <neto>"], rows)
    return book


def test_text_and_numbers_match_openpyxl():
    def build() -> Workbook:
        book = _table_book([[text, number] for text in TEXTS for number in NUMBERS])
        book.active["C3"].font = Font(bold=True)  # styled, without a value
        book.active["D3"] = ""  # empty text is still a cell
        return book

    _assert_same_as_openpyxl(build)


def test_titles_heights_tables_and_several_sheets_match_openpyxl():
    def build() -> Workbook:
        book = Workbook()
        sheet = book.active
        sheet.merge_cells("A1:B1")
        sheet["A1"] = "Title"
        sheet.row_dimensions[1].height = 30.5
        sheet.row_dimensions[2].height = 12  # a sized row without cells
        write_table(sheet, ["Code", "Price"], [["1", 2], [None, 3]], top=2)
        sheet.add_table(Table(displayName="Prices", ref="A3:B5"))
        write_table(book.create_sheet("Other"), ["A"], [["x"]])
        book.create_sheet("Empty")
        return book

    _assert_same_as_openpyxl(build)


@pytest.mark.parametrize("kind", ["formula", "date", "bool", "comment", "hyperlink"])
def test_cells_the_fast_path_does_not_know_fall_back_to_openpyxl(kind):
    def build() -> Workbook:
        book = _table_book([["a", 1]])
        cell = book.active["C2"]
        if kind == "comment":
            cell.comment = Comment("note", "someone")
        elif kind == "hyperlink":
            cell.hyperlink = "https://example.com"
        else:
            cell.value = {"formula": "=1+1", "date": datetime(2026, 10, 1), "bool": True}[kind]
        return book

    _assert_same_as_openpyxl(build)


def test_codes_stored_as_text_are_not_flagged_and_stay_text():
    content = workbook_bytes(_table_book([["00123", 1], ["=1+1", 2]]))
    with zipfile.ZipFile(io.BytesIO(content)) as archive:
        xml = archive.read("xl/worksheets/sheet1.xml").decode("utf-8")
    assert '<ignoredError sqref="A2:B3" numberStoredAsText="1"/>' in xml
    sheet = load_workbook(io.BytesIO(content)).active
    assert [(cell.value, cell.data_type) for cell in sheet["A"][1:]] == [("00123", "s"), ("=1+1", "s")]
