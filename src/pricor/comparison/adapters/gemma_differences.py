"""Model comments on candidates, checked against the candidates that were sent.

The reply must have exactly one entry per candidate. One that names any other, or breaks the
contract in another way, is discarded whole: nothing in it can be trusted.
"""

import json
from collections.abc import Sequence
from typing import Any

from pricor.comparison.ports.difference_reader import DifferenceComment, DifferenceKind
from pricor.shared.adapters.model_output import (
    expect_choice,
    expect_index,
    expect_list,
    expect_object,
    fail,
)
from pricor.shared.adapters.prompt_safety import (
    DATA_BEGIN,
    DATA_END,
    LANGUAGES,
    UNTRUSTED_RULES,
    defang,
)
from pricor.shared.ports.chat_client import ChatClient

MAX_DESCRIPTION = 200
MAX_SENTENCE = 160
_KINDS = tuple(kind.value for kind in DifferenceKind)
_FIELDS = ("candidate", "sentence", "kinds")

SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "candidates": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "candidate": {"type": "integer"},
                    "sentence": {"type": "string"},
                    "kinds": {"type": "array", "items": {"type": "string", "enum": list(_KINDS)}},
                },
                "required": list(_FIELDS),
                "additionalProperties": False,
            },
        }
    },
    "required": ["candidates"],
    "additionalProperties": False,
}


def system_prompt(language: str) -> str:
    return (
        "A store owner compares a product of one supplier with candidates from the lists of other "
        "suppliers, to see whether they are the same product. For every candidate, point out what "
        "its description states that makes it different from the product. "
        "Kinds of difference: brand (another brand); model (another model, line, type, material or "
        "colour); size (another weight, measure, volume, or number of pieces in a set); pack (only "
        "how many units come in the box or package). "
        "Suppliers abbreviate, reorder words, leave out details and write units in their own way. "
        "None of that is a difference. A detail that only one of the two descriptions states is "
        "not a difference either, unless it shows that they are two products. "
        "Compare only what the descriptions say. Do not guess, do not calculate, do not mention "
        "prices and do not say that two products are the same. "
        "Return one entry per candidate, with its number. With differences: their kinds, and one "
        f"short sentence of at most {MAX_SENTENCE} characters that names both sides. Without "
        "differences: no kinds and an empty sentence. "
        f"Write the sentences in {LANGUAGES[language]}.\n" + UNTRUSTED_RULES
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

    def read(
        self, product: str, candidates: Sequence[str], language: str
    ) -> tuple[DifferenceComment, ...]:
        if language not in LANGUAGES:
            raise ValueError(f"unsupported language {language!r}; use one of {sorted(LANGUAGES)}")
        if not candidates:
            return ()
        reply = self._client.chat_json(
            system_prompt(language), _data_block(product, candidates), SCHEMA
        )
        root = expect_object(reply.content, "$", ("candidates",))
        count = len(candidates)
        entries = expect_list(root["candidates"], "$.candidates", min_items=count, max_items=count)
        comments: dict[int, DifferenceComment | None] = {}
        for at, raw in enumerate(entries):
            path = f"$.candidates[{at}]"
            entry = expect_object(raw, path, _FIELDS)
            position = expect_index(entry["candidate"], f"{path}.candidate")
            if position >= count or position in comments:
                raise fail(f"{path}.candidate", "must name each received candidate once")
            comments[position] = _comment(entry, position, path)
        return tuple(comment for _, comment in sorted(comments.items()) if comment)


def _comment(entry: dict[str, Any], position: int, path: str) -> DifferenceComment | None:
    kinds = [
        expect_choice(kind, f"{path}.kinds", _KINDS)
        for kind in expect_list(entry["kinds"], f"{path}.kinds", max_items=len(_KINDS))
    ]
    if len(set(kinds)) != len(kinds):
        raise fail(f"{path}.kinds", "must not repeat a kind")
    sentence = entry["sentence"]
    if not isinstance(sentence, str) or len(sentence) > MAX_SENTENCE:
        raise fail(f"{path}.sentence", f"must be a text of at most {MAX_SENTENCE} characters")
    if not kinds:
        return None  # whatever the sentence says, no difference was named
    if not sentence.strip():
        raise fail(f"{path}.sentence", "must explain the difference")
    return DifferenceComment(position, tuple(map(DifferenceKind, kinds)), sentence.strip())
