"""XLSX exporter (openpyxl).

The workbook has a `Products` sheet (contract columns + traceability) and a
`Rejected rows` sheet. Text is always stored as a text cell, never as a
formula, so a supplier's `=...` cannot run; codes, barcodes and original cells
keep leading zeros. Money and rates are numeric cells whose number format shows
their own decimals. A spreadsheet number is an IEEE double, exact up to 15
significant digits: a decimal with more digits is written as text instead of
being rounded silently.
"""

import base64
import re
from collections.abc import Mapping, Sequence

from openpyxl import Workbook
from openpyxl.formatting.rule import ColorScale, DataBar, FormatObject, IconSet, Rule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.numbers import NumberFormat
from openpyxl.styles.table import TableStyle as WorkbookTableStyle
from openpyxl.styles.table import TableStyleElement, TableStyleList
from openpyxl.utils import get_column_letter
from openpyxl.cell.cell import MergedCell
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.worksheet.worksheet import Worksheet

from pricor.export.adapters.export_common import (
    combined_products,
    combined_rejected,
    formatted_product_values,
    product_columns,
    product_headers,
    product_values,
    rejected_header,
    rejected_width,
)
from pricor.export.adapters.reason_text import join_reasons
from pricor.shared.ports.exporter import ImportExport
from pricor.shared.ports.output_format import OutputFormat
from pricor.shared.ports.template_style import (
    FILE_STYLE_TEMPLATE,
    BorderSide,
    CellStyle,
    ConditionalRule,
    DxfStyle,
    RulePoint,
    TableStyle,
    TemplateStyle,
    TitleBlock,
)
from pricor.shared.adapters.xlsx_writing import (
    CellLook,
    ColumnLook,
    apply_look,
    header_row,
    set_number,
    set_text,
    style_data_cell,
    table_width,
    workbook_bytes,
    write_header,
    write_table,
)

PRODUCTS_SHEET = "Products"
REJECTED_SHEET = "Rejected rows"
PRODUCTS_SHEET_ES = "Productos"
REJECTED_SHEET_ES = "Filas rechazadas"
_TEXT_COLUMNS = frozenset(
    {"supplier_code", "description", "currency", "barcode", "category", "fx_source", "fx_date"}
)


def _argb(color: str | None) -> str | None:
    return None if color is None else f"FF{color}"


def _side(side: BorderSide | None) -> Side:
    return Side() if side is None else Side(style=side.style, color=_argb(side.color))


def _look(style: CellStyle | None) -> CellLook | None:
    if style is None:
        return None
    return CellLook(
        Font(
            name=style.font_name, size=style.font_size, bold=style.bold, italic=style.italic,
            underline=style.underline, color=_argb(style.font_color),
        ),
        PatternFill("solid", start_color=_argb(style.fill_color), end_color=_argb(style.fill_color))
        if style.fill_color else None,
        Border(left=_side(style.left), right=_side(style.right), top=_side(style.top), bottom=_side(style.bottom)),
        Alignment(horizontal=style.horizontal, vertical=style.vertical, wrap_text=style.wrap_text),
        None if style.number_format in (None, "General") else style.number_format,
    )


def _template_looks(output_format: OutputFormat | None, offset: int = 0) -> Mapping[int, ColumnLook]:
    """Look per 1-based sheet column for the output columns that come from a template column.

    Empty unless the format asks for the template style and has a captured one. `offset` is the
    number of leading columns the sheet adds before the output columns (the combined supplier).
    """
    if output_format is None or output_format.file_style != FILE_STYLE_TEMPLATE or output_format.template_style is None:
        return {}
    cache: dict[int, ColumnLook] = {}
    looks: dict[int, ColumnLook] = {}
    for position, column in enumerate(output_format.columns):
        if column.template_index is None:
            continue
        if column.template_index not in cache:
            captured = output_format.template_style.column(column.template_index)
            if captured is None:
                continue
            cache[column.template_index] = ColumnLook(
                _look(captured.header), tuple(_look(style) for style in captured.data_band),
                captured.width if captured.width and captured.width > 0 else None,
            )
        looks[position + offset + 1] = cache[column.template_index]
    return looks


def _template_style(output_format: OutputFormat | None) -> TemplateStyle | None:
    if output_format is None or output_format.file_style != FILE_STYLE_TEMPLATE:
        return None
    return output_format.template_style


def _table_style(output_format: OutputFormat | None) -> TableStyle | None:
    style = _template_style(output_format)
    return None if style is None else style.table


def _apply_theme(book: Workbook, output_format: OutputFormat | None) -> None:
    """Write the template's theme so theme-based colours render with its palette."""
    style = _template_style(output_format)
    if style is not None and style.theme:
        book.loaded_theme = base64.b64decode(style.theme)


def _title_block(output_format: OutputFormat | None) -> TitleBlock | None:
    style = _template_style(output_format)
    return None if style is None else style.title


def _write_title(sheet: Worksheet, title: TitleBlock | None) -> int:
    """The template's title block from row 1, verbatim; returns the rows it takes (0 without one).

    Ranges are merged first: merging replaces the covered cells, so styling them before would be
    lost. Text is always a text cell and numbers keep the template's number format.
    """
    if title is None:
        return 0
    for merged in title.merges:
        sheet.merge_cells(
            start_row=merged.first_row, start_column=merged.first_column,
            end_row=merged.last_row, end_column=merged.last_column,
        )
    for item in title.cells:
        cell = sheet.cell(row=item.row, column=item.column)
        if item.value is not None and not isinstance(cell, MergedCell):
            cell.value = item.value
            if isinstance(item.value, str):
                cell.data_type = "s"  # assigning "=..." would otherwise make it a formula
        look = _look(item.style)
        if look is not None:
            apply_look(cell, look, number_format=not isinstance(item.value, str))  # a formula's cell keeps its format
    for number, height in enumerate(title.heights, start=1):
        if height:
            sheet.row_dimensions[number].height = height
    return title.rows


def _table_name(book: Workbook, sheet: Worksheet) -> str:
    base = re.sub(r"\W", "_", sheet.title) or "Table"
    if not (base[0].isalpha() or base[0] == "_"):
        base = f"_{base}"
    taken = {name.lower() for worksheet in book.worksheets for name in worksheet.tables}
    name, number = base, 1
    while name.lower() in taken:
        number += 1
        name = f"{base}_{number}"
    return name


_DXF_NUMBER_FORMAT_ID = 164


def _dxf(style: DxfStyle) -> DifferentialStyle:
    border = Border(
        left=_side(style.left), right=_side(style.right), top=_side(style.top), bottom=_side(style.bottom),
        horizontal=_side(style.horizontal), vertical=_side(style.vertical),
    )
    has_font = any((style.font_name, style.font_size, style.bold, style.italic, style.underline, style.font_color))
    has_border = any((style.left, style.right, style.top, style.bottom, style.horizontal, style.vertical))
    return DifferentialStyle(
        font=Font(
            name=style.font_name, size=style.font_size, bold=style.bold or None, italic=style.italic or None,
            underline=style.underline, color=_argb(style.font_color),
        ) if has_font else None,
        fill=PatternFill("solid", start_color=_argb(style.fill_color), end_color=_argb(style.fill_color))
        if style.fill_color else None,
        border=border if has_border else None,
        numFmt=NumberFormat(numFmtId=_DXF_NUMBER_FORMAT_ID, formatCode=style.number_format)
        if style.number_format else None,
    )


def _define_custom_style(book: Workbook, style: TableStyle) -> None:
    """Add a custom table style to the workbook: its formats are appended to the differential
    styles and each element's `dxfId` is remapped to the position the format got there."""
    styles = book._table_styles
    if not isinstance(styles, TableStyleList) or any(s.name == style.name for s in styles.tableStyle):
        return
    elements = [
        TableStyleElement(type=element.type, size=element.size, dxfId=book._differential_styles.add(_dxf(element.format)))
        for element in style.elements
        if element.format is not None
    ]
    styles.tableStyle = [*styles.tableStyle, WorkbookTableStyle(name=style.name, table=True, pivot=False, tableStyleElement=elements)]


def _usable_table(output_format: OutputFormat | None, headers: Sequence[str]) -> TableStyle | None:
    """The template's table style, unless the headers are not unique non-empty text (Excel would repair)."""
    style = _table_style(output_format)
    keys = {header.lower() for header in headers if header}
    return style if style is not None and headers and len(keys) == len(headers) == sum(map(bool, headers)) else None


def _add_table(book: Workbook, sheet: Worksheet, style: TableStyle) -> None:
    """An Excel table over the header and every data row (the sheet's own autofilter is skipped).

    A table without data rows spans the header and one empty row, as Excel represents it.
    """
    header_at = header_row(sheet)
    table = Table(
        displayName=_table_name(book, sheet),
        ref=f"A{header_at}:{get_column_letter(table_width(sheet, header_at))}{max(sheet.max_row, header_at + 1)}",
    )
    table.tableStyleInfo = TableStyleInfo(
        name=style.name, showRowStripes=style.row_stripes, showColumnStripes=style.column_stripes,
        showFirstColumn=style.first_column, showLastColumn=style.last_column,
    )
    if style.custom:
        _define_custom_style(book, style)
    sheet.add_table(table)


def _number_text(value: float) -> str:
    return str(int(value)) if value == int(value) else repr(value)


def _points(points: Sequence[RulePoint]) -> list[FormatObject]:
    return [
        FormatObject(
            type=point.type, val=None if point.value is None else _number_text(point.value),
            gte=None if point.gte else False,
        )
        for point in points
    ]


def _rule(rule: ConditionalRule) -> Rule:
    """An openpyxl rule rebuilt from stored data; the template's XML is never copied."""
    stop = True if rule.stop_if_true else None
    dxf = _dxf(rule.format) if rule.format is not None else None
    if rule.kind == "cellIs":
        return Rule(type="cellIs", operator=rule.operator, formula=list(rule.operands), dxf=dxf, stopIfTrue=stop)
    if rule.kind == "colorScale":
        scale = ColorScale(cfvo=_points(rule.points), color=[Color(rgb=_argb(c)) for c in rule.colors])
        return Rule(type="colorScale", colorScale=scale, stopIfTrue=stop)
    if rule.kind == "dataBar":
        bar = DataBar(
            cfvo=_points(rule.points), color=Color(rgb=_argb(rule.colors[0])),
            showValue=None if rule.show_value else False,
        )
        return Rule(type="dataBar", dataBar=bar, stopIfTrue=stop)
    if rule.kind == "iconSet":
        icons = IconSet(
            iconSet=rule.icon_set, cfvo=_points(rule.points), showValue=None if rule.show_value else False,
            reverse=True if rule.reverse else None,
        )
        return Rule(type="iconSet", iconSet=icons, stopIfTrue=stop)
    if rule.kind == "top10":
        return Rule(
            type="top10", rank=rule.rank, percent=True if rule.percent else None,
            bottom=True if rule.bottom else None, dxf=dxf, stopIfTrue=stop,
        )
    return Rule(
        type="aboveAverage", aboveAverage=None if rule.above else False,
        equalAverage=True if rule.equal_average else None, stdDev=rule.std_dev, dxf=dxf, stopIfTrue=stop,
    )


def _column_ranges(columns: Sequence[int], first_row: int, last_row: int) -> str:
    """`A2:C9 E2:E9`: the data rows of the given sheet columns, adjacent columns merged."""
    groups: list[list[int]] = []
    for column in sorted(set(columns)):
        if groups and column == groups[-1][-1] + 1:
            groups[-1].append(column)
        else:
            groups.append([column])
    return " ".join(
        f"{get_column_letter(group[0])}{first_row}:{get_column_letter(group[-1])}{last_row}" for group in groups
    )


def _apply_rules(sheet: Worksheet, output_format: OutputFormat | None, offset: int = 0) -> None:
    """Conditional formatting of the template over the exported data rows of its linked columns.

    A rule keeps its template priority order; columns that are not exported are dropped and a rule
    left with none is skipped. A sheet without data rows gets none.
    """
    style = _template_style(output_format)
    first_row = header_row(sheet) + 1
    if style is None or not style.rules or output_format is None or sheet.max_row < first_row:
        return
    sheet_columns: dict[int, list[int]] = {}
    for position, column in enumerate(output_format.columns):
        if column.template_index is not None:
            sheet_columns.setdefault(column.template_index, []).append(position + offset + 1)
    for rule in style.rules:
        linked = [column for index in rule.columns for column in sheet_columns.get(index, ())]
        if linked:
            sheet.conditional_formatting.add(_column_ranges(linked, first_row, sheet.max_row), _rule(rule))


def _products_sheet_name(language: str) -> str:
    return PRODUCTS_SHEET_ES if language == "es" else PRODUCTS_SHEET


def _rejected_sheet_name(language: str) -> str:
    return REJECTED_SHEET_ES if language == "es" else REJECTED_SHEET


def _products(
    sheet: Worksheet, data: ImportExport, output_format: OutputFormat | None = None, plain_header: bool = False,
    top: int = 0,
) -> None:
    """Header on row `top + 1` (below a title block of `top` rows) and the accepted rows under it."""
    keys = tuple(c.name for c in output_format.columns) if output_format else product_columns(data)
    headers = keys if output_format else product_headers(keys, data.language, data)
    looks = _template_looks(output_format)
    write_header(sheet, list(headers), looks, _header_height(output_format) if looks else None, plain_header, top + 1)
    first = top + 2
    for row, item in enumerate(data.accepted, start=first):
        values = (
            formatted_product_values(item.row_number, item.record, output_format)
            if output_format
            else product_values(item.row_number, item.record, keys)
        )
        for column, (key, value) in enumerate(zip(keys, values, strict=True), start=1):
            if value is None:
                continue
            if (isinstance(value, str) if output_format else key in _TEXT_COLUMNS):
                set_text(sheet, row, column, value)
            else:
                set_number(sheet, row, column, value)
            if looks:
                style_data_cell(sheet.cell(row=row, column=column), looks.get(column), row - first)


def _header_height(output_format: OutputFormat | None) -> float | None:
    return output_format.template_style.header_height if output_format and output_format.template_style else None


def _fixed_widths(looks: Mapping[int, ColumnLook]) -> dict[int, float]:
    return {column: look.width for column, look in looks.items() if look.width is not None}


def _rejected(sheet: Worksheet, data: ImportExport) -> None:
    write_header(sheet, rejected_header(data))
    width = rejected_width(data)
    for row, entry in enumerate(data.rejected, start=2):
        sheet.cell(row=row, column=1, value=entry.row_number)
        set_text(sheet, row, 2, join_reasons(entry.reasons, data.language))
        for offset in range(width):
            if offset < len(entry.cells) and entry.cells[offset] != "":
                set_text(sheet, row, 3 + offset, entry.cells[offset])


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
        table = _usable_table(output_format, [column.name for column in output_format.columns])
        top = _write_title(products, _title_block(output_format))
        _products(products, data, output_format, plain_header=table is not None, top=top)
        if table is not None:
            _add_table(book, products, table)
        _apply_rules(products, output_format)
        _apply_theme(book, output_format)
        _rejected(book.create_sheet(_rejected_sheet_name(data.language)), data)
        return workbook_bytes(book, {products.title: _fixed_widths(_template_looks(output_format))})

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
        looks = _template_looks(output_format, offset=1)
        table = _usable_table(output_format, header)
        top = _write_title(products, _title_block(output_format))
        write_table(
            products, header, rows, looks, _header_height(output_format) if looks else None,
            plain_header=table is not None, top=top,
        )
        if table is not None:
            _add_table(book, products, table)
        _apply_rules(products, output_format, offset=1)
        _apply_theme(book, output_format)
        return workbook_bytes(book, {products.title: _fixed_widths(looks)})

    def export_rejected_combined(self, parts: Sequence[ImportExport]) -> bytes:
        language = "es" if any(part.language == "es" for part in parts) else "en"
        header, rows = combined_rejected(parts)
        book = Workbook()
        report = book.active
        report.title = _rejected_sheet_name(language)
        write_table(report, header, rows)
        return workbook_bytes(book)
