"""Saved suppliers and semantic memory: `/suppliers` and `/memories`."""

from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from pricor.memory.application.manage_memory import ManageMemory
from pricor.shared.application.errors import MemoryUnavailableError
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import memory_body
from pricor.entrypoints.http.schemas import AcceptedSuggestionMemoryBody, EditMemoryBody, MemoryNoteBody
from pricor.importing.ports.plan_repository import PlanRepository


def build_router(dependencies: ApiDependencies, plans: PlanRepository | None) -> APIRouter:
    router = APIRouter()

    @router.get("/suppliers")
    def list_suppliers() -> dict[str, list[str]]:
        if plans is None:
            return {"suppliers": []}
        return {"suppliers": list(plans.list_suppliers())}

    def memories() -> ManageMemory:
        if dependencies.memory is None:
            raise MemoryUnavailableError("semantic memory is not configured")
        return dependencies.memory

    @router.get("/memories")
    def list_memories() -> list[dict[str, Any]]:
        return [memory_body(item) for item in memories().list()]

    @router.post("/memories", status_code=201)
    def create_memory(
        body: MemoryNoteBody | AcceptedSuggestionMemoryBody,
    ) -> dict[str, Any]:
        manager = memories()
        if isinstance(body, MemoryNoteBody):
            created = manager.create_note(body.text, body.supplier_name)
        else:
            created = manager.create_accepted_suggestion(body.session_id, body.question_id)
        return memory_body(created)

    @router.patch("/memories/{memory_id}")
    def edit_memory(memory_id: str, body: EditMemoryBody) -> dict[str, Any]:
        return memory_body(memories().edit(memory_id, body.text))

    @router.delete("/memories/{memory_id}", status_code=204)
    def delete_memory(memory_id: str) -> Response:
        memories().delete(memory_id)
        return Response(status_code=204)

    return router
