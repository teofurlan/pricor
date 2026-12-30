"""The sizes and the pack count that a description states, and how two descriptions differ in them.

Two kinds of number are told apart because they mean different things when comparing suppliers. A
size (`100 g`, `3/4`, `4020`) is part of what the product is. A pack count (`CAJA X50`, `x20u`) only
says how many pieces come together, so it never makes two products different.

Nothing is guessed: a pack count that can be read in two ways is `None`, and the user types it.
"""

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction

from .description_text import TIMES, UNITS, canonical_number, tokens_of

PIECE = "u"
_BASE = {"mm": ("m", 1000), "cm": ("m", 100), "g": ("kg", 1000), "ml": ("l", 1000)}
_PACKS = frozenset(
    "caja cajita cajas paq paquete paquetes pack bolsa bulto pote display exhibidor".split()
)
# `estuche x12 colores` is a set with 12 things in it. These need the word "unidades" to be a pack.
_CONTAINERS = _PACKS | frozenset("estuche blister tubo set".split())
_LINKS = frozenset({TIMES, "de", "por", "c", "con"})
_SHEETS = frozenset({"h", "hj", "hjs", "hoja", "hojas"})
_SHORT_FORMS = {"c": "con", "s": "sin", "p": "para"} | dict.fromkeys(_SHEETS, "hojas")
_SET_WORDS = frozenset({"color", "colores"})
_THOUSANDS = re.compile(r"[0-9]{1,3}(?:[.,][0-9]{3})+")


@dataclass(frozen=True)
class Measure:
    number: str
    unit: str  # one of the values of `UNITS`, or "" when the text has none

    def __str__(self) -> str:
        return f"{self.number} {self.unit}".strip()

    @property
    def amount(self) -> tuple[Fraction, str] | None:
        """In the base unit, so `1 kg` is `1000 g`. `None` if it has no unit or may be a thousand."""
        if not self.unit or re.search(r"\.[0-9]{3}$", self.number):
            return None
        base, parts = _BASE.get(self.unit, (self.unit, 1))
        over, _, under = self.number.partition("/")
        if under and not Fraction(under):
            return None
        return Fraction(over) / Fraction(under or 1) / parts, base


@dataclass(frozen=True)
class ReadDescription:
    words: frozenset[str]  # without units nor packaging, and with the usual short forms spelled out
    sizes: tuple[Measure, ...]  # in the order they are written
    pieces: Decimal | None  # how many pieces the pack has, when the text says it clearly

    @property
    def terms(self) -> frozenset[str]:
        return self.words | {size.number for size in self.sizes}


def rough_terms(texts: Sequence[str]) -> list[set[str]]:
    """Every word and number of each text. Fast, and never lacks a term that `terms` has."""
    return [
        {canonical_number(part) if part[0].isdigit() else _SHORT_FORMS.get(part, part) for part in parts}
        for parts in tokens_of(texts, split_mixed=True)
    ]


def _count(number: str) -> Decimal | None:
    digits = re.sub(r"[.,]", "", number) if _THOUSANDS.fullmatch(number) else number
    return Decimal(digits) if digits.isdigit() and int(digits) else None


def _is_pack(parts: Sequence[str], at: int) -> bool:
    """Whether the number at `at` counts the pieces of a pack."""
    after = parts[at + 1] if at + 1 < len(parts) else ""
    if UNITS.get(after) == PIECE:
        return True
    if after in UNITS or after in _SET_WORDS or after == TIMES or after[:1].isdigit():
        return False
    before = at - 1
    while before >= 0 and parts[before] in _LINKS:
        before -= 1
    return before >= 0 and parts[before] in _PACKS


def read_description(text: str) -> ReadDescription:
    parts = tokens_of([text], split_mixed=True)[0]
    words, sizes, counts = set(), [], set()
    skip = False  # the unit or the sheets that belong to the number before
    for at, part in enumerate(parts):
        if skip:
            skip = False
        elif not part[0].isdigit():
            if part != TIMES and part not in _CONTAINERS and UNITS.get(part) != PIECE:
                words.add(_SHORT_FORMS.get(part, part))
        else:
            after = parts[at + 1] if at + 1 < len(parts) else ""
            if _is_pack(parts, at):
                counts.add(_count(part))
                skip = after in _SHEETS or after in UNITS
            else:
                sizes.append(Measure(canonical_number(part), UNITS.get(after, "")))
                skip = after in UNITS
    pieces = counts.pop() if len(counts) == 1 else None
    return ReadDescription(frozenset(words), tuple(sizes), pieces)


def pieces_in(description: str) -> Decimal | None:
    return read_description(description).pieces


@dataclass(frozen=True)
class SizeDifferences:
    """What only one of the two descriptions states, as text to show."""

    product: tuple[str, ...]
    candidate: tuple[str, ...]
    conflict: bool  # both state a size that the other lacks; a pack count is not a size

    def __bool__(self) -> bool:
        return bool(self.product or self.candidate)


def _same(one: Measure, other: Measure) -> bool:
    if one.number == other.number and (not one.unit or not other.unit or one.unit == other.unit):
        return True
    return one.amount is not None and one.amount == other.amount


def _unmatched(
    sizes: Sequence[Measure], others: Sequence[Measure]
) -> tuple[list[Measure], list[Measure]]:
    """The sizes of each side without a counterpart. Those written alike are paired first."""
    common = Counter(sizes) & Counter(others)
    left, right = list(sizes), list(others)
    for size in common.elements():
        left.remove(size)
        right.remove(size)
    for size in tuple(left):
        match = next((other for other in right if _same(size, other)), None)
        if match is not None:
            left.remove(size)
            right.remove(match)
    return left, right


def compare_sizes(product: ReadDescription, candidate: ReadDescription) -> SizeDifferences:
    left, right = _unmatched(product.sizes, candidate.sizes)
    conflict = bool(left and right)
    if product.pieces != candidate.pieces:
        for side, only in ((product, left), (candidate, right)):
            if side.pieces is not None:
                only.append(Measure(str(side.pieces), PIECE))
    return SizeDifferences(tuple(map(str, left)), tuple(map(str, right)), conflict)


def size_differences(product: str, candidate: str) -> SizeDifferences:
    return compare_sizes(read_description(product), read_description(candidate))
