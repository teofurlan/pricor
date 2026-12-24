"""Port for the links a user made by hand between supplier codes and store products."""

from collections.abc import Sequence
from typing import Protocol

from pricor.domain.store_match import StoreLink

StoreItemId = tuple[str, tuple[tuple[str, str], ...]]  # (url_id, variant), as in `StoreItem`


class StoreLinkStore(Protocol):
    """Suppliers and codes are matched by normalized text, as saved plans are."""

    def list(self, supplier: str) -> tuple[StoreLink, ...]: ...

    def replace(self, supplier: str, supplier_code: str, items: Sequence[StoreItemId]) -> None:
        """Make `items` the only ones linked to the code; none removes its links.

        An item has one code per supplier: linking it to another code moves it.
        """
        ...
