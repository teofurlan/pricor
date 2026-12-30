"""The names of the standard products file's columns, and what a store changed about them.

The standard file adapts to each list: an optional column is written only when some row has a
value for it. So a store's choice is kept as changes over that file (hidden, renamed, moved)
and never as a fixed list: a column it has not touched keeps appearing when a list brings it.
A format of the store's own (`OutputFormat`) is the fixed list, and it ignores these changes.
"""

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from typing import Protocol

from pricor.shared.ports.exporter import TRACEABILITY_COLUMNS
from pricor.shared.ports.output_format import OUTPUT_FIELDS

MAX_NAME_LENGTH = 100
# In every standard file, whatever the list brings.
ALWAYS_WRITTEN = ("supplier_code", "description", "unit_cost_net", "currency", *TRACEABILITY_COLUMNS)

_SPANISH_LABELS: dict[str, str] = {
    "supplier_code": "Código",
    "description": "Descripción",
    "unit_cost_net": "Costo neto",
    "currency": "Moneda",
    "vat_rate": "IVA",
    "units_per_pack": "Unidades por bulto",
    "barcode": "Código de barras",
    "suggested_retail_price": "Precio sugerido",
    "category": "Categoría",
    "unit_price": "Precio unitario",
    "unit_cost_net_converted": "Costo convertido",
    "fx_rate": "Cotización",
    "fx_source": "Fuente de cotización",
    "fx_date": "Fecha de cotización",
    "source_row": "Fila original",
}


def standard_label(field: str, language: str = "en") -> str:
    """The header Pricor gives a standard column."""
    return _SPANISH_LABELS.get(field, field) if language == "es" else field


@dataclass(frozen=True)
class ColumnChoice:
    field: str
    visible: bool
    name: str | None = None  # None: Pricor's own name


@dataclass(frozen=True)
class StandardColumns:
    """Only what was changed; the defaults are the standard file as it comes."""

    hidden: tuple[str, ...] = ()
    names: tuple[tuple[str, str], ...] = ()
    order: tuple[str, ...] = ()  # every column, or empty for Pricor's order

    def arranged(self, present: Collection[str]) -> tuple[str, ...]:
        """The columns a list brings, hidden ones too, in the store's order."""
        return tuple(field for field in self._full_order() if field in present)

    def visible(self, present: Collection[str]) -> tuple[str, ...]:
        """The columns to write."""
        return tuple(field for field in self.arranged(present) if field not in self.hidden)

    def name_of(self, field: str, language: str = "en") -> str:
        return dict(self.names).get(field) or standard_label(field, language)

    def with_choices(self, columns: Sequence[ColumnChoice]) -> "StandardColumns":
        """These changes updated with the columns one list showed, in the order chosen for them.

        What was changed about any other column stays. `ValueError` for a choice that cannot be
        written: an unknown or repeated column, a repeated name, or a file that could be empty.
        """
        chosen = [column.field for column in columns]
        if not chosen:
            raise ValueError("no columns were chosen")
        for field in chosen:
            if field not in OUTPUT_FIELDS:
                raise ValueError(f"unknown column {field!r}")
        if len(set(chosen)) != len(chosen):
            raise ValueError("a column is repeated")

        hidden = (set(self.hidden) - set(chosen)) | {column.field for column in columns if not column.visible}
        if hidden.issuperset(ALWAYS_WRITTEN):
            raise ValueError("leave at least one of the columns every list has")

        names = dict(self.names)
        for column in columns:
            name = (column.name or "").strip()
            if len(name) > MAX_NAME_LENGTH:
                raise ValueError(f"a column name can have at most {MAX_NAME_LENGTH} characters")
            if name and name not in (standard_label(column.field), standard_label(column.field, "es")):
                names[column.field] = name
            else:
                names.pop(column.field, None)

        # The chosen columns share out the places they already had; the others do not move.
        places = iter(chosen)
        order = tuple(next(places) if field in chosen else field for field in self._full_order())
        changed = StandardColumns(
            tuple(field for field in OUTPUT_FIELDS if field in hidden),
            tuple((field, names[field]) for field in OUTPUT_FIELDS if field in names),
            () if order == OUTPUT_FIELDS else order,
        )
        changed._check_names()
        return changed

    def _full_order(self) -> tuple[str, ...]:
        return (*self.order, *(field for field in OUTPUT_FIELDS if field not in self.order))

    def _check_names(self) -> None:
        """Unique among every column that could be written, also the ones this list lacks."""
        for language in ("en", "es"):
            seen: set[str] = set()
            for field in OUTPUT_FIELDS:
                if field in self.hidden:
                    continue
                name = self.name_of(field, language)
                if name.casefold() in seen:
                    raise ValueError(f"column names must be unique; {name!r} is repeated")
                seen.add(name.casefold())


class StandardColumnsStore(Protocol):
    def get(self) -> StandardColumns:
        """The saved changes; the defaults when nothing was changed."""
        ...

    def save(self, columns: StandardColumns) -> None: ...
