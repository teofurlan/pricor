"""`SuggestCandidates`: rows of other suppliers that may be the same product, for the user to judge."""

from dataclasses import dataclass
from decimal import Decimal

from pricor.comparison.ports.compared_products import SupplierLists
from pricor.domain.candidate_search import Candidate, find_candidates, proposed_pieces
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import ApprovedList, ListRow
from pricor.shared.application.errors import InvalidInputError


@dataclass(frozen=True)
class Suggestions:
    """What was looked for and what was found. Nothing here is saved."""

    supplier: str
    source: ApprovedList
    row: ListRow
    pieces: Decimal | None  # proposed for the user to confirm
    candidates: tuple[Candidate, ...]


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
        return Suggestions(name, source, row, proposed_pieces(row.record), candidates)
