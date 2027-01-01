"""Response bodies for sessions, questions, previews, output formats and memories, and the file download."""

from dataclasses import asdict
from typing import Any

from fastapi.responses import Response

from pricor.domain.fx import FxSnapshot
from pricor.export.application.export_import import ExportedFile
from pricor.importing.ports.import_session_repository import UnfinishedImport
from pricor.importing.application.questions import Question, answered_question, option_groups
from pricor.shared.ports.import_session import ImportSession, PlanChange, PreviewPage, PreviewRow
from pricor.memory.ports.memory import Memory
from pricor.shared.ports.output_format import OUTPUT_FIELDS, SELLING_PRICE_SOURCE, OutputFormat, check_fit
from pricor.shared.ports.standard_columns import StandardColumns
from pricor.shared.ports.plan_advisor import ParameterId
from pricor.shared.ports.question_model import Option


def _option(option: Option, groups: dict[str, str] | None) -> dict[str, Any]:
    body: dict[str, Any] = {"token": option.token, "label": option.label.as_dict()}
    if groups is not None:
        body["group"] = groups[option.token]
    return body


def _question(question: Question) -> dict[str, Any]:
    suggestion = question.suggestion
    conflict = question.note_conflict
    groups = option_groups(question)
    return {
        "id": question.id.value,
        "text": question.text.as_dict(),
        "options": [_option(option, groups) for option in question.options],
        "allows_custom": question.allows_custom,
        "reason": question.reason,
        "model_phrasing": question.model_phrasing,
        "suggestion": None
        if suggestion is None
        else {
            "suggested_by": suggestion.suggested_by,
            "option": suggestion.option,
            "confidence": suggestion.confidence,
            "calibrated": suggestion.calibrated,
            "memory_ids": suggestion.memory_ids,
            "cites_note": suggestion.cites_note,
            "evidence": [
                {"column_index": item.column_index, "sample": item.sample}
                for item in suggestion.evidence
            ],
        },
        "note_conflict": None
        if conflict is None
        else {
            "note_option": conflict.note_option,
            "file_option": conflict.file_option,
            "file_evidence": [
                {"column_index": item.column_index, "sample": item.sample}
                for item in conflict.file_evidence
            ],
        },
    }


def _change(change: PlanChange) -> dict[str, Any]:
    return {
        "kind": change.kind,
        "header": change.header,
        "old_index": change.old_index,
        "new_index": change.new_index,
        "old_type": change.old_type,
        "new_type": change.new_type,
        "used_by_plan": change.used_by_plan,
        "role": change.role,
        "old_value": change.old_value,
        "new_value": change.new_value,
    }


def output_format_body(output_format: OutputFormat) -> dict[str, Any]:
    fit = check_fit(output_format)
    markup = output_format.pricing.markup_percent
    vat = output_format.pricing.vat_percent
    return {
        **{
            key: value for key, value in asdict(output_format).items()
            if key not in ("pricing", "template_style", "columns")  # the raw captured style never leaves the server
        },
        "columns": [
            {key: value for key, value in column.items() if key != "template_index"}
            for column in asdict(output_format)["columns"]
        ],
        "template_style_available": output_format.template_style_available(),
        "template_has_style": output_format.template_style is not None,
        "pricing": {
            "markup_percent": None if markup is None else format(markup, "f"),
            "round_up_to": output_format.pricing.round_up_to,
            "vat_percent": None if vat is None else format(vat, "f"),
        },
        "selling_price_source": SELLING_PRICE_SOURCE,
        "fields": list(OUTPUT_FIELDS),
        "fit": {
            "matched": fit.matched, "total": fit.total,
            "unmatched": list(fit.unmatched), "mismatch": fit.mismatch,
        },
    }


def standard_columns_body(columns: StandardColumns) -> dict[str, Any]:
    return {
        "customized": columns != StandardColumns(),
        "hidden": list(columns.hidden),
        "names": dict(columns.names),
    }


def memory_body(memory: Memory) -> dict[str, Any]:
    return {
        "id": memory.id,
        "text": memory.text,
        "supplier_name": memory.supplier_name,
        "source": memory.source,
        "created_at": memory.created_at.isoformat(),
        "updated_at": memory.updated_at.isoformat(),
    }


def fx_snapshot_body(snapshot: FxSnapshot | None) -> dict[str, Any] | None:
    if snapshot is None:
        return None
    return {
        "rate": str(snapshot.rate),
        "rate_type": snapshot.rate_type,
        "side": snapshot.side,
        "source": snapshot.source,
        "quoted_at": snapshot.quoted_at.isoformat(),
        "date": snapshot.date,
        "stale": snapshot.stale,
    }


def _fx_state(session: ImportSession) -> dict[str, Any] | None:
    step = session.conversion
    if step is None:
        return None
    return {
        "from": step.from_currency,
        "to": step.to_currency,
        "rate_type": step.rate_type,
        "side": step.side,
        "error": session.fx_error,
        "snapshot": fx_snapshot_body(session.fx_snapshot),
    }


def _currency_mismatch(session: ImportSession) -> dict[str, Any] | None:
    mismatch = session.currency_mismatch
    if mismatch is None:
        return None
    return {
        "chosen": mismatch.chosen,
        "rows": mismatch.rows,
        "total_rows": mismatch.total_rows,
        "found": list(mismatch.found),
        "confirmed": ParameterId.CURRENCY in session.answers,
    }


def session_state(session: ImportSession) -> dict[str, Any]:
    profile = session.profile
    samples = {column.index: list(column.samples) for column in profile.columns}
    quantity_discounts = {column.index for column in profile.columns if column.quantity_discount}
    empty_rows = {column.index: column.empty_rows for column in profile.columns}
    data_rows = {column.index: column.data_rows for column in profile.columns}
    return {
        "id": session.id,
        "status": session.status.value,
        "supplier_name": session.supplier_name,
        "note": session.note,
        "file_name": session.file_name,
        "sheet_name": session.sheet_name,
        "header": {
            "row_index": profile.header_row,
            "confidence": profile.header_confidence,
            "ambiguous": profile.header_ambiguous,
            "candidates": [
                {"row_index": item.row_index, "file_row": item.file_row, "cells": list(item.cells)}
                for item in session.header_candidates
            ],
        },
        "columns": [
            {
                "index": column.index,
                "header": column.header,
                "role": None if column.role is None else column.role.value,
                "decided_by": column.decided_by,
                "score": column.score,
                "rationale": column.rationale,
                "samples": samples.get(column.index, []),
                "quantity_discount": column.index in quantity_discounts,
                "empty_rows": empty_rows.get(column.index, 0),
                "data_rows": data_rows.get(column.index, 0),
                "proposals": [
                    {
                        "stage": item.stage,
                        "role": item.role.value,
                        "score": item.score,
                        "rationale": item.rationale,
                    }
                    for item in column.proposals
                ],
            }
            for column in session.columns
        ],
        "role_issues": list(session.role_issues),
        "questions": [_question(question) for question in session.questions],
        "answers": {parameter.value: token for parameter, token in session.answers.items()},
        "answered_questions": [
            _question(question)
            for parameter, token in session.answers.items()
            if (question := answered_question(parameter, token)) is not None
        ],
        "reused_answers": [
            parameter.value for parameter in session.answers if parameter in session.reused_answers
        ],
        "currency_mismatch": _currency_mismatch(session),
        "notices": [
            {"code": item.code, "message": item.message, "stage": item.stage}
            for item in session.notices
        ],
        "approved": session.approved,
        "mode": session.mode,
        "based_on_plan_version": session.based_on_plan_version,
        "based_on_approved_at": session.based_on_approved_at,
        "changes": [_change(item) for item in session.changes],
        "fx": _fx_state(session),
    }


def unfinished_body(item: UnfinishedImport) -> dict[str, Any]:
    return {**asdict(item), "status": item.status.value}


def _trace(item: PreviewRow) -> list[dict[str, Any]]:
    """The value after each step; the conversion also carries what it was computed from.

    The engine converts the unrounded cost, which is the step just before
    "rounding", so showing it next to the rate explains a converted figure that
    does not match the rounded cost.
    """
    steps = [{"step": step.step, "value": step.value} for step in item.trace]
    names = [step.step for step in item.trace]
    if "rounding" in names and item.record is not None and item.record.get("fx_rate"):
        position = names.index("rounding")
        if position > 0 and steps[-1]["step"] == "convert_currency":
            steps[-1]["source"] = steps[position - 1]["value"]
            steps[-1]["rate"] = item.record["fx_rate"]
    return steps


def preview_body(page: PreviewPage) -> dict[str, Any]:
    return {
        "offset": page.offset,
        "limit": page.limit,
        "total_items": page.total_items,
        "totals": page.totals,
        "items": [
            {
                "row_number": item.row_number,
                "status": item.status,
                "original": list(item.original),
                "trace": _trace(item),
                "record": item.record,
                "reasons": list(item.reasons),
            }
            for item in page.items
        ],
    }



def _download(file: ExportedFile) -> Response:
    # Filenames are ASCII slugs built by the use case: safe inside a quoted header value.
    return Response(
        file.content,
        media_type=file.media_type,
        headers={"Content-Disposition": f'attachment; filename="{file.filename}"'},
    )
