"""Whether a single currency chosen for a whole list contradicts the list's currency column."""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from .plan_builder import recognized_currency


@dataclass(frozen=True)
class CurrencyMismatch:
    """Rows the file marks in another currency than the one chosen for every row."""

    chosen: str  # ISO code the user picked for the whole list
    rows: int
    total_rows: int
    found: tuple[str, ...]  # the other ISO codes, the most frequent first


def currency_mismatch(chosen: str, cells: Iterable[str]) -> CurrencyMismatch | None:
    """Compare the chosen currency with the text of every data row's currency cell.

    Only a recognized value can contradict the choice: an empty or unknown cell says nothing.
    """
    codes = [recognized_currency(cell) for cell in cells]
    others = Counter(code for code in codes if code is not None and code != chosen)
    if not others:
        return None
    found = tuple(code for code, _ in others.most_common())
    return CurrencyMismatch(chosen, others.total(), len(codes), found)
