"""Visual style captured from an XLSX output template, as plain declarative data.

The style is data, never code: every value is validated and bounded when it is built
(from a workbook or from storage) and anything out of range is dropped, never
evaluated or coerced into something else. Colours are `RRGGBB` hex strings; theme
colours and any colour that cannot be resolved deterministically are not captured.
"""

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

FILE_STYLE_STANDARD = "standard"
FILE_STYLE_TEMPLATE = "template"
FILE_STYLES = (FILE_STYLE_STANDARD, FILE_STYLE_TEMPLATE)

MAX_STYLED_COLUMNS = 200
MAX_FONT_NAME_LENGTH = 64
MAX_NUMBER_FORMAT_LENGTH = 100
MIN_FONT_SIZE = 1
MAX_FONT_SIZE = 409
MAX_COLUMN_WIDTH = 255
MAX_ROW_HEIGHT = 409

BORDER_STYLES = frozenset({
    "thin", "medium", "thick", "dashed", "dotted", "double", "hair", "mediumDashed",
    "dashDot", "mediumDashDot", "dashDotDot", "mediumDashDotDot", "slantDashDot",
})
UNDERLINES = frozenset({"single", "double", "singleAccounting", "doubleAccounting"})
HORIZONTAL_ALIGNMENTS = frozenset({
    "general", "left", "center", "right", "fill", "justify", "centerContinuous", "distributed",
})
VERTICAL_ALIGNMENTS = frozenset({"top", "center", "bottom", "justify", "distributed"})
BORDER_SIDES = ("left", "right", "top", "bottom")
_HEX = re.compile(r"(?:[0-9A-Fa-f]{2})?[0-9A-Fa-f]{6}")
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


@dataclass(frozen=True)
class BorderSide:
    style: str
    color: str | None = None


@dataclass(frozen=True)
class CellStyle:
    font_name: str | None = None
    font_size: float | None = None
    bold: bool = False
    italic: bool = False
    underline: str | None = None
    font_color: str | None = None
    fill_color: str | None = None
    left: BorderSide | None = None
    right: BorderSide | None = None
    top: BorderSide | None = None
    bottom: BorderSide | None = None
    horizontal: str | None = None
    vertical: str | None = None
    wrap_text: bool = False
    number_format: str | None = None


@dataclass(frozen=True)
class ColumnStyle:
    """Style of one template column: its header cell, its first data cell and its width."""

    index: int
    header: CellStyle | None = None
    data: CellStyle | None = None
    width: float | None = None


@dataclass(frozen=True)
class TemplateStyle:
    columns: tuple[ColumnStyle, ...] = ()
    header_height: float | None = None

    def column(self, index: int) -> ColumnStyle | None:
        return next((column for column in self.columns if column.index == index), None)


class TemplateStyleReader(Protocol):
    def read(self, path: Path, sheet: str, header_row: int, columns: int) -> TemplateStyle | None:
        """Style of the header row (1-based `header_row`) and the row after it, or None."""
        ...


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool) and value == value


def _color(value: Any) -> str | None:
    if isinstance(value, str) and _HEX.fullmatch(value):
        return value[-6:].upper()
    return None


def _bounded(value: Any, low: float, high: float) -> float | None:
    if _is_number(value) and low <= value <= high:
        return float(value)
    return None


def _choice(value: Any, allowed: frozenset[str]) -> str | None:
    return value if isinstance(value, str) and value in allowed else None


def _side(data: Any) -> BorderSide | None:
    if not isinstance(data, Mapping):
        return None
    style = _choice(data.get("style"), BORDER_STYLES)
    return None if style is None else BorderSide(style, _color(data.get("color")))


def cell_style_from_data(data: Any) -> CellStyle | None:
    """Build a bounded cell style from untrusted mapping data; invalid fields are dropped."""
    if not isinstance(data, Mapping):
        return None
    name = data.get("font_name")
    if not (isinstance(name, str) and 1 <= len(name) <= MAX_FONT_NAME_LENGTH and not _CONTROL.search(name)):
        name = None
    number_format = data.get("number_format")
    if not (
        isinstance(number_format, str)
        and 1 <= len(number_format) <= MAX_NUMBER_FORMAT_LENGTH
        and not _CONTROL.search(number_format)
    ):
        number_format = None
    return CellStyle(
        font_name=name,
        font_size=_bounded(data.get("font_size"), MIN_FONT_SIZE, MAX_FONT_SIZE),
        bold=data.get("bold") is True,
        italic=data.get("italic") is True,
        underline=_choice(data.get("underline"), UNDERLINES),
        font_color=_color(data.get("font_color")),
        fill_color=_color(data.get("fill_color")),
        left=_side(data.get("left")),
        right=_side(data.get("right")),
        top=_side(data.get("top")),
        bottom=_side(data.get("bottom")),
        horizontal=_choice(data.get("horizontal"), HORIZONTAL_ALIGNMENTS),
        vertical=_choice(data.get("vertical"), VERTICAL_ALIGNMENTS),
        wrap_text=data.get("wrap_text") is True,
        number_format=number_format,
    )


def column_style_from_data(data: Any) -> ColumnStyle | None:
    if not isinstance(data, Mapping):
        return None
    index = data.get("index")
    if isinstance(index, bool) or not isinstance(index, int) or not 0 <= index < MAX_STYLED_COLUMNS:
        return None
    return ColumnStyle(
        index,
        cell_style_from_data(data.get("header")),
        cell_style_from_data(data.get("data")),
        _bounded(data.get("width"), 0, MAX_COLUMN_WIDTH),
    )


def template_style_from_data(data: Any) -> TemplateStyle | None:
    """Build a template style from untrusted data (a workbook capture or a stored row)."""
    if not isinstance(data, Mapping):
        return None
    raw = data.get("columns")
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return None
    columns: dict[int, ColumnStyle] = {}
    for item in raw[:MAX_STYLED_COLUMNS]:
        column = column_style_from_data(item)
        if column is not None:
            columns.setdefault(column.index, column)
    if not columns:
        return None
    return TemplateStyle(
        tuple(sorted(columns.values(), key=lambda column: column.index)),
        _bounded(data.get("header_height"), 0, MAX_ROW_HEIGHT),
    )
