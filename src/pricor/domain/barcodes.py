"""When a code is a barcode that means the same product everywhere (a GTIN).

The check digit alone is not enough: the numbers that GS1 reserves for restricted circulation have
the format of a barcode, but each company gives them to its own products. See
https://www.gs1.org/standards/id-keys/company-prefix and the GS1 General Specifications.
"""

import re

_LENGTHS = frozenset({8, 12, 13, 14})
_GTIN = 14  # shorter ones are the same number with zeros in front


def _has_valid_check_digit(digits: str) -> bool:
    weighted = sum(int(digit) * (3 if i % 2 else 1) for i, digit in enumerate(reversed(digits)))
    return weighted % 10 == 0


def _is_restricted(gtin: str) -> bool:
    if gtin.startswith("0" * 6):  # 8 digits: 000-099 and 200-299
        return gtin[6] in "02"
    return gtin[1] == "2" or gtin[1:3] in ("02", "04")  # 200-299, 020-029 and 040-049


def trade_barcode(text: str | None) -> str | None:
    """The 14 digits of a barcode shared by all suppliers, or `None` for anything else."""
    digits = re.sub(r"[\s-]", "", text or "")
    if not re.fullmatch(r"[0-9]+", digits) or len(digits) not in _LENGTHS:
        return None
    gtin = digits.zfill(_GTIN)
    return gtin if _has_valid_check_digit(gtin) and not _is_restricted(gtin) else None
