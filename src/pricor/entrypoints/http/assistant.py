"""Read-only in-app assistant endpoint: `POST /assistant/ask`."""

from typing import Any

from fastapi import APIRouter

from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.comparison.application.compare_products import RateChoice
from pricor.entrypoints.http.compared_products import matches_body
from pricor.entrypoints.http.schemas import AskAssistantBody
from pricor.assistant.ports.assistant import AssistantCitation, AssistantRequestContext, AssistantTurn


def _assistant_citation_body(citation: AssistantCitation) -> dict[str, Any]:
    return {
        "id": citation.id,
        "kind": citation.kind,
        "label": citation.label,
        "detail": citation.detail,
        "supplier_name": citation.supplier_name,
        "session_id": citation.session_id,
        "file_name": citation.file_name,
        "sheet_name": citation.sheet_name,
        "row_number": citation.row_number,
        "row_status": citation.row_status,
        "supplier_code": citation.supplier_code,
        "plan_version": citation.plan_version,
        "memory_id": citation.memory_id,
    }


def build_router(assistant: AskAssistant) -> APIRouter:
    router = APIRouter()

    @router.post("/assistant/ask")
    def ask_assistant(body: AskAssistantBody) -> dict[str, Any]:
        chosen = body.comparison_rate
        reply = assistant.execute(
            AssistantRequestContext(
                screen=body.screen,
                language=body.language,
                session_id=body.session_id,
                supplier_name=body.supplier_name,
            ),
            body.message,
            tuple(AssistantTurn(turn.role, turn.text) for turn in body.history),
            RateChoice() if chosen is None else RateChoice(chosen.rate_type, chosen.side, chosen.rate),
        )
        proposal = reply.proposal
        return {
            "reply": reply.reply,
            "citations": [_assistant_citation_body(item) for item in reply.citations],
            "proposal": None if proposal is None else {"query": proposal.query, **matches_body(proposal.rows)},
        }

    return router
