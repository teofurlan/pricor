"""Port for the choices a user makes once and expects in every browser."""

from typing import Protocol


class PreferenceStore(Protocol):
    def csv_delimiter(self) -> str | None:
        """The saved key of `CSV_DELIMITERS`, or `None` while the user has not chosen."""
        ...

    def save_csv_delimiter(self, delimiter: str) -> None: ...
