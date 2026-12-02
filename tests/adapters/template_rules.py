"""Template workbooks with conditional formatting rules for the conditional-formatting tests."""

from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import (
    CellIsRule,
    ColorScaleRule,
    DataBarRule,
    FormatObject,
    IconSet,
    IconSetRule,
    Rule,
)
from openpyxl.styles import Font, PatternFill
from openpyxl.styles.colors import Color
from openpyxl.styles.differential import DifferentialStyle

RED = PatternFill(start_color="FFFF0000", end_color="FFFF0000", fill_type="solid")
GREEN = PatternFill(start_color="FF00CC00", end_color="FF00CC00", fill_type="solid")


def dxf(fill=RED, **font):
    return DifferentialStyle(fill=fill, font=Font(**font) if font else None)


def rules_template(path: Path, rules=(), *, data_rows: int = 3) -> Path:
    """Sheet `Lista`: header Code/Price/Note on row 1, `data_rows` data rows, then `(range, rule)` pairs."""
    book = Workbook()
    sheet = book.active
    sheet.title = "Lista"
    sheet.append(["Code", "Price", "Note"])
    for number in range(data_rows):
        sheet.append([f"00{number}", 10.0 * (number + 1), "x"])
    for cells, rule in rules:
        sheet.conditional_formatting.add(cells, rule)
    book.save(path)
    return path


def cell_is(operator="greaterThan", formula=("100",), fill=RED):
    return CellIsRule(operator=operator, formula=list(formula), fill=fill)


def top10(rank=3, percent=None, bottom=None, fill=RED):
    return Rule(type="top10", rank=rank, percent=percent, bottom=bottom, dxf=dxf(fill))


def above_average(above=None, fill=RED):
    return Rule(type="aboveAverage", aboveAverage=above, dxf=dxf(fill))


def formula_rule(formula="A2>1"):
    return Rule(type="expression", formula=[formula], dxf=dxf())


def color_scale(three=True):
    if three:
        return ColorScaleRule(
            start_type="min", start_color="FFF8696B", mid_type="percentile", mid_value=50,
            mid_color="FFFFEB84", end_type="max", end_color="FF63BE7B",
        )
    return ColorScaleRule(start_type="num", start_value=0, start_color="FFFFFFFF", end_type="num", end_value=500, end_color="FF00AA00")


def data_bar():
    return DataBarRule(start_type="num", start_value=0, end_type="max", color="FF638EC6", showValue=False)


def icon_set(name="3Arrows"):
    return IconSetRule(name, "percent", [0, 33, 67], showValue=None, reverse=True)


__all__ = [
    "GREEN", "RED", "Color", "FormatObject", "IconSet", "above_average", "cell_is", "color_scale", "data_bar",
    "dxf", "formula_rule", "icon_set", "rules_template", "top10",
]
