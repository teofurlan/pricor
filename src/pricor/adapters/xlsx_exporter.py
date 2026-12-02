"""XLSX exporter (openpyxl).

The workbook has a `Products` sheet (contract columns + traceability) and a
`Rejected rows` sheet. Text is always stored as a text cell, never as a
formula, so a supplier's `=...` cannot run; codes, barcodes and original cells
keep leading zeros. Money and rates are numeric cells whose number format shows
their own decimals. A spreadsheet number is an IEEE double, exact up to 15
significant digits: a decimal with more digits is written as text instead of
being rounded silently.
"""

import io
import zipfile
from collections.abc import Sequence
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

from pricor.adapters.export_common import (
    combined_products,
    combined_rejected,
    formatted_product_values,
    product_columns,
    product_headers,
    product_values,
    rejected_header,
    rejected_width,
)
from pricor.ports.exporter import ImportExport
from pricor.ports.output_format import OutputFormat

PRODUCTS_SHEET = "Products"
REJECTED_SHEET = "Rejected rows"
PRODUCTS_SHEET_ES = "Productos"
REJECTED_SHEET_ES = "Filas rechazadas"
MAX_EXACT_DIGITS = 15
MIN_COLUMN_WIDTH = 6
MAX_COLUMN_WIDTH = 60
_HEADER_PADDING = 4  # room for the bold face and the autofilter button
_CELL_PADDING = 2
_HEADER_FONT = Font(bold=True)
_HEADER_FILL = PatternFill("solid", start_color="F2F2F2", end_color="F2F2F2")
_HEADER_BORDER = Border(bottom=Side(style="thin", color="808080"))
_HEADER_ALIGNMENT = Alignment(vertical="center", wrap_text=True)
_TEXT_COLUMNS = frozenset(
    {"supplier_code", "description", "currency", "barcode", "category", "fx_source", "fx_date"}
)


def _products_sheet_name(language: str) -> str:
    return PRODUCTS_SHEET_ES if language == "es" else PRODUCTS_SHEET


def _rejected_sheet_name(language: str) -> str:
    return REJECTED_SHEET_ES if language == "es" else REJECTED_SHEET


def _set_text(sheet: Worksheet, row: int, column: int, text: str) -> None:
    cell = sheet.cell(row=row, column=column, value=text)
    cell.data_type = "s"  # assigning "=..." would otherwise make it a formula
    cell.number_format = "@"


def _set_number(sheet: Worksheet, row: int, column: int, value: Decimal | int) -> None:
    if isinstance(value, Decimal) and len(value.normalize().as_tuple().digits) > MAX_EXACT_DIGITS:
        _set_text(sheet, row, column, format(value, "f"))
        return
    cell = sheet.cell(row=row, column=column, value=value)
    decimals = -value.as_tuple().exponent if isinstance(value, Decimal) else 0
    cell.number_format = "0." + "0" * decimals if decimals > 0 else "0"


def _header(sheet: Worksheet, names: list[str]) -> None:
    for column, name in enumerate(names, start=1):
        _set_text(sheet, 1, column, name)
        cell = sheet.cell(row=1, column=column)
        cell.font = _HEADER_FONT
        cell.fill = _HEADER_FILL
        cell.border = _HEADER_BORDER
        cell.alignment = _HEADER_ALIGNMENT
    sheet.freeze_panes = "A2"


def _display_length(cell) -> int:
    """Characters the cell shows: numbers by their number format, text by its longest line."""
    value = cell.value
    if value is None:
        return 0
    if isinstance(value, (int, Decimal)) and not isinstance(value, bool):
        decimals = len(cell.number_format.partition(".")[2])
        return len(f"{value:.{decimals}f}")
    return max((len(line) for line in str(value).splitlines()), default=0)


def _fit_sheet(sheet: Worksheet) -> None:
    """Column widths from the content (one pass), an autofilter on the header and the data."""
    if sheet.max_column < 1:
        return
    widths = [0] * sheet.max_column
    for row in sheet.iter_rows(min_row=2):
        for index, cell in enumerate(row):
            length = _display_length(cell)
            if length > widths[index]:
                widths[index] = length
    for index, cell in enumerate(sheet[1]):
        width = max(_display_length(cell) + _HEADER_PADDING, widths[index] + _CELL_PADDING)
        letter = get_column_letter(index + 1)
        sheet.column_dimensions[letter].width = min(max(width, MIN_COLUMN_WIDTH), MAX_COLUMN_WIDTH)
    sheet.auto_filter.ref = f"A1:{get_column_letter(sheet.max_column)}{sheet.max_row}"


def _products(sheet: Worksheet, data: ImportExport, output_format: OutputFormat | None = None) -> None:
    keys = tuple(c.name for c in output_format.columns) if output_format else product_columns(data)
    headers = keys if output_format else product_headers(keys, data.language)
    _header(sheet, list(headers))
    for row, item in enumerate(data.accepted, start=2):
        values = (
            formatted_product_values(item.row_number, item.record, output_format)
            if output_format
            else product_values(item.row_number, item.record, keys)
        )
        for column, (key, value) in enumerate(zip(keys, values, strict=True), start=1):
            if value is None:
                continue
            if (isinstance(value, str) if output_format else key in _TEXT_COLUMNS):
                _set_text(sheet, row, column, value)
            else:
                _set_number(sheet, row, column, value)


def _rejected(sheet: Worksheet, data: ImportExport) -> None:
    _header(sheet, rejected_header(data))
    width = rejected_width(data)
    for row, entry in enumerate(data.rejected, start=2):
        sheet.cell(row=row, column=1, value=entry.row_number)
        _set_text(sheet, row, 2, "; ".join(entry.reasons))
        for offset in range(width):
            if offset < len(entry.cells) and entry.cells[offset] != "":
                _set_text(sheet, row, 3 + offset, entry.cells[offset])


def write_table(sheet: Worksheet, header: list[str], rows: list[list[object]]) -> None:
    """Header and rows: strings as text cells, numbers as numeric cells."""
    _header(sheet, header)
    for row, values in enumerate(rows, start=2):
        for column, value in enumerate(values, start=1):
            if value is None or value == "":
                continue
            if isinstance(value, str):
                _set_text(sheet, row, column, value)
            else:
                _set_number(sheet, row, column, value)


def _data_ranges(book: Workbook) -> dict[str, str]:
    """Map `xl/worksheets/sheetN.xml` to its data range (`A2:ColRow`) for sheets with data rows."""
    ranges: dict[str, str] = {}
    for index, sheet in enumerate(book.worksheets, start=1):
        if sheet.max_row >= 2 and sheet.max_column >= 1:
            end_col = get_column_letter(sheet.max_column)
            ranges[f"xl/worksheets/sheet{index}.xml"] = f"A2:{end_col}{sheet.max_row}"
    return ranges


def workbook_bytes(book: Workbook) -> bytes:
    for sheet in book.worksheets:
        _fit_sheet(sheet)
    raw = io.BytesIO()
    book.save(raw)
    ranges = _data_ranges(book)
    if not ranges:
        return raw.getvalue()
    # openpyxl 3.1 does not serialize worksheet.ignored_errors; inject it in OOXML position
    # (after pageMargins, before </worksheet>) so Excel does not flag text-stored codes with
    # green "Number Stored as Text" triangles while keeping leading zeros intact.
    raw.seek(0)
    out = io.BytesIO()
    with zipfile.ZipFile(raw, "r") as zin, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for item in zin.infolist():
            payload = zin.read(item.filename)
            sqref = ranges.get(item.filename)
            if sqref is not None:
                xml = payload.decode("utf-8")
                tag = f'<ignoredErrors><ignoredError sqref="{sqref}" numberStoredAsText="1"/></ignoredErrors>'
                if "</worksheet>" in xml and "<ignoredErrors>" not in xml:
                    xml = xml.replace("</worksheet>", f"{tag}</worksheet>", 1)
                    payload = xml.encode("utf-8")
            zout.writestr(item, payload)
    return out.getvalue()


class XlsxExporter:
    format = "xlsx"
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    extension = ".xlsx"

    def export(self, data: ImportExport) -> bytes:
        book = Workbook()
        products = book.active
        products.title = _products_sheet_name(data.language)
        _products(products, data)
        _rejected(book.create_sheet(_rejected_sheet_name(data.language)), data)
        return workbook_bytes(book)

    def export_formatted(self, data: ImportExport, output_format: OutputFormat) -> bytes:
        if output_format.state != "confirmed":
            return self.export(data)
        book = Workbook()
        products = book.active
        products.title = _products_sheet_name(data.language)
        _products(products, data, output_format)
        _rejected(book.create_sheet(_rejected_sheet_name(data.language)), data)
        return workbook_bytes(book)

    def export_rejected(self, data: ImportExport) -> bytes:
        book = Workbook()
        report = book.active
        report.title = _rejected_sheet_name(data.language)
        _rejected(report, data)
        return workbook_bytes(book)

    def export_combined(self, parts: Sequence[ImportExport], output_format: OutputFormat | None) -> bytes:
        language = "es" if any(part.language == "es" for part in parts) else "en"
        header, rows = combined_products(parts, output_format)
        book = Workbook()
        products = book.active
        products.title = _products_sheet_name(language)
        write_table(products, header, rows)
        return workbook_bytes(book)

    def export_rejected_combined(self, parts: Sequence[ImportExport]) -> bytes:
        language = "es" if any(part.language == "es" for part in parts) else "en"
        header, rows = combined_rejected(parts)
        book = Workbook()
        report = book.active
        report.title = _rejected_sheet_name(language)
        write_table(report, header, rows)
        return workbook_bytes(book)
