"""Reads the products CSV that Tiendanube exports.

A real export (2026-12) is separated by `;`, encoded in Windows-1252 and writes prices with a
comma for thousands and a dot for decimals (`15,000.00`). A file saved again by a spreadsheet
program may come in UTF-8 or separated by commas, so both are detected.

This file ends up changing the prices of a live store, so nothing is guessed: a price that could
be read in two ways, a broken row or a barcode a spreadsheet program already rounded stops the
whole file. File contents are untrusted data.
"""

import csv
import io
import re
from decimal import Decimal
from pathlib import Path

from pricor.domain.store_export import StoreExport, StoreItem
from pricor.shared.ports.spreadsheet import (
    FileTooLargeError,
    SpreadsheetError,
    TooManyRowsError,
    UnsupportedFormatError,
)
from pricor.store_update.ports.store_export_reader import NotAStoreExportError

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ROWS = 200_000

URL_ID = "Identificador de URL"
NAME = "Nombre"
PRICE = "Precio"
PROMOTIONAL_PRICE = "Precio promocional"
SKU = "SKU"
BARCODE = "Código de barras"
COST = "Costo"
STOCK = "Stock"
_NEEDED = (URL_ID, NAME, PRICE, PROMOTIONAL_PRICE, SKU, BARCODE)
_PROPERTIES = tuple(
    (f"Nombre de propiedad {number}", f"Valor de propiedad {number}") for number in (1, 2, 3)
)

_DELIMITERS = (";", ",", "\t")
_BOM = b"\xef\xbb\xbf"
# At most two decimals: `15.000` is fifteen thousand to a reader in Argentina, never fifteen.
_PRICE = re.compile(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]{1,2})?")
_ROUNDED_NUMBER = re.compile(r"[0-9](?:[.,][0-9]+)?E\+[0-9]+", re.IGNORECASE)


class TiendanubeExportReader:
    def __init__(self, max_file_bytes: int = MAX_FILE_BYTES, max_rows: int = MAX_ROWS):
        self.max_file_bytes = max_file_bytes
        self.max_rows = max_rows

    def read(self, path: Path) -> StoreExport:
        return self.parse(self.load(path), path.name)

    def parse(self, data: bytes, name: str) -> StoreExport:
        text, encoding = decode(data)
        delimiter, columns = layout(text)
        records = csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, strict=True)
        rows: list[tuple[int, tuple[str, ...]]] = []
        try:
            header = tuple(next(records))
            for row_number, record in enumerate(records, start=2):
                if not any(cell.strip() for cell in record):
                    continue
                if len(record) != len(header):
                    raise SpreadsheetError(
                        f"row {row_number} has {len(record)} cells and the header has {len(header)}"
                    )
                rows.append((row_number, tuple(record)))
                if len(rows) > self.max_rows:
                    raise TooManyRowsError(f"the file has more than {self.max_rows} rows")
        except csv.Error as error:
            raise SpreadsheetError(f"cannot read {name}: {error}") from error
        if not rows:
            raise SpreadsheetError("the file has no products")

        names: dict[str, str] = {}
        for _, cells in rows:
            if product := cells[columns[NAME]].strip():
                names.setdefault(cells[columns[URL_ID]].strip(), product)
        items = tuple(_item(row_number, cells, columns, names) for row_number, cells in rows)
        return StoreExport(header, items, encoding, delimiter)

    def load(self, path: Path) -> bytes:
        if path.suffix.lower() != ".csv":
            raise UnsupportedFormatError("the store export must be the .csv file the store produces")
        try:
            size = path.stat().st_size
            if size > self.max_file_bytes:
                raise FileTooLargeError(
                    f"{path.name} is {size} bytes; the limit is {self.max_file_bytes}"
                )
            return path.read_bytes()
        except OSError as error:
            raise SpreadsheetError(f"cannot read {path.name}: {error.strerror}") from error


def decode(data: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig" if data.startswith(_BOM) else "utf-8", "cp1252"):
        try:
            return data.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    raise SpreadsheetError("cannot decode the file as text")


def layout(text: str) -> tuple[str, dict[str, int]]:
    """The delimiter under which the needed columns appear, and where each column is."""
    first_line = text.split("\n", 1)[0].rstrip("\r")
    closest: tuple[str, ...] = _NEEDED
    for delimiter in _DELIMITERS:
        header = next(csv.reader([first_line], delimiter=delimiter), [])
        names = [name.strip() for name in header]
        known = (*_NEEDED, COST, STOCK, *(name for pair in _PROPERTIES for name in pair))
        wrong = tuple(
            name for name in known if names.count(name) > 1 or (name in _NEEDED and name not in names)
        )
        if not wrong:
            return delimiter, {name: names.index(name) for name in known if name in names}
        if len(wrong) < len(closest):
            closest = wrong
    raise NotAStoreExportError(closest)


def _item(
    row_number: int, cells: tuple[str, ...], columns: dict[str, int], names: dict[str, str]
) -> StoreItem:
    def cell(column: str) -> str:
        return cells[columns[column]].strip() if column in columns else ""

    url_id = cell(URL_ID)
    if not url_id:
        raise SpreadsheetError(f"row {row_number} has no value in {URL_ID!r}")
    if _ROUNDED_NUMBER.fullmatch(cell(BARCODE)):
        raise SpreadsheetError(
            f"row {row_number} has a barcode that a spreadsheet program rounded "
            f"({cell(BARCODE)}); export the products again and do not save the file from there"
        )
    return StoreItem(
        row_number=row_number,
        url_id=url_id,
        name=names.get(url_id, ""),
        variant=tuple((cell(name), cell(value)) for name, value in _PROPERTIES if cell(value)),
        sku=cell(SKU),
        barcode=cell(BARCODE),
        price=_price(row_number, PRICE, cell(PRICE)),
        promotional_price=_price(row_number, PROMOTIONAL_PRICE, cell(PROMOTIONAL_PRICE)),
        cost=_price(row_number, COST, cell(COST)),
        cells=cells,
    )


def _price(row_number: int, column: str, written: str) -> Decimal | None:
    if not written:
        return None
    if not _PRICE.fullmatch(written):
        raise SpreadsheetError(
            f"row {row_number} has a value in {column!r} that is not a price "
            f"such as 15,000.00: {written[:40]!r}"
        )
    return Decimal(written.replace(",", ""))
