"""The standard products file drops optional columns that no row fills; custom formats do not."""

import csv
import io
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.domain.contract import ContractRecord
from pricor.shared.ports.exporter import ImportExport
from pricor.shared.ports.output_format import OutputColumn, OutputFormat, OutputProposal
from pricor.shared.ports.price_history import ImportedRecord

CORE = ["supplier_code", "description", "unit_cost_net", "currency"]
OPTIONAL = ["vat_rate", "units_per_pack", "barcode", "suggested_retail_price"]
BARE = ContractRecord("A", "Tuerca", Decimal("1.5"), "ARS")


def view(supplier="Alfa", **filled):
    record = ContractRecord("B", "Clavo", Decimal("2"), "ARS", **filled)
    return ImportExport(supplier, (ImportedRecord(2, BARE), ImportedRecord(3, record)), (), ("a",))


def csv_header(content: bytes) -> list[str]:
    return next(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))


def xlsx_header(content: bytes) -> list[str]:
    sheet = load_workbook(io.BytesIO(content)).worksheets[0]
    return [cell.value for cell in sheet[1]]


HEADERS = [("csv", CsvExporter(), csv_header), ("xlsx", XlsxExporter(), xlsx_header)]


@pytest.mark.parametrize("_name, exporter, header", HEADERS)
def test_empty_optional_columns_are_not_written(_name, exporter, header):
    assert header(exporter.export(view())) == [*CORE, "source_row"]


@pytest.mark.parametrize("_name, exporter, header", HEADERS)
@pytest.mark.parametrize(
    "field, value",
    [
        ("vat_rate", Decimal("21")),
        ("units_per_pack", Decimal("6")),
        ("barcode", "0779"),
        ("suggested_retail_price", Decimal("9.9")),
    ],
)
def test_an_optional_column_is_kept_when_any_row_has_a_value(_name, exporter, header, field, value):
    columns = header(exporter.export(view(**{field: value})))
    assert columns == [*CORE, field, "source_row"]


@pytest.mark.parametrize("_name, exporter, header", HEADERS)
def test_an_empty_barcode_text_counts_as_empty(_name, exporter, header):
    assert header(exporter.export(view(barcode=""))) == [*CORE, "source_row"]


@pytest.mark.parametrize("_name, exporter, header", HEADERS)
def test_combined_export_decides_presence_over_all_parts(_name, exporter, header):
    with_vat = view("Alfa", vat_rate=Decimal("21"))
    without = view("Beta")
    content = exporter.export_combined([without, with_vat], None)
    assert header(content) == ["supplier", *CORE, "vat_rate", "source_row"]
    assert header(exporter.export_combined([without, view("Gamma")], None)) == ["supplier", *CORE, "source_row"]


def test_combined_csv_rows_share_the_header_width():
    content = CsvExporter().export_combined([view("Beta"), view("Alfa", vat_rate=Decimal("21"))], None)
    rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig"), newline="")))
    assert {len(row) for row in rows} == {len(rows[0])}
    assert rows[1][5] == "" and rows[3][5] == ""  # Beta rows leave IVA blank
    assert rows[4][5] == "21"


def test_a_custom_format_keeps_every_defined_column_even_when_empty():
    names = (("Cod", "supplier_code"), ("IVA", "vat_rate"), ("EAN", "barcode"))
    layout = OutputFormat(
        "Mine",
        "confirmed",
        tuple(
            OutputColumn(i, name, (), OutputProposal(f"field:{field}", "test", 1.0), f"field:{field}")
            for i, (name, field) in enumerate(names)
        ),
    )
    data = view()
    csv_out = CsvExporter().export_formatted(data, layout)
    assert csv_header(csv_out) == ["Cod", "IVA", "EAN"]
    assert xlsx_header(XlsxExporter().export_formatted(data, layout)) == ["Cod", "IVA", "EAN"]
    combined = CsvExporter().export_combined([data], layout)
    assert csv_header(combined) == ["supplier", "Cod", "IVA", "EAN"]


def test_spanish_headers_follow_the_present_columns():
    data = ImportExport("Alfa", view().accepted, (), ("a",), language="es")
    assert csv_header(CsvExporter().export(data)) == ["Código", "Descripción", "Costo neto", "Moneda", "Fila original"]
