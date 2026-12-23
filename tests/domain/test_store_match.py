from decimal import Decimal

import pytest

from pricor.domain.contract import ContractRecord
from pricor.domain.store_export import StoreItem
from pricor.domain.store_match import (
    ItemReason,
    ListRow,
    MatchedBy,
    RowReason,
    match_store,
)


def row(number, code, barcode=None):
    return ListRow(number, ContractRecord(code, f"Product {code}", Decimal("10"), "ARS", barcode=barcode))


def item(number, sku="", barcode="", url="product"):
    return StoreItem(number, url, "Name", (), sku, barcode, Decimal("20"), None, None, ())


def pairs(match):
    return [(pair.row.row_number, pair.item.row_number) for pair in match.pairs]


def unmatched(match):
    return [(entry.row.row_number, entry.reason, [i.row_number for i in entry.candidates]) for entry in match.unmatched_rows]


def left_items(match):
    return [(entry.item.row_number, entry.reason) for entry in match.unmatched_items]


@pytest.mark.parametrize(
    ("supplier", "store", "matched_by"),
    [
        (row(2, "00123"), item(2, sku="00123"), (MatchedBy.SKU,)),
        (row(2, "A1", "779001"), item(2, barcode="779001"), (MatchedBy.BARCODE,)),
        (row(2, "A1", "779001"), item(2, sku="779001"), (MatchedBy.SKU,)),  # the shop keeps the barcode as SKU
        (row(2, "779001"), item(2, barcode="779001"), (MatchedBy.BARCODE,)),  # the supplier uses it as code
        (row(2, "A1", "779001"), item(2, sku="A1", barcode="779001"), (MatchedBy.SKU, MatchedBy.BARCODE)),
        (row(2, "  rem   s "), item(2, sku="REM S"), (MatchedBy.SKU,)),
    ],
)
def test_a_row_and_an_item_with_the_same_code_are_a_pair(supplier, store, matched_by):
    match = match_store([supplier], [store])

    assert pairs(match) == [(2, 2)]
    assert match.pairs[0].matched_by == matched_by
    assert (match.unmatched_rows, match.unmatched_items) == ((), ())


@pytest.mark.parametrize("sku", ["123", "0123", "00123-A", "00 123"])
def test_a_similar_code_is_not_a_match(sku):
    match = match_store([row(2, "00123")], [item(2, sku=sku)])

    assert unmatched(match) == [(2, RowReason.NOT_IN_STORE, [])]
    assert left_items(match) == [(2, ItemReason.NO_SUPPLIER_ROW)]


def test_each_variant_is_matched_by_its_own_code():
    match = match_store(
        [row(2, "REM-M"), row(3, "REM-S")],
        [item(2, "REM-S", url="remera"), item(3, "REM-M", url="remera"), item(4, "REM-L", url="remera")],
    )

    assert pairs(match) == [(2, 3), (3, 2)]
    assert left_items(match) == [(4, ItemReason.NO_SUPPLIER_ROW)]


def test_a_code_on_several_store_items_matches_none():
    match = match_store([row(2, "REM")], [item(2, "REM"), item(3, "REM")])

    assert match.pairs == ()
    assert unmatched(match) == [(2, RowReason.SEVERAL_STORE_ITEMS, [2, 3])]
    assert left_items(match) == [(2, ItemReason.AMBIGUOUS), (3, ItemReason.AMBIGUOUS)]


def test_a_code_and_a_barcode_that_point_to_different_items_match_none():
    match = match_store([row(2, "A1", "779001")], [item(2, sku="A1"), item(3, barcode="779001")])

    assert match.pairs == ()
    assert unmatched(match) == [(2, RowReason.SEVERAL_STORE_ITEMS, [2, 3])]


def test_several_rows_for_one_store_item_match_none():
    match = match_store([row(2, "A1"), row(3, "a1")], [item(2, "A1")])

    assert match.pairs == ()
    assert unmatched(match) == [
        (2, RowReason.SEVERAL_SUPPLIER_ROWS, [2]),
        (3, RowReason.SEVERAL_SUPPLIER_ROWS, [2]),
    ]
    assert left_items(match) == [(2, ItemReason.AMBIGUOUS)]


def test_a_row_is_not_matched_to_an_item_that_another_ambiguous_row_may_own():
    match = match_store([row(2, "A1"), row(3, "A2", "779001")], [item(2, "A1", "779001"), item(3, "A2")])

    assert match.pairs == ()
    assert unmatched(match) == [
        (2, RowReason.SEVERAL_SUPPLIER_ROWS, [2]),
        (3, RowReason.SEVERAL_STORE_ITEMS, [2, 3]),
    ]


def test_blank_codes_never_match_each_other():
    match = match_store([row(2, "A1", ""), row(3, "A2", None), row(4, "A3", "  ")], [item(2), item(3, sku="B")])

    assert match.pairs == ()
    assert [reason for _, reason, _ in unmatched(match)] == [RowReason.NOT_IN_STORE] * 3
    assert left_items(match) == [(2, ItemReason.NO_CODE), (3, ItemReason.NO_SUPPLIER_ROW)]


@pytest.mark.parametrize(
    ("supplier", "store", "differs"),
    [
        (row(2, "A1", "779001"), item(2, "A1", "779002"), True),
        (row(2, "A1", "779001"), item(2, "A1", "779001"), False),
        (row(2, "A1", "779001"), item(2, "A1"), False),
        (row(2, "A1"), item(2, "A1", "779002"), False),
        (row(2, "A1", "779001"), item(2, "779001", "internal-7"), False),  # the barcode did agree, as SKU
    ],
)
def test_a_pair_says_when_the_two_barcodes_disagree(supplier, store, differs):
    match = match_store([supplier], [store])

    assert pairs(match) == [(2, 2)]
    assert match.pairs[0].barcode_differs is differs


def test_everything_is_listed_once_and_in_file_order():
    match = match_store(
        [row(2, "Z"), row(3, "A"), row(4, "X"), row(5, "M")],
        [item(2, "A"), item(3, "Q"), item(4, "Z"), item(5)],
    )

    assert pairs(match) == [(2, 4), (3, 2)]
    assert [entry.row.row_number for entry in match.unmatched_rows] == [4, 5]
    assert left_items(match) == [(3, ItemReason.NO_SUPPLIER_ROW), (5, ItemReason.NO_CODE)]
