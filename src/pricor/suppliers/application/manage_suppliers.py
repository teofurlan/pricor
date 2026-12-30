"""`ManageSuppliers`: list, rename, merge and delete saved suppliers."""

from dataclasses import dataclass
from decimal import Decimal

from pricor.domain.parsing import lookup_key, normalize_text
from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.output_format import OutputFormatStore
from pricor.suppliers.ports.supplier_store import SupplierMerge, SupplierStore, SupplierSummary


@dataclass(frozen=True)
class SuppliersOverview:
    store_markup_percent: Decimal | None
    suppliers: tuple[SupplierSummary, ...]


def _required_name(raw: str, field: str) -> str:
    cleaned = normalize_text(raw)
    if not cleaned:
        raise InvalidInputError(f"{field} is required")
    return cleaned


class ManageSuppliers:
    def __init__(
        self,
        store: SupplierStore,
        output_format: OutputFormatStore | None = None,
    ):
        self._store = store
        self._output_format = output_format

    def list(self) -> SuppliersOverview:
        stored_format = self._output_format.get() if self._output_format is not None else None
        store_markup = (
            stored_format.pricing.markup_percent
            if stored_format is not None and stored_format.pricing is not None
            else None
        )
        return SuppliersOverview(
            store_markup_percent=store_markup,
            suppliers=self._store.list_summaries(),
        )

    def rename(self, supplier: str, new_name: str) -> SupplierSummary:
        current = _required_name(supplier, "supplier")
        renamed = _required_name(new_name, "new_name")
        return self._store.rename(current, renamed)

    def merge(self, source: str, target: str) -> SupplierMerge:
        clean_source = _required_name(source, "source")
        clean_target = _required_name(target, "target")
        if lookup_key(clean_source) == lookup_key(clean_target):
            raise InvalidInputError("cannot merge a supplier with itself")
        return self._store.merge(clean_source, clean_target)

    def delete(self, supplier: str) -> None:
        clean_supplier = _required_name(supplier, "supplier")
        self._store.delete(clean_supplier)
