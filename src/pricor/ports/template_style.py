"""Visual style captured from an XLSX output template, as plain declarative data.

The style is data, never code: every value is validated and bounded when it is built
(from a workbook or from storage) and anything out of range is dropped, never
evaluated or coerced into something else. Colours are `RRGGBB` hex strings; theme
colours and any colour that cannot be resolved deterministically are not captured.
"""

import base64
import binascii
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol
from xml.etree import ElementTree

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

MAX_THEME_BYTES = 256 * 1024
_THEME_ROOT = "{http://schemas.openxmlformats.org/drawingml/2006/main}theme"
# Only Excel's built-in table styles are recreated; a custom style name has no definition to copy.
_TABLE_STYLE = re.compile(
    r"TableStyle(?:Light(?:[1-9]|1\d|2[01])|Medium(?:[1-9]|1\d|2[0-8])|Dark(?:[1-9]|10|11))"
)

MAX_BAND_LENGTH = 3
MAX_RULES = 20
MAX_RULE_SCAN = 200  # stored/captured rules looked at to find up to MAX_RULES valid ones
MAX_RANK = 1000
MAX_PERCENT = 100
MAX_STD_DEV = 3
MAX_CONSTANT = 10 ** 15
# A conditional-format threshold is a constant and nothing else: a plain decimal number or a
# quoted string literal without quotes inside. Never a reference, a name or a function.
_NUMBER_CONSTANT = re.compile(r"-?\d{1,15}(?:\.\d{1,15})?")
_STRING_CONSTANT = re.compile(r'"[^"\x00-\x1f\x7f]{1,100}"')
RULE_KINDS = frozenset({"cellIs", "colorScale", "dataBar", "iconSet", "top10", "aboveAverage"})
CELL_IS_OPERATORS = frozenset({
    "between", "notBetween", "equal", "notEqual", "greaterThan", "lessThan",
    "greaterThanOrEqual", "lessThanOrEqual",
})
POINT_TYPES = frozenset({"min", "max", "num", "percent", "percentile"})
ICON_SETS = frozenset({
    "3Arrows", "3ArrowsGray", "3Flags", "3TrafficLights1", "3TrafficLights2", "3Signs", "3Symbols",
    "3Symbols2", "4Arrows", "4ArrowsGray", "4RedToBlack", "4Rating", "4TrafficLights", "5Arrows",
    "5ArrowsGray", "5Rating", "5Quarters",
})
MAX_TABLE_ELEMENTS = 30
MAX_TABLE_STYLE_NAME = 255
MIN_BAND_SIZE = 1
MAX_BAND_SIZE = 9
TABLE_ELEMENT_TYPES = frozenset({
    "wholeTable", "headerRow", "totalRow", "firstColumn", "lastColumn", "firstRowStripe",
    "secondRowStripe", "firstColumnStripe", "secondColumnStripe", "firstHeaderCell",
    "lastHeaderCell", "firstTotalCell", "lastTotalCell", "firstSubtotalColumn",
    "secondSubtotalColumn", "thirdSubtotalColumn", "firstSubtotalRow", "secondSubtotalRow",
    "thirdSubtotalRow", "blankRow", "firstColumnSubheading", "secondColumnSubheading",
    "thirdColumnSubheading", "firstRowSubheading", "secondRowSubheading", "thirdRowSubheading",
    "pageFieldLabels", "pageFieldValues",
})
# Names Excel reserves for its own styles: a custom style may never borrow them.
_RESERVED_PREFIXES = ("tablestyle", "pivotstyle")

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

MAX_TITLE_ROWS = 10  # a header further down than this has no title block
MAX_TITLE_CELLS = 400
MAX_TITLE_TEXT = 500
MAX_TITLE_MERGES = 50
_TITLE_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")  # a title may break lines (\n) and tab (\t)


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
    """Style of one template column: its header cell, its data cells and its width.

    `band` is the repeating pattern of data-row styles (1 to 3 rows, applied cyclically down
    the exported rows); `data` is always `band[0]`, the first data row's style.
    """

    index: int
    header: CellStyle | None = None
    data: CellStyle | None = None
    width: float | None = None
    band: tuple[CellStyle | None, ...] = ()

    @property
    def data_band(self) -> tuple[CellStyle | None, ...]:
        """The data-row styles to cycle through; legacy rows have the single `data` style."""
        return self.band or (self.data,)


@dataclass(frozen=True)
class DxfStyle:
    """A table style's differential format: only what the style sets, colours as `RRGGBB`."""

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
    horizontal: BorderSide | None = None  # the line between rows
    vertical: BorderSide | None = None  # the line between columns
    number_format: str | None = None


@dataclass(frozen=True)
class TableElement:
    """One `tableStyleElement` of a custom table style (for example `headerRow`)."""

    type: str
    size: int | None = None  # stripe band size
    format: DxfStyle | None = None


@dataclass(frozen=True)
class TableStyle:
    """Excel table style of the template and its banding options.

    `name` is a built-in style (`elements` empty) or a custom style defined by the template,
    whose definition travels in `elements`. `totals_row` records that the template showed a
    totals row; exports never write one.
    """

    name: str
    row_stripes: bool = True
    column_stripes: bool = False
    first_column: bool = False
    last_column: bool = False
    totals_row: bool = False
    elements: tuple[TableElement, ...] = ()

    @property
    def custom(self) -> bool:
        return bool(self.elements)


@dataclass(frozen=True)
class RulePoint:
    """One threshold (`cfvo`) of a colour scale, data bar or icon set: constant, never a formula."""

    type: str
    value: float | None = None  # only for num, percent and percentile
    gte: bool = True


@dataclass(frozen=True)
class ConditionalRule:
    """An allow-listed conditional-format rule over template columns (0-based `columns`).

    Which fields apply depends on `kind`: `cellIs` uses operator/operands/format; `colorScale`
    points/colors; `dataBar` points and one colour; `iconSet` icon_set/points/reverse/show_value;
    `top10` rank/percent/bottom/format; `aboveAverage` above/equal_average/std_dev/format.
    `operands` are validated constants kept as formula text (`12.5` or `"text"`).
    """

    kind: str
    columns: tuple[int, ...]
    stop_if_true: bool = False
    operator: str | None = None
    operands: tuple[str, ...] = ()
    format: DxfStyle | None = None
    points: tuple[RulePoint, ...] = ()
    colors: tuple[str, ...] = ()
    icon_set: str | None = None
    show_value: bool = True
    reverse: bool = False
    rank: int | None = None
    percent: bool = False
    bottom: bool = False
    above: bool = True
    equal_average: bool = False
    std_dev: int | None = None


@dataclass(frozen=True)
class TitleCell:
    """One cell of the title block (1-based `row` inside the block, 1-based `column`).

    `value` is plain text or a number, never a formula: text is always written as a text cell.
    """

    row: int
    column: int
    value: str | int | float | None = None
    style: CellStyle | None = None


@dataclass(frozen=True)
class MergedRange:
    """A merged range inside the title block, 1-based and inclusive."""

    first_row: int
    first_column: int
    last_row: int
    last_column: int

    def overlaps(self, other: "MergedRange") -> bool:
        return not (
            self.last_row < other.first_row or other.last_row < self.first_row
            or self.last_column < other.first_column or other.last_column < self.first_column
        )


@dataclass(frozen=True)
class TitleBlock:
    """The template rows above its header (a store name, a title, a date line), copied verbatim
    above the exported table. `heights` has one entry per row (None: the default height)."""

    rows: int
    cells: tuple[TitleCell, ...] = ()
    merges: tuple[MergedRange, ...] = ()
    heights: tuple[float | None, ...] = ()


@dataclass(frozen=True)
class TemplateStyle:
    columns: tuple[ColumnStyle, ...] = ()
    header_height: float | None = None
    table: TableStyle | None = None
    theme: str | None = None  # base64 of the template's theme XML (JSON-safe)
    rules: tuple[ConditionalRule, ...] = ()  # in the template's priority order
    title: TitleBlock | None = None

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
    raw_band = data.get("band")
    band: tuple[CellStyle | None, ...] = ()
    if isinstance(raw_band, Sequence) and not isinstance(raw_band, str):
        band = tuple(cell_style_from_data(item) for item in raw_band[:MAX_BAND_LENGTH])
    first = band[0] if band else cell_style_from_data(data.get("data"))
    return ColumnStyle(
        index,
        cell_style_from_data(data.get("header")),
        first,
        _bounded(data.get("width"), 0, MAX_COLUMN_WIDTH),
        band if len(band) > 1 else (),  # a band of one is just `data`
    )


def _text(value: Any, high: int) -> str | None:
    if isinstance(value, str) and 1 <= len(value) <= high and not _CONTROL.search(value):
        return value
    return None


def dxf_style_from_data(data: Any) -> DxfStyle | None:
    """Bounded differential format from untrusted data; None when nothing valid is set."""
    if not isinstance(data, Mapping):
        return None
    style = DxfStyle(
        font_name=_text(data.get("font_name"), MAX_FONT_NAME_LENGTH),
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
        horizontal=_side(data.get("horizontal")),
        vertical=_side(data.get("vertical")),
        number_format=_text(data.get("number_format"), MAX_NUMBER_FORMAT_LENGTH),
    )
    return None if style == DxfStyle() else style


def _elements_from_data(raw: Any) -> tuple[TableElement, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return ()
    elements: list[TableElement] = []
    for item in raw[:MAX_TABLE_ELEMENTS]:
        if not isinstance(item, Mapping) or item.get("type") not in TABLE_ELEMENT_TYPES:
            continue
        style = dxf_style_from_data(item.get("format"))
        if style is None:
            continue
        size = item.get("size")
        if isinstance(size, bool) or not isinstance(size, int) or not MIN_BAND_SIZE <= size <= MAX_BAND_SIZE:
            size = None
        elements.append(TableElement(item["type"], size, style))
    return tuple(elements)


def table_style_from_data(data: Any) -> TableStyle | None:
    if not isinstance(data, Mapping):
        return None
    name = data.get("name")
    elements: tuple[TableElement, ...] = ()
    if isinstance(name, str) and _TABLE_STYLE.fullmatch(name):
        pass  # built-in: Excel owns the definition, anything sent with it is dropped
    else:
        name = _text(name, MAX_TABLE_STYLE_NAME)
        if name is None or name.casefold().startswith(_RESERVED_PREFIXES):
            return None
        elements = _elements_from_data(data.get("elements"))
        if not elements:
            return None  # a custom name without a usable definition renders as nothing
    return TableStyle(
        name,
        data.get("row_stripes") is True,
        data.get("column_stripes") is True,
        data.get("first_column") is True,
        data.get("last_column") is True,
        data.get("totals_row") is True,
        elements,
    )


def constant(value: Any) -> str | None:
    """`value` when it is a plain decimal number or a quoted string literal, else None."""
    if isinstance(value, str) and (_NUMBER_CONSTANT.fullmatch(value) or _STRING_CONSTANT.fullmatch(value)):
        return value
    return None


def _number_constant(value: Any) -> float | None:
    if isinstance(value, str):
        return float(value) if _NUMBER_CONSTANT.fullmatch(value) else None
    if _is_number(value) and abs(value) < MAX_CONSTANT:
        return float(value)
    return None


def _points(raw: Any, low: int, high: int) -> tuple[RulePoint, ...] | None:
    if not isinstance(raw, Sequence) or isinstance(raw, str) or not low <= len(raw) <= high:
        return None
    points = []
    for item in raw:
        if not isinstance(item, Mapping) or item.get("type") not in POINT_TYPES:
            return None
        kind = item["type"]
        value = None
        if kind not in ("min", "max"):
            value = _number_constant(item.get("value"))
            if value is None:
                return None
        points.append(RulePoint(kind, value, item.get("gte") is not False))
    return tuple(points)


def _colors(raw: Any, count: int) -> tuple[str, ...] | None:
    if not isinstance(raw, Sequence) or isinstance(raw, str) or len(raw) != count:
        return None
    colors = [_color(item) for item in raw]
    return None if any(color is None for color in colors) else tuple(colors)  # type: ignore[arg-type]


def _rule_columns(raw: Any) -> tuple[int, ...] | None:
    if not isinstance(raw, Sequence) or isinstance(raw, str) or not raw:
        return None
    indexes = set()
    for item in raw[:MAX_STYLED_COLUMNS]:
        if isinstance(item, bool) or not isinstance(item, int) or not 0 <= item < MAX_STYLED_COLUMNS:
            return None
        indexes.add(item)
    return tuple(sorted(indexes))


def conditional_rule_from_data(data: Any) -> ConditionalRule | None:
    """Build an allow-listed rule from untrusted data; None unless every part is valid.

    A rule is all or nothing: one threshold that is not a constant drops the whole rule.
    """
    if not isinstance(data, Mapping):
        return None
    kind = data.get("kind")
    columns = _rule_columns(data.get("columns"))
    if kind not in RULE_KINDS or columns is None:
        return None
    stop = data.get("stop_if_true") is True
    fmt = dxf_style_from_data(data.get("format"))
    if kind == "cellIs":
        operator, raw = data.get("operator"), data.get("operands")
        if operator not in CELL_IS_OPERATORS or fmt is None or not isinstance(raw, Sequence) or isinstance(raw, str):
            return None
        operands = tuple(constant(item) for item in raw)
        if len(operands) != (2 if operator in ("between", "notBetween") else 1) or None in operands:
            return None
        return ConditionalRule(kind, columns, stop, operator=operator, operands=operands, format=fmt)  # type: ignore[arg-type]
    if kind == "colorScale":
        points = _points(data.get("points"), 2, 3)
        colors = None if points is None else _colors(data.get("colors"), len(points))
        return None if colors is None else ConditionalRule(kind, columns, stop, points=points, colors=colors)
    if kind == "dataBar":
        points, colors = _points(data.get("points"), 2, 2), _colors(data.get("colors"), 1)
        if points is None or colors is None:
            return None
        return ConditionalRule(kind, columns, stop, points=points, colors=colors, show_value=data.get("show_value") is not False)
    if kind == "iconSet":
        name = data.get("icon_set")
        points = _points(data.get("points"), 3, 5) if name in ICON_SETS else None
        if points is None or len(points) != int(name[0]):
            return None
        return ConditionalRule(
            kind, columns, stop, icon_set=name, points=points, reverse=data.get("reverse") is True,
            show_value=data.get("show_value") is not False,
        )
    if fmt is None:
        return None
    if kind == "top10":
        rank, percent = data.get("rank"), data.get("percent") is True
        if isinstance(rank, bool) or not isinstance(rank, int) or not 1 <= rank <= (MAX_PERCENT if percent else MAX_RANK):
            return None
        return ConditionalRule(kind, columns, stop, rank=rank, percent=percent, bottom=data.get("bottom") is True, format=fmt)
    std_dev = data.get("std_dev")
    if std_dev is not None and (isinstance(std_dev, bool) or not isinstance(std_dev, int) or not 0 <= std_dev <= MAX_STD_DEV):
        return None
    return ConditionalRule(
        kind, columns, stop, above=data.get("above") is not False,
        equal_average=data.get("equal_average") is True, std_dev=std_dev, format=fmt,
    )


def _rules_from_data(raw: Any) -> tuple[ConditionalRule, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return ()
    rules = (conditional_rule_from_data(item) for item in raw[:MAX_RULE_SCAN])
    return tuple([rule for rule in rules if rule is not None][:MAX_RULES])


def theme_xml(theme: Any) -> bytes | None:
    """The theme XML bytes behind a captured/stored theme, or None unless it is safe to keep.

    Accepts raw bytes (a workbook capture) or a base64 string (a stored row). Untrusted XML:
    size-capped, DOCTYPE/ENTITY refused, well-formed, and its root must be `a:theme`.
    """
    if isinstance(theme, str):
        try:
            theme = base64.b64decode(theme, validate=True)
        except (binascii.Error, ValueError):
            return None
    if not isinstance(theme, bytes | bytearray) or not theme or len(theme) > MAX_THEME_BYTES:
        return None
    raw = bytes(theme)
    if b"<!DOCTYPE" in raw or b"<!ENTITY" in raw:
        return None
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError:
        return None
    return raw if root.tag == _THEME_ROOT else None


def theme_from_data(theme: Any) -> str | None:
    """Base64 text of a safe theme, or None."""
    raw = theme_xml(theme)
    return None if raw is None else base64.b64encode(raw).decode("ascii")


def _position(value: Any, high: int) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= high:
        return None
    return value


def _title_value(value: Any) -> str | int | float | None:
    if isinstance(value, str):
        return value if 1 <= len(value) <= MAX_TITLE_TEXT and not _TITLE_CONTROL.search(value) else None
    if _is_number(value) and abs(value) < MAX_CONSTANT:  # NaN and infinities fail one test or the other
        return value
    return None


def _title_cells(raw: Any, rows: int) -> tuple[TitleCell, ...]:
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return ()
    cells: dict[tuple[int, int], TitleCell] = {}
    for item in raw[:MAX_TITLE_CELLS]:
        if not isinstance(item, Mapping):
            continue
        row, column = _position(item.get("row"), rows), _position(item.get("column"), MAX_STYLED_COLUMNS)
        if row is None or column is None:
            continue
        value, style = _title_value(item.get("value")), cell_style_from_data(item.get("style"))
        style = None if style == CellStyle() else style
        if value is not None or style is not None:
            cells.setdefault((row, column), TitleCell(row, column, value, style))
    return tuple(cells.values())


def _merge(item: Any, rows: int) -> MergedRange | None:
    if not isinstance(item, Mapping):
        return None
    first_row, last_row = _position(item.get("first_row"), rows), _position(item.get("last_row"), rows)
    first_column = _position(item.get("first_column"), MAX_STYLED_COLUMNS)
    last_column = _position(item.get("last_column"), MAX_STYLED_COLUMNS)
    if None in (first_row, last_row, first_column, last_column):
        return None
    if first_row > last_row or first_column > last_column:  # type: ignore[operator]
        return None
    if (first_row, first_column) == (last_row, last_column):
        return None  # a single cell is not a merge
    return MergedRange(first_row, first_column, last_row, last_column)  # type: ignore[arg-type]


def _merges(raw: Any, rows: int) -> tuple[MergedRange, ...]:
    """Valid merges in order; one that overlaps an earlier merge is dropped (Excel would repair it)."""
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        return ()
    merges: list[MergedRange] = []
    for item in raw:
        merge = _merge(item, rows)
        if merge is not None and not any(merge.overlaps(kept) for kept in merges):
            merges.append(merge)
            if len(merges) == MAX_TITLE_MERGES:
                break
    return tuple(merges)


def title_block_from_data(data: Any) -> TitleBlock | None:
    """Build a title block from untrusted data; None unless it has rows with something in them."""
    if not isinstance(data, Mapping):
        return None
    rows = _position(data.get("rows"), MAX_TITLE_ROWS)
    if rows is None:
        return None
    cells, merges = _title_cells(data.get("cells"), rows), _merges(data.get("merges"), rows)
    if not cells and not merges:
        return None
    raw = data.get("heights")
    raw = raw if isinstance(raw, Sequence) and not isinstance(raw, str) else ()
    heights = tuple(_bounded(raw[index], 0, MAX_ROW_HEIGHT) if index < len(raw) else None for index in range(rows))
    return TitleBlock(rows, cells, merges, heights)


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
        table_style_from_data(data.get("table")),
        theme_from_data(data.get("theme")),
        _rules_from_data(data.get("rules")),
        title_block_from_data(data.get("title")),
    )
