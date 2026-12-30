"""Port for model-assisted classification of uploads the deterministic check is unsure about."""

from collections.abc import Sequence
from typing import Any, Protocol

from pricor.domain.price_list_check import Verdict


class PriceListClassifier(Protocol):
    """Second opinion invoked only when the deterministic price-list check returns `unsure`."""

    def classify_rows(self, rows: Sequence[Sequence[Any]]) -> Verdict:
        """Judge a bounded sample of rows from a spreadsheet or PDF table."""
        ...

    def classify_text(self, lines: Sequence[str]) -> Verdict:
        """Judge a bounded sample of plain-text lines from a PDF without a table."""
        ...
