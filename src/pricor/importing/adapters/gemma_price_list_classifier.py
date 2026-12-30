"""Model-backed second opinion for uploads the deterministic price-list check is unsure about.

Only a small, defanged sample of rows or plain text is ever sent to the model. The model
returns one closed verdict (`price_list`, `not_price_list`, or `unsure`); callers only let
the import continue on `price_list` and keep the deterministic rejection on every other
outcome or failure.
"""

import json
from collections.abc import Sequence
from typing import Any

from pricor.domain.cells import display, is_blank
from pricor.domain.price_list_check import Verdict
from pricor.shared.adapters.model_output import expect_choice, expect_object
from pricor.shared.adapters.prompt_safety import (
    DATA_BEGIN,
    DATA_END,
    MAX_VALUE_LENGTH,
    UNTRUSTED_RULES,
    defang,
)
from pricor.shared.ports.chat_client import ChatClient

MAX_SAMPLE_ROWS = 20
MAX_SAMPLE_COLUMNS = 12
MAX_CELL_LENGTH = MAX_VALUE_LENGTH
MAX_SAMPLE_LINES = 40
MAX_LINE_LENGTH = 120

_ALLOWED_VERDICTS = tuple(verdict.value for verdict in Verdict)

PRICE_LIST_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "verdict": {
            "type": "string",
            "enum": list(_ALLOWED_VERDICTS),
        },
    },
    "required": ["verdict"],
    "additionalProperties": False,
}

PRICE_LIST_SYSTEM = (
    "You decide whether a short sample of an uploaded file is a supplier price list.\n"
    "A supplier price list lists products or items with their prices or costs, even when "
    "headers are missing, product codes are absent, or PDF lines wrap across lines.\n"
    "Documents that are NOT price lists include resumes, articles, contracts, letters, "
    "invoices or receipts for a single purchase, attendance logs, and generic contact tables.\n"
    "Allowed verdicts (closed set; use no others):\n"
    "- price_list: the sample clearly looks like a supplier price list.\n"
    "- not_price_list: the sample is clearly not a supplier price list.\n"
    "- unsure: the sample is too sparse or ambiguous to tell.\n"
    + UNTRUSTED_RULES
)


def _sample_rows(rows: Sequence[Sequence[Any]]) -> list[list[str]]:
    sampled: list[list[str]] = []
    for row in rows:
        if len(sampled) >= MAX_SAMPLE_ROWS:
            break
        if not any(not is_blank(cell) for cell in row):
            continue
        cells = [
            "" if is_blank(cell) else defang(display(cell), MAX_CELL_LENGTH)
            for cell in row[:MAX_SAMPLE_COLUMNS]
        ]
        while cells and not cells[-1]:
            cells.pop()
        sampled.append(cells)
    return sampled


def _sample_lines(lines: Sequence[str]) -> list[str]:
    sampled: list[str] = []
    for line in lines:
        if len(sampled) >= MAX_SAMPLE_LINES:
            break
        cleaned = " ".join(line.split())
        if not cleaned:
            continue
        sampled.append(defang(cleaned, MAX_LINE_LENGTH))
    return sampled


def _render_block(document: dict[str, Any]) -> str:
    body = json.dumps(document, ensure_ascii=False, indent=1)
    return f"{DATA_BEGIN}\n{body}\n{DATA_END}"


class GemmaPriceListClassifier:
    """Classifies bounded samples of `unsure` uploads using a structured `ChatClient`."""

    def __init__(self, client: ChatClient):
        self._client = client

    def classify_rows(self, rows: Sequence[Sequence[Any]]) -> Verdict:
        document = {"kind": "spreadsheet_rows", "rows": _sample_rows(rows)}
        return self._ask(
            "Decide whether this spreadsheet sample is a supplier price list.\n"
            + _render_block(document)
        )

    def classify_text(self, lines: Sequence[str]) -> Verdict:
        document = {"kind": "pdf_text", "lines": _sample_lines(lines)}
        return self._ask(
            "Decide whether this PDF text sample is a supplier price list.\n"
            + _render_block(document)
        )

    def _ask(self, user_prompt: str) -> Verdict:
        response = self._client.chat_json(PRICE_LIST_SYSTEM, user_prompt, PRICE_LIST_SCHEMA)
        root = expect_object(response.content, "$", ("verdict",))
        verdict = expect_choice(root["verdict"], "$.verdict", _ALLOWED_VERDICTS)
        return Verdict(verdict)
