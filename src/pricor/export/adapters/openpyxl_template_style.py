"""Capture the visual style of an XLSX template with openpyxl.

Only the header row and the first data row after it are inspected, and only for the
sheet the output format was read from. The workbook is loaded normally (not read-only)
because column widths are invisible to a read-only load. Colours are kept only when they
resolve deterministically: RGB, indexed and theme colours (the theme is read from the
workbook with the stdlib XML parser) with their tint applied by Excel's HLS rule; automatic
colours and anything malformed are left unset. An Excel table over the header (a built-in style, or a custom style with its definition) and the workbook theme are kept
as declarative data, and so are allow-listed conditional formatting rules (see `_rules`) and the
title block above the header (see `_title`). Images are not captured. Everything is passed through
the port's validators, nothing is evaluated.
"""

import colorsys
import math
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

import openpyxl
from openpyxl.styles.colors import COLOR_INDEX, Color
from openpyxl.utils import get_column_letter
from openpyxl.utils.cell import range_boundaries

from pricor.shared.ports.template_style import (
    BORDER_SIDES,
    MAX_BAND_LENGTH,
    MAX_RULE_SCAN,
    MAX_STYLED_COLUMNS,
    MAX_TABLE_ELEMENTS,
    MAX_TITLE_CELLS,
    MAX_TITLE_MERGES,
    MAX_TITLE_ROWS,
    TemplateStyle,
    cell_style_from_data,
    template_style_from_data,
)


# Excel's theme colour index order: the first four slots swap dark and light relative to
# the order of the elements in `a:clrScheme` (dk1, lt1, dk2, lt2, accent1-6, hlink, folHlink).
_THEME_SLOTS = (
    "lt1", "dk1", "lt2", "dk2", "accent1", "accent2", "accent3", "accent4", "accent5", "accent6",
    "hlink", "folHlink",
)
_DRAWING_NS = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_MAX_THEME_BYTES = 1_000_000
_HEX = re.compile(r"[0-9A-Fa-f]{6}")


def _theme_palette(theme: Any) -> dict[int, str]:
    """`RRGGBB` per Excel theme index from the workbook theme XML; empty when unusable.

    Untrusted XML: entity declarations (DOCTYPE) are refused and the size is capped before
    the stdlib parser sees it.
    """
    if not isinstance(theme, bytes | bytearray) or not theme or len(theme) > _MAX_THEME_BYTES:
        return {}
    if b"<!DOCTYPE" in theme or b"<!ENTITY" in theme:
        return {}
    try:
        scheme = ElementTree.fromstring(bytes(theme)).find(f".//{_DRAWING_NS}clrScheme")
    except ElementTree.ParseError:
        return {}
    if scheme is None:
        return {}
    palette: dict[int, str] = {}
    for index, slot in enumerate(_THEME_SLOTS):
        element = scheme.find(f"{_DRAWING_NS}{slot}")
        if element is None or len(element) != 1:
            continue
        child = element[0]
        value = child.get("val") if child.tag == f"{_DRAWING_NS}srgbClr" else (
            child.get("lastClr") if child.tag == f"{_DRAWING_NS}sysClr" else None
        )
        if isinstance(value, str) and _HEX.fullmatch(value):
            palette[index] = value.upper()
    return palette


def _tinted(rgb: str, tint: Any) -> str | None:
    """Excel's HLS tint: below 0 darkens (L*(1+tint)), above 0 lightens (L*(1-tint)+tint)."""
    if isinstance(tint, bool) or not isinstance(tint, int | float) or not math.isfinite(tint) or not -1 <= tint <= 1:
        return None
    if tint == 0:
        return rgb
    red, green, blue = (int(rgb[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, saturation = colorsys.rgb_to_hls(red, green, blue)
    light = light * (1 + tint) if tint < 0 else light * (1 - tint) + tint
    out = colorsys.hls_to_rgb(hue, min(max(light, 0.0), 1.0), saturation)
    return "".join(f"{round(channel * 255):02X}" for channel in out)


def _resolve(color: Any, palette: dict[int, str]) -> str | None:
    """`RRGGBB` for an RGB, indexed or theme colour, with its tint; None when not deterministic."""
    if not isinstance(color, Color):
        return None
    try:
        base = None
        if color.type == "rgb" and isinstance(color.rgb, str) and _HEX.fullmatch(color.rgb[-6:]):
            base = color.rgb[-6:].upper()
        elif color.type == "indexed" and isinstance(color.indexed, int) and 0 <= color.indexed < len(COLOR_INDEX):
            base = COLOR_INDEX[color.indexed][-6:]
        elif color.type == "theme" and isinstance(color.theme, int):
            base = palette.get(color.theme)
        return None if base is None else _tinted(base, color.tint)
    except (TypeError, ValueError):
        return None


def _cell_data(cell: Any, palette: dict[int, str]) -> dict[str, Any]:
    font, fill, border, alignment = cell.font, cell.fill, cell.border, cell.alignment
    data: dict[str, Any] = {
        "font_name": font.name,
        "font_size": font.sz,
        "bold": bool(font.b),
        "italic": bool(font.i),
        "underline": font.u,
        "font_color": _resolve(font.color, palette),
        "horizontal": alignment.horizontal,
        "vertical": alignment.vertical,
        "wrap_text": bool(alignment.wrap_text),
        "number_format": cell.number_format,
    }
    if fill.fill_type == "solid":
        data["fill_color"] = _resolve(fill.fgColor, palette)
    for name in BORDER_SIDES:
        side = getattr(border, name)
        if side is not None and side.style:
            data[name] = {"style": side.style, "color": _resolve(side.color, palette)}
    return data


def _widths(worksheet: Any, columns: int) -> dict[int, float]:
    """Explicit column widths by 0-based index; a `<col>` entry may span several columns."""
    widths: dict[int, float] = {}
    for dimension in worksheet.column_dimensions.values():
        if not dimension.width or dimension.hidden:
            continue
        first = dimension.min or openpyxl.utils.column_index_from_string(dimension.index)
        last = dimension.max or first
        for position in range(first, min(last, columns) + 1):
            widths[position - 1] = float(dimension.width)
    return widths


def _dxf_data(dxf: Any, palette: dict[int, str]) -> dict[str, Any]:
    """A differential format as plain data. Colours are resolved to RGB (theme and tint applied
    with the template's own palette), so the export does not depend on theme references."""
    data: dict[str, Any] = {}
    font, fill, border = dxf.font, dxf.fill, dxf.border
    if font is not None:
        data.update({
            "font_name": font.name, "font_size": font.sz, "bold": bool(font.b), "italic": bool(font.i),
            "underline": font.u, "font_color": _resolve(font.color, palette),
        })
    if fill is not None:
        # a differential solid fill keeps its colour in bgColor (Excel) or fgColor (openpyxl)
        data["fill_color"] = _resolve(getattr(fill, "bgColor", None), palette) or _resolve(
            getattr(fill, "fgColor", None), palette
        )
    if border is not None:
        for name in (*BORDER_SIDES, "horizontal", "vertical"):
            side = getattr(border, name, None)
            if side is not None and side.style:
                data[name] = {"style": side.style, "color": _resolve(side.color, palette)}
    if dxf.numFmt is not None:
        data["number_format"] = dxf.numFmt.formatCode
    return data


def _custom_elements(workbook: Any, name: str, palette: dict[int, str]) -> list[dict[str, Any]] | None:
    """Elements of the custom table style `name` defined in the template's styles, or None."""
    try:
        definition = next((s for s in workbook._table_styles.tableStyle if s.name == name), None)
        if definition is None:
            return None
        dxfs = workbook._differential_styles.styles
        elements = []
        for element in list(definition.tableStyleElement)[:MAX_TABLE_ELEMENTS]:
            if element.dxfId is None or not 0 <= element.dxfId < len(dxfs):
                continue
            elements.append({
                "type": element.type, "size": element.size, "format": _dxf_data(dxfs[element.dxfId], palette),
            })
        return elements
    except (AttributeError, TypeError, ValueError):
        return None


def _table(worksheet: Any, workbook: Any, palette: dict[int, str], header_row: int, columns: int) -> dict[str, Any] | None:
    """Style info of the Excel table that starts at the header row and spans the template columns."""
    for table in worksheet.tables.values():
        try:
            first_col, first_row, last_col, _ = range_boundaries(table.ref)
        except (TypeError, ValueError):
            continue
        info = table.tableStyleInfo
        if first_row != header_row or first_col > 1 or last_col < columns or info is None or not info.name:
            continue
        return {
            "elements": _custom_elements(workbook, info.name, palette),
            "name": info.name,
            "row_stripes": bool(info.showRowStripes),
            "column_stripes": bool(info.showColumnStripes),
            "first_column": bool(info.showFirstColumn),
            "last_column": bool(info.showLastColumn),
            "totals_row": bool(table.totalsRowCount),
        }
    return None


_MAX_BAND_ROWS = 6


def _band_period(rows: list[tuple[Any, ...]]) -> int:
    """Smallest period p in 1..3 such that every captured row repeats row `i % p`.

    A period above 1 needs the repetition observed (at least p + 1 rows), except that exactly two
    rows that differ count as p = 2 (the usual two sample rows). No fit means 1: the first row only.
    """
    for period in range(1, MAX_BAND_LENGTH + 1):
        if period > 1 and len(rows) < period + 1 and not (period == 2 and len(rows) == 2):
            continue
        if all(row == rows[index % period] for index, row in enumerate(rows)):
            return period
    return 1


def _band_rows(worksheet: Any, palette: dict[int, str], header_row: int, columns: int) -> list[list[dict[str, Any]]]:
    """Raw data of up to six consecutive data rows below the header, per template column.

    A row counts when one of its template cells has a value or a non-default style; the first
    row that has neither ends the data.
    """
    rows: list[list[dict[str, Any]]] = []
    for number in range(header_row + 1, header_row + 1 + _MAX_BAND_ROWS):
        cells = [worksheet.cell(row=number, column=index + 1) for index in range(columns)]
        if not any(cell.value is not None or cell.has_style for cell in cells):
            break
        rows.append([_cell_data(cell, palette) for cell in cells])
    return rows


def _band(worksheet: Any, palette: dict[int, str], header_row: int, columns: int) -> list[list[dict[str, Any]]]:
    """The first `period` data rows as raw per-column data (at least the first row, even if empty)."""
    raw = _band_rows(worksheet, palette, header_row, columns)
    if not raw:
        return [[_cell_data(worksheet.cell(row=header_row + 1, column=index + 1), palette) for index in range(columns)]]
    validated = [tuple(cell_style_from_data(cell) for cell in row) for row in raw]
    return raw[:_band_period(validated)]


def _points_data(cfvo: Any) -> list[dict[str, Any]]:
    return [{"type": point.type, "value": point.val, "gte": point.gte is not False} for point in cfvo or ()]


def _rule_data(rule: Any, palette: dict[int, str]) -> dict[str, Any] | None:
    """A rule of an allow-listed type as raw data; the port validates every part (constants only)."""
    data: dict[str, Any] = {"kind": rule.type, "stop_if_true": bool(rule.stopIfTrue)}
    if rule.type == "cellIs":
        data.update({
            "operator": rule.operator, "operands": [str(item) for item in rule.formula or ()],
            "format": _dxf_data(rule.dxf, palette) if rule.dxf is not None else None,
        })
    elif rule.type == "colorScale" and rule.colorScale is not None:
        data.update({
            "points": _points_data(rule.colorScale.cfvo),
            "colors": [_resolve(color, palette) for color in rule.colorScale.color or ()],
        })
    elif rule.type == "dataBar" and rule.dataBar is not None:
        data.update({
            "points": _points_data(rule.dataBar.cfvo), "colors": [_resolve(rule.dataBar.color, palette)],
            "show_value": rule.dataBar.showValue is not False,
        })
    elif rule.type == "iconSet" and rule.iconSet is not None:
        data.update({
            "icon_set": rule.iconSet.iconSet, "points": _points_data(rule.iconSet.cfvo),
            "reverse": bool(rule.iconSet.reverse), "show_value": rule.iconSet.showValue is not False,
        })
    elif rule.type == "top10":
        data.update({
            "rank": rule.rank, "percent": bool(rule.percent), "bottom": bool(rule.bottom),
            "format": _dxf_data(rule.dxf, palette) if rule.dxf is not None else None,
        })
    elif rule.type == "aboveAverage":
        data.update({
            "above": rule.aboveAverage is not False, "equal_average": bool(rule.equalAverage),
            "std_dev": rule.stdDev, "format": _dxf_data(rule.dxf, palette) if rule.dxf is not None else None,
        })
    else:
        return None  # formula, expression, containsText, timePeriod and anything else
    return data


def _rule_columns(sqref: Any, first_row: int, columns: int) -> list[int] | None:
    """0-based template columns a rule covers, or None unless every range sits in template
    columns and starts at or below the first data row."""
    found: set[int] = set()
    for cells in sqref.ranges:
        if cells.min_row is None or cells.min_row < first_row or cells.min_col is None or cells.max_col is None:
            return None
        if cells.min_col < 1 or cells.max_col > columns:
            return None
        found.update(range(cells.min_col - 1, cells.max_col))
    return sorted(found) or None


def _rules(worksheet: Any, palette: dict[int, str], header_row: int, columns: int) -> list[dict[str, Any]]:
    """Allow-listed conditional formatting rules over template data cells, in priority order.

    Each rule is raw data targeting template column indexes (never A1 ranges); the port keeps
    it only when every threshold is a constant. Reading is best effort and never fails the
    upload: whatever openpyxl cannot make sense of is simply not captured.
    """
    found: list[tuple[int, dict[str, Any]]] = []
    try:
        for formatting in worksheet.conditional_formatting:
            targets = _rule_columns(formatting.sqref, header_row + 1, columns)
            if targets is None:
                continue
            for rule in formatting.rules:
                data = _rule_data(rule, palette)
                if data is not None:
                    found.append((rule.priority or 0, {**data, "columns": targets}))
    except Exception:  # noqa: BLE001 - untrusted workbook: a malformed rule part must not fail the upload
        return []
    found.sort(key=lambda item: item[0])  # stable: equal priorities keep their file order
    return [data for _, data in found[:MAX_RULE_SCAN]]


def _hidden_columns(worksheet: Any, columns: int) -> set[int]:
    """1-based columns hidden in the sheet; a `<col>` entry may span several columns."""
    hidden: set[int] = set()
    for dimension in worksheet.column_dimensions.values():
        if dimension.hidden:
            first = dimension.min or openpyxl.utils.column_index_from_string(dimension.index)
            hidden.update(range(first, min(dimension.max or first, columns) + 1))
    return hidden


def _title(worksheet: Any, palette: dict[int, str], header_row: int) -> dict[str, Any] | None:
    """The rows above the header as raw data: cell values (text and numbers; formulas and dates
    are not values the export can copy), styles, merged ranges inside those rows and row heights.
    Hidden rows and columns are left out, so hidden text is neither stored nor exported.

    Best effort: anything openpyxl cannot make sense of leaves the template without a title block.
    """
    rows = header_row - 1
    if not 1 <= rows <= MAX_TITLE_ROWS:
        return None
    try:
        cells: list[dict[str, Any]] = []
        width = min(worksheet.max_column, MAX_STYLED_COLUMNS)
        hidden_rows = {n for n in range(1, rows + 1) if n in worksheet.row_dimensions and worksheet.row_dimensions[n].hidden}
        hidden_columns = _hidden_columns(worksheet, width)
        for line in worksheet.iter_rows(min_row=1, max_row=rows, max_col=width):
            for cell in line:
                if cell.row in hidden_rows or cell.column in hidden_columns:
                    continue  # hidden text stays out of the stored style and the export
                if cell.value is None and not cell.has_style:
                    continue
                cells.append({
                    "row": cell.row, "column": cell.column,
                    "value": None if cell.data_type == "f" else cell.value,
                    "style": _cell_data(cell, palette) if cell.has_style else None,
                })
                if len(cells) == MAX_TITLE_CELLS:
                    break
            if len(cells) == MAX_TITLE_CELLS:
                break
        merges = [
            {"first_row": merged.min_row, "first_column": merged.min_col, "last_row": merged.max_row, "last_column": merged.max_col}
            for merged in worksheet.merged_cells.ranges
            if merged.max_row <= rows
            and not hidden_rows.intersection(range(merged.min_row, merged.max_row + 1))
            and not hidden_columns.intersection(range(merged.min_col, merged.max_col + 1))
        ]
        heights = [
            worksheet.row_dimensions[number].height if number in worksheet.row_dimensions else None
            for number in range(1, rows + 1)
        ]
    except Exception:  # noqa: BLE001 - untrusted workbook: the title block must not fail the upload
        return None
    return {"rows": rows, "cells": cells, "merges": merges[:MAX_TITLE_MERGES], "heights": heights}


class OpenpyxlTemplateStyleReader:
    def read(self, path: Path, sheet: str, header_row: int, columns: int) -> TemplateStyle | None:
        columns = min(columns, MAX_STYLED_COLUMNS)
        workbook = openpyxl.load_workbook(path, keep_vba=False)
        try:
            if sheet not in workbook.sheetnames:
                return None
            worksheet = workbook[sheet]
            widths = _widths(worksheet, columns)
            palette = _theme_palette(workbook.loaded_theme)
            band = _band(worksheet, palette, header_row, columns)
            raw_columns = []
            for index in range(columns):
                letter = get_column_letter(index + 1)
                raw_columns.append({
                    "index": index,
                    "header": _cell_data(worksheet[f"{letter}{header_row}"], palette),
                    "data": band[0][index],
                    "band": [row[index] for row in band],
                    "width": widths.get(index),
                })
            height = worksheet.row_dimensions[header_row].height if header_row in worksheet.row_dimensions else None
            return template_style_from_data({
                "columns": raw_columns, "header_height": height,
                "table": _table(worksheet, workbook, palette, header_row, columns), "theme": workbook.loaded_theme,
                "rules": _rules(worksheet, palette, header_row, columns),
                "title": _title(worksheet, palette, header_row),
            })
        finally:
            workbook.close()
