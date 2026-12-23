"""Deterministic profile of one spreadsheet sheet.

The profiler answers, without any model: where the header is, which rows are
data / empty / totals / section titles / preamble, and what each column looks
like (apparent type, null and distinct ratios, currency markers, number
format, representative and atypical samples). Nothing is dropped silently:
every row other than the header gets exactly one class.

Row indexes are 0-based positions in the sheet; the 1-based file row number is
`index + 1`.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import Any, Literal

from .cells import (
    CellKind,
    CellShape,
    NumberFormat,
    classify_cell,
    detect_number_format,
    display,
    find_currency_markers,
    is_blank,
)
from .parsing import CellError, is_quantity_discount, normalize_text, parse_number
from .plan import column_header

HEADER_SEARCH_ROWS = 30
_MAX_REPRESENTATIVE = 5
_MAX_OFF_TYPE = 3
# Columns with at most this many distinct values list all of them (currency, VAT, unit columns).
MAX_DISTINCT_VALUES = 25
_TYPE_THRESHOLD = 0.8
# Share of non-empty cells that must read as numbers (plain numbers or percents) for the
# column to be numeric; the remaining cells are outliers listed as `off_type` samples.
NUMERIC_MAJORITY_THRESHOLD = 0.8
_MIN_HEADER_CELL_SHARE = 0.8  # share of non-blank cells that must be non-numeric text
_HEADER_WIDTH_SHARE = 0.7  # a header must be at least this wide relative to the widest candidate
_MIN_CONTACT_CELL_SHARE = 0.5  # share of contact cells that makes a row a contact line
_MIN_PHONE_DIGITS = 8
_CONTACT_LABEL = re.compile(
    r"(?:whats\s?app|wsp|tel(?:[eé]fonos?|efax)?|cel(?:ular(?:es)?)?|m[oó]vil|fax|e-?mails?|mails?|correo"
    r"|(?:p[aá]gina\s+|sitio\s+)?web|phones?|contacto)\b",
    re.IGNORECASE,
)
_CONTACT_ADDRESS = re.compile(r"[^\s@]+@[^\s@]+\.[a-z]{2,}|\bwww\.|https?://", re.IGNORECASE)
_PHONE_BODY = re.compile(r"[\d\s().,/+-]+")
_TOTAL_LABEL = re.compile(r"(?:sub\s*-?\s*)?total(?:es)?\b", re.IGNORECASE)
_SECTION_PREFIX = re.compile(
    r"^(?:grupo(?:\s+de\s+productos)?|rubro|categor[ií]a|secci[oó]n|familia|l[ií]nea|subgrupo|category|section|group|family)(?:\s*[:–—]\s*|\s+-\s+|\s+|$)",
    re.IGNORECASE,
)

Row = Sequence[Any]


class RowClass(StrEnum):
    DATA = "data"
    EMPTY = "empty"
    TOTAL = "total"
    SECTION = "section"
    PREAMBLE = "preamble"  # non-empty rows above the header: titles, banners, contact lines


class ColumnType(StrEnum):
    TEXT = "text"
    INTEGER = "integer"
    DECIMAL = "decimal"
    PERCENT = "percent"
    MONEY = "money"
    BARCODE = "barcode"
    CODE = "code"
    DATE = "date"
    EMPTY = "empty"


@dataclass(frozen=True)
class RowClassification:
    index: int
    kind: RowClass


@dataclass(frozen=True)
class Sample:
    kind: str  # "min", "max", "longest" or "off_type"
    value: str
    row_index: int


@dataclass(frozen=True)
class ColumnProfile:
    index: int
    raw_header: str
    header: str  # normalized: trimmed, whitespace collapsed, case-folded
    apparent_type: ColumnType
    null_ratio: float
    distinct_ratio: float
    currencies: tuple[str, ...]  # markers seen in cell values
    header_currencies: tuple[str, ...]  # markers seen in the header text
    number_format: NumberFormat | None
    samples: tuple[str, ...]
    atypical: tuple[Sample, ...]
    # Every distinct (whitespace-normalized) value, or None when the column has more than
    # `MAX_DISTINCT_VALUES`; unlike `samples` it is complete, so it can be checked against.
    distinct_values: tuple[str, ...] | None = None
    # Most non-empty values are conditional quantity discounts (`10% x 10 UN`): not a unit-cost discount.
    quantity_discount: bool = False
    # Data rows (not empty, section or total rows) whose cell in this column is empty, and how
    # many data rows there are: a product code empty in half the rows is a poor row identity.
    empty_rows: int = 0
    data_rows: int = 0

    @property
    def plan_header(self) -> str:
        """The header plans use for this column (`column_N` when it has none)."""
        return column_header(self.index, self.raw_header)


@dataclass(frozen=True)
class SheetProfile:
    header_row: int | None
    header_confidence: float
    header_ambiguous: bool
    duplicated_headers: tuple[str, ...]
    row_classes: tuple[RowClassification, ...]
    columns: tuple[ColumnProfile, ...]

    @property
    def class_counts(self) -> dict[RowClass, int]:
        counts = dict.fromkeys(RowClass, 0)
        for item in self.row_classes:
            counts[item.kind] += 1
        return counts

    def indexes_of(self, kind: RowClass) -> list[int]:
        return [item.index for item in self.row_classes if item.kind is kind]


# -- header detection -----------------------------------------------------------


def _non_blank(row: Row) -> list[Any]:
    return [cell for cell in row if not is_blank(cell)]


def _header_like(row: Row) -> bool:
    """True when the non-blank cells read as labels rather than values."""
    cells = _non_blank(row)
    if not cells:
        return False
    labels = sum(
        1
        for cell in cells
        if isinstance(cell, str)
        and classify_cell(cell).kind in (CellKind.TEXT, CellKind.CODE)
    )
    return labels / len(cells) >= _MIN_HEADER_CELL_SHARE


def _is_contact_row(row: Row) -> bool:
    """True for a line of phones, mails or web pages, such as `WHATSAPP: | 011-15-5555-0101`.

    Its cells are text, so it reads like a row of labels. A contact word alone is not enough
    (a column can be called `Mail`), and neither are bare digits (`1000-4999` is a quantity range).
    """
    cells = [normalize_text(display(cell)) for cell in _non_blank(row)]
    labels = addresses = phones = contact = 0
    for text in cells:
        label = _CONTACT_LABEL.match(text)
        address = _CONTACT_ADDRESS.search(text)
        rest = text[label.end() :] if label else text
        phone = (
            _PHONE_BODY.fullmatch(rest.lstrip(" .:")) is not None
            and sum(char.isdigit() for char in rest) >= _MIN_PHONE_DIGITS
        )
        labels += bool(label)
        addresses += bool(address)
        phones += phone
        contact += bool(label or address or phone)
    has_contact = addresses > 0 or (labels > 0 and phones > 0)
    return has_contact and contact / len(cells) >= _MIN_CONTACT_CELL_SHARE


def _has_number(row: Row) -> bool:
    return any(
        classify_cell(cell).kind in (CellKind.INTEGER, CellKind.DECIMAL) for cell in _non_blank(row)
    )


def _normalize_header(raw: str) -> str:
    return normalize_text(raw).casefold()


def _detect_header(rows: Sequence[Row]) -> tuple[int | None, float, bool]:
    """Return (header index, confidence 0..1, ambiguous)."""
    widest_sheet = max((len(_non_blank(row)) for row in rows), default=0)
    min_width = min(2, widest_sheet)
    window = range(min(HEADER_SEARCH_ROWS, len(rows)))
    candidates = [
        i
        for i in window
        if len(_non_blank(rows[i])) >= max(min_width, 1)
        and _header_like(rows[i])
        and not _is_contact_row(rows[i])
    ]
    if not candidates:
        return None, 0.0, True
    widest = max(len(_non_blank(rows[i])) for i in candidates)
    best = next(i for i in candidates if len(_non_blank(rows[i])) >= _HEADER_WIDTH_SHARE * widest)
    width = len(_non_blank(rows[best]))

    following = [row for row in rows[best + 1 :] if len(_non_blank(row)) >= 2][:5]
    width_support = (
        sum(1 for row in following if len(_non_blank(row)) >= width / 2) / len(following)
        if following
        else 0.0
    )
    numeric_support = float(
        any(
            classify_cell(cell).kind in (CellKind.INTEGER, CellKind.DECIMAL, CellKind.PERCENT)
            for row in following
            for cell in _non_blank(row)
        )
    )
    labels = [_normalize_header(display(cell)) for cell in _non_blank(rows[best])]
    uniqueness = len(set(labels)) / len(labels)
    window_width = max(len(_non_blank(rows[i])) for i in window)
    confidence = (
        0.35 * width_support
        + 0.25 * numeric_support
        + 0.20 * uniqueness
        + 0.20 * min(1.0, width / window_width)
    )

    # A second row of labels leaves the choice open. A number that shows up only below the header
    # marks the row as data, even when the rest is text (code, description, brand and one price);
    # with a number in both rows, the "header" may be the first product of a headerless list.
    data_follows = bool(following) and _has_number(following[0]) and not _has_number(rows[best])
    stacked = bool(following) and (
        _header_like(following[0])
        and not data_follows
        and len(_non_blank(following[0])) >= _HEADER_WIDTH_SHARE * width
    )
    ambiguous = stacked or confidence < 0.5
    return best, round(confidence, 3), ambiguous


# -- row classification ---------------------------------------------------------


def _is_numeric_zero(cell: Any) -> bool:
    return isinstance(cell, int | Decimal) and not isinstance(cell, bool) and cell == 0


def _is_numeric_like(cell: Any) -> bool:
    if isinstance(cell, bool):
        return False
    if isinstance(cell, int | Decimal | float):
        return True
    if not isinstance(cell, str):
        return False
    shape = classify_cell(cell)
    return shape.kind in (CellKind.INTEGER, CellKind.DECIMAL, CellKind.PERCENT) or bool(shape.markers)


def _is_multi_cell_section(cells: Sequence[Any], table_width: int) -> bool:
    if len(cells) < 2 or not isinstance(cells[0], str):
        return False
    if not _SECTION_PREFIX.match(normalize_text(cells[0])):
        return False
    if any(_is_numeric_like(cell) for cell in cells[1:]):
        return False
    return len(cells) < table_width or table_width == 2


def section_title(row: Row) -> str | None:
    """Human-readable category name extracted from a section row, or None when empty."""
    parts = [
        normalize_text(display(cell))
        for cell in _non_blank(row)
        if not _is_numeric_zero(cell)
    ]
    parts = [part for part in parts if part]
    if not parts:
        return None
    joined = " ".join(parts)
    stripped = _SECTION_PREFIX.sub("", joined, count=1).strip()
    return stripped or joined


def _classify_row(row: Row, index: int, header_row: int | None, table_width: int) -> RowClass:
    # Numeric zeros are filler (exports pad blank rows with a zero price), not content.
    cells = [cell for cell in _non_blank(row) if not _is_numeric_zero(cell)]
    if not cells:
        return RowClass.EMPTY
    if header_row is not None and index < header_row:
        return RowClass.PREAMBLE
    first = cells[0]
    if isinstance(first, str) and _TOTAL_LABEL.match(normalize_text(first)):
        return RowClass.TOTAL
    if (
        len(cells) == 1
        and table_width > 1
        and isinstance(first, str)
        and classify_cell(first).kind is CellKind.TEXT  # a lone code-like cell is a sparse data row
    ):
        return RowClass.SECTION
    if _is_multi_cell_section(cells, table_width):
        return RowClass.SECTION
    return RowClass.DATA


# -- column profiling -----------------------------------------------------------


def _cell(row: Row, index: int) -> Any:
    return row[index] if index < len(row) else None


def _share(count: int, total: int) -> float:
    return count / total if total else 0.0


def _decide_type(shapes: list[CellShape]) -> ColumnType:
    total = len(shapes)
    if total == 0:
        return ColumnType.EMPTY
    barcode = sum(shape.barcode_like for shape in shapes)
    percent = sum(shape.kind is CellKind.PERCENT for shape in shapes)
    numeric_kinds = (CellKind.INTEGER, CellKind.DECIMAL)
    numeric = sum(shape.kind in numeric_kinds for shape in shapes)
    marked = sum(bool(shape.markers) for shape in shapes)
    dates = sum(shape.kind is CellKind.DATE for shape in shapes)
    codes = sum(shape.kind is CellKind.CODE for shape in shapes)
    if _share(barcode, total) >= _TYPE_THRESHOLD:
        return ColumnType.BARCODE
    if _share(percent, total) >= _TYPE_THRESHOLD:
        return ColumnType.PERCENT
    if _share(numeric + percent, total) >= NUMERIC_MAJORITY_THRESHOLD:
        if _share(marked, total) >= 0.5:
            return ColumnType.MONEY
        if any(shape.kind is CellKind.DECIMAL for shape in shapes):
            return ColumnType.DECIMAL
        return ColumnType.INTEGER
    if _share(dates, total) >= _TYPE_THRESHOLD:
        return ColumnType.DATE
    if _share(codes, total) >= _TYPE_THRESHOLD:
        return ColumnType.CODE
    return ColumnType.TEXT


def _fits(column_type: ColumnType, shape: CellShape) -> bool:
    match column_type:
        case ColumnType.BARCODE:
            return shape.barcode_like
        case ColumnType.PERCENT:
            return shape.kind is CellKind.PERCENT
        case ColumnType.INTEGER:
            return shape.kind is CellKind.INTEGER
        case ColumnType.DECIMAL | ColumnType.MONEY:
            return shape.kind in (CellKind.INTEGER, CellKind.DECIMAL)
        case ColumnType.DATE:
            return shape.kind is CellKind.DATE
        case ColumnType.CODE:
            return shape.kind is CellKind.CODE
        case _:
            return True


_NUMERIC_TYPES = frozenset(
    {ColumnType.INTEGER, ColumnType.DECIMAL, ColumnType.PERCENT, ColumnType.MONEY}
)


def _numeric_value(value: Any, fmt: NumberFormat) -> Decimal | None:
    """Numeric value of a cell under the detected format, or None when unreadable."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int | Decimal):
        return Decimal(value) if value == value else None
    if not isinstance(value, str):
        return None
    try:
        # Plain digit strings need no separators; ambiguity was excluded by the caller.
        return parse_number(value, fmt.decimal_sep or ".", fmt.thousands_sep or "")
    except CellError:
        return None


def _representative(values: list[str]) -> tuple[str, ...]:
    distinct = list(dict.fromkeys(values))
    if len(distinct) <= _MAX_REPRESENTATIVE:
        return tuple(distinct)
    last = len(distinct) - 1
    picks = sorted({round(i * last / (_MAX_REPRESENTATIVE - 1)) for i in range(_MAX_REPRESENTATIVE)})
    return tuple(distinct[i] for i in picks)


def _atypical(
    entries: list[tuple[int, Any, CellShape]], column_type: ColumnType, fmt: NumberFormat | None
) -> tuple[Sample, ...]:
    samples: list[Sample] = []
    if column_type in _NUMERIC_TYPES and fmt is not None and not fmt.ambiguous:
        numbers = [
            (number, row_index, value)
            for row_index, value, shape in entries
            if _fits(column_type, shape) or shape.kind is CellKind.PERCENT
            if (number := _numeric_value(value, fmt)) is not None
        ]
        if numbers:
            low = min(numbers, key=lambda item: item[0])
            high = max(numbers, key=lambda item: item[0])
            samples.append(Sample("min", display(low[2]), low[1]))
            samples.append(Sample("max", display(high[2]), high[1]))
    if entries:
        row_index, value, _ = max(entries, key=lambda item: len(display(item[1])))
        samples.append(Sample("longest", display(value), row_index))
    off_type = [
        Sample("off_type", display(value), row_index)
        for row_index, value, shape in entries
        if not _fits(column_type, shape)
    ]
    samples.extend(off_type[:_MAX_OFF_TYPE])
    return tuple(samples)


def _distinct_values(normalized: list[str]) -> tuple[str, ...] | None:
    distinct = tuple(dict.fromkeys(normalized))
    return distinct if len(distinct) <= MAX_DISTINCT_VALUES else None


def _profile_column(index: int, raw_header: str, data: list[tuple[int, Row]]) -> ColumnProfile:
    entries = [
        (row_index, value, classify_cell(value))
        for row_index, row in data
        if not is_blank(value := _cell(row, index))
    ]
    shapes = [shape for _, _, shape in entries]
    column_type = _decide_type(shapes)
    texts = [display(value) for _, value, _ in entries]

    fmt: NumberFormat | None = None
    if column_type in _NUMERIC_TYPES:
        bodies = [shape.body for shape in shapes if shape.body is not None]
        fmt = detect_number_format(bodies, sum(shape.native for shape in shapes))

    markers: dict[str, None] = {}
    for shape in shapes:
        markers.update(dict.fromkeys(shape.markers))
    normalized = [normalize_text(text) for text in texts]
    return ColumnProfile(
        index=index,
        raw_header=raw_header,
        header=_normalize_header(raw_header),
        apparent_type=column_type,
        null_ratio=1 - _share(len(entries), len(data)) if data else 0.0,
        distinct_ratio=_share(len(set(normalized)), len(normalized)),
        currencies=tuple(markers),
        header_currencies=find_currency_markers(raw_header),
        number_format=fmt,
        samples=_representative(texts),
        atypical=_atypical(entries, column_type, fmt),
        distinct_values=_distinct_values(normalized),
        empty_rows=len(data) - len(entries),
        data_rows=len(data),
        quantity_discount=bool(texts) and 2 * sum(map(is_quantity_discount, texts)) > len(texts),
    )


# -- entry points ---------------------------------------------------------------


def profile_sheet(rows: Sequence[Row], header_row: int | None | Literal["auto"] = "auto") -> SheetProfile:
    """Profile the rows of one sheet.

    By default the header row is detected. Pass an index to force the row the
    user chose, or `None` to declare the sheet header-less (columns then get
    synthesized `column_N` headers).
    """
    if header_row == "auto":
        header_row, confidence, ambiguous = _detect_header(rows)
    else:
        if header_row is not None and not 0 <= header_row < len(rows):
            raise ValueError(f"header row {header_row} is outside the sheet ({len(rows)} rows)")
        confidence, ambiguous = (1.0, False) if header_row is not None else (0.0, False)
    if header_row is not None:
        table_width = len(_non_blank(rows[header_row]))
    else:
        table_width = max((len(_non_blank(row)) for row in rows), default=0)

    row_classes = tuple(
        RowClassification(index, _classify_row(row, index, header_row, table_width))
        for index, row in enumerate(rows)
        if index != header_row
    )
    data = [(item.index, rows[item.index]) for item in row_classes if item.kind is RowClass.DATA]

    header_cells = list(rows[header_row]) if header_row is not None else []
    width = max([len(header_cells)] + [len(row) for _, row in data], default=0)
    raw_headers = [
        display(header_cells[i]) if i < len(header_cells) and header_cells[i] is not None else ""
        for i in range(width)
    ]
    normalized = [_normalize_header(raw) for raw in raw_headers if raw.strip()]
    duplicated = tuple(name for name in dict.fromkeys(normalized) if normalized.count(name) > 1)
    columns = tuple(_profile_column(i, raw_headers[i], data) for i in range(width))
    return SheetProfile(header_row, confidence, ambiguous, duplicated, row_classes, columns)


def engine_input(
    rows: Sequence[Row], profile: SheetProfile
) -> tuple[list[str], list[tuple[int, Row]]]:
    """Return `(headers, [(file_row_number, row), ...])` for the plan engine.

    Only `data` rows are returned; the others stay visible in `profile.row_classes`.
    Row numbers are 1-based file rows, so rejections point at the right line.
    """
    if profile.header_row is None:
        raise ValueError("no header row was detected; choose one before running a plan")
    headers = [column.plan_header for column in profile.columns]
    data = [(index + 1, rows[index]) for index in profile.indexes_of(RowClass.DATA)]
    return headers, data


def section_categories(rows: Sequence[Row], profile: SheetProfile) -> dict[int, str]:
    """Map 1-based data row numbers to the active section title above them."""
    categories: dict[int, str] = {}
    current: str | None = None
    for item in profile.row_classes:
        if item.kind is RowClass.SECTION:
            title = section_title(rows[item.index])
            if title is not None:
                current = title
        elif item.kind is RowClass.DATA and current is not None:
            categories[item.index + 1] = current
    return categories
