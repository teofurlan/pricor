import io
from decimal import Decimal

from openpyxl import load_workbook

from pricor.price_report.adapters.report_xlsx_exporter import ReportXlsxExporter
from pricor.domain.contract import ContractRecord
from pricor.domain.price_report import compare_price_lists

D = Decimal


def record(code, cost, currency="ARS", description=None):
    return ContractRecord(code, description or f"Producto {code}", D(cost), currency)


def export(previous, current, language="en", threshold=D("0.30")):
    report = compare_price_lists(previous, current, threshold)
    return load_workbook(io.BytesIO(ReportXlsxExporter().export(report, language=language)))


def values(sheet):
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


PREVIOUS = [
    record("007", "100.00"),
    record("A2", "50.00"),
    record("A3", "10.00"),
    record("A4", "8.00"),
    record("A5", "1.00", "ARS"),
    record("A6", "3.00"),
    record("A6", "3.10"),
]
CURRENT = [
    record("007", "110.00"),  # +10%
    record("A2", "20.00"),  # -60%: an anomaly
    record("A4", "8.00"),  # unchanged
    record("A5", "2.00", "USD"),  # currency changed
    record("A6", "3.00"),  # ambiguous: once before twice, now once
    record("=A9", "5.50"),  # new, and a formula-looking code
]


def test_it_is_an_xlsx_file():
    exporter = ReportXlsxExporter()

    assert (exporter.format, exporter.extension) == ("xlsx", ".xlsx")
    assert exporter.media_type == (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )


def test_an_empty_report_has_only_the_summary():
    book = export([], [])

    assert book.sheetnames == ["Summary"]
    assert values(book["Summary"])[0] == ["Metric", "Value"]


def test_the_summary_comes_first_with_the_median_and_the_anomalies():
    book = export(PREVIOUS, CURRENT)

    assert book.sheetnames == [
        "Summary",
        "Increases",
        "Decreases",
        "New",
        "Discontinued",
        "Currency changed",
        "Ambiguous codes",
    ]
    assert values(book["Summary"]) == [
        ["Metric", "Value"],
        ["Median change %", D("-25.00")],
        ["Anomalies", 1],
        ["Anomaly threshold %", D("30.00")],
        ["Increases", 1],
        ["Decreases", 1],
        ["From zero", 0],
        ["New products", 1],
        ["Discontinued", 1],
        ["Currency changed", 1],
        ["Ambiguous codes", 1],
        ["Unchanged", 1],
    ]


def test_each_section_keeps_exact_numbers_and_text_codes():
    book = export(PREVIOUS, CURRENT)

    increases = book["Increases"]
    assert values(increases) == [
        ["Code", "Description", "Currency", "Previous cost", "Current cost", "Change",
         "Change %", "Anomaly"],
        ["007", "Producto 007", "ARS", D("100.00"), D("110.00"), D("10.00"), D("10.00"), "no"],
    ]
    code = increases.cell(row=2, column=1)
    assert (code.data_type, code.number_format) == ("s", "@")
    assert increases.cell(row=2, column=4).number_format == "0.00"
    assert values(book["Decreases"])[1] == [
        "A2", "Producto A2", "ARS", D("50.00"), D("20.00"), D("-30.00"), D("-60.00"), "yes",
    ]
    assert values(book["New"]) == [
        ["Code", "Description", "Currency", "Current cost"],
        ["=A9", "Producto =A9", "ARS", D("5.50")],
    ]
    assert book["New"].cell(row=2, column=1).data_type == "s"
    assert values(book["Discontinued"]) == [
        ["Code", "Description", "Currency", "Previous cost"],
        ["A3", "Producto A3", "ARS", D("10.00")],
    ]
    assert values(book["Currency changed"]) == [
        ["Code", "Description", "Previous currency", "Current currency", "Previous cost",
         "Current cost"],
        ["A5", "Producto A5", "ARS", "USD", D("1.00"), D("2.00")],
    ]
    assert values(book["Ambiguous codes"]) == [
        ["Code", "Times in the previous list", "Times in the current list"],
        ["A6", 2, 1],
    ]


def test_spanish_sessions_get_spanish_sheets_headers_and_flags():
    book = export(PREVIOUS, CURRENT, language="es")

    assert book.sheetnames == [
        "Resumen",
        "Aumentos",
        "Bajas",
        "Nuevos",
        "Discontinuados",
        "Cambio de moneda",
        "Códigos ambiguos",
    ]
    assert values(book["Resumen"])[:3] == [
        ["Indicador", "Valor"],
        ["Variación mediana %", D("-25.00")],
        ["Anomalías", 1],
    ]
    assert values(book["Aumentos"])[0] == [
        "Código", "Descripción", "Moneda", "Costo anterior", "Costo actual", "Diferencia",
        "Variación %", "Anomalía",
    ]
    assert values(book["Bajas"])[1][-1] == "sí"
    assert values(book["Códigos ambiguos"])[0] == [
        "Código", "Veces en la lista anterior", "Veces en la lista actual",
    ]


def test_a_report_without_price_changes_has_no_median():
    book = export([record("A1", "1.00")], [record("A1", "1.00"), record("A2", "2.00")])

    assert values(book["Summary"])[1] == ["Median change %", None]
