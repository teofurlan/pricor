"""`ManagePreferences`: the download choices that are kept with the user's work.

The browser sends the separator with every download, so nothing here changes a file by itself.
"""

from dataclasses import dataclass

from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.exporter import CSV_DELIMITERS
from pricor.shared.ports.preferences import PreferenceStore


@dataclass(frozen=True)
class Preferences:
    csv_delimiter: str | None  # None: never chosen, so each browser keeps its own


class ManagePreferences:
    def __init__(self, store: PreferenceStore):
        self._store = store

    def get(self) -> Preferences:
        return Preferences(self._store.csv_delimiter())

    def set_csv_delimiter(self, delimiter: str) -> Preferences:
        if delimiter not in CSV_DELIMITERS:
            raise InvalidInputError(f"unknown delimiter {delimiter!r}; use one of: {', '.join(CSV_DELIMITERS)}")
        self._store.save_csv_delimiter(delimiter)
        return self.get()
