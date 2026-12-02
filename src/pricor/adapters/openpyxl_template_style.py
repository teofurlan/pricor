"""Capture the visual style of an XLSX template with openpyxl.

Only the header row and the first data row after it are inspected, and only for the
sheet the output format was read from. The workbook is loaded normally (not read-only)
because column widths are invisible to a read-only load. Colours are kept only when they
resolve deterministically: RGB, indexed and theme colours (the theme is read from the
workbook with the stdlib XML parser) with their tint applied by Excel's HLS rule; automatic
colours and anything malformed are left unset. An Excel table over the header (built-in style only) and the workbook theme are kept
as declarative data. Conditional formatting, merged cells and images are not
captured. Everything is passed through the port's validators, nothing is evaluated.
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

from pricor.ports.template_style import (
    BORDER_SIDES,
    MAX_STYLED_COLUMNS,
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


def _table(worksheet: Any, header_row: int, columns: int) -> dict[str, Any] | None:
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
            "name": info.name,
            "row_stripes": bool(info.showRowStripes),
            "column_stripes": bool(info.showColumnStripes),
            "first_column": bool(info.showFirstColumn),
            "last_column": bool(info.showLastColumn),
            "totals_row": bool(table.totalsRowCount),
        }
    return None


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
            raw_columns = []
            for index in range(columns):
                letter = get_column_letter(index + 1)
                raw_columns.append({
                    "index": index,
                    "header": _cell_data(worksheet[f"{letter}{header_row}"], palette),
                    "data": _cell_data(worksheet[f"{letter}{header_row + 1}"], palette),
                    "width": widths.get(index),
                })
            height = worksheet.row_dimensions[header_row].height if header_row in worksheet.row_dimensions else None
            return template_style_from_data({
                "columns": raw_columns, "header_height": height,
                "table": _table(worksheet, header_row, columns), "theme": workbook.loaded_theme,
            })
        finally:
            workbook.close()
