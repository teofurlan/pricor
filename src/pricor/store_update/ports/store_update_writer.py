"""Port for writing the file a shop imports to update the prices of its online store."""

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path
from typing import Protocol


class StoreUpdateWriter(Protocol):
    media_type: str
    extension: str  # with the dot

    def write(self, export: Path, prices: Mapping[int, Decimal]) -> bytes:
        """The store's own export with only these prices changed, by row number of the file.

        It carries the products that have a new price and leaves the rest out.
        """
        ...
