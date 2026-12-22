"""`ManageSupplierMarkup`: the optional markup of one supplier.

It replaces the store-wide markup for that supplier's lists only; the round-up step and VAT
stay store-wide. An import keeps the markup that was in force when it was approved.
"""

from dataclasses import dataclass
from decimal import Decimal

from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.output_format import OutputFormatStore, validate_pricing
from pricor.shared.ports.supplier_markup import SupplierMarkupStore


@dataclass(frozen=True)
class SupplierMarkup:
    supplier: str
    supplier_percent: Decimal | None  # None: the store-wide markup applies
    store_percent: Decimal | None


class ManageSupplierMarkup:
    def __init__(self, store: SupplierMarkupStore, output_formats: OutputFormatStore):
        self._store = store
        self._output_formats = output_formats

    def get(self, supplier: str) -> SupplierMarkup:
        name = self._name(supplier)
        output_format = self._output_formats.get()
        store_percent = output_format.pricing.markup_percent if output_format else None
        return SupplierMarkup(name, self._store.get(name), store_percent)

    def set(self, supplier: str, markup_percent: Decimal | None) -> SupplierMarkup:
        """Remember the supplier's markup; `None` goes back to the store-wide one."""
        name = self._name(supplier)
        if markup_percent is None:
            self._store.delete(name)
        else:
            try:
                validate_pricing(markup_percent, None)
            except ValueError as error:
                raise InvalidInputError(str(error)) from error
            self._store.save(name, markup_percent)
        return self.get(name)

    @staticmethod
    def _name(supplier: str) -> str:
        name = supplier.strip()
        if not name:
            raise InvalidInputError("the supplier name is empty")
        return name
