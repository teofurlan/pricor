"""The products a shop already has in its online store, as the store exported them.

One `StoreItem` is one row of the export: a product, or one variant of it. The typed fields are
what matching and the review need; `cells` keeps the whole row exactly as it was read, so the
update file can be written from it without changing anything the user did not approve.
"""

from dataclasses import dataclass
from decimal import Decimal


@dataclass(frozen=True)
class StoreItem:
    row_number: int  # 1-based position in the file, as a spreadsheet program shows it
    url_id: str  # the store's identifier: the variants of one product share it
    name: str  # the product's name, also on the variant rows that leave it blank
    variant: tuple[tuple[str, str], ...]  # (property, value), e.g. (("Talle", "S"),); empty without variants
    sku: str  # "" when the shop left it blank; leading zeros are kept
    barcode: str
    price: Decimal | None  # None when the cell is blank
    promotional_price: Decimal | None
    cost: Decimal | None
    cells: tuple[str, ...]


@dataclass(frozen=True)
class StoreExport:
    header: tuple[str, ...]
    items: tuple[StoreItem, ...]
    encoding: str  # Python codec name that reproduces the file, byte-order mark included
    delimiter: str
