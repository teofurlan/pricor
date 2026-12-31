"""Shared formatting rules of the file exporters."""

from collections.abc import Sequence
from dataclasses import replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from pricor.domain.contract import ContractRecord
from pricor.shared.ports.exporter import (
    CATEGORY_COLUMNS,
    CONVERTED_COLUMNS,
    REJECTED_COLUMNS,
    SUPPLIER_COLUMN,
    TRACEABILITY_COLUMNS,
    UNIT_PRICE_COLUMNS,
    ImportExport,
    PreviewColumn,
)

from pricor.shared.ports.output_format import (
    SELLING_PRICE_CURRENCY_SOURCE,
    SELLING_PRICE_SOURCE,
    OutputFormat,
    Pricing,
    cost_to_price,
    parse_decimal_text,
    selling_price,
)
from pricor.shared.ports.standard_columns import StandardColumns, standard_label
from pricor.shared.adapters.csv_writing import decimal_text
from pricor.export.adapters.reason_text import join_reasons

_SPANISH_REPORT_HEADERS = {"reasons": "Motivos", SUPPLIER_COLUMN: "Proveedor"}


def column_label(name: str, language: str = "en") -> str:
    """Display header for a canonical export column name."""
    if language == "es" and name in _SPANISH_REPORT_HEADERS:
        return _SPANISH_REPORT_HEADERS[name]
    return standard_label(name, language)


def rejected_header(data: ImportExport) -> list[str]:
    """Fixed columns, then one name per original cell (`column_N` / `Columna N` where none is known)."""
    width = max((len(entry.cells) for entry in data.rejected), default=0)
    width = max(width, len(data.source_headers))
    names = [
        data.source_headers[i]
        if i < len(data.source_headers)
        else (f"Columna {i + 1}" if data.language == "es" else f"column_{i}")
        for i in range(width)
    ]
    leading = [column_label(col, data.language) for col in REJECTED_COLUMNS]
    return [*leading, *names]


def rejected_width(data: ImportExport) -> int:
    return len(rejected_header(data)) - len(REJECTED_COLUMNS)


# The standard products file, in order: each group of columns with the record attribute that
# decides whether the group is written (`None`: always). A group is written when at least one
# exported row has a non-empty value for that attribute.
_ALWAYS = ("supplier_code", "description", "unit_cost_net", "currency")
_COLUMN_GROUPS: tuple[tuple[tuple[str, ...], str | None], ...] = (
    (_ALWAYS, None),
    (("vat_rate",), "vat_rate"),
    (("units_per_pack",), "units_per_pack"),
    (("barcode",), "barcode"),
    (("suggested_retail_price",), "suggested_retail_price"),
    (CATEGORY_COLUMNS, "category"),
    (UNIT_PRICE_COLUMNS, "unit_price"),
    (CONVERTED_COLUMNS, "unit_cost_net_converted"),
    (TRACEABILITY_COLUMNS, None),
)


def _filled(value: object) -> bool:
    return value is not None and value != ""


def present_columns(*parts: ImportExport) -> tuple[str, ...]:
    """The standard columns with a value in some row of `parts`, in Pricor's order.

    Several parts (a combined export) are decided together so they share one header.
    """
    records = [item.record for part in parts for item in part.accepted]
    columns: list[str] = []
    for names, driver in _COLUMN_GROUPS:
        if driver is None or any(_filled(getattr(record, driver)) for record in records):
            columns.extend(names)
    return tuple(columns)


def _changes(*parts: ImportExport) -> StandardColumns:
    """What the store had changed when the last of `parts` was approved.

    Hiding, renaming or moving a column changes no value, so files approved before and after
    a change can still be combined: the most recent choice holds for all of them.
    """
    return parts[-1].standard_columns or StandardColumns()


def product_columns(*parts: ImportExport) -> tuple[str, ...]:
    """The columns of the standard file, with the store's changes applied."""
    return _changes(*parts).visible(present_columns(*parts))


def product_headers(columns: Sequence[str], language: str, *parts: ImportExport) -> tuple[str, ...]:
    """Display headers for `columns` of the standard file of `parts`."""
    changes = _changes(*parts)
    return tuple(changes.name_of(col, language) for col in columns)


def previewed_columns(data: ImportExport) -> tuple[PreviewColumn, ...]:
    """Every column this list brings, hidden ones too, so the store can choose."""
    changes = _changes(data)
    return tuple(
        PreviewColumn(
            field, changes.name_of(field, data.language), standard_label(field, data.language),
            field not in changes.hidden,
        )
        for field in changes.arranged(present_columns(data))
    )


def product_fields(row_number: int, record: ContractRecord) -> dict[str, object]:
    """Every exportable field of one row by column name (Decimal/None for numbers, str for text)."""
    return {
        "supplier_code": record.supplier_code,
        "description": record.description,
        "unit_cost_net": record.unit_cost_net,
        "currency": record.currency,
        "vat_rate": record.vat_rate,
        "units_per_pack": record.units_per_pack,
        "barcode": record.barcode,
        "suggested_retail_price": record.suggested_retail_price,
        "category": record.category,
        "unit_price": record.unit_price,
        "unit_cost_net_converted": record.unit_cost_net_converted,
        "fx_rate": record.fx_rate,
        "fx_source": record.fx_source,
        "fx_date": record.fx_date,
        "source_row": row_number,
    }


def product_values(row_number: int, record: ContractRecord, columns: Sequence[str]) -> list[object]:
    """Typed values of `columns` for one row."""
    fields = product_fields(row_number, record)
    return [fields[column] for column in columns]



_CENTS = Decimal("0.01")


def _as_decimal(value: object) -> Decimal | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, Decimal):
        return value if value.is_finite() else None
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        return parse_decimal_text(value)
    return None


def apply_kind(value: object, kind: str | None) -> object:
    """Shape one value by its column type; `None` (legacy) and missing values stay as they are."""
    if kind is None or value is None:
        return value
    if kind in ("text", "description", "code"):
        return decimal_text(value) if isinstance(value, Decimal) else str(value)
    number = _as_decimal(value)
    if number is None:
        return value
    if kind != "price":
        return number
    try:
        return number.quantize(_CENTS, rounding=ROUND_HALF_UP)
    except InvalidOperation:  # too many digits for the context: keep the value as written
        return value


def _priced(record: ContractRecord, pricing: Pricing) -> tuple[Decimal | None, str | None]:
    """The selling price of one row and its currency; both `None` when there is no price."""
    net, currency = cost_to_price(record)
    cost = _as_decimal(net)
    price = None if cost is None else selling_price(cost, pricing, record.vat_rate)
    return price, None if price is None else currency


def selling_price_currencies(data: ImportExport, output_format: OutputFormat) -> tuple[str, ...] | None:
    """The currencies of the selling prices of the whole file; `None` when it has none."""
    if not output_format.uses_selling_price():
        return None
    found = (_priced(item.record, output_format.pricing)[1] for item in data.accepted)
    return tuple(sorted({currency for currency in found if currency})) or None


def formatted_product_values(
    row_number: int, record: ContractRecord, output_format: OutputFormat
) -> list[object]:
    """Project already-computed values, never interpret source text as code."""
    fields = product_fields(row_number, record)
    values = []
    for column in output_format.columns:
        source = column.source
        if source is None:
            raise ValueError("output format has an unconfirmed source")
        if source == "empty":
            values.append(None)
        elif source == SELLING_PRICE_SOURCE:
            values.append(_priced(record, output_format.pricing)[0])
        elif source == SELLING_PRICE_CURRENCY_SOURCE:
            values.append(_priced(record, output_format.pricing)[1])
        elif source.startswith("field:"):
            values.append(fields[source.removeprefix("field:")])
        elif source.startswith("constant:"):
            values.append(source.removeprefix("constant:"))
        else:
            raise ValueError("output format has an invalid source")
        values[-1] = apply_kind(values[-1], column.kind)
    return values


def combined_products(
    parts: Sequence[ImportExport], output_format: OutputFormat | None
) -> tuple[list[str], list[list[object]]]:
    """Header and rows of several imports in one table, the supplier name first on every row.

    Without a layout the optional columns appear when any import has a value for them.
    """
    language = "es" if any(part.language == "es" for part in parts) else "en"
    columns: tuple[str, ...] = ()
    if output_format is not None:
        header = [column.name for column in output_format.columns]
    else:
        columns = product_columns(*parts)
        header = list(product_headers(columns, language, *parts))
    rows: list[list[object]] = []
    for part in parts:
        # The columns are shared, but each import keeps the markup it was approved with.
        layout = output_format
        if layout is not None and part.pricing is not None:
            layout = replace(layout, pricing=part.pricing)
        for item in part.accepted:
            values = (
                formatted_product_values(item.row_number, item.record, layout)
                if layout is not None
                else product_values(item.row_number, item.record, columns)
            )
            rows.append([part.supplier_name, *values])
    return [column_label(SUPPLIER_COLUMN, language), *header], rows


def combined_rejected(parts: Sequence[ImportExport]) -> tuple[list[str], list[list[object]]]:
    """The rejected report of several imports, padded with empty cells to the widest layout.

    Each supplier's file names its columns differently, so the original cells go under
    neutral `cell_1..cell_N` (`Celda 1..Celda N` in Spanish) headings instead of one file's names.
    """
    language = "es" if any(part.language == "es" for part in parts) else "en"
    cells_width = max((len(rejected_header(part)) - len(REJECTED_COLUMNS) for part in parts), default=0)
    cell_prefix = "Celda " if language == "es" else "cell_"
    widest = [
        *(column_label(col, language) for col in REJECTED_COLUMNS),
        *(f"{cell_prefix}{n}" for n in range(1, cells_width + 1)),
    ]
    rows: list[list[object]] = [
        [
            part.supplier_name, entry.row_number, join_reasons(entry.reasons, language),
            *entry.cells, *[""] * (cells_width - len(entry.cells)),
        ]
        for part in parts
        for entry in part.rejected
    ]
    return [column_label(SUPPLIER_COLUMN, language), *widest], rows
