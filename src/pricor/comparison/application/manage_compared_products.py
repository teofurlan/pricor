"""`ManageComparedProducts`: which rows of different suppliers the user says are one product."""

import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from pricor.comparison.application.suggest_candidates import SeenCandidates, SuggestCandidates
from pricor.comparison.ports.compared_products import ComparedProductStore, SupplierLists
from pricor.domain.parsing import CellError, lookup_key, normalize_text, parse_units
from pricor.domain.supplier_comparison import (
    ComparedProduct,
    Presentation,
    PresentationError,
    Unit,
)
from pricor.shared.application.errors import InvalidInputError


@dataclass(frozen=True)
class PresentationInput:
    """What the user confirmed, as typed. Nothing in it has a default that changes a cost."""

    supplier: str
    supplier_code: str
    description: str  # the one the user read, so a list that changed meanwhile is "to review"
    quantity: str
    unit: str
    equivalent: bool = False


def _name(raw: str) -> str:
    name = normalize_text(raw)
    if not name:
        raise InvalidInputError("name is required")
    return name


class ManageComparedProducts:
    def __init__(
        self,
        store: ComparedProductStore,
        lists: SupplierLists,
        id_factory: Callable[[], str] = lambda: uuid.uuid4().hex,
    ):
        self._store = store
        self._lists = lists
        self._id_factory = id_factory

    def create(
        self,
        name: str,
        presentations: Sequence[PresentationInput],
        seen: SeenCandidates | None = None,
    ) -> ComparedProduct:
        """With `seen`, raises `CandidatesChangedError` if the user judged rows that changed meanwhile."""
        if seen is not None:
            SuggestCandidates(self._lists).check_unchanged(seen)
        confirmed = tuple(self._confirmed(item) for item in presentations)
        try:
            product = ComparedProduct(self._id_factory(), _name(name), confirmed)
        except PresentationError as error:
            raise InvalidInputError(str(error)) from error
        self._store.add(product)
        return product

    def rename(self, product_id: str, name: str) -> ComparedProduct:
        self._store.rename(product_id, _name(name))
        return self._store.get(product_id)

    def set_presentation(self, product_id: str, item: PresentationInput) -> ComparedProduct:
        """Add a supplier, change what the store buys from it, or confirm it again."""
        self._store.get(product_id)  # an unknown product is reported before a bad presentation
        self._store.put_presentation(product_id, self._confirmed(item))
        return self._store.get(product_id)

    def remove_supplier(self, product_id: str, supplier: str) -> ComparedProduct:
        self._store.remove_presentation(product_id, supplier)
        return self._store.get(product_id)

    def delete(self, product_id: str) -> None:
        self._store.delete(product_id)

    def _confirmed(self, item: PresentationInput) -> Presentation:
        try:
            unit = Unit(item.unit)
        except ValueError as error:
            raise InvalidInputError(f"unit must be one of: {', '.join(Unit)}") from error
        try:
            presentation = Presentation(
                normalize_text(item.supplier),
                normalize_text(item.supplier_code),
                normalize_text(item.description),
                parse_units(item.quantity),
                unit,
                item.equivalent,
            )
        except (CellError, PresentationError) as error:
            raise InvalidInputError(str(error)) from error
        if not presentation.description:
            raise InvalidInputError("description is required")
        supplier = self._lists.supplier_name(presentation.supplier)
        if supplier is None:
            raise InvalidInputError(f"no approved list of the supplier {presentation.supplier!r}")
        code = presentation.supplier_code
        found = self._lists.lists_with(supplier, [code])[lookup_key(code)]
        if not any(price_list.rows for price_list in found):
            raise InvalidInputError(f"no list of {supplier!r} has the code {code!r}")
        return replace(presentation, supplier=supplier)
