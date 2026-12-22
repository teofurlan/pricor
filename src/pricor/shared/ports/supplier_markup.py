"""Port for the markup a user set for one supplier, which replaces the store-wide one."""

from decimal import Decimal
from typing import Protocol


class SupplierMarkupStore(Protocol):
    """Suppliers are matched by normalized name, as saved plans are."""

    def get(self, supplier: str) -> Decimal | None:
        """The supplier's own markup, or `None` when the store-wide one applies."""
        ...

    def save(self, supplier: str, markup_percent: Decimal) -> None: ...

    def delete(self, supplier: str) -> None: ...
