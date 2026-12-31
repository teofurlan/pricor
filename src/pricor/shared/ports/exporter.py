"""Port for turning an approved import into files a store can use.

Two artifacts per import: the products in the target contract (`export`) and
the rejected-rows report (`export_rejected`). Both are built from the same
`ImportExport` view, so a file can never disagree with what the user approved.
"""

from dataclasses import dataclass
from collections.abc import Sequence
from typing import TYPE_CHECKING, Protocol

from pricor.shared.ports.price_history import ImportedRecord

if TYPE_CHECKING:
    from pricor.shared.ports.output_format import OutputFormat, Pricing
    from pricor.shared.ports.standard_columns import StandardColumns

# Fixed order of the exported product columns: the target contract fields in
# declaration order, then traceability.
CONTRACT_COLUMNS = (
    "supplier_code",
    "description",
    "unit_cost_net",
    "currency",
    "vat_rate",
    "units_per_pack",
    "barcode",
    "suggested_retail_price",
)
# Written only when section rows provided a category for imported products.
CATEGORY_COLUMNS = ("category",)
# Written only when an optional unit_price column was imported.
UNIT_PRICE_COLUMNS = ("unit_price",)
# Written between the contract and traceability columns, only when some record was converted.
CONVERTED_COLUMNS = ("unit_cost_net_converted", "fx_rate", "fx_source", "fx_date")
TRACEABILITY_COLUMNS = ("source_row",)  # 1-based row number in the supplier's file
PRODUCT_COLUMNS = CONTRACT_COLUMNS + TRACEABILITY_COLUMNS

# Fixed leading columns of the rejected-rows report; the original cells follow.
REJECTED_COLUMNS = ("source_row", "reasons")

# Values of the `delimiter` request parameter of the CSV downloads, and the character each writes.
CSV_DELIMITERS = {"comma": ",", "semicolon": ";"}
DEFAULT_DELIMITER = "comma"

# First column of a combined export: the supplier each row came from.
SUPPLIER_COLUMN = "supplier"


@dataclass(frozen=True)
class RejectedEntry:
    row_number: int
    cells: tuple[str, ...]  # the original cells, as text
    reasons: tuple[str, ...]


@dataclass(frozen=True)
class ImportExport:
    supplier_name: str
    accepted: tuple[ImportedRecord, ...]
    rejected: tuple[RejectedEntry, ...]
    source_headers: tuple[str, ...]  # names for the original cells in the rejected report
    language: str = "en"
    pricing: "Pricing | None" = None  # the selling-price setting this import was approved with
    # What the store had changed about the standard columns at approval (None: nothing).
    standard_columns: "StandardColumns | None" = None


@dataclass(frozen=True)
class PreviewColumn:
    """A standard column a list brings, whether or not the store writes it."""

    field: str
    name: str
    standard_name: str
    visible: bool


@dataclass(frozen=True)
class ProductsPreview:
    """The start of the products file, cell for cell as text."""

    header: tuple[str, ...]
    rows: tuple[tuple[str, ...], ...]
    total: int  # rows in the whole file
    columns: tuple[PreviewColumn, ...] | None  # None: a format of the store's own, with fixed columns
    # The currencies of the selling prices of every row, not only of these; None: the file has none.
    selling_price_currencies: tuple[str, ...] | None = None


class ProductsPreviewer(Protocol):
    def preview(
        self, data: ImportExport, output_format: "OutputFormat | None", limit: int
    ) -> ProductsPreview:
        """The header and first `limit` rows `export` (or `export_formatted`) would write."""
        ...


class Exporter(Protocol):
    format: str  # "csv", "xlsx": the value of the `format` request parameter
    media_type: str
    extension: str  # with the dot

    def export(self, data: ImportExport) -> bytes:
        """The products file."""
        ...

    def export_rejected(self, data: ImportExport) -> bytes:
        """The rejected-rows report."""
        ...

    def export_combined(self, parts: Sequence[ImportExport], output_format: "OutputFormat | None") -> bytes:
        """The accepted rows of several imports in one file, a `supplier` column first."""
        ...

    def export_rejected_combined(self, parts: Sequence[ImportExport]) -> bytes:
        """The rejected rows of several imports in one report, a `supplier` column first."""
        ...
