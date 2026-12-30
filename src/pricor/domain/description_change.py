"""Whether a supplier code now brings a clearly different description.

The user confirms that a supplier's row is a product while reading its description. If the same
code later brings something else, the pair must be confirmed again. Two rules, either is enough:

* A number or a measure changed: `20 m` against `10 m`, `20 cm`, or nothing. A unit that was only
  added or removed (`20` against `20 m`) is not a change.
* Fewer than half of the words are shared, measured against the longer description.

Case, accents, spacing, punctuation and word order never count. A false alarm costs one
confirmation while a missed change can name the wrong cheapest supplier, so doubts are changes:
`1.000` may be a thousand, and is therefore never read as `1`.
"""

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass

_UNITS = {
    spelling: unit
    for unit, spellings in {
        "mm": "mm milimetro milimetros",
        "cm": "cm cms centimetro centimetros",
        "m": "m mt mts metro metros",
        "g": "g gr grs gramo gramos",
        "kg": "kg kgs kilo kilos kilogramo kilogramos",
        "ml": "ml cc",
        "l": "l lt lts litro litros",
        "u": "u un und uds unid unidad unidades",
    }.items()
    for spelling in spellings.split()
}
_NUMBER = r"[0-9]+(?:[.,][0-9]+)?(?:/[0-9]+)?"
_TOKEN = re.compile(rf"{_NUMBER}|[a-z]+")
_TIMES = "x"  # `20x30`: separates measures, it is not a word


@dataclass(frozen=True)
class _Description:
    measures: dict[str, Counter[str]]  # per number, the units written after it ("" for none)
    words: frozenset[str]


def _tokens(text: str) -> list[str]:
    spaced = re.sub(r"(?<=[0-9])(?=[¼½¾⅓⅔⅛⅜⅝⅞])", " ", text)  # `1½` is `1 1/2`, not `11/2`
    decomposed = unicodedata.normalize("NFKD", spaced.casefold())
    plain = "".join(char for char in decomposed if not unicodedata.combining(char))
    plain = plain.replace("⁄", "/").replace("×", _TIMES)
    return _TOKEN.findall(re.sub(r"(?<=[0-9])\s*/\s*(?=[0-9])", "/", plain))


def _number(token: str) -> str:
    whole, dot, decimals = token.replace(",", ".").partition(".")
    if dot and "/" not in decimals and len(decimals) != 3:
        decimals = decimals.rstrip("0")
    return f"{whole}.{decimals}" if decimals else whole


def _read(text: str) -> _Description:
    measures: dict[str, Counter[str]] = {}
    words = set()
    number = None  # the number just before this token
    for token in _tokens(text):
        if token[0].isdigit():
            number = _number(token)
            measures.setdefault(number, Counter())[""] += 1
            continue
        if number is not None and token in _UNITS:
            measures[number][""] -= 1
            measures[number][_UNITS[token]] += 1
        elif token != _TIMES:
            words.add(token)
        number = None
    return _Description(measures, frozenset(words))


def _same_measures(before: _Description, after: _Description) -> bool:
    if before.measures.keys() != after.measures.keys():
        return False
    for number, old in before.measures.items():
        new = after.measures[number]
        if old.total() != new.total():
            return False
        old_units, new_units = (Counter({u: n for u, n in c.items() if u}) for c in (old, new))
        if not (old_units <= new_units or new_units <= old_units):
            return False
    return True


def is_clearly_different(confirmed: str, current: str) -> bool:
    before, after = _read(confirmed), _read(current)
    if not _same_measures(before, after):
        return True
    shared = len(before.words & after.words)
    return 2 * shared < max(len(before.words), len(after.words))
