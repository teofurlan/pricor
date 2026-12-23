"""Which store product each row of a supplier list belongs to, by exact code or by a link.

A row and a store item are *candidates* for each other when the supplier code or the barcode of
the row is the SKU or the barcode of the item. Codes are compared as everywhere else in Pricor
(trimmed, whitespace collapsed, case-folded); `123` and `00123` are different codes.

They become a pair only when each one is the other's single candidate. Anything else stays
unmatched with its reason, because a wrong pair would put the wrong price in a live store. A row
the import rejected is not here, so its item is reported as `NO_SUPPLIER_ROW`.

A link made by hand replaces the codes for its supplier code: the row takes the linked items and no
others, and those items stop being candidates of any other row. A link that cannot be applied never
falls back to the codes, because the user already said that they do not tell which product it is.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from .contract import ContractRecord
from .parsing import lookup_key
from .store_export import StoreItem


class MatchedBy(StrEnum):
    """What pairs them: a link made by hand, or the store field with one of the row's codes."""

    LINK = "link"
    SKU = "sku"
    BARCODE = "barcode"


class RowReason(StrEnum):
    NOT_IN_STORE = "not_in_store"
    SEVERAL_STORE_ITEMS = "several_store_items"
    SEVERAL_SUPPLIER_ROWS = "several_supplier_rows"  # its only item has other candidate rows
    LINKED_TO_ANOTHER_CODE = "linked_to_another_code"  # every item with its code is taken by a link
    LINK_NOT_IN_STORE = "link_not_in_store"  # it was linked, but those items left the store


class ItemReason(StrEnum):
    NO_CODE = "no_code"  # neither SKU nor barcode, so it can only be linked by hand
    NO_SUPPLIER_ROW = "no_supplier_row"
    AMBIGUOUS = "ambiguous"  # it has candidates, but no pair could be decided
    LINKED_CODE_NOT_IN_LIST = "linked_code_not_in_list"  # linked to a code this list does not bring


@dataclass(frozen=True)
class StoreLink:
    """One store item the user assigned to a supplier code. A code can have several."""

    supplier_code: str
    url_id: str
    variant: tuple[tuple[str, str], ...]  # as in `StoreItem`: renaming the variant breaks the link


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
    """Every row and every item, each group in the order of its file.

    An item appears exactly once. So does a row, except that one linked to several items has a
    pair for each.
    """

    pairs: tuple[MatchedPair, ...]
    unmatched_rows: tuple[UnmatchedRow, ...]
    unmatched_items: tuple[UnmatchedItem, ...]
    missing_links: tuple[StoreLink, ...] = ()  # of codes in the list, to items no longer in the store


def _keys(*codes: str | None) -> set[str]:
    return {key for code in codes if code and (key := lookup_key(code))}


def _pair(row: ListRow, item: StoreItem, *, linked: bool = False) -> MatchedPair:
    codes = _keys(row.record.supplier_code, row.record.barcode)
    matched_by = tuple(
        field
        for field, code in ((MatchedBy.SKU, item.sku), (MatchedBy.BARCODE, item.barcode))
        if _keys(code) & codes
    )
    if linked:
        matched_by = (MatchedBy.LINK, *matched_by)
    barcode = _keys(row.record.barcode)
    disagrees = bool(barcode and _keys(item.barcode)) and not barcode & _keys(item.sku, item.barcode)
    return MatchedPair(row, item, matched_by, disagrees)


@dataclass(frozen=True)
class _Links:
    """The links resolved against one list and one export. Items are positions in the export."""

    items: dict[str, list[int]]  # per linked code of the list, its items still in the store
    held: dict[int, bool]  # every linked item -> whether its code is in the list
    missing: tuple[StoreLink, ...]


def _resolve(links: Sequence[StoreLink], items: Sequence[StoreItem], codes: set[str]) -> _Links:
    positions: dict[tuple, list[int]] = {}
    for position, item in enumerate(items):
        positions.setdefault((item.url_id, item.variant), []).append(position)
    found: dict[str, list[int]] = {}
    held: dict[int, bool] = {}
    missing = []
    for link in links:
        code = lookup_key(link.supplier_code)
        listed = code in codes
        linked = positions.get((link.url_id, link.variant), [])
        held.update(dict.fromkeys(linked, listed))
        if listed:
            found.setdefault(code, []).extend(linked)
            if not linked:
                missing.append(link)
    return _Links({code: sorted(set(spots)) for code, spots in found.items()}, held, tuple(missing))


def match_store(
    rows: Sequence[ListRow], items: Sequence[StoreItem], links: Sequence[StoreLink] = ()
) -> StoreMatch:
    items_by_key: dict[str, list[int]] = {}
    for position, item in enumerate(items):
        for key in _keys(item.sku, item.barcode):
            items_by_key.setdefault(key, []).append(position)
    row_codes = [lookup_key(row.record.supplier_code) for row in rows]
    code_count = Counter(row_codes)
    resolved = _resolve(links, items, set(row_codes))
    identity_count = Counter((item.url_id, item.variant) for item in items)

    def linkable(code: str) -> bool:
        spots = resolved.items[code]
        return (
            bool(spots)
            and code_count[code] == 1
            and all(identity_count[items[i].url_id, items[i].variant] == 1 for i in spots)
        )

    candidates: list[list[int]] = []  # per row, the positions of its items by code, in file order
    claims = [0] * len(items)  # per item, how many rows without an applied link have it as a candidate
    mentioned: set[int] = set()  # items with a code of any row
    for row, code in zip(rows, row_codes, strict=True):
        found = {
            position
            for key in _keys(row.record.supplier_code, row.record.barcode)
            for position in items_by_key.get(key, ())
        }
        candidates.append(sorted(found))
        mentioned |= found
        if code not in resolved.items or not linkable(code):
            for position in found:
                claims[position] += 1

    pairs: list[MatchedPair] = []
    unmatched_rows: list[UnmatchedRow] = []
    paired: set[int] = set()
    for row, code, by_code in zip(rows, row_codes, candidates, strict=True):
        free = [position for position in by_code if position not in resolved.held]
        if code in resolved.items:
            chosen = resolved.items[code]
            if linkable(code):
                pairs.extend(_pair(row, items[position], linked=True) for position in chosen)
                paired.update(chosen)
                continue
            if not chosen:
                reason, chosen = RowReason.LINK_NOT_IN_STORE, free
            elif code_count[code] > 1:
                reason = RowReason.SEVERAL_SUPPLIER_ROWS
            else:
                reason = RowReason.SEVERAL_STORE_ITEMS
        elif len(free) == 1 and claims[free[0]] == 1:
            pairs.append(_pair(row, items[free[0]]))
            paired.add(free[0])
            continue
        elif not by_code:
            reason, chosen = RowReason.NOT_IN_STORE, []
        elif not free:
            reason, chosen = RowReason.LINKED_TO_ANOTHER_CODE, by_code
        elif len(free) > 1:
            reason, chosen = RowReason.SEVERAL_STORE_ITEMS, free
        else:
            reason, chosen = RowReason.SEVERAL_SUPPLIER_ROWS, free
        unmatched_rows.append(UnmatchedRow(row, reason, tuple(items[i] for i in chosen)))

    unmatched_items = []
    for position, item in enumerate(items):
        if position in paired:
            continue
        if resolved.held.get(position) is False:
            why = ItemReason.LINKED_CODE_NOT_IN_LIST
        elif position in resolved.held or position in mentioned:
            why = ItemReason.AMBIGUOUS
        elif _keys(item.sku, item.barcode):
            why = ItemReason.NO_SUPPLIER_ROW
        else:
            why = ItemReason.NO_CODE
        unmatched_items.append(UnmatchedItem(item, why))
    return StoreMatch(tuple(pairs), tuple(unmatched_rows), tuple(unmatched_items), resolved.missing)
