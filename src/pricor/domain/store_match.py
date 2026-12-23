"""Which store product each row of a supplier list belongs to, by exact code.

A row and a store item are *candidates* for each other when the supplier code or the barcode of
the row is the SKU or the barcode of the item. Codes are compared as everywhere else in Pricor
(trimmed, whitespace collapsed, case-folded); `123` and `00123` are different codes.

They become a pair only when each one is the other's single candidate. Anything else stays
unmatched with its reason, because a wrong pair would put the wrong price in a live store. A row
the import rejected is not here, so its item is reported as `NO_SUPPLIER_ROW`.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from .contract import ContractRecord
from .parsing import lookup_key
from .store_export import StoreItem


class MatchedBy(StrEnum):
    """The store field that carries one of the row's codes."""

    SKU = "sku"
    BARCODE = "barcode"


class RowReason(StrEnum):
    NOT_IN_STORE = "not_in_store"
    SEVERAL_STORE_ITEMS = "several_store_items"
    SEVERAL_SUPPLIER_ROWS = "several_supplier_rows"  # its only item has other candidate rows


class ItemReason(StrEnum):
    NO_CODE = "no_code"  # neither SKU nor barcode, so it can only be linked by hand
    NO_SUPPLIER_ROW = "no_supplier_row"
    AMBIGUOUS = "ambiguous"  # it has candidates, but no pair could be decided


@dataclass(frozen=True)
class ListRow:
    row_number: int  # 1-based row in the supplier's file
    record: ContractRecord


@dataclass(frozen=True)
class MatchedPair:
    row: ListRow
    item: StoreItem
    matched_by: tuple[MatchedBy, ...]
    barcode_differs: bool  # both have a barcode and they disagree: the review must show it


@dataclass(frozen=True)
class UnmatchedRow:
    row: ListRow
    reason: RowReason
    candidates: tuple[StoreItem, ...]


@dataclass(frozen=True)
class UnmatchedItem:
    item: StoreItem
    reason: ItemReason


@dataclass(frozen=True)
class StoreMatch:
    """Every row and every item exactly once, each group in the order of its file."""

    pairs: tuple[MatchedPair, ...]
    unmatched_rows: tuple[UnmatchedRow, ...]
    unmatched_items: tuple[UnmatchedItem, ...]


def _keys(*codes: str | None) -> set[str]:
    return {key for code in codes if code and (key := lookup_key(code))}


def _pair(row: ListRow, item: StoreItem) -> MatchedPair:
    codes = _keys(row.record.supplier_code, row.record.barcode)
    matched_by = tuple(
        field
        for field, code in ((MatchedBy.SKU, item.sku), (MatchedBy.BARCODE, item.barcode))
        if _keys(code) & codes
    )
    barcode = _keys(row.record.barcode)
    disagrees = bool(barcode and _keys(item.barcode)) and not barcode & _keys(item.sku, item.barcode)
    return MatchedPair(row, item, matched_by, disagrees)


def match_store(rows: Sequence[ListRow], items: Sequence[StoreItem]) -> StoreMatch:
    items_by_key: dict[str, list[int]] = {}
    for position, item in enumerate(items):
        for key in _keys(item.sku, item.barcode):
            items_by_key.setdefault(key, []).append(position)

    candidates: list[list[int]] = []  # per row, the positions of its items in file order
    claims = [0] * len(items)  # per item, how many rows have it as a candidate
    for row in rows:
        found = {
            position
            for key in _keys(row.record.supplier_code, row.record.barcode)
            for position in items_by_key.get(key, ())
        }
        candidates.append(sorted(found))
        for position in found:
            claims[position] += 1

    pairs: list[MatchedPair] = []
    unmatched_rows: list[UnmatchedRow] = []
    paired: set[int] = set()
    for row, found_items in zip(rows, candidates, strict=True):
        if len(found_items) == 1 and claims[found_items[0]] == 1:
            pairs.append(_pair(row, items[found_items[0]]))
            paired.add(found_items[0])
            continue
        if not found_items:
            reason = RowReason.NOT_IN_STORE
        elif len(found_items) > 1:
            reason = RowReason.SEVERAL_STORE_ITEMS
        else:
            reason = RowReason.SEVERAL_SUPPLIER_ROWS
        unmatched_rows.append(UnmatchedRow(row, reason, tuple(items[i] for i in found_items)))

    unmatched_items = []
    for position, item in enumerate(items):
        if position in paired:
            continue
        if claims[position]:
            why = ItemReason.AMBIGUOUS
        elif _keys(item.sku, item.barcode):
            why = ItemReason.NO_SUPPLIER_ROW
        else:
            why = ItemReason.NO_CODE
        unmatched_items.append(UnmatchedItem(item, why))
    return StoreMatch(tuple(pairs), tuple(unmatched_rows), tuple(unmatched_items))
