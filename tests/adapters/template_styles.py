"""Styled template workbooks for the template-style tests."""

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.styles.colors import Color


def styled_template(path: Path, *, leading_blank_rows: int = 0) -> Path:
    """Code (Arial header, red-indexed text), Price (blue fill, 0.00), Note (theme colour), Plain."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Lista"
    top = leading_blank_rows + 1
    for column, name in enumerate(("Code", "Price", "Note", "Plain"), start=1):
        sheet.cell(row=top, column=column, value=name)
        sheet.cell(row=top + 1, column=column, value="001" if column != 2 else 12.5)
    head, first = sheet.cell(top, 1), sheet.cell(top + 1, 1)
    head.font = Font(name="Arial", size=14, bold=True, italic=True, underline="single", color="FF112233")
    head.fill = PatternFill("solid", start_color="FFFFCC00", end_color="FFFFCC00")
    head.border = Border(bottom=Side(style="medium", color="FF000000"), left=Side(style="thin", color="FFFF0000"))
    head.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
    first.font = Font(name="Courier New", size=9, color=Color(indexed=10))  # indexed 10 is red
    first.number_format = "000000"
    price_head, price = sheet.cell(top, 2), sheet.cell(top + 1, 2)
    price_head.fill = PatternFill("solid", start_color="FF0000FF", end_color="FF0000FF")
    price.number_format = '#,##0.00 "ARS"'
    price.fill = PatternFill("solid", start_color="FFEEEEEE", end_color="FFEEEEEE")
    price.alignment = Alignment(horizontal="right")
    sheet.cell(top, 3).font = Font(color=Color(theme=1), bold=True)
    sheet.cell(top + 1, 3).fill = PatternFill("solid", start_color=Color(theme=4), end_color=Color(theme=4))
    tinted_head, tinted = sheet.cell(top, 4), sheet.cell(top + 1, 4)
    tinted_head.fill = PatternFill("solid", start_color=Color(theme=4, tint=0.3999755851924192), end_color=Color(theme=4))
    tinted_head.font = Font(color=Color(theme=0))
    tinted.fill = PatternFill("solid", start_color=Color(theme=4, tint=-0.249977111117893), end_color=Color(theme=4))
    tinted.font = Font(color=Color(theme=1, tint=0.5))
    sheet.column_dimensions["A"].width = 30
    sheet.column_dimensions["B"].width = 18.5
    sheet.row_dimensions[top].height = 33
    book.save(path)
    return path


def titled_template(path: Path, *, values: bool = True) -> Path:
    """`styled_template` with its header on row 4 under a title block.

    Row 1: store name merged over A1:D1 (bold 16, yellow fill, 30 high, thick right edge on D1).
    Row 2: a subtitle and, with `values`, a number, a formula and a date. Row 3: an empty spacer.
    """
    styled_template(path, leading_blank_rows=3)
    book = load_workbook(path)
    sheet = book["Lista"]
    sheet["A1"] = "Ferreteria Ejemplo"
    sheet["A1"].font = Font(bold=True, size=16)
    sheet["A1"].fill = PatternFill("solid", start_color="FFFFFF00", end_color="FFFFFF00")
    sheet.merge_cells("A1:D1")
    sheet["D1"].border = Border(right=Side(style="thick"))
    sheet.row_dimensions[1].height = 30
    sheet["A2"] = "Lista de precios\nDiciembre"
    sheet["A2"].font = Font(italic=True)
    if values:
        sheet["B2"] = 2026
        sheet["C2"] = "=TODAY()"
        sheet["D2"] = datetime(2026, 12, 1)
    book.save(path)
    return path
