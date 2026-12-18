import csv
import io
from datetime import UTC, datetime
from decimal import Decimal

from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.domain.contract import ContractRecord
from pricor.shared.ports.exporter import ImportExport
from pricor.shared.ports.output_format import OutputColumn, OutputFormat, OutputProposal
from pricor.shared.ports.price_history import ImportedRecord


def _record(code: str, category: str | None = None) -> ContractRecord:
    return ContractRecord(
        supplier_code=code,
        description="Limpia motor",
        unit_cost_net=Decimal("1286.26"),
        currency="ARS",
        category=category,
    )


def _export(records: list[ContractRecord], language: str = "en") -> ImportExport:
    return ImportExport(
        supplier_name="Domitec",
        accepted=tuple(ImportedRecord(i + 2, rec) for i, rec in enumerate(records)),
        rejected=(),
        source_headers=("COD_ALFA", "DETALLE", "PRECIO"),
        language=language,
    )


def test_sqlite_history_persists_and_reads_optional_category(tmp_path):
    db = SqliteDatabase(tmp_path / "cat.db")
    try:
        db.history.record_import(
            "imp-1",
            "Domitec",
            datetime(2026, 11, 29, tzinfo=UTC),
            (
                ImportedRecord(3, _record("A1", "01 - AUTOMOVIL")),
                ImportedRecord(4, _record("A2", None)),
            ),
        )
        stored = db.history.records_of("imp-1")
        assert [item.record.category for item in stored] == ["01 - AUTOMOVIL", None]
    finally:
        db.close()


def test_csv_and_xlsx_export_category_only_when_present_and_localize_header():
    without = _export([_record("A1", None)], language="en")
    csv_without = list(csv.reader(io.StringIO(CsvExporter().export(without).decode("utf-8-sig"))))
    assert "category" not in csv_without[0]

    with_cat_en = _export([_record("A1", "01 - AUTOMOVIL"), _record("A2", None)], language="en")
    csv_en = list(csv.reader(io.StringIO(CsvExporter().export(with_cat_en).decode("utf-8-sig"))))
    assert "category" in csv_en[0]
    cat_idx = csv_en[0].index("category")
    assert csv_en[1][cat_idx] == "01 - AUTOMOVIL"
    assert csv_en[2][cat_idx] == ""

    with_cat_es = _export([_record("A1", "=01 - AUTOMOVIL")], language="es")
    csv_es = list(csv.reader(io.StringIO(CsvExporter().export(with_cat_es).decode("utf-8-sig"))))
    assert "Categoría" in csv_es[0]
    assert csv_es[1][csv_es[0].index("Categoría")] == "'=01 - AUTOMOVIL"

    wb = load_workbook(io.BytesIO(XlsxExporter().export(with_cat_es)))
    ws = wb["Productos"]
    headers = [cell.value for cell in ws[1]]
    assert "Categoría" in headers
    col = headers.index("Categoría") + 1
    cell = ws.cell(row=2, column=col)
    assert cell.value == "=01 - AUTOMOVIL"
    assert cell.data_type == "s"
    assert cell.number_format == "@"


def test_combined_and_formatted_exports_include_category():
    part_a = _export([_record("A1", "01 - AUTOMOVIL")], language="es")
    part_b = _export([_record("B1", None)], language="es")
    rows = list(csv.reader(io.StringIO(CsvExporter().export_combined([part_a, part_b], None).decode("utf-8-sig"))))
    assert "Categoría" in rows[0]
    cat_idx = rows[0].index("Categoría")
    assert rows[1][cat_idx] == "01 - AUTOMOVIL"
    assert rows[2][cat_idx] == ""

    fmt = OutputFormat(
        name="custom.csv",
        state="confirmed",
        columns=(
            OutputColumn(0, "SKU", (), OutputProposal("field:supplier_code", "heuristics", 1.0), source="field:supplier_code", kind="code"),
            OutputColumn(1, "Rubro", (), OutputProposal("field:category", "heuristics", 1.0), source="field:category", kind="text"),
        ),
    )
    formatted = list(csv.reader(io.StringIO(CsvExporter().export_formatted(part_a, fmt).decode("utf-8-sig"))))
    assert formatted == [["SKU", "Rubro"], ["A1", "01 - AUTOMOVIL"]]
