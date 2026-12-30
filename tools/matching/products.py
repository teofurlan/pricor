"""The products of the real lists, read with fixed columns so that no classifier is involved."""

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pricor.shared.ports.spreadsheet import Cell, SpreadsheetReader


@dataclass(frozen=True)
class ListSource:
    """Where each value is in one supplier's list (zero-based column indexes)."""

    id: str
    code: int
    description: int
    price: int
    brand: int | None = None


# Suppliers of the same trade. A supplier appears once even if it publishes several lists.
STATIONERY = (
    ListSource("distrilap-libreria", code=0, description=1, price=2),
    ListSource("megamayorista-libreria", code=0, description=1, price=2),
)
HARDWARE = (
    ListSource("dipel-lista-pagina-web", code=1, description=2, price=5, brand=3),
    ListSource("distribucion-masiva-ferreteria", code=0, description=3, price=5),
    ListSource("electricidad-emilio", code=1, description=2, price=4),
    ListSource("bulonera-camba-completa", code=1, description=2, price=4),
)


@dataclass(frozen=True)
class Product:
    source: str
    row: int  # as shown by the spreadsheet program, from 1
    code: str
    description: str
    brand: str | None
    price: str  # as written in the list: only shown to the person who labels

    @property
    def id(self) -> str:
        return f"{self.source}#{self.row}"

    @property
    def text(self) -> str:
        if self.brand and self.brand.casefold() not in self.description.casefold():
            return f"{self.description} {self.brand}"
        return self.description


def _text(cell: Cell) -> str:
    if isinstance(cell, Decimal) and cell == cell.to_integral_value():
        cell = int(cell)
    return " ".join(str(cell).split()) if cell is not None else ""


def _has_price(text: str) -> bool:
    return any(char in "123456789" for char in text)


def read_products(source: ListSource, path: Path, reader: SpreadsheetReader) -> list[Product]:
    """Every row with a code, a description and a price other than zero."""
    products = []
    for number, row in enumerate(reader.read_sheet(path).rows, start=1):

        def value(column: int | None) -> str:
            return _text(row[column]) if column is not None and column < len(row) else ""

        code, description, price = value(source.code), value(source.description), value(source.price)
        if code and description and _has_price(price):
            products.append(
                Product(source.id, number, code, description, value(source.brand) or None, price)
            )
    return products
