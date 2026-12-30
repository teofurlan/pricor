"""How the free text of a description is split into words, numbers and units."""

import re
import unicodedata
from collections.abc import Sequence

UNITS = {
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
TIMES = "x"  # `20x30`: separates measures, it is not a word


_BREAK = "\x00"  # between texts: it is not a space nor part of a token


def tokens_of(texts: Sequence[str], *, split_mixed: bool = False) -> list[list[str]]:
    """The tokens of each text. Cleaning them all at once is several times faster.

    With `split_mixed`, `2.1/2` (common in lists of bolts) is read as `2 1/2`.
    """
    joined = _BREAK.join(text.replace(_BREAK, " ") for text in texts)
    if split_mixed:
        joined = re.sub(r"(?<=[0-9])[.,](?=[0-9]+/[0-9])", " ", joined)
    spaced = re.sub(r"(?<=[0-9])(?=[¼½¾⅓⅔⅛⅜⅝⅞])", " ", joined)  # `1½` is `1 1/2`, not `11/2`
    decomposed = unicodedata.normalize("NFKD", spaced.casefold())
    plain = decomposed.replace("⁄", "/").replace("×", TIMES)
    for mark in filter(unicodedata.combining, set(plain)):
        plain = plain.replace(mark, "")
    plain = re.sub(r"(?<=[0-9])\s*/\s*(?=[0-9])", "/", plain)
    return [_TOKEN.findall(text) for text in plain.split(_BREAK)]


def tokens(text: str) -> list[str]:
    return tokens_of([text])[0]


def canonical_number(token: str) -> str:
    whole, dot, decimals = token.replace(",", ".").partition(".")
    if dot and "/" not in decimals and len(decimals) != 3:
        decimals = decimals.rstrip("0")
    return f"{whole}.{decimals}" if decimals else whole
