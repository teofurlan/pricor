"""Port for inspecting and mutating saved suppliers atomically across workspace data."""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Protocol


class SupplierNotFoundError(Exception):
    """Raised when the named supplier does not exist in this workspace."""


class SupplierAlreadyExistsError(Exception):
    """Raised when renaming a supplier onto a name already owned by another supplier."""


@dataclass(frozen=True)
class SupplierNote:
    id: str
    text: str
    source: str
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class SupplierSummary:
    name: str
    last_import_at: datetime | None
    import_count: int
    plan_versions: int
    markup_percent: Decimal | None
    store_links_count: int
    notes: tuple[SupplierNote, ...]
    sessions_count: int
    compared_products_count: int


@dataclass(frozen=True)
class SupplierMerge:
    supplier: SupplierSummary
    """The target, with what it received."""
    compared_products_kept: int
    """Compared products that had both suppliers: the target's presentation stayed in them."""


class SupplierStore(Protocol):
    def list_summaries(self) -> tuple[SupplierSummary, ...]: ...

    def rename(self, supplier: str, new_name: str) -> SupplierSummary: ...

    def merge(self, source: str, target: str) -> SupplierMerge: ...

    def delete(self, supplier: str) -> None: ...
