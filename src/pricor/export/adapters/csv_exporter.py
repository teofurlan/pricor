"""CSV exporter.

Format: UTF-8 with a byte-order mark (so Excel detects the encoding), `,` as
delimiter, CRLF line ends and RFC 4180 quoting. Every value is written as
text; decimals keep their own digits (`855.00`) and use `.` as the decimal
separator, or `,` when the delimiter is `;` (text keeps its own marks). A
spreadsheet program that turns text into numbers on open will drop leading zeros
of codes: use the XLSX export for that, or import the CSV with the code columns
declared as text. Excel installed with a `;` list separator (es-AR)
needs `delimiter=semicolon` on the download (`CsvExporter(delimiter=";")`).

Text that a spreadsheet would run as a formula is neutralized (see `neutralize`).
"""

from collections.abc import Iterator, Sequence
from itertools import islice

from pricor.export.adapters.export_common import (
    combined_products,
    combined_rejected,
    formatted_product_values,
    previewed_columns,
    product_columns,
    product_headers,
    product_values,
    rejected_header,
    rejected_width,
    selling_price_currencies,
)
from pricor.export.adapters.reason_text import join_reasons
from pricor.shared.ports.exporter import ImportExport, ProductsPreview
from pricor.shared.ports.output_format import OutputFormat
from pricor.shared.adapters.csv_writing import csv_bytes, csv_cell


def _products(data: ImportExport, output_format: OutputFormat | None) -> tuple[list[str], Iterator[list[object]]]:
    """Header and rows of the products file: the confirmed layout's columns, or the standard ones."""
    if output_format is not None and output_format.state == "confirmed":
        layout = output_format
        return [column.name for column in layout.columns], (
            formatted_product_values(item.row_number, item.record, layout) for item in data.accepted
        )
    columns = product_columns(data)
    return list(product_headers(columns, data.language, data)), (
        product_values(item.row_number, item.record, columns) for item in data.accepted
    )


class CsvExporter:
    format = "csv"
    media_type = "text/csv; charset=utf-8"
    extension = ".csv"

    def __init__(self, delimiter: str = ","):
        self.delimiter = delimiter

    def with_delimiter(self, delimiter: str) -> "CsvExporter":
        """The same exporter writing `delimiter` between fields."""
        return CsvExporter(delimiter)

    def export(self, data: ImportExport) -> bytes:
        return csv_bytes(*_products(data, None), self.delimiter)

    def export_formatted(self, data: ImportExport, output_format: OutputFormat) -> bytes:
        return csv_bytes(*_products(data, output_format), self.delimiter)

    def preview(self, data: ImportExport, output_format: OutputFormat | None, limit: int) -> ProductsPreview:
        header, rows = _products(data, output_format)
        own = output_format if output_format is not None and output_format.state == "confirmed" else None
        return ProductsPreview(
            tuple(csv_cell(name) for name in header),
            tuple(tuple(csv_cell(value) for value in row) for row in islice(rows, limit)),
            len(data.accepted),
            previewed_columns(data) if own is None else None,
            None if own is None else selling_price_currencies(data, own),
        )

    def export_rejected(self, data: ImportExport) -> bytes:
        width = rejected_width(data)
        rows = (
            [entry.row_number, join_reasons(entry.reasons, data.language), *entry.cells, *[""] * (width - len(entry.cells))]
            for entry in data.rejected
        )
        return csv_bytes(rejected_header(data), rows, self.delimiter)

    def export_combined(self, parts: Sequence[ImportExport], output_format: OutputFormat | None) -> bytes:
        header, rows = combined_products(parts, output_format)
        return csv_bytes(header, rows, self.delimiter)

    def export_rejected_combined(self, parts: Sequence[ImportExport]) -> bytes:
        header, rows = combined_rejected(parts)
        return csv_bytes(header, rows, self.delimiter)
