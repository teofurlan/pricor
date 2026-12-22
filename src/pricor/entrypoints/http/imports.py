"""The import flow: `/sheets` and `/imports/...` up to approval."""

import logging
import shutil
import tempfile
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, Form, UploadFile

from pricor.importing.application.ask_about_question import AskAboutQuestion
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.memory.application.manage_memory import MAX_MEMORY_TEXT_LENGTH
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import preview_body, session_state
from pricor.entrypoints.http.schemas import (
    AnswerBody,
    AskQuestionBody,
    HeaderBody,
    RateBody,
    ResolveRowsBody,
    RolesBody,
)
from pricor.entrypoints.http.uploads import _store_upload
from pricor.importing.ports.question_helper import QuestionTurn
from pricor.shared.adapters.sentry_tracing import (
    PendingColumn,
    ProposalView,
    agent_run,
    record_person_review,
)
from pricor.shared.ports.import_session import ImportSession, SessionStatus
from pricor.shared.ports.spreadsheet import SpreadsheetReader

events_logger = logging.getLogger("pricor.events")

IMPORT_AGENT = "pricor-import"
_MAX_TRACKED_SESSIONS = 1000


def _status_line(session: ImportSession) -> str:
    waiting = sum(1 for column in session.columns if column.role is None)
    return f"{session.status.value}: {waiting} column(s) waiting for the person"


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
    # When each session first needed the person, so the `ask_person` span lasts as long as they took.
    ready_since: OrderedDict[str, float] = OrderedDict()

    def note_ready(session: ImportSession) -> None:
        if session.status is SessionStatus.ROLE_CONFIRMATION_REQUIRED:
            ready_since.setdefault(session.id, time.time())
            while len(ready_since) > _MAX_TRACKED_SESSIONS:
                ready_since.popitem(last=False)

    @router.post("/imports", status_code=201)
    def create_import(
        file: UploadFile = File(...),
        supplier_name: str = Form(...),
        sheet: str | None = Form(None),
        language: str = Form("en"),
        force_first_import: bool = Form(False),
        note: str | None = Form(None),
        continue_anyway: bool = Form(False),
    ) -> dict[str, Any]:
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
            if continue_anyway:
                events_logger.info("pricor_event event=price_list_check_overridden")
            # The id is chosen here, before the cascade runs, so every model call of this import
            # can be traced as one conversation.
            session_id = uuid.uuid4().hex
            with agent_run(
                IMPORT_AGENT, session_id, f"Import {file.filename} from {supplier_name}"
            ) as run:
                session = use_case.start(
                    path,
                    supplier_name,
                    sheet or None,
                    language,
                    force_first_import,
                    note=clean_note,
                    skip_price_list_check=continue_anyway,
                    session_id=session_id,
                )
                run.set_output(_status_line(session))
        finally:
            shutil.rmtree(directory, ignore_errors=True)
        note_ready(session)
        return session_state(session)

    @router.get("/imports/{session_id}")
    def get_import(session_id: str) -> dict[str, Any]:
        return session_state(use_case.get(session_id))

    @router.put("/imports/{session_id}/header")
    def choose_header(session_id: str, body: HeaderBody) -> dict[str, Any]:
        with agent_run(IMPORT_AGENT, session_id, f"Header row: {body.row_index}") as run:
            session = use_case.choose_header(session_id, body.row_index)
            run.set_output(_status_line(session))
        note_ready(session)
        return session_state(session)

    @router.put("/imports/{session_id}/roles")
    def set_roles(session_id: str, body: RolesBody) -> dict[str, Any]:
        # taken first: the advisor runs inside `set_roles`, and that is not the person's time
        answered_at = time.time()
        before = use_case.get(session_id)
        pending = [
            PendingColumn(
                index,
                before.decisions[index].header,
                tuple(
                    ProposalView(p.stage, str(p.role), p.score)
                    for p in before.decisions[index].proposals
                ),
                None if before.decisions[index].role is None else str(before.decisions[index].role),
            )
            for index in body.roles
            if index in before.decisions
        ]
        accepted_silently = sum(
            1
            for index, decision in before.decisions.items()
            if decision.role is not None and index not in body.roles
        )
        with agent_run(IMPORT_AGENT, session_id, "The person confirmed the column roles") as run:
            session = use_case.set_roles(session_id, body.roles)
            run.set_output(_status_line(session))
        record_person_review(
            conversation_id=session_id,
            pending=pending,
            chosen={index: str(role) for index, role in body.roles.items()},
            ready_at=ready_since.pop(session_id, None),
            accepted_silently=accepted_silently,
            answered_at=answered_at,
        )
        return session_state(session)

    @router.post("/imports/{session_id}/answers")
    def answer(session_id: str, body: AnswerBody) -> dict[str, Any]:
        with agent_run(
            IMPORT_AGENT, session_id, f"Answer {body.question_id}: {body.option}"
        ) as run:
            session = use_case.answer(session_id, body.question_id, body.option)
            run.set_output(_status_line(session))
        return session_state(session)

    @router.post("/imports/{session_id}/questions/{question_id}/ask")
    def ask_about_question(
        session_id: str, question_id: str, body: AskQuestionBody
    ) -> dict[str, str | None]:
        with agent_run("pricor-question-helper", session_id, body.message) as run:
            reply = question_help.execute(
                session_id,
                question_id,
                body.message,
                tuple(QuestionTurn(turn.role, turn.text) for turn in body.history),
            )
            run.set_output(reply.reply)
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
