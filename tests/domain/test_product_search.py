from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pricor.domain.candidate_search import SupplierList
from pricor.domain.contract import ContractRecord
from pricor.domain.product_search import search_products
from pricor.domain.supplier_comparison import ApprovedList, ListRow

EAN = "7790001000019"


def supplier_list(supplier, *rows):
    records = [
        ListRow(number, ContractRecord(code, text, Decimal(10), "ARS", barcode=barcode))
        for number, (code, text, barcode) in enumerate(
            ((*row, None)[:3] for row in rows), start=2
        )
    ]
    listed_at = datetime(2026, 12, 1, tzinfo=UTC)
    return SupplierList(supplier, ApprovedList(f"{supplier}-1", None, listed_at, records))


ALFA = supplier_list(
    "Alfa",
    ("AB-120", "CINTA AISLADORA ACME 20MTS"),
    ("AB-121", "Cinta de papel 200 m"),
    ("AB-122", "Lámpara LED 9 W", EAN),
)


def codes(query, *lists, limit=20):
    return [m.row.record.supplier_code for m in search_products(query, lists or [ALFA], limit).matches]


@pytest.mark.parametrize(
    "query",
    ["cinta aisladora", "AISLADORA cinta", "cint aisl", "cinta 20 m", "cinta 20 metros", "ab-120", "AB120"],
)
def test_finds_a_product_by_the_start_of_its_words_or_its_code_in_any_order(query):
    assert codes(query)[0] == "AB-120"


def test_every_word_has_to_be_in_the_row():
    assert codes("cinta martillo") == []


def test_accents_do_not_matter():
    assert codes("lampara") == codes("lámpara") == ["AB-122"]


def test_finds_a_product_by_its_whole_barcode():
    assert codes(EAN) == ["AB-122"]
    assert codes(EAN[:6]) == []


def test_a_whole_word_goes_before_the_start_of_one():
    assert codes("cinta 20") == ["AB-120", "AB-121"]


def test_the_exact_code_goes_first():
    beta = supplier_list("Beta", ("X1", "120"), ("120", "Tornillo largo cabeza fresada 120 mm"))
    assert codes("120", beta) == ["120", "X1"]


def test_shorter_descriptions_go_first_whatever_the_supplier():
    beta = supplier_list("Beta", ("B1", "Cinta"))
    assert codes("cinta", ALFA, beta)[0] == "B1"


def test_keeps_the_best_ones_and_counts_all():
    result = search_products("cinta", [ALFA], 1)
    assert (len(result.matches), result.total) == (1, 2)


@pytest.mark.parametrize("query", ["", "  ", "-?"])
def test_without_words_nothing_is_found(query):
    result = search_products(query, [ALFA], 20)
    assert (result.matches, result.total) == ((), 0)


def test_says_when_the_code_is_repeated_in_its_own_list():
    alfa = supplier_list("Alfa", ("A1", "Clavo 1"), (" a1", "Clavo 2"), ("A2", "Clavo 3"))
    beta = supplier_list("Beta", ("A2", "Clavo 4"))

    matches = search_products("clavo", [alfa, beta], 20).matches

    repeated = {m.row.record.description: m.repeated_code for m in matches}
    assert repeated == {"Clavo 1": True, "Clavo 2": True, "Clavo 3": False, "Clavo 4": False}


def test_proposes_the_pieces_that_the_row_states():
    alfa = supplier_list("Alfa", ("A1", "Clavo caja x50"), ("A2", "Clavo largo"))
    matches = search_products("clavo", [alfa], 20).matches
    assert {m.row.record.supplier_code: m.pieces for m in matches} == {"A1": Decimal(50), "A2": None}
