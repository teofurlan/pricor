"""Deterministic check that a file looks like a price list before any costly step.

The check never proves a file is a price list. It only separates three cases:

- `price_list`: the signals look like a supplier list (price header with prices, or code plus
  price columns), so the import goes on.
- `not_price_list`: there is nothing price-like at all (no prices and no price header, or a
  sheet that is almost all text). Only clear cases land here.
- `unsure`: anything in between, such as numbers without a price or code column.

Both `unsure` and `not_price_list` are meant to be shown to the user with an override, so the
bias is toward `price_list`: a real list must never be refused without a way out.
"""

import re
import unicodedata
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from .cells import CellKind, classify_cell, display, is_blank


class Verdict(StrEnum):
    PRICE_LIST = "price_list"
    UNSURE = "unsure"
    NOT_PRICE_LIST = "not_price_list"


NO_PRICES = "no_prices"
NO_CODES = "no_codes"
FEW_ROWS = "few_rows"
MOSTLY_TEXT = "mostly_text"

# A header scan looks at the top of the sheet only; titles and logos can push it down a little.
_HEADER_SCAN_ROWS = 40
_HEADER_MAX_CHARS = 40
_HEADER_MAX_TOKENS = 10

_MIN_TABLE_ROWS = 3
_MIN_PRICED_ROWS = 2
_MIN_PRICED_SHARE = 0.5
_MIN_CODE_SHARE = 0.3
# A column of plain integers is read as codes only under these stricter, column-wide conditions.
_MIN_INTEGER_CODE_DIGITS = 3
_MIN_INTEGER_CODE_SHARE = 0.8
_MIN_DISTINCT_CODE_SHARE = 0.9
_MOSTLY_TEXT_NUMERIC_SHARE = 0.1
_MOSTLY_TEXT_MIN_CELLS = 10

_MIN_TEXT_CHARS = 30
_MIN_TEXT_PRICED_LINES = 5
_MIN_TEXT_PRICED_SHARE = 0.3
_DENSE_TEXT_PRICED_SHARE = 0.6
_MIN_PRICED_LINES_WITH_HEADER = 3
_MIN_DENSE_PRICED_LINES = 3

_PRICE_WORDS = frozenset(
    {
        "precio", "precios", "pcio", "prec", "pvp", "costo", "importe", "monto", "valor",
        "neto", "price", "prices", "cost", "pricing", "lista", "mayorista", "minorista",
    }
)
_CODE_WORDS = frozenset(
    {
        "codigo", "cod", "sku", "ref", "referencia", "ean", "barcode", "item", "art",
        "articulo", "code", "upc", "id",
    }
)
_DESCRIPTION_WORDS = frozenset(
    {"descripcion", "detalle", "producto", "productos", "description", "product", "nombre"}
)
_NON_WORD = re.compile(r"[^a-z0-9$]+")
_CODE_SHAPE = re.compile(r"(?=.*[0-9])[A-Za-z0-9][A-Za-z0-9._/\-]{1,19}")


@dataclass(frozen=True)
class PriceListAssessment:
    verdict: Verdict
    reasons: tuple[str, ...] = ()


def _tokens(text: str) -> list[str]:
    stripped = "".join(
        ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)
    )
    return [token for token in _NON_WORD.split(stripped.casefold()) if token]


def _header_hits(text: str) -> tuple[bool, bool, bool]:
    """(price, code, description) words in one short text; long sentences are not headers."""
    if len(text) > _HEADER_MAX_CHARS:
        return False, False, False
    tokens = _tokens(text)
    if not tokens or len(tokens) > _HEADER_MAX_TOKENS:
        return False, False, False
    price = any(token in _PRICE_WORDS or token == "$" for token in tokens)
    return (
        price,
        any(token in _CODE_WORDS for token in tokens),
        any(token in _DESCRIPTION_WORDS for token in tokens),
    )


def _is_price_like(value: Any) -> bool:
    """A number that could be a price: not a date, a percentage or a barcode."""
    if isinstance(value, bool) or is_blank(value):
        return False
    shape = classify_cell(value)
    if shape.kind in (CellKind.DATE, CellKind.PERCENT, CellKind.CODE, CellKind.TEXT):
        return bool(shape.markers) and shape.kind != CellKind.DATE
    return not shape.barcode_like


def _is_numeric(value: Any) -> bool:
    if isinstance(value, bool) or is_blank(value):
        return False
    shape = classify_cell(value)
    return shape.kind in (CellKind.INTEGER, CellKind.DECIMAL, CellKind.PERCENT) or bool(shape.markers)


def _has_amount_shape(value: Any) -> bool:
    if isinstance(value, bool) or is_blank(value):
        return False
    shape = classify_cell(value)
    return shape.kind == CellKind.DECIMAL or bool(shape.markers)


def _is_code_like(value: Any) -> bool:
    if is_blank(value):
        return False
    shape = classify_cell(value)
    if shape.barcode_like or shape.kind == CellKind.CODE:
        return True
    return isinstance(value, str) and shape.kind == CellKind.TEXT and bool(
        _CODE_SHAPE.fullmatch(value.strip())
    )


def _is_integer_code(value: Any) -> bool:
    shape = classify_cell(value)
    return (
        shape.kind == CellKind.INTEGER
        and not shape.markers
        and len(display(value).strip().lstrip("+-")) >= _MIN_INTEGER_CODE_DIGITS
    )


def _is_plain_text(value: Any) -> bool:
    shape = classify_cell(value)
    return shape.kind == CellKind.TEXT and not shape.markers


def _has_integer_code_column(table_rows: Sequence[Sequence[tuple[int, Any]]]) -> bool:
    """True when a column of mostly distinct integers sits next to a text and a marked price.

    One integer says nothing: it can be a quantity, a year or a line number. The whole column
    and its neighbours are what make it a product code.
    """
    if len(table_rows) < _MIN_TABLE_ROWS:
        return False
    columns: dict[int, list[Any]] = {}
    listed_rows: dict[int, int] = {}
    for cells in table_rows:
        marked = {index for index, cell in cells if classify_cell(cell).markers}
        texts = {index for index, cell in cells if _is_plain_text(cell)}
        for index, cell in cells:
            columns.setdefault(index, []).append(cell)
            if marked - {index} and texts - {index}:
                listed_rows[index] = listed_rows.get(index, 0) + 1
    for index, values in columns.items():
        codes = [cell for cell in values if _is_code_like(cell) or _is_integer_code(cell)]
        if (
            listed_rows.get(index, 0) / len(table_rows) >= _MIN_PRICED_SHARE
            and len(codes) / len(values) >= _MIN_INTEGER_CODE_SHARE
            and len({display(cell).strip() for cell in codes}) / len(codes) >= _MIN_DISTINCT_CODE_SHARE
        ):
            return True
    return False


def assess_price_list(rows: Sequence[Sequence[Any]]) -> PriceListAssessment:
    """Judge rows read from a spreadsheet or a PDF table."""
    # Keep column positions: a numeric code column must not count as price evidence.
    positioned = [
        [(index, cell) for index, cell in enumerate(row) if not is_blank(cell)] for row in rows
    ]
    positioned = [cells for cells in positioned if cells]

    price_header = code_header = False
    best_hits = 0
    header_price_columns: set[int] = set()
    header_label_columns: set[int] = set()
    for cells in positioned[:_HEADER_SCAN_ROWS]:
        row_price: set[int] = set()
        row_label: set[int] = set()
        for index, cell in cells:
            if isinstance(cell, str):
                price, code, description = _header_hits(cell)
                price_header = price_header or price
                code_header = code_header or code or description
                if price:
                    row_price.add(index)
                elif code or description:
                    row_label.add(index)
        hits = len(row_price) + len(row_label)
        # One table header row decides the columns; the first row wins a tie, so a preamble
        # row with fewer hits never excludes the price column.
        if hits > best_hits:
            best_hits = hits
            header_price_columns, header_label_columns = row_price, row_label
    # Columns headed as a code or description (and never as a price) are not price evidence,
    # unless they carry decimals or currency-marked amounts: codes are not decimals.
    amount_columns = {
        index for cells in positioned for index, cell in cells if _has_amount_shape(cell)
    }
    excluded = header_label_columns - header_price_columns - amount_columns

    filled = [[cell for _, cell in cells] for cells in positioned]
    table_rows = [cells for cells in positioned if len(cells) >= 2]

    priced_rows = sum(
        any(index not in excluded and _is_price_like(cell) for index, cell in cells)
        for cells in table_rows
    )
    coded_rows = sum(any(_is_code_like(cell) for _, cell in cells) for cells in table_rows)
    all_cells = [cell for cells in filled for cell in cells]
    numeric_cells = sum(
        index not in excluded and _is_numeric(cell) for cells in positioned for index, cell in cells
    )

    table_count = len(table_rows)
    priced_share = priced_rows / table_count if table_count else 0.0
    code_share = coded_rows / table_count if table_count else 0.0
    has_codes = (
        code_header or code_share >= _MIN_CODE_SHARE or _has_integer_code_column(table_rows)
    )

    reasons: list[str] = []
    if table_count < _MIN_TABLE_ROWS:
        reasons.append(FEW_ROWS)
    if priced_rows == 0:
        reasons.append(NO_PRICES)
    if not has_codes:
        reasons.append(NO_CODES)
    mostly_text = (
        len(all_cells) >= _MOSTLY_TEXT_MIN_CELLS
        and numeric_cells / len(all_cells) < _MOSTLY_TEXT_NUMERIC_SHARE
    )
    if mostly_text:
        reasons.append(MOSTLY_TEXT)

    if price_header and priced_rows >= 1:
        return PriceListAssessment(Verdict.PRICE_LIST)
    if price_header and code_header and table_count >= _MIN_TABLE_ROWS:
        # Prices written as words ("consultar") under a price and a code header still form a list.
        return PriceListAssessment(Verdict.PRICE_LIST)
    if (
        priced_rows >= _MIN_PRICED_ROWS
        and priced_share >= _MIN_PRICED_SHARE
        and has_codes
    ):
        return PriceListAssessment(Verdict.PRICE_LIST)
    if not filled or (priced_rows == 0 and not price_header):
        return PriceListAssessment(Verdict.NOT_PRICE_LIST, _with(reasons, NO_PRICES))
    if mostly_text and not price_header and priced_share < _MOSTLY_TEXT_NUMERIC_SHARE:
        return PriceListAssessment(Verdict.NOT_PRICE_LIST, tuple(reasons))
    return PriceListAssessment(Verdict.UNSURE, tuple(reasons))


def _with(reasons: list[str], code: str) -> tuple[str, ...]:
    return tuple(reasons) if code in reasons else (*reasons, code)


# -- plain page text (PDFs without a table) ---------------------------------------


def has_meaningful_text(lines: Iterable[str]) -> bool:
    """True when a PDF carries digital text; scanned pages have none and need vision."""
    return sum(len("".join(line.split())) for line in lines) >= _MIN_TEXT_CHARS


def _line_ends_with_price(line: str) -> bool:
    tokens = line.split()
    return len(tokens) >= 2 and _is_price_like(tokens[-1])


def assess_price_list_text(lines: Sequence[str]) -> PriceListAssessment:
    """Judge the digital text of a PDF in which no table was found."""
    text_lines = [line.strip() for line in lines if line.strip()]
    price_header = any(_header_hits(line)[0] for line in text_lines)
    priced_lines = sum(_line_ends_with_price(line) for line in text_lines)
    share = priced_lines / len(text_lines) if text_lines else 0.0

    reasons: list[str] = []
    if len(text_lines) < _MIN_TABLE_ROWS:
        reasons.append(FEW_ROWS)
    if priced_lines == 0:
        reasons.append(NO_PRICES)
    elif share < _MOSTLY_TEXT_NUMERIC_SHARE:
        reasons.append(MOSTLY_TEXT)

    if price_header and priced_lines >= _MIN_PRICED_LINES_WITH_HEADER:
        return PriceListAssessment(Verdict.PRICE_LIST)
    if priced_lines >= _MIN_TEXT_PRICED_LINES and share >= _MIN_TEXT_PRICED_SHARE:
        return PriceListAssessment(Verdict.PRICE_LIST)
    if priced_lines >= _MIN_DENSE_PRICED_LINES and share >= _DENSE_TEXT_PRICED_SHARE:
        return PriceListAssessment(Verdict.PRICE_LIST)
    if priced_lines == 0 and not price_header:
        return PriceListAssessment(Verdict.NOT_PRICE_LIST, tuple(reasons))
    return PriceListAssessment(Verdict.UNSURE, tuple(reasons))
