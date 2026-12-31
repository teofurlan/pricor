"""Ports for the products the user compares, and for the lists their costs come from."""

from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Protocol

from pricor.domain.candidate_search import SupplierList
from pricor.domain.supplier_comparison import ApprovedList, ComparedProduct, Presentation


class ComparedProductNotFoundError(Exception):
    """No compared product has that id in this workspace."""


class PresentationNotFoundError(Exception):
    """The compared product has no presentation of that supplier."""


class ComparedProductStore(Protocol):
    """Suppliers are matched by normalized name, as saved plans are.

    Every method that takes an id raises `ComparedProductNotFoundError` for an unknown one.
    """

    def list(self) -> tuple[ComparedProduct, ...]:
        """Oldest first."""
        ...

    def get(self, product_id: str) -> ComparedProduct: ...

    def add(self, product: ComparedProduct) -> None: ...

    def rename(self, product_id: str, name: str) -> None: ...

    def put_presentation(self, product_id: str, presentation: Presentation) -> None:
        """Add the supplier's presentation, or replace the one it had."""
        ...

    def remove_presentation(self, product_id: str, supplier: str) -> None:
        """Leave the supplier out, or raise `PresentationNotFoundError`."""
        ...

    def delete(self, product_id: str) -> None: ...


class SupplierLists(Protocol):
    """The approved lists of the workspace, read only."""

    def supplier_name(self, supplier: str) -> str | None:
        """The name as its latest approved list has it, `None` without any."""
        ...

    def lists_with(
        self, supplier: str, codes: Sequence[str], since: datetime | None = None
    ) -> Mapping[str, tuple[ApprovedList, ...]]:
        """Per code (as `lookup_key`), what `find_cost` needs, oldest first.

        That is the latest list and the ones before it, back to the first that has the code; all
        of them when none has it. Each list carries only the rows with that code.

        `since` goes further back, to know the cost at any moment from then on: to the first
        list with the code that was approved before it.
        """
        ...

    def latest_lists(
        self, *, excluding: str | None = None, only: str | None = None
    ) -> tuple[SupplierList, ...]:
        """The latest list of every supplier, except one or only one, with all its rows."""
        ...
