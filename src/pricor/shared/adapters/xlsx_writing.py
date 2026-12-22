"""Helpers that write a header + rows table into an openpyxl sheet and serialize a workbook.

Shared by the import export and the price report export: text is always stored as a
text cell (never a formula), numbers as numeric cells, and the sheet gets fitted column
widths, an autofilter and an `ignoredErrors` entry for text-stored codes.
"""

import io
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.compat import safe_string
from openpyxl.drawing.spreadsheet_drawing import SpreadsheetDrawing
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet._writer import WorksheetWriter
from openpyxl.worksheet.worksheet import Worksheet
from openpyxl.writer.excel import ExcelWriter
from openpyxl.xml.functions import Element


MAX_EXACT_DIGITS = 15
MIN_COLUMN_WIDTH = 6
MAX_COLUMN_WIDTH = 60
_HEADER_PADDING = 4  # room for the bold face and the autofilter button
_CELL_PADDING = 2
_ATTRIBUTE_ESCAPES = {'"': "&quot;"}
_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", start_color="F2F2F2", end_color="F2F2F2")
_HEADER_BORDER = Border(bottom=Side(style="thin", color="808080"))
_HEADER_ALIGNMENT = Alignment(vertical="center", wrap_text=True)


@dataclass(frozen=True)
class CellLook:
    """openpyxl style objects built once per template cell style and shared by every cell."""

    font: Font
    fill: PatternFill | None
    border: Border
    alignment: Alignment
    number_format: str | None


@dataclass(frozen=True)
class ColumnLook:
    header: CellLook | None
    band: tuple[CellLook | None, ...]  # data-row looks, applied cyclically down the rows
    width: float | None


def header_row(sheet: Worksheet) -> int:
    """The sheet's header row, read back from the panes `write_header` freezes just below it."""
    frozen = sheet.freeze_panes
    return int(frozen[1:]) - 1 if frozen else 1


def table_width(sheet: Worksheet, header_row: int) -> int:
    """Columns used from the header down: title cells further right do not widen the table."""
    return max((column for row, column in sheet._cells if row >= header_row), default=0)


def apply_look(cell, look: CellLook, *, number_format: bool = False) -> None:
    cell.font = look.font
    if look.fill is not None:
        cell.fill = look.fill
    cell.border = look.border
    cell.alignment = look.alignment
    if number_format and look.number_format is not None:
        cell.number_format = look.number_format


def style_data_cell(cell, look: ColumnLook | None, index: int) -> None:
    """Style the data cell of 0-based data row `index` with the band slot `index % len(band)`."""
    if look is not None:
        slot = look.band[index % len(look.band)]
        if slot is not None:
            apply_look(cell, slot, number_format=cell.data_type == "n")


def set_text(sheet: Worksheet, row: int, column: int, text: str) -> None:
    cell = sheet.cell(row=row, column=column, value=text)
    cell.data_type = "s"  # assigning "=..." would otherwise make it a formula
    cell.number_format = "@"


def set_number(sheet: Worksheet, row: int, column: int, value: Decimal | int) -> None:
    if isinstance(value, Decimal) and len(value.normalize().as_tuple().digits) > MAX_EXACT_DIGITS:
        set_text(sheet, row, column, format(value, "f"))
        return
    cell = sheet.cell(row=row, column=column, value=value)
    decimals = -value.as_tuple().exponent if isinstance(value, Decimal) else 0
    cell.number_format = "0." + "0" * decimals if decimals > 0 else "0"


def write_header(
    sheet: Worksheet, names: list[str], looks: Mapping[int, ColumnLook] | None = None,
    header_height: float | None = None, plain: bool = False, row: int = 1,
) -> None:
    for column, name in enumerate(names, start=1):
        set_text(sheet, row, column, name)
        cell = sheet.cell(row=row, column=column)
        look = looks.get(column) if looks else None
        if look is not None and look.header is not None:
            apply_look(cell, look.header)
            continue
        if plain:  # an Excel table styles its own header
            continue
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _HEADER_BORDER
        cell.alignment = _HEADER_ALIGNMENT
    if header_height:
        sheet.row_dimensions[row].height = header_height
    sheet.freeze_panes = f"A{row + 1}"


def _display_length(cell) -> int:
    """Characters the cell shows: numbers by their number format, text by its longest line."""
    value = cell.value
    if value is None:
        return 0
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        decimals = len(cell.number_format.partition(".")[2])
        return len(f"{value:.{decimals}f}")
    return max((len(line) for line in str(value).splitlines()), default=0)


def _fit_sheet(sheet: Worksheet, fixed: Mapping[int, float] | None = None) -> None:
    """Column widths from the header and data (one pass; `fixed` 1-based columns keep their width),
    an autofilter on the header and the data. A title block above the header is left out."""
    header_at = header_row(sheet)
    columns = table_width(sheet, header_at)
    if columns < 1:
        return
    widths = [0] * columns
    for row in sheet.iter_rows(min_row=header_at + 1, max_col=columns):
        for index, cell in enumerate(row):
            length = _display_length(cell)
            if length > widths[index]:
                widths[index] = length
    for index, cell in enumerate(next(sheet.iter_rows(min_row=header_at, max_row=header_at, max_col=columns))):
        width = max(_display_length(cell) + _HEADER_PADDING, widths[index] + _CELL_PADDING)
        letter = get_column_letter(index + 1)
        if fixed and index + 1 in fixed:
            width = fixed[index + 1]
        else:
            width = min(max(width, MIN_COLUMN_WIDTH), MAX_COLUMN_WIDTH)
        sheet.column_dimensions[letter].width = width
    if not sheet.tables:  # a table brings its own filter
        sheet.auto_filter.ref = f"A{header_at}:{get_column_letter(columns)}{sheet.max_row}"


def write_table(
    sheet: Worksheet, header: list[str], rows: list[list[object]],
    looks: Mapping[int, ColumnLook] | None = None, header_height: float | None = None,
    plain_header: bool = False, top: int = 0,
) -> None:
    """Header on row `top + 1` and rows under it: strings as text cells, numbers as numeric cells."""
    write_header(sheet, header, looks, header_height, plain_header, top + 1)
    first = top + 2
    for row, values in enumerate(rows, start=first):
        for column, value in enumerate(values, start=1):
            if value is None or value == "":
                continue
            if isinstance(value, str):
                set_text(sheet, row, column, value)
            else:
                set_number(sheet, row, column, value)
            if looks:
                style_data_cell(sheet.cell(row=row, column=column), looks.get(column), row - first)


def _row_xml(sheet: Worksheet, number: int, cells: list) -> str | None:
    """One `<row>` exactly as openpyxl serializes it, or `None` if a cell needs openpyxl itself."""
    attributes = {"r": str(number), **dict(sheet.row_dimensions.get(number, {}))}
    parts = ["<row", *(f' {name}="{escape(value, _ATTRIBUTE_ESCAPES)}"' for name, value in attributes.items()), ">"]
    for cell in cells:
        value = cell._value
        if cell._comment is not None or cell.hyperlink is not None or cell.data_type not in ("s", "n"):
            return None
        style = f' s="{cell.style_id}"' if cell.has_style else ""
        if value is None:
            if style:
                parts.append(f'<c r="{cell.coordinate}"{style} t="{cell.data_type}" />')
        elif cell.data_type == "n":
            parts.append(f'<c r="{cell.coordinate}"{style} t="n"><v>{safe_string(value)}</v></c>')
        elif type(value) is not str:
            return None
        elif value == "":
            parts.append(f'<c r="{cell.coordinate}"{style} t="inlineStr" />')
        else:
            space = ' xml:space="preserve"' if value.strip() not in ("", value) else ""
            parts.append(
                f'<c r="{cell.coordinate}"{style} t="inlineStr"><is><t{space}>{escape(value)}</t></is></c>'
            )
    parts.append("</row>")
    return "".join(parts)


class _SheetWriter(WorksheetWriter):
    """Leaves `<sheetData />` in place of the rows and keeps their XML apart.

    openpyxl builds an element tree per cell, which was most of the export time.
    """

    rows_xml: str | None = None

    def write_rows(self) -> None:
        rows = []
        for number, cells in self.rows():
            row = _row_xml(self.ws, number, cells)
            if row is None:
                super().write_rows()
                return
            rows.append(row)
        self.rows_xml = "".join(rows)
        self.xf.send(Element("sheetData"))


def _data_range(sheet: Worksheet) -> str | None:
    """The data range (`A2:ColRow`) of a sheet with data rows."""
    first = header_row(sheet) + 1
    width = table_width(sheet, first - 1)
    return f"A{first}:{get_column_letter(width)}{sheet.max_row}" if sheet.max_row >= first and width >= 1 else None


class _WorkbookWriter(ExcelWriter):
    """openpyxl's writer for sheets without drawings, with faster rows and `ignoredErrors`."""

    def write_worksheet(self, ws: Worksheet) -> None:
        ws._drawing = SpreadsheetDrawing()
        writer = _SheetWriter(ws, io.BytesIO())
        writer.write()
        xml = writer.read().decode("utf-8")
        if writer.rows_xml is not None:
            xml = xml.replace("<sheetData />", f"<sheetData>{writer.rows_xml}</sheetData>", 1)
        sqref = _data_range(ws)
        if sqref is not None:
            # openpyxl 3.1 does not serialize worksheet.ignored_errors; inject it in OOXML position
            # (after pageMargins, before tableParts) so Excel does not flag text-stored codes with
            # green "Number Stored as Text" triangles while keeping leading zeros intact.
            tag = f'<ignoredErrors><ignoredError sqref="{sqref}" numberStoredAsText="1"/></ignoredErrors>'
            anchor = "<tableParts" if "<tableParts" in xml else "</worksheet>"
            xml = xml.replace(anchor, f"{tag}{anchor}", 1)
        ws._rels = writer._rels
        self._archive.writestr(ws.path[1:], xml)
        self.manifest.append(ws)


def workbook_bytes(book: Workbook, fixed_widths: Mapping[str, Mapping[int, float]] | None = None) -> bytes:
    for sheet in book.worksheets:
        _fit_sheet(sheet, (fixed_widths or {}).get(sheet.title))
    out = io.BytesIO()
    book.properties.modified = book.properties.created  # built and saved in one go
    _WorkbookWriter(book, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED)).save()  # closes the archive
    return out.getvalue()
