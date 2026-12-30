"""Which rows of other suppliers may be the same product. Nothing here pairs anything.

Two reasons to propose a row, in this order:

* Both rows have the same barcode, and it is one that means the same everywhere (`barcodes`).
* The descriptions are alike. Words and numbers weigh more the fewer rows have them, so a brand or
  a model counts more than "caja". A long word and its abbreviation count as almost the same.
  When both state a size that the other lacks, the score drops, because `100 g` and `500 g` of one
  article share everything else. A different pack count does not lower it.

A row under the minimum score is left out, so a product without a good candidate gets none. The
thresholds and what they achieve on labeled real pairs are in `docs/candidate-search.md`.
"""

import math
from collections import Counter
from collections.abc import Iterable, Sequence, Set
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum

from .barcodes import trade_barcode
from .contract import ContractRecord
from .description_sizes import SizeDifferences, compare_sizes, read_description, rough_terms
from .supplier_comparison import ApprovedList, ListRow

MIN_SCORE = 0.6
PER_SUPPLIER = 5
SIZE_CONFLICT = 0.6  # multiplies the score
_ABBREVIATION = 0.8  # how much of a word its abbreviation is worth
_SHORTEST_ABBREVIATION = 4


class Reason(StrEnum):
    BARCODE = "barcode"
    TEXT = "text"


@dataclass(frozen=True)
class SupplierList:
    """The latest approved list of a supplier, with all its rows."""

    supplier: str
    latest: ApprovedList


@dataclass(frozen=True)
class Candidate:
    supplier: str
    source: ApprovedList
    row: ListRow
    reasons: tuple[Reason, ...]
    score: float  # of the descriptions, from 0 to 1; it orders candidates and is not a probability
    differences: SizeDifferences
    pieces: Decimal | None  # proposed for the user to confirm; `None` when the text is not clear


def proposed_pieces(record: ContractRecord) -> Decimal | None:
    """How many pieces the saved cost covers, as far as the row says."""
    if record.units_per_pack is not None:
        return Decimal(1)  # the import already divided the cost by the pack
    return read_description(record.description).pieces


def _abbreviates(one: str, other: str) -> bool:
    short, long = sorted((one, other), key=len)
    return len(short) >= _SHORTEST_ABBREVIATION and short.isalpha() and long.startswith(short)


def same_words(one: Set[str], other: Set[str]) -> bool:
    """Whether each word of one side is in the other, whole or abbreviated."""

    def written_in(word: str, words: Set[str]) -> bool:
        return word in words or any(_abbreviates(word, item) for item in words)

    return all(written_in(word, other) for word in one) and all(written_in(word, one) for word in other)


def same_detail(one: str, other: str) -> bool:
    """Whether two pieces of a description say the same, as this search reads them."""
    first, second = read_description(one), read_description(other)
    return not compare_sizes(first, second) and same_words(first.words, second.words)


class _Weights:
    """How much each term says about a product, from how few rows have it."""

    def __init__(self, rows: Sequence[set[str]]):
        self._rows = len(rows)
        self._frequency = Counter(term for terms in rows for term in terms)

    def of(self, term: str) -> float:
        return math.log(1 + self._rows / max(self._frequency[term], 1))

    def total(self, terms: Iterable[str]) -> float:
        return sum(map(self.of, terms))

    def written_as(self, terms: Iterable[str]) -> dict[str, dict[str, float]]:
        """Per term, the terms of the rows that stand for it and how much of it they are worth."""
        return {
            term: {term: 1.0}
            | {
                other: _ABBREVIATION
                for other in self._frequency
                if other != term and _abbreviates(term, other)
            }
            for term in terms
        }


class _Product:
    """The product that is looked for, ready to be scored against many rows."""

    def __init__(self, record: ContractRecord, weights: _Weights):
        self.read = read_description(record.description)
        self.barcode = trade_barcode(record.barcode)
        self._weights = weights
        self._spellings = weights.written_as(self.read.terms)
        self._any_spelling = {other for others in self._spellings.values() for other in others}
        self._total = weights.total(self.read.terms)

    def _common(self, terms: Set[str]) -> tuple[float, float]:
        """The weight in common with a row, counted on both sides, and how much is the row's."""
        present = terms & self._any_spelling
        common = theirs = 0.0
        if present:
            for term, spellings in self._spellings.items():
                worth, found = max(
                    ((spellings[t], t) for t in present & spellings.keys()), default=(0.0, "")
                )
                if found:
                    common += worth * (self._weights.of(term) + self._weights.of(found))
                    theirs += self._weights.of(found)
        return common, theirs

    def best_score(self, rough: Set[str]) -> float:
        """A score that the row cannot exceed, known without reading its description closely."""
        common, theirs = self._common(rough)
        return common / (self._total + theirs) if common else 0.0

    def score(self, terms: Set[str]) -> float:
        """The share of the weight of both descriptions that is in common, from 0 to 1."""
        common, _ = self._common(terms)
        return min(common / (self._total + self._weights.total(terms)), 1.0) if common else 0.0

    def has_barcode_of(self, record: ContractRecord) -> bool:
        return self.barcode is not None and trade_barcode(record.barcode) == self.barcode


def _candidate(
    product: _Product, item: SupplierList, row: ListRow, rough: Set[str], minimum: float
) -> Candidate | None:
    same_barcode = product.has_barcode_of(row.record)
    if not same_barcode and product.best_score(rough) < minimum:
        return None
    read = read_description(row.record.description)
    differences = compare_sizes(product.read, read)
    score = product.score(read.terms) * (SIZE_CONFLICT if differences.conflict else 1)
    reasons = (
        *((Reason.BARCODE,) if same_barcode else ()),
        *((Reason.TEXT,) if score >= minimum else ()),
    )
    if not reasons:
        return None
    pieces = proposed_pieces(row.record)
    return Candidate(item.supplier, item.latest, row, reasons, score, differences, pieces)


def find_candidates(
    product: ContractRecord,
    lists: Sequence[SupplierList],
    *,
    minimum: float = MIN_SCORE,
    per_supplier: int = PER_SUPPLIER,
) -> tuple[Candidate, ...]:
    """The best rows of each list, best first. The lists must be those of the other suppliers."""
    rough = [rough_terms([row.record.description for row in item.latest.rows]) for item in lists]
    wanted = _Product(product, _Weights([terms for rows in rough for terms in rows]))
    candidates: list[Candidate] = []
    for item, terms_by_row in zip(lists, rough, strict=True):
        found = (
            _candidate(wanted, item, row, terms, minimum)
            for row, terms in zip(item.latest.rows, terms_by_row, strict=True)
        )
        candidates += sorted((c for c in found if c is not None), key=_order)[:per_supplier]
    return tuple(sorted(candidates, key=_order))


def _order(candidate: Candidate) -> tuple[bool, float, str, int]:
    by_text_only = Reason.BARCODE not in candidate.reasons
    return by_text_only, -candidate.score, candidate.supplier, candidate.row.row_number
