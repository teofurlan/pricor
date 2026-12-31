"""Gemma output mapping proposals, validated against the closed source vocabulary."""

import json
from collections.abc import Sequence

from pricor.shared.adapters.model_output import (
    expect_index, expect_list, expect_object, expect_unit_interval, fail,
)
from pricor.shared.ports.chat_client import ChatClient
from pricor.shared.ports.output_format import (
    OUTPUT_FIELDS,
    SELLING_PRICE_SOURCES,
    OutputProposal,
    TemplateColumn,
    validate_source,
)
from pricor.shared.adapters.prompt_safety import (
    DATA_BEGIN,
    DATA_END,
    MAX_SAMPLES,
    UNTRUSTED_RULES,
    defang,
)

OUTPUT_FORMAT_SYSTEM = (
    "Propose a source for every column of a store's output template, in column order. "
    "Allowed field sources (closed set): "
    + ", ".join(f"field:{name}" for name in OUTPUT_FIELDS)
    + ". Alternatively propose empty, or constant:<text> (1–200 characters) for a fixed "
    "value the user must enter or confirm. Do not infer an unknown field or generate code. "
    "A field may feed multiple columns. Give each column its index, source and confidence "
    "between 0 and 1 (an uncalibrated estimate). These are proposals only: the user must "
    "confirm every source before it is applied. "
    + UNTRUSTED_RULES
)


def render_output_format_data_block(columns: Sequence[TemplateColumn]) -> str:
    document = {"columns": [
        {"index": column.index, "name": defang(column.name),
         "samples": [defang(sample) for sample in column.samples[:MAX_SAMPLES]]}
        for column in columns
    ]}
    return f"{DATA_BEGIN}\n{json.dumps(document, ensure_ascii=False, indent=1)}\n{DATA_END}"


OUTPUT_FORMAT_SCHEMA = {
    "type": "object",
    "properties": {"columns": {
        "type": "array",
        "items": {
            "type": "object",
            "properties": {
                "index": {"type": "integer"},
                "source": {"type": "string"},
                "confidence": {"type": "number"},
            },
            "required": ["index", "source", "confidence"],
            "additionalProperties": False,
        },
    }},
    "required": ["columns"],
    "additionalProperties": False,
}


class GemmaOutputFormat:
    def __init__(self, client: ChatClient):
        self._client = client

    def propose(self, columns: Sequence[TemplateColumn]) -> tuple[OutputProposal, ...]:
        reply = self._client.chat_json(
            OUTPUT_FORMAT_SYSTEM, render_output_format_data_block(columns), OUTPUT_FORMAT_SCHEMA
        )
        root = expect_object(reply.content, "$", ["columns"])
        items = expect_list(root["columns"], "$.columns", min_items=len(columns), max_items=len(columns))
        indexes = {column.index for column in columns}
        proposals = {}
        for position, raw in enumerate(items):
            path = f"$.columns[{position}]"
            item = expect_object(raw, path, ["index", "source", "confidence"])
            index = expect_index(item["index"], f"{path}.index")
            if index not in indexes or index in proposals:
                raise fail(f"{path}.index", "must name a requested column exactly once")
            try:
                source = validate_source(item["source"])
            except ValueError as error:
                raise fail(f"{path}.source", str(error)) from error
            confidence = expect_unit_interval(item["confidence"], f"{path}.confidence")
            if source in SELLING_PRICE_SOURCES:  # opt-in only: a model never proposes it
                source, confidence = "empty", 0.0
            proposals[index] = OutputProposal(source, "gemma", confidence)
        return tuple(proposals[column.index] for column in columns)
