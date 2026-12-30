"""Finding a product by what the user types: words of its description, its code or its barcode.

Every word typed has to be in the row, as a whole word or as the start of one, in any order. This is
a plain search, not the likeness of `candidate_search`: a row that lacks a word is not a result.
"""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from .candidate_search import SupplierList, proposed_pieces
from .description_text import UNITS, canonical_number, tokens_of
from .parsing import lookup_key
from .supplier_comparison import ApprovedList, ListRow


@dataclass(frozen=True)
class ProductMatch:
    supplier: str
    source: ApprovedList
    row: ListRow
    pieces: Decimal | None  # proposed for the user to confirm; `None` when the text is not clear
    repeated_code: bool  # other rows of the list have this code, so it does not name one product


@dataclass(frozen=True)
class ProductMatches:
    matches: tuple[ProductMatch, ...]
    total: int  # how many rows match, also those left out by the limit


def _terms(texts: Sequence[str]) -> list[list[str]]:
    return [
        [canonical_number(part) if part[0].isdigit() else UNITS.get(part, part) for part in parts]
        for parts in tokens_of(texts)
    ]


def search_products(query: str, lists: Sequence[SupplierList], limit: int) -> ProductMatches:
    """The rows that have every word, those written exactly as typed first."""
    # A unit also counts as typed: "m" is the start of "martillo", not only a metre.
    typed = tokens_of([query])[0]
    wanted = list(zip(typed, _terms([query])[0], strict=True))
    if not wanted:
        return ProductMatches((), 0)
    code = lookup_key(query)
    found: list[tuple[tuple[bool, int, int, str, int], SupplierList, ListRow]] = []
    for item in lists:
        rows = item.latest.rows
        terms = _terms([f"{row.record.description} {row.record.supplier_code}" for row in rows])
        vocabulary = {term for row_terms in terms for term in row_terms}
        starts = [{term for term in vocabulary if term.startswith(word)} for word, _ in wanted]
        for row, row_terms in zip(rows, terms, strict=True):
            present = set(row_terms)
            same_code = code in (lookup_key(row.record.supplier_code), row.record.barcode)
            whole = [term in present for _, term in wanted]
            if not same_code and not all(
                is_whole or start & present for is_whole, start in zip(whole, starts, strict=True)
            ):
                continue
            order = (not same_code, whole.count(False), len(row_terms), item.supplier, row.row_number)
            found.append((order, item, row))
    found.sort(key=lambda entry: entry[0])
    best = found[:limit]
    codes = {
        item.supplier: Counter(lookup_key(row.record.supplier_code) for row in item.latest.rows)
        for _, item, _ in best
    }
    return ProductMatches(
        tuple(
            ProductMatch(
                item.supplier,
                item.latest,
                row,
                proposed_pieces(row.record),
                codes[item.supplier][lookup_key(row.record.supplier_code)] > 1,
            )
            for _, item, row in best
        ),
        len(found),
    )
