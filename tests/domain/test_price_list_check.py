from decimal import Decimal

import pytest

from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.domain.price_list_check import (
    FEW_ROWS,
    MOSTLY_TEXT,
    NO_CODES,
    NO_PRICES,
    Verdict,
    assess_price_list,
    assess_price_list_text,
    has_meaningful_text,
)
from pricor.samples import SAMPLES

D = Decimal


def real_list():
    return [
        ("Codigo", "Descripcion", "Precio"),
        ("A001", "Aceite girasol 900 ml", D("1520.50")),
        ("A002", "Arroz largo fino 1 kg", D("1100")),
        ("A003", "Fideos tallarin 500 g", D("890")),
    ]


def test_a_list_with_price_header_and_prices_is_a_price_list():
    assert assess_price_list(real_list()).verdict == Verdict.PRICE_LIST


def test_a_price_header_below_a_title_block_is_found():
    rows = [("Distribuidora Ejemplo", None, None), (None, None, None), *real_list()]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_headerless_list_with_codes_and_prices_is_a_price_list():
    rows = [(f"SKU{i}", f"Producto {i}", D(100 + i)) for i in range(6)]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def headerless_integer_code_list():
    """Shaped like a real list: sections, few codes with a leading zero, `$` next to the digits."""
    rows = []
    for i in range(12):
        if i % 4 == 0:
            rows.append((None, f"SECCION {i}", None))
        code = f"0{4755 + i}" if i < 2 else 10250 + i * 7
        rows.append((code, f"Cuaderno tapa dura {i}", f"${1500 + i}.064"))
    return rows


def test_a_headerless_list_with_integer_codes_and_marked_prices_is_a_price_list():
    assert assess_price_list(headerless_integer_code_list()).verdict == Verdict.PRICE_LIST


def test_integer_codes_stored_as_text_count_too():
    rows = [
        (None if code is None else str(code), name, price)
        for code, name, price in headerless_integer_code_list()
    ]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


@pytest.mark.parametrize(
    "integers",
    [
        pytest.param([1, 2, 1, 3, 1, 2, 1, 1], id="quantities"),
        pytest.param([2024, 2025] * 4, id="years"),
        pytest.param(list(range(1, 9)), id="line-numbers"),
    ],
)
def test_other_integers_next_to_amounts_are_not_codes(integers):
    rows = [(n, f"Concepto de gasto {i}", f"${100 + i},00") for i, n in enumerate(integers)]
    assessment = assess_price_list(rows)
    assert assessment.verdict == Verdict.UNSURE
    assert NO_CODES in assessment.reasons


def test_integers_next_to_unmarked_decimals_are_not_enough_to_be_codes():
    rows = [(31000 + i, f"Alumno {i}", D("7.5")) for i in range(8)]
    assert assess_price_list(rows).verdict == Verdict.UNSURE


def test_integer_codes_without_a_description_column_are_not_enough():
    rows = [(31000 + i, f"${100 + i},00") for i in range(8)]
    assert assess_price_list(rows).verdict == Verdict.UNSURE


def test_prices_written_as_text_with_a_currency_marker_count():
    rows = [("Articulo", "Precio"), ("Yerba 1 kg", "$ 2.350,00"), ("Azucar 1 kg", "$ 1.200,00")]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_tiny_list_with_a_price_header_is_still_a_price_list():
    rows = [("Codigo", "Precio"), ("A1", D("10"))]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_numeric_code_column_is_not_price_evidence():
    rows = [("Codigo", "Descripcion"), ("1001", "Tornillo"), ("1002", "Tuerca")]
    assert assess_price_list(rows).verdict != Verdict.PRICE_LIST


def test_a_numeric_code_column_next_to_an_amount_column_is_a_price_list():
    rows = [
        ("Codigo", "Descripcion", "Importe"),
        ("1001", "Tornillo", D("120.50")),
        ("1002", "Tuerca", D("80")),
    ]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_numeric_code_column_next_to_an_unlabelled_amount_column_is_a_price_list():
    rows = [
        ("Codigo", "Descripcion", ""),
        ("1001", "Tornillo", D("120.50")),
        ("1002", "Tuerca", D("80")),
    ]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_preamble_row_does_not_exclude_the_price_column():
    rows = [
        ("Proveedor", "Nombre"),
        ("Codigo", "", "Descripcion"),
        ("1001", D("120.50"), "Tornillo"),
        ("1002", D("80"), "Tuerca"),
    ]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_label_column_holding_decimals_is_still_price_evidence():
    rows = [
        ("Codigo", "Descripcion"),
        ("A1", D("120.50")),
        ("A2", D("80.25")),
        ("A3", D("10.10")),
    ]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_no_rows_is_not_a_price_list():
    assessment = assess_price_list([(None, None), ()])
    assert assessment.verdict == Verdict.NOT_PRICE_LIST
    assert NO_PRICES in assessment.reasons


def test_no_price_like_value_and_no_price_header_is_not_a_price_list():
    rows = [
        ("Persona", "Empresa", "Rol"),
        ("Ana Perez", "Acme", "Developer"),
        ("Luis Gomez", "Globex", "Designer"),
        ("Marta Diaz", "Initech", "Manager"),
    ]
    assessment = assess_price_list(rows)
    assert assessment.verdict == Verdict.NOT_PRICE_LIST
    assert NO_PRICES in assessment.reasons
    assert NO_CODES in assessment.reasons


def test_mostly_text_with_a_few_stray_numbers_is_not_a_price_list():
    rows = [(f"Paragraph of plain text number {i}", "more text here", "and more words") for i in range(12)]
    rows[0] = ("Titulo", "2024", None)
    assessment = assess_price_list(rows)
    assert assessment.verdict == Verdict.NOT_PRICE_LIST
    assert MOSTLY_TEXT in assessment.reasons


def test_grades_without_a_price_header_or_codes_are_unsure():
    rows = [("Alumno", "Nota")] + [(f"Alumno {i}", D("7.5")) for i in range(6)]
    assessment = assess_price_list(rows)
    assert assessment.verdict == Verdict.UNSURE
    assert NO_CODES in assessment.reasons


def test_a_price_header_without_any_price_is_unsure():
    rows = [("Persona", "Precio"), ("Ana", "consultar"), ("Luis", "consultar")]
    assert assess_price_list(rows).verdict == Verdict.UNSURE


def test_price_and_code_headers_with_prices_as_words_are_still_a_price_list():
    rows = [("Codigo", "Precio"), ("A1", "consultar"), ("A2", "consultar")]
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_few_rows_is_reported():
    assessment = assess_price_list([("Hola", "mundo")])
    assert FEW_ROWS in assessment.reasons


def test_long_sentences_with_a_price_word_are_not_headers():
    rows = [("El precio de nuestra propuesta de valor es un diferencial para toda la empresa", None)] * 4
    assert assess_price_list(rows).verdict == Verdict.NOT_PRICE_LIST


def test_barcodes_and_dates_are_not_prices():
    rows = [("Item", "Fecha", "EAN")] + [(f"x{i}", "01/02/2024", "7790001234567") for i in range(5)]
    assert assess_price_list(rows).verdict == Verdict.NOT_PRICE_LIST


# -- PDF page text -----------------------------------------------------------------


def test_pdf_text_with_a_price_header_and_priced_lines_is_a_price_list():
    lines = ["Lista de precios", "Codigo Descripcion Precio", "A001 Aceite 1520.50", "A002 Arroz 1100", "A003 Fideos 890"]
    assert assess_price_list_text(lines).verdict == Verdict.PRICE_LIST


def test_pdf_text_with_many_priced_lines_and_no_header_is_a_price_list():
    lines = [f"Producto {i} {1000 + i}" for i in range(12)]
    assert assess_price_list_text(lines).verdict == Verdict.PRICE_LIST


def test_pdf_prose_is_not_a_price_list():
    lines = ["Curriculum Vitae", "Experience in backend development", "Studied computer science", "Speaks English and Spanish"]
    assessment = assess_price_list_text(lines)
    assert assessment.verdict == Verdict.NOT_PRICE_LIST
    assert NO_PRICES in assessment.reasons


def test_pdf_text_with_a_few_numbers_is_unsure():
    lines = ["Quarterly review", "Slide one is about growth 12", "Slide two", "Slide three", "Slide four", "Slide five"]
    assert assess_price_list_text(lines).verdict == Verdict.UNSURE


def test_meaningful_text_distinguishes_digital_from_scanned_pages():
    assert has_meaningful_text(["Lista de precios de la distribuidora", "A001 Aceite 1520"])
    assert not has_meaningful_text(["", "  ", "1"])
    assert not has_meaningful_text([])


# -- every real list in the repository must pass ------------------------------------


@pytest.mark.parametrize("sample", SAMPLES, ids=lambda sample: sample.id)
def test_every_bundled_sample_is_a_price_list(sample):
    rows = FileSpreadsheetReader().read_sheet(sample.path).rows
    assert assess_price_list(rows).verdict == Verdict.PRICE_LIST


def test_a_short_pdf_text_where_most_lines_end_in_a_price_is_a_price_list():
    lines = ["SKU 001  Tornillo  100,00", "SKU 002  Tuerca    200,00", "SKU 003  Arandela  300,00"]
    assert assess_price_list_text(lines).verdict == Verdict.PRICE_LIST
