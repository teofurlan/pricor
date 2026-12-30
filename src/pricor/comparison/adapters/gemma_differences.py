"""Model comments on candidates, checked against the descriptions that were sent.

The reply must have exactly one entry per candidate. One that names any other, or breaks the
contract in another way, is discarded whole: nothing in it can be trusted.

The model does not write sentences. It copies the value that each description states, and the code
drops a difference that only one of them states, whose words are not in its description, or that
is the same detail written in another way.
"""

import json
from collections.abc import Sequence
from typing import Any

from pricor.comparison.ports.difference_reader import Difference, DifferenceKind
from pricor.domain.candidate_search import same_detail
from pricor.domain.description_text import UNITS, canonical_number, tokens
from pricor.shared.adapters.model_output import (
    MAX_TEXT_LENGTH,
    expect_choice,
    expect_index,
    expect_list,
    expect_object,
    fail,
)
from pricor.shared.adapters.prompt_safety import DATA_BEGIN, DATA_END, UNTRUSTED_RULES, defang
from pricor.shared.ports.chat_client import ChatClient

MAX_DESCRIPTION = 200
MAX_DIFFERENCES = 10
_KINDS = tuple(kind.value for kind in DifferenceKind)
_FIELDS = ("kind", "in_product", "in_candidate")
_VALUE = {"type": ["string", "null"]}


def _object(**properties: Any) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


SCHEMA = _object(
    candidates={
        "type": "array",
        "items": _object(
            candidate={"type": "integer"},
            differences={
                "type": "array",
                "items": _object(
                    kind={"type": "string", "enum": list(_KINDS)},
                    in_product=_VALUE,
                    in_candidate=_VALUE,
                ),
            },
        ),
    }
)

SYSTEM = (
    "A store owner compares a product of one supplier with candidates from the lists of other "
    "suppliers, to see whether they are the same product. For every candidate, list the details in "
    "which its description contradicts the description of the product. "
    "Kinds: brand; model (model, line, type or material); colour; size (weight, measure, volume, or "
    "number of pieces in a set); pack (only how many units come in the box or package). "
    "in_product and in_candidate are the two values of the same detail, each copied exactly as its "
    "own description writes it. Use null for a description that does not state that detail. "
    "Suppliers abbreviate, reorder words, leave out details and write units in their own way. "
    "None of that is a difference. "
    "Compare only what the descriptions say. Do not guess and do not calculate. "
    "Return one entry per candidate, with its number, and an empty list when nothing differs.\n"
    + UNTRUSTED_RULES
)


def _data_block(product: str, candidates: Sequence[str]) -> str:
    document = {
        "product": defang(product, MAX_DESCRIPTION),
        "candidates": [
            {"candidate": position, "description": defang(text, MAX_DESCRIPTION)}
            for position, text in enumerate(candidates)
        ],
    }
    return f"{DATA_BEGIN}\n{json.dumps(document, ensure_ascii=False, indent=1)}\n{DATA_END}"


class GemmaDifferenceReader:
    def __init__(self, client: ChatClient):
        self._client = client

    def read(self, product: str, candidates: Sequence[str]) -> tuple[tuple[Difference, ...], ...]:
        if not candidates:
            return ()
        reply = self._client.chat_json(SYSTEM, _data_block(product, candidates), SCHEMA)
        root = expect_object(reply.content, "$", ("candidates",))
        count = len(candidates)
        entries = expect_list(root["candidates"], "$.candidates", min_items=count, max_items=count)
        found: dict[int, tuple[Difference, ...]] = {}
        for at, raw in enumerate(entries):
            path = f"$.candidates[{at}]"
            entry = expect_object(raw, path, ("candidate", "differences"))
            position = expect_index(entry["candidate"], f"{path}.candidate")
            if position >= count or position in found:
                raise fail(f"{path}.candidate", "must name each received candidate once")
            found[position] = _differences(entry["differences"], path, product, candidates[position])
        return tuple(found[position] for position in range(count))


def _differences(raw: Any, path: str, product: str, candidate: str) -> tuple[Difference, ...]:
    differences = []
    for at, item in enumerate(
        expect_list(raw, f"{path}.differences", max_items=MAX_DIFFERENCES)
    ):
        here = f"{path}.differences[{at}]"
        fields = expect_object(item, here, _FIELDS)
        kind = DifferenceKind(expect_choice(fields["kind"], f"{here}.kind", _KINDS))
        ours = _value(fields["in_product"], f"{here}.in_product")
        theirs = _value(fields["in_candidate"], f"{here}.in_candidate")
        if (
            _states(product, ours)
            and _states(candidate, theirs)
            and not same_detail(ours, theirs)
        ):
            differences.append(Difference(kind, ours, theirs))
    return tuple(differences)


def _value(raw: Any, path: str) -> str:
    if raw is None:
        return ""
    if not isinstance(raw, str) or len(raw) > MAX_TEXT_LENGTH:
        raise fail(path, f"must be null or a text of at most {MAX_TEXT_LENGTH} characters")
    return raw.strip()


def _read(text: str) -> list[str]:
    return [
        canonical_number(part) if part[0].isdigit() else UNITS.get(part, part)
        for part in tokens(text)
    ]


def _states(description: str, value: str) -> bool:
    words = _read(value)
    return bool(words) and set(words) <= set(_read(description))
