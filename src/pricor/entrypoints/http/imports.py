"""The import flow: `/sheets` and `/imports/...` up to approval."""

import asyncio
import inspect
import json
import logging
import shutil
import tempfile
import threading
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, Request, UploadFile
from fastapi.responses import JSONResponse, Response, StreamingResponse

from pricor.importing.application.ask_about_question import AskAboutQuestion
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.memory.application.manage_memory import MAX_MEMORY_TEXT_LENGTH
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.errors import error_response_parts
from pricor.entrypoints.http.presenters import preview_body, session_state, unfinished_body
from pricor.entrypoints.http.schemas import (
    AnswerBody,
    AskQuestionBody,
    HeaderBody,
    RateBody,
    ResolveRowsBody,
    RolesBody,
)
from pricor.entrypoints.http.uploads import _display_name, _store_upload
from pricor.importing.ports.question_helper import QuestionTurn
from pricor.shared.ports.spreadsheet import SpreadsheetReader

events_logger = logging.getLogger("pricor.events")


def build_sheets_router(dependencies: ApiDependencies, reader: SpreadsheetReader | None) -> APIRouter:
    router = APIRouter()

    @router.post("/sheets")
    def list_sheets(file: UploadFile = File(...)) -> dict[str, list[str]]:
        if reader is None:
            raise InvalidOperationError("spreadsheet reader is not configured")
        parent = None if dependencies.upload_dir is None else str(dependencies.upload_dir)
        directory = Path(tempfile.mkdtemp(prefix="pricor-sheets-", dir=parent))
        try:
            path = _store_upload(file, directory, dependencies.max_upload_bytes)
            names = reader.sheet_names(path)
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        return {"sheets": names}
    return router


def build_router(dependencies: ApiDependencies, question_help: AskAboutQuestion) -> APIRouter:
    router = APIRouter()
    use_case = dependencies.use_case

    @router.post("/imports", status_code=201)
    def create_import(
        request: Request,
        file: UploadFile = File(...),
        supplier_name: str = Form(...),
        sheet: str | None = Form(None),
        language: str = Form("en"),
        force_first_import: bool = Form(False),
        note: str | None = Form(None),
        continue_anyway: bool = Form(False),
    ) -> Response:
        if language not in ("en", "es"):
            raise InvalidInputError("language must be 'en' or 'es'")
        clean_note = (note or "").strip() or None
        if clean_note is not None and len(clean_note) > MAX_MEMORY_TEXT_LENGTH:
            raise InvalidInputError(
                f"note must be at most {MAX_MEMORY_TEXT_LENGTH:,} characters"
            )
        parent = None if dependencies.upload_dir is None else str(dependencies.upload_dir)
        directory = Path(tempfile.mkdtemp(prefix="pricor-upload-", dir=parent))
        try:
            path = _store_upload(file, directory, dependencies.max_upload_bytes)
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        if continue_anyway:
            events_logger.info("pricor_event event=price_list_check_overridden")
        display_name = _display_name(file.filename)
        wants_stream = "application/x-ndjson" in (request.headers.get("accept") or "").lower()
        if not wants_stream:
            try:
                session = use_case.start(
                    path,
                    supplier_name,
                    sheet or None,
                    language,
                    force_first_import,
                    note=clean_note,
                    skip_price_list_check=continue_anyway,
                    file_name=display_name,
                )
            finally:
                shutil.rmtree(directory, ignore_errors=True)
            return JSONResponse(session_state(session), status_code=201)

        supports_progress = "on_progress" in inspect.signature(use_case.start).parameters

        async def stream_events() -> AsyncIterator[bytes]:
            loop = asyncio.get_running_loop()
            queue: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue()

            def put(item: dict[str, Any] | None) -> None:
                try:
                    loop.call_soon_threadsafe(queue.put_nowait, item)
                except RuntimeError:
                    pass

            def emit(stage: str) -> None:
                put({"type": "stage", "stage": stage})

            def worker() -> None:
                try:
                    kwargs: dict[str, Any] = {
                        "note": clean_note,
                        "skip_price_list_check": continue_anyway,
                        "file_name": display_name,
                    }
                    if supports_progress:
                        kwargs["on_progress"] = emit
                    session = use_case.start(
                        path,
                        supplier_name,
                        sheet or None,
                        language,
                        force_first_import,
                        **kwargs,
                    )
                    put({"type": "result", "session": session_state(session)})
                except Exception as exc:
                    status, payload = error_response_parts(exc)
                    put({"type": "error", "status": status, **payload})
                finally:
                    shutil.rmtree(directory, ignore_errors=True)
                    put(None)

            thread = threading.Thread(target=worker, name="import-stream", daemon=True)
            thread.start()
            while True:
                item = await queue.get()
                if item is None:
                    break
                yield (json.dumps(item, ensure_ascii=False) + "\n").encode("utf-8")

        return StreamingResponse(
            stream_events(),
            status_code=200,
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @router.get("/imports")
    def list_unfinished(limit: int = 20) -> dict[str, Any]:
        return {"imports": [unfinished_body(item) for item in use_case.list_unfinished(limit)]}

    @router.delete("/imports/{session_id}", status_code=204)
    def discard_import(session_id: str) -> None:
        use_case.discard(session_id)

    @router.get("/imports/{session_id}")
    def get_import(session_id: str) -> dict[str, Any]:
        return session_state(use_case.get(session_id))

    @router.put("/imports/{session_id}/header")
    def choose_header(session_id: str, body: HeaderBody) -> dict[str, Any]:
        return session_state(use_case.choose_header(session_id, body.row_index))

    @router.put("/imports/{session_id}/roles")
    def set_roles(session_id: str, body: RolesBody) -> dict[str, Any]:
        return session_state(use_case.set_roles(session_id, body.roles))

    @router.post("/imports/{session_id}/answers")
    def answer(session_id: str, body: AnswerBody) -> dict[str, Any]:
        return session_state(
            use_case.answer(session_id, body.question_id, body.option, confirmed=body.confirmed)
        )

    @router.post("/imports/{session_id}/questions/{question_id}/ask")
    def ask_about_question(
        session_id: str, question_id: str, body: AskQuestionBody
    ) -> dict[str, str | None]:
        reply = question_help.execute(
            session_id,
            question_id,
            body.message,
            tuple(QuestionTurn(turn.role, turn.text) for turn in body.history),
        )
        return {"reply": reply.reply, "suggested_option": reply.suggested_option}

    @router.put("/imports/{session_id}/fx")
    def set_manual_rate(session_id: str, body: RateBody) -> dict[str, Any]:
        return session_state(use_case.set_manual_rate(session_id, body.rate))

    @router.post("/imports/{session_id}/fx/refresh")
    def refresh_rate(session_id: str) -> dict[str, Any]:
        return session_state(use_case.refresh_fx(session_id))

    @router.get("/imports/{session_id}/preview")
    def preview(
        session_id: str,
        offset: int = 0,
        limit: int = 50,
        q: str = "",
        status: str = "all",
        row_number: int | None = None,
    ) -> dict[str, Any]:
        return preview_body(
            use_case.preview(
                session_id, offset, limit, query=q, status=status, row_number=row_number
            )
        )

    @router.get("/imports/{session_id}/rows/{row_number}/context")
    def row_context(session_id: str, row_number: int, radius: int = 2) -> dict[str, Any]:
        return use_case.row_context(session_id, row_number, radius=radius)

    @router.post("/imports/{session_id}/resolve-rows")
    def resolve_rows(session_id: str, body: ResolveRowsBody) -> dict[str, Any]:
        return use_case.resolve_rows(
            session_id,
            body.action,
            row_number=body.row_number,
            reason=body.reason,
            column_index=body.column_index,
            value=body.value,
        )

    @router.get("/imports/{session_id}/sample")
    def sample(session_id: str, limit: int = 5) -> dict[str, Any]:
        return use_case.sample(session_id, limit)

    @router.post("/imports/{session_id}/approve")
    def approve(session_id: str) -> dict[str, Any]:
        return session_state(use_case.approve(session_id))

    return router
