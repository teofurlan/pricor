"""Port for reading the products file a shop exports from its online store."""

from pathlib import Path
from typing import Protocol

from pricor.domain.store_export import StoreExport
from pricor.shared.ports.spreadsheet import SpreadsheetError


class NotAStoreExportError(SpreadsheetError):
    """The file opens fine but its columns are not those of a store's products export.

    `missing` names the needed columns that are absent, or that appear more than once.
    """

    def __init__(self, missing: tuple[str, ...]):
        super().__init__(
            "the file is not a products export of the store; "
            f"columns missing or repeated: {', '.join(missing)}"
        )
        self.missing = missing


class StoreExportReader(Protocol):
    def read(self, path: Path) -> StoreExport:
        """Read the whole export. A row that cannot be trusted stops the file and is named."""
        ...
