"""Port for reading the cells of a spreadsheet file.

Cell values are restricted to `str`, `Decimal`, `int`, `date`/`datetime` and
`None`. A `float` never crosses this boundary: adapters convert numeric cells
to `Decimal(str(value))` so prices keep their shortest exact representation.
Numeric cells with an active Excel percentage format become percentage-point
text (stored `0.21` becomes `21.00%`); ordinary numbers remain unchanged.
File contents are untrusted data.
"""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Protocol

Cell = str | Decimal | int | date | datetime | None
Row = tuple[Cell, ...]


class SpreadsheetError(Exception):
    """The file cannot be read. The message is safe to show to the user."""


class UnsupportedFormatError(SpreadsheetError):
    """The file extension is not one of the supported spreadsheet formats."""


class FileTooLargeError(SpreadsheetError):
    """The file is bigger than the configured size limit."""


class TooManyRowsError(SpreadsheetError):
    """The sheet has more rows than the configured limit."""


class SheetNotFoundError(SpreadsheetError):
    """The requested sheet does not exist in the workbook."""


class NotAPriceListError(SpreadsheetError):
    """The file opens fine but does not look like a price list.

    `verdict` is `unsure` or `not_price_list`; `reasons` are stable codes (`no_prices`,
    `no_codes`, `few_rows`, `mostly_text`) that callers can turn into a message.
    """

    def __init__(self, verdict: str, reasons: tuple[str, ...] = ()):
        super().__init__("the file does not look like a price list")
        self.verdict = verdict
        self.reasons = tuple(reasons)


@dataclass(frozen=True)
class Sheet:
    name: str
    rows: tuple[Row, ...]
    extraction: str | None = None


class SpreadsheetReader(Protocol):
    def sheet_names(self, path: Path) -> list[str]:
        """Names of the sheets in the file (CSV files have a single one)."""
        ...

    def read_sheet(
        self, path: Path, sheet: str | None = None, *, skip_price_list_check: bool = False
    ) -> Sheet:
        """Read one sheet; by default the first sheet that has any content.

        `skip_price_list_check` lets a PDF without a table go to the visual reader even when
        its text does not look like a price list (the user chose to continue).
        """
        ...
