from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pricor.comparison.application.comment_candidates import CommentCandidates
from pricor.comparison.application.suggest_candidates import SuggestCandidates
from pricor.comparison.ports.difference_reader import Difference, DifferenceKind
from pricor.domain.candidate_search import SupplierList
from pricor.domain.contract import ContractRecord
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import ApprovedList, ListRow
from pricor.shared.ports.model_errors import ModelUnavailableError

BRAND = Difference(DifferenceKind.BRAND, "Acme", "Otra")
PACK = Difference(DifferenceKind.SIZE, "x50", "caja x10 u")


class Lists:
    """Alfa has the product; Beta has what the test gives it."""

    def __init__(self, *descriptions):
        self.alfa = self._list("alfa", ["Cinta aisladora Acme 20 m caja x50"])
        self.beta = self._list("beta", [*descriptions, "Martillo", "Pintura latex", "Candado bronce"])

    @staticmethod
    def _list(name, descriptions):
        rows = [
            ListRow(at, ContractRecord(f"{name}{at}", text, Decimal(1), "ARS"))
            for at, text in enumerate(descriptions, start=2)
        ]
        return ApprovedList(name, None, datetime(2026, 12, 30, tzinfo=UTC), rows)

    def supplier_name(self, supplier):
        return supplier

    def lists_with(self, supplier, codes, since=None):
        return {lookup_key(codes[0]): (self.alfa,)}

    def latest_lists(self, *, excluding=None, only=None):
        return (SupplierList("beta", self.beta),)


class Reader:
    def __init__(self, *found):
        self.found, self.calls = found, []

    def read(self, product, candidates):
        self.calls.append((product, tuple(candidates)))
        return self.found


def comment(reader, *descriptions):
    return CommentCandidates(SuggestCandidates(Lists(*descriptions)), reader).comment("alfa", "alfa2")


def test_the_model_reads_only_the_candidates_and_only_their_descriptions():
    reader = Reader((), (BRAND,))

    ((candidate, differences),) = comment(reader, "Cinta aisladora Acme 20 mts", "Cinta aisladora Otra 20 m")

    assert reader.calls == [
        ("Cinta aisladora Acme 20 m caja x50", ("Cinta aisladora Acme 20 mts", "Cinta aisladora Otra 20 m"))
    ]
    assert (candidate.row.row_number, differences) == (3, (BRAND,))


def test_a_pack_count_that_the_rules_already_show_is_not_repeated():
    ((_, differences),) = comment(Reader((PACK, BRAND)), "Cinta aisladora Acme 20 m caja x10")

    assert differences == (BRAND,)


def test_a_candidate_with_nothing_new_has_no_comment():
    assert comment(Reader((PACK,)), "Cinta aisladora Acme 20 m caja x10") == ()


def test_the_model_is_not_asked_without_candidates():
    reader = Reader()

    assert (comment(reader), reader.calls) == ((), [])


def test_without_a_model_it_says_so():
    with pytest.raises(ModelUnavailableError):
        comment(None, "Cinta aisladora Acme 10 m")
