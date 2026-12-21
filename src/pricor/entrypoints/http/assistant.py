"""Read-only in-app assistant endpoint: `POST /assistant/ask`."""

from typing import Any

from fastapi import APIRouter

from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.entrypoints.http.schemas import AskAssistantBody
from pricor.shared.adapters.sentry_tracing import SentryToolTracer, agent_run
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
    # The fact lookup shows up in traces as an `execute_tool` span (nothing is recorded without Sentry).
    assistant = assistant.with_tool_tracer(SentryToolTracer())

    @router.post("/assistant/ask")
    def ask_assistant(body: AskAssistantBody) -> dict[str, Any]:
        # The assistant has no conversation of its own; one about an import joins that import's.
        with agent_run("pricor-assistant", body.session_id, body.message) as run:
            reply = assistant.execute(
                AssistantRequestContext(
                    screen=body.screen,
                    language=body.language,
                    session_id=body.session_id,
                    supplier_name=body.supplier_name,
                ),
                body.message,
                tuple(AssistantTurn(turn.role, turn.text) for turn in body.history),
            )
            run.set_output(reply.reply)
        return {
            "reply": reply.reply,
            "citations": [_assistant_citation_body(item) for item in reply.citations],
        }

    return router
