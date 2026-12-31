"""`SuggestCandidates`: rows of other suppliers that may be the same product, for the user to judge."""

from dataclasses import dataclass
from decimal import Decimal
from hashlib import sha256

from pricor.comparison.ports.compared_products import SupplierLists
from pricor.domain.candidate_search import Candidate, find_candidates, proposed_pieces
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import ApprovedList, ListRow
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError


@dataclass(frozen=True)
class Suggestions:
    """What was looked for and what was found. Nothing here is saved."""

    supplier: str
    source: ApprovedList
    row: ListRow
    pieces: Decimal | None  # proposed for the user to confirm
    candidates: tuple[Candidate, ...]
    latest_import_id: str  # of the supplier's newest list, which may not have the row any more

    @property
    def version(self) -> str:
        """The same while these are the rows, whatever else changes in the lists."""
        shown = [(self.supplier, self.source, self.row)]
        shown += [(item.supplier, item.source, item.row) for item in self.candidates]
        rows = [f"{supplier}\n{source.import_id}\n{row.row_number}" for supplier, source, row in shown]
        return sha256("\n".join([self.latest_import_id, *rows]).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class SeenCandidates:
    """The candidates that the user had on screen when they confirmed a pair."""

    supplier: str
    supplier_code: str
    version: str


class CandidatesChangedError(InvalidOperationError):
    """The rows the user judged are not the ones the lists give now."""


class SuggestCandidates:
    def __init__(self, lists: SupplierLists):
        self._lists = lists

    def suggest(self, supplier: str, supplier_code: str) -> Suggestions:
        """Candidates for the product, as the last list that has it describes it."""
        name = self._lists.supplier_name(supplier)
        if name is None:
            raise InvalidInputError(f"no approved list of the supplier {supplier!r}")
        code = lookup_key(supplier_code)
        found = self._lists.lists_with(name, [supplier_code])[code] if code else ()
        source = next((item for item in reversed(found) if item.rows), None)
        if source is None:
            raise InvalidInputError(f"no list of {name!r} has the code {supplier_code!r}")
        if len(source.rows) > 1:
            raise InvalidInputError(f"the code {supplier_code!r} is repeated in the list of {name!r}")
        (row,) = source.rows
        others = self._lists.latest_lists(excluding=name)
        candidates = find_candidates(row.record, others)
        return Suggestions(name, source, row, proposed_pieces(row.record), candidates, found[-1].import_id)

    def check_unchanged(self, seen: SeenCandidates) -> None:
        try:
            unchanged = self.suggest(seen.supplier, seen.supplier_code).version == seen.version
        except InvalidInputError:  # the row they started from is gone
            unchanged = False
        if not unchanged:
            raise CandidatesChangedError("the lists changed since these rows were shown; search again")
