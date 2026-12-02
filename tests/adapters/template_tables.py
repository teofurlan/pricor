"""Template workbooks with an Excel table and a custom theme for the table/theme tests."""

from pathlib import Path

from openpyxl import load_workbook
from openpyxl.styles import Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color
from openpyxl.styles.differential import DifferentialStyle
from openpyxl.styles.table import TableStyle, TableStyleElement
from openpyxl.worksheet.table import Table, TableStyleInfo
from openpyxl.writer.theme import theme_xml

from .template_styles import styled_template


def custom_theme() -> bytes:
    """The default Office theme with its first accent colour changed to a recognisable green."""
    return theme_xml.replace("4F81BD", "00AA55").encode("utf-8")


def table_template(
    path: Path, *, style: str | None = "TableStyleMedium9", ref: str = "A1:D2", theme: bytes | None = None,
    **options: bool,
) -> Path:
    """Like `styled_template` plus an Excel table (and optionally a custom theme) over `ref`."""
    styled_template(path)
    book = load_workbook(path)
    table = Table(displayName="Lista1", ref=ref)
    if style is not None:
        table.tableStyleInfo = TableStyleInfo(name=style, **options)
    book["Lista"].add_table(table)
    if theme is not None:
        book.loaded_theme = theme
    book.save(path)
    return path


def custom_table_template(
    path: Path, name: str = "Pricor Verde",
    *, elements: tuple[str, ...] = ("headerRow", "firstRowStripe", "wholeTable"), **kwargs,
) -> Path:
    """A template whose table uses a custom style defined in the template's own styles part."""
    table_template(path, style=name, **kwargs)
    book = load_workbook(path)
    grey = Side(style="thin", color="FF888888")
    formats = {
        "headerRow": DifferentialStyle(
            font=Font(b=True, color="FFFFFFFF"),
            fill=PatternFill("solid", start_color="FF008800", end_color="FF008800"),
        ),
        "firstRowStripe": DifferentialStyle(
            fill=PatternFill("solid", start_color=Color(theme=4), end_color=Color(theme=4)),
        ),
        "wholeTable": DifferentialStyle(
            font=Font(name="Calibri", color="FF222222"), border=Border(horizontal=grey, left=grey),
        ),
    }
    listed = []
    for element in elements:
        dxf_id = book._differential_styles.add(formats[element])
        listed.append(TableStyleElement(type=element, size=2 if element == "firstRowStripe" else None, dxfId=dxf_id))
    book._table_styles.tableStyle = [TableStyle(name=name, table=True, pivot=False, tableStyleElement=listed)]
    book.save(path)
    return path
