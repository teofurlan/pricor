"""Writes the products CSV that Tiendanube imports to modify prices.

The new prices are put inside the text the store exported, and the Stock column (when present) is
left blank so Tiendanube keeps the store's live stock instead of overwriting it with an older
snapshot. Everything else is copied as it is. A CSV library is not used to write it, because the
store quotes cells in its own way and a rewritten file would differ in places nobody approved. The
result is read back before it is handed over.

A product goes with all its variants: its name and other fields are only on its first row. Products
without a new price are left out, which Tiendanube allows.
"""

import re
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pricor.shared.ports.spreadsheet import SpreadsheetError, TooManyRowsError
from pricor.store_update.adapters.tiendanube_export_reader import (
    PRICE,
    STOCK,
    TiendanubeExportReader,
    decode,
    layout,
)

MAX_IMPORT_ROWS = 20_000  # what Tiendanube processes in one import
_CENTS = Decimal("0.01")


@dataclass(frozen=True)
class _Record:
    """Where one row of the file is in its text, line end included, and where tracked cells are."""

    start: int
    end: int
    cells: Mapping[int, tuple[int, int]]


class TiendanubeUpdateWriter:
    media_type = "text/csv"
    extension = ".csv"

    def __init__(
        self, reader: TiendanubeExportReader | None = None, max_import_rows: int = MAX_IMPORT_ROWS
    ):
        self._reader = reader or TiendanubeExportReader()
        self.max_import_rows = max_import_rows

    def write(self, export: Path, prices: Mapping[int, Decimal]) -> bytes:
        data = self._reader.load(export)
        source = self._reader.parse(data, export.name)
        written = {row_number: _price_text(row_number, price) for row_number, price in prices.items()}
        products = {item.url_id for item in source.items if item.row_number in written}
        kept = [item for item in source.items if item.url_id in products]
        if absent := written.keys() - {item.row_number for item in kept}:
            raise SpreadsheetError(f"row {min(absent)} is not a product of the file")
        if len(kept) > self.max_import_rows:
            raise TooManyRowsError(
                f"the update has {len(kept)} rows and the store takes {self.max_import_rows} per import"
            )

        text, encoding = decode(data)
        delimiter, columns = layout(text)
        price_col = columns[PRICE]
        stock_col = columns.get(STOCK)
        tracked = tuple(sorted({price_col, *(() if stock_col is None else (stock_col,))}))
        records = dict(enumerate(_records(text, delimiter, tracked), start=1))
        pieces = [text[records[1].start : records[1].end]]
        for item in kept:
            record = records[item.row_number]
            edits: list[tuple[int, int, str]] = []
            if item.row_number in written:
                edits.append((*record.cells[price_col], written[item.row_number]))
            if stock_col is not None:
                edits.append((*record.cells[stock_col], ""))
            pieces.append(_apply(text, record, edits))
        content = "".join(pieces).encode(encoding)

        expected = [
            _expected_cells(item.cells, price_col, written.get(item.row_number), stock_col)
            for item in kept
        ]
        updated = self._reader.parse(content, export.name)
        if updated.header != source.header or [item.cells for item in updated.items] != expected:
            raise SpreadsheetError(f"cannot change the prices of {export.name} without changing anything else")
        return content


def _apply(text: str, record: _Record, edits: list[tuple[int, int, str]]) -> str:
    parts: list[str] = []
    position = record.start
    for start, end, value in sorted(edits):
        parts.append(text[position:start])
        parts.append(value)
        position = end
    parts.append(text[position : record.end])
    return "".join(parts)


def _expected_cells(
    cells: tuple[str, ...], price_col: int, price: str | None, stock_col: int | None
) -> tuple[str, ...]:
    row = list(cells)
    if price is not None:
        row[price_col] = price
    if stock_col is not None:
        row[stock_col] = ""
    return tuple(row)


def _price_text(row_number: int, price: Decimal) -> str:
    """`1250.50`: written like the example of the store's guide, without a thousands separator."""
    if price <= 0 or price != price.quantize(_CENTS):
        raise SpreadsheetError(f"row {row_number} has a new price the store cannot take: {price}")
    return format(price.quantize(_CENTS), "f")


def _records(text: str, delimiter: str, columns: tuple[int, ...]) -> Iterator[_Record]:
    """The rows as `csv.reader` splits them, blank ones included. `text` was already read by it."""
    mark = re.escape(delimiter)
    cell = rf'(?:"[^"]*(?:""[^"]*)*"|(?!")[^{mark}\r\n]*)'
    parts: list[str] = []
    previous = -1
    for index in columns:
        if previous >= 0:
            parts.append(mark)
        gap = index - previous - 1
        if gap:
            parts.append(rf"(?:{cell}{mark}){{{gap}}}")
        parts.append(f"({cell})")
        previous = index
    cells = "".join(parts) + rf"(?:{mark}{cell})*"
    row = re.compile(rf"(?:{cells}|)(?:\r\n|\r|\n|\Z)")
    position = 0
    while position < len(text):
        found = row.match(text, position)
        if found is None:
            raise SpreadsheetError("cannot tell the cells of the file apart")
        spans = {column: found.span(group) for group, column in enumerate(columns, start=1)}
        yield _Record(*found.span(), cells=spans)
        position = found.end()
