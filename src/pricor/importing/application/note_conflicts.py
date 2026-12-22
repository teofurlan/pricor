"""Deterministic detection of file-vs-note contradictions.

A local LLM can miss a contradiction between what the user typed in the import note
and what a column header or detected value map explicitly states. These checks catch
clear file signals deterministically so neither side is silently applied.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence

from pricor.domain.plan_builder import ColumnSource, RoleAssignment
from pricor.domain.roles import ColumnRole
from pricor.shared.ports.plan_advisor import CURRENCIES, Evidence, ParameterId, parse_value

_VAT_EXCLUDED = re.compile(
    r"(?:\bs\s*/\s*iva\b|\bsin\s+iva\b|\bmas\s+iva\b|\+\s*iva\b|\bex\s+vat\b|\bexcl\.?\s*vat\b)"
)
_VAT_INCLUDED = re.compile(
    r"(?:\bc\s*/\s*iva\b|\bcon\s+iva\b|\biva\s+inc(?:l(?:uido|uye)?\.?)?(?=$|\W)|\bincl\.?\s*vat\b|\bvat\s+incl(?:\.?(?=$|\W)))"
)
_PER_PACK = re.compile(
    r"(?:\b(?:x|por)\s*(?:bulto|caja|pack|paquete)\b|\bprecio\s+(?:bulto|caja|pack)\b|\bper\s+pack\b)"
)
_PER_UNIT = re.compile(
    r"(?:\b(?:x|por)\s*(?:unidad|unid\.?)\b|\bprecio\s+unitario\b|\bper\s+unit\b)"
)
_USD_HEADER = re.compile(r"(?:\busd\b|u\$s|us\$|\bdolar(?:es)?\b)")
_ARS_HEADER = re.compile(r"(?:\bars\b|\bpesos\b)")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    ascii_like = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    return " ".join(ascii_like.lower().split())


def _first_column(assignments: Sequence[RoleAssignment], role: ColumnRole):
    for item in assignments:
        if item.role is role:
            return item.column
    return None


def _exclusive_match(
    header: str, positive: re.Pattern[str], negative: re.Pattern[str], pos_token: str, neg_token: str
) -> str | None:
    folded = _fold(header)
    if not folded:
        return None
    is_pos = bool(positive.search(folded))
    is_neg = bool(negative.search(folded))
    if is_pos and not is_neg:
        return pos_token
    if is_neg and not is_pos:
        return neg_token
    return None


def detect_file_signal(
    parameter: ParameterId, assignments: Sequence[RoleAssignment]
) -> tuple[str, tuple[Evidence, ...]] | None:
    """Return `(file_token, evidence)` when the sheet explicitly states `parameter`."""
    if not assignments:
        return None
    if parameter is ParameterId.DISCOUNTS:
        discount_col = _first_column(assignments, ColumnRole.DISCOUNT)
        if discount_col is not None:
            return ("column", (Evidence(discount_col.index, discount_col.raw_header),))
        return None

    cost_col = _first_column(assignments, ColumnRole.COST_PRICE)
    if cost_col is None or not cost_col.raw_header.strip():
        return None

    token: str | None = None
    if parameter is ParameterId.PRICE_INCLUDES_VAT:
        token = _exclusive_match(cost_col.raw_header, _VAT_INCLUDED, _VAT_EXCLUDED, "yes", "no")
    elif parameter is ParameterId.PRICE_IS_PER_PACK:
        token = _exclusive_match(cost_col.raw_header, _PER_PACK, _PER_UNIT, "yes", "no")
    elif parameter is ParameterId.CURRENCY:
        token = _exclusive_match(cost_col.raw_header, _USD_HEADER, _ARS_HEADER, "USD", "ARS")

    if token is None:
        return None
    return (token, (Evidence(cost_col.index, cost_col.raw_header),))


def detected_map_agrees(detected_token: str, note_token: str) -> bool:
    """True when a note's currency choice agrees with the deterministically detected map."""
    if note_token == detected_token:
        return True
    if note_token not in CURRENCIES:
        return False
    try:
        parsed = parse_value(ParameterId.CURRENCY, detected_token)
    except ValueError:
        return False
    if isinstance(parsed, ColumnSource) and parsed.value_map:
        return set(parsed.value_map.values()) == {note_token}
    return False
