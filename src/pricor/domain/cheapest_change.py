"""Whether a supplier's new list changes who is the cheapest for a compared product.

The product is compared twice, without the new list and with it, with the same exchange rate and
the same costs of the other suppliers. Only the new list can therefore explain a difference.

It is a change only when it can be stated:

* An exchange rate that only one of the two comparisons lacks says nothing about the list.
* When the supplier's earlier row is to review, it may be another product, so its cost cannot be
  held against the new one.
* With no cheapest before (fewer than two suppliers to compare), the list matters only if its own
  supplier is now the cheapest. That is how a first list can produce a notice.
* When nobody is the cheapest any more, there must be a reason in the supplier that was.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from .parsing import lookup_key
from .supplier_comparison import ApprovedList, Blocker, Comparison, SupplierCost

__all__ = ["CheapestChange", "cheapest_change", "lists_around"]


@dataclass(frozen=True)
class CheapestChange:
    before: tuple[str, ...]  # who was the cheapest; several in a tie, none when nobody was
    after: Comparison
    lost: SupplierCost | None  # who was the cheapest and can no longer be, with its blockers


def lists_around(
    lists: Sequence[ApprovedList], import_id: str
) -> tuple[tuple[ApprovedList, ...], tuple[ApprovedList, ...]]:
    """A supplier's lists (oldest first) before that import, and up to it."""
    position = next(index for index, item in enumerate(lists) if item.import_id == import_id)
    return tuple(lists[:position]), tuple(lists[: position + 1])


def _without_rate(comparison: Comparison) -> set[str]:
    return {
        line.presentation.supplier
        for line in comparison.suppliers
        if Blocker.NO_EXCHANGE_RATE in line.blockers
    }


def cheapest_change(
    supplier: str, before: Comparison, after: Comparison
) -> CheapestChange | None:
    """What the new list of `supplier` changed, `None` when there is nothing to tell."""
    if set(before.cheapest) == set(after.cheapest):
        return None
    if _without_rate(before) != _without_rate(after):
        return None
    own = lookup_key(supplier)
    if any(
        lookup_key(line.presentation.supplier) == own and Blocker.TO_REVIEW in line.blockers
        for line in before.suppliers
    ):
        return None
    if not before.cheapest and own not in {lookup_key(name) for name in after.cheapest}:
        return None
    lost = next(
        (
            line
            for line in after.suppliers
            if line.presentation.supplier in before.cheapest and line.blockers
        ),
        None,
    )
    if not after.cheapest and lost is None:
        return None
    return CheapestChange(before.cheapest, after, lost)
