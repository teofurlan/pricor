import csv
import io
from decimal import Decimal

from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.price_report.adapters.report_csv_exporter import REPORT_COLUMNS, ReportCsvExporter
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.domain.contract import ContractRecord
from pricor.domain.price_report import compare_price_lists
from pricor.shared.ports.exporter import ImportExport, RejectedEntry
from pricor.shared.ports.output_format import OutputColumn, OutputFormat, OutputProposal
from pricor.shared.ports.price_history import ImportedRecord


def _csv_rows(raw: bytes) -> list[list[str]]:
    text = raw.decode("utf-8-sig")
    return list(csv.reader(io.StringIO(text)))


def _sample_export(language: str = "es") -> ImportExport:
    record = ContractRecord(
        supplier_code="00123",
        description="Tornillo 8x1",
        unit_cost_net=Decimal("125.50"),
        currency="USD",
        vat_rate=Decimal("21"),
        units_per_pack=10,
        barcode="7790001234567",
        suggested_retail_price=Decimal("200.00"),
        unit_price=Decimal("12.55"),
        unit_cost_net_converted=Decimal("150600.00"),
        fx_rate=Decimal("1200.00"),
        fx_source="bna:venta",
        fx_date="2026-10-01",
    )
    return ImportExport(
        supplier_name="Ferretería Norte",
        accepted=(ImportedRecord(2, record),),
        rejected=(RejectedEntry(3, ("", "Sin código"), ("missing code",)),),
        source_headers=("Cod",),
        language=language,
    )


def test_csv_products_and_rejected_use_spanish_headers_when_es():
    data = _sample_export("es")
    exporter = CsvExporter()

    products = _csv_rows(exporter.export(data))
    assert products[0] == [
        "Código",
        "Descripción",
        "Costo neto",
        "Moneda",
        "IVA",
        "Unidades por bulto",
        "Código de barras",
        "Precio sugerido",
        "Precio unitario",
        "Costo convertido",
        "Cotización",
        "Fuente de cotización",
        "Fecha de cotización",
        "Fila original",
    ]
    assert products[1][0] == "00123"
    assert products[1][2] == "125.50"

    rejected = _csv_rows(exporter.export_rejected(data))
    assert rejected[0] == ["Fila original", "Motivos", "Cod", "Columna 2"]


def test_xlsx_uses_spanish_headers_sheet_names_and_preserves_cell_types():
    data = _sample_export("es")
    book = load_workbook(io.BytesIO(XlsxExporter().export(data)))

    assert book.sheetnames == ["Productos", "Filas rechazadas"]
    products = book["Productos"]
    headers = [products.cell(1, col).value for col in range(1, 15)]
    assert headers[:4] == ["Código", "Descripción", "Costo neto", "Moneda"]
    assert headers[-1] == "Fila original"

    # Leading zeros on code must stay text; net cost must stay numeric.
    code_cell = products.cell(2, 1)
    assert code_cell.value == "00123"
    assert code_cell.data_type == "s"
    cost_cell = products.cell(2, 3)
    assert cost_cell.value == 125.5

    rejected = book["Filas rechazadas"]
    assert [rejected.cell(1, col).value for col in range(1, 5)] == [
        "Fila original",
        "Motivos",
        "Cod",
        "Columna 2",
    ]


def test_combined_exports_use_spanish_headers_and_respect_custom_output_format():
    data = _sample_export("es")
    exporter = CsvExporter()

    combined = _csv_rows(exporter.export_combined([data], None))
    assert combined[0][0] == "Proveedor"
    assert combined[0][1:5] == ["Código", "Descripción", "Costo neto", "Moneda"]
    assert combined[0][-1] == "Fila original"

    custom = OutputFormat(
        name="plantilla.xlsx",
        state="confirmed",
        columns=(
            OutputColumn(
                0,
                "MI_SKU",
                (),
                OutputProposal("field:supplier_code", "heuristics", 1.0),
                "field:supplier_code",
            ),
            OutputColumn(
                1,
                "MI_COSTO",
                (),
                OutputProposal("field:unit_cost_net", "heuristics", 1.0),
                "field:unit_cost_net",
            ),
        ),
    )
    combined_custom = _csv_rows(exporter.export_combined([data], custom))
    assert combined_custom[0] == ["Proveedor", "MI_SKU", "MI_COSTO"]

    rejected = _csv_rows(exporter.export_rejected_combined([data]))
    assert rejected[0] == ["Proveedor", "Fila original", "Motivos", "Celda 1", "Celda 2"]


RAW_REASONS = ("Costo: not a number: 'abc'", "missing code")
SPANISH_REASONS = (
    "Costo: no es un número: 'abc'; Esta fila tiene un problema que no pudimos describir. "
    "Revise sus valores en el archivo original."
)


def _export_with_reasons(language: str) -> ImportExport:
    base = _sample_export(language)
    return ImportExport(
        supplier_name=base.supplier_name,
        accepted=base.accepted,
        rejected=(RejectedEntry(3, ("", "Sin código"), RAW_REASONS),),
        source_headers=base.source_headers,
        language=language,
    )


def test_rejected_reasons_are_spanish_in_every_rejected_export_when_es():
    data = _export_with_reasons("es")
    exporter = CsvExporter()

    assert _csv_rows(exporter.export_rejected(data))[1][1] == SPANISH_REASONS
    assert _csv_rows(exporter.export_rejected_combined([data]))[1][2] == SPANISH_REASONS

    sheet = load_workbook(io.BytesIO(XlsxExporter().export(data)))["Filas rechazadas"]
    assert sheet.cell(2, 2).value == SPANISH_REASONS

    combined = load_workbook(io.BytesIO(XlsxExporter().export_rejected_combined([data]))).active
    assert SPANISH_REASONS in [cell.value for cell in combined[2]]


def test_rejected_reasons_stay_english_in_every_rejected_export_when_en():
    data = _export_with_reasons("en")
    english = "; ".join(RAW_REASONS)
    exporter = CsvExporter()

    assert _csv_rows(exporter.export_rejected(data))[1][1] == english
    assert _csv_rows(exporter.export_rejected_combined([data]))[1][2] == english

    sheet = load_workbook(io.BytesIO(XlsxExporter().export(data)))["Rejected rows"]
    assert sheet.cell(2, 2).value == english


def test_combined_rejected_reasons_follow_the_combined_language():
    spanish, english = _export_with_reasons("es"), _export_with_reasons("en")

    rows = _csv_rows(CsvExporter().export_rejected_combined([english, spanish]))

    assert rows[0][2] == "Motivos"
    assert [row[2] for row in rows[1:]] == [SPANISH_REASONS, SPANISH_REASONS]


def test_report_csv_exporter_uses_spanish_headers_when_es_and_english_by_default():
    before = [
        ContractRecord("A1", "Tornillo", Decimal("100.00"), "ARS"),
    ]
    after = [
        ContractRecord("A1", "Tornillo", Decimal("120.00"), "ARS"),
    ]
    report = compare_price_lists(before, after)
    exporter = ReportCsvExporter()

    es_rows = _csv_rows(exporter.export(report, language="es"))
    assert es_rows[0] == [
        "Sección",
        "Código",
        "Descripción",
        "Moneda anterior",
        "Moneda actual",
        "Costo anterior",
        "Costo actual",
        "Diferencia",
        "Variación %",
        "Anomalía",
        "Nota",
    ]

    en_rows = _csv_rows(exporter.export(report))
    assert en_rows[0] == list(REPORT_COLUMNS)
