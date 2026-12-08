"""XLSX look: fitted column widths, styled header, autofilter, frozen header."""

import io
from decimal import Decimal

from openpyxl import load_workbook

from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.shared.adapters.xlsx_writing import MAX_COLUMN_WIDTH, MIN_COLUMN_WIDTH
from pricor.domain.contract import ContractRecord
from pricor.shared.ports.exporter import ImportExport, RejectedEntry
from pricor.shared.ports.price_history import ImportedRecord

LONG = "Descripcion muy larga " * 20


def data(language="es", description=LONG):
    records = (
        ImportedRecord(2, ContractRecord("A1", description, Decimal("1234567.50"), "ARS", category="Ferreteria")),
        ImportedRecord(3, ContractRecord("A2", "Tuerca", Decimal("0.1"), "ARS", category="Ferreteria")),
    )
    rejected = (RejectedEntry(5, ("A9", "Brida", "abc"), ("Precio: not a number",)),)
    return ImportExport("Alfa", records, rejected, ("Codigo", "Descripcion", "Precio"), language)


def sheets(content: bytes):
    book = load_workbook(io.BytesIO(content))
    return book.worksheets


def test_header_is_bold_filled_bordered_and_vertically_centred_on_every_sheet():
    for sheet in sheets(XlsxExporter().export(data())):
        for cell in sheet[1]:
            assert cell.font.b is True
            assert cell.fill.fill_type == "solid" and cell.fill.start_color.rgb.endswith("F2F2F2")
            assert cell.border.bottom.style == "thin"
            assert cell.alignment.vertical == "center"


def test_header_is_frozen_and_filterable_over_header_and_data():
    products, rejected = sheets(XlsxExporter().export(data()))
    assert products.freeze_panes == "A2" and rejected.freeze_panes == "A2"
    assert products.auto_filter.ref == f"A1:F{products.max_row}"  # 4 core + category + source_row
    assert rejected.auto_filter.ref == f"A1:E{rejected.max_row}"


def test_header_only_sheet_still_has_a_filter_on_the_header():
    empty = ImportExport("Alfa", (), (), ("a",))
    sheet = sheets(XlsxExporter().export_rejected(empty))[0]
    assert sheet.auto_filter.ref == "A1:C1"


def test_widths_fit_the_header_and_are_capped_for_long_text():
    sheet = sheets(XlsxExporter().export(data()))[0]
    widths = {sheet.cell(1, c).value: sheet.column_dimensions[chr(64 + c)].width for c in range(1, sheet.max_column + 1)}
    assert widths["Descripción"] == MAX_COLUMN_WIDTH
    assert widths["Categoría"] >= len("Categoría")
    assert widths["Fila original"] >= len("Fila original")
    assert widths["Moneda"] >= len("Moneda")
    assert all(MIN_COLUMN_WIDTH <= w <= MAX_COLUMN_WIDTH for w in widths.values())


def test_short_content_gets_the_minimum_and_never_less_than_the_header():
    one = ImportExport("A", (ImportedRecord(1, ContractRecord("X", "Y", Decimal("1"), "ARS")),), (), ("a",), "en")
    sheet = sheets(XlsxExporter().export(one))[0]
    assert sheet.column_dimensions["A"].width >= len("supplier_code")
    assert sheet.column_dimensions["E"].width >= MIN_COLUMN_WIDTH  # source_row, a one-digit number


def test_width_of_a_number_uses_its_displayed_text():
    sheet = sheets(XlsxExporter().export(data()))[0]
    cost = next(c for c in range(1, sheet.max_column + 1) if sheet.cell(1, c).value == "Costo neto")
    letter = chr(64 + cost)
    assert sheet.column_dimensions[letter].width >= len("1234567.50") + 2


def test_row_heights_are_left_automatic_and_data_is_not_wrapped():
    sheet = sheets(XlsxExporter().export(data()))[0]
    assert all(dim.height is None for dim in sheet.row_dimensions.values())
    assert not sheet["B2"].alignment.wrap_text


def test_numbers_stay_numeric_with_their_formats():
    sheet = sheets(XlsxExporter().export(data()))[0]
    cost = next(c for c in range(1, sheet.max_column + 1) if sheet.cell(1, c).value == "Costo neto")
    cell = sheet.cell(2, cost)
    assert cell.data_type == "n" and cell.number_format == "0.00" and cell.value == 1234567.5


def test_combined_exports_get_the_same_presentation():
    sheet = sheets(XlsxExporter().export_combined([data(), data()], None))[0]
    assert sheet["A1"].font.b is True and sheet.auto_filter.ref.startswith("A1:")
    assert sheet.column_dimensions["C"].width == MAX_COLUMN_WIDTH
