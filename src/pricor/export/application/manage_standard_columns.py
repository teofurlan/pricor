"""`ManageStandardColumns`: what the store changed about the standard products file."""

from collections.abc import Sequence

from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.standard_columns import ColumnChoice, StandardColumns, StandardColumnsStore


class ManageStandardColumns:
    def __init__(self, store: StandardColumnsStore):
        self._store = store

    def get(self) -> StandardColumns:
        return self._store.get()

    def choose(self, columns: Sequence[ColumnChoice]) -> StandardColumns:
        """Remember the choice made over the columns of one list, for every later list."""
        try:
            changed = self._store.get().with_choices(columns)
        except ValueError as error:
            raise InvalidInputError(str(error)) from error
        self._store.save(changed)
        return changed

    def reset(self) -> None:
        self._store.save(StandardColumns())
