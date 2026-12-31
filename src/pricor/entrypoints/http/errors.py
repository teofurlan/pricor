"""The shared error envelope and the exception handlers that produce it."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from pricor.shared.application.errors import (
    AcceptedSuggestionConflictError,
    ApplicationError,
    EmbedderUnavailableError,
    InvalidInputError,
    InvalidOperationError,
    MemoryUnavailableError,
    NoAcceptedRowsError,
    NoPreviousImportError,
    QuestionNotFoundError,
)
from pricor.comparison.application.suggest_candidates import CandidatesChangedError
from pricor.comparison.ports.compared_products import (
    ComparedProductNotFoundError,
    PresentationNotFoundError,
)
from pricor.memory.application.manage_memory import InvalidMemoryTextError
from pricor.importing.ports.import_session_repository import SessionNotFoundError
from pricor.memory.ports.memory import MemoryNotFoundError
from pricor.shared.ports.model_errors import ModelError
from pricor.shared.ports.output_format import OutputFormatNotFoundError
from pricor.shared.ports.spreadsheet import (
    FileTooLargeError,
    NotAPriceListError,
    SpreadsheetError,
    TooManyRowsError,
    UnsupportedFormatError,
)
from pricor.store_update.application.prepare_store_update import StoreReviewChangedError
from pricor.store_update.ports.store_export_reader import NotAStoreExportError
from pricor.suppliers.ports.supplier_store import (
    SupplierAlreadyExistsError,
    SupplierNotFoundError,
)

events_logger = logging.getLogger("pricor.events")


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse({"error": {"code": code, "message": message}}, status_code=status)


def _spreadsheet_status(error: SpreadsheetError) -> tuple[int, str]:
    if isinstance(error, NotAPriceListError):
        return 422, "not_a_price_list"
    if isinstance(error, NotAStoreExportError):
        return 422, "not_a_store_export"
    if isinstance(error, UnsupportedFormatError):
        return 415, "unsupported_format"
    if isinstance(error, FileTooLargeError):
        return 413, "file_too_large"
    if isinstance(error, TooManyRowsError):
        return 422, "too_many_rows"
    return 422, "unreadable_file"


def error_response_parts(error: Exception) -> tuple[int, dict[str, Any]]:
    """Map an application or adapter exception to `(http_status, normalized_error_body)`."""
    if isinstance(error, SessionNotFoundError):
        return 404, {"error": {"code": "session_not_found", "message": str(error)}}
    if isinstance(error, OutputFormatNotFoundError):
        return 404, {"error": {"code": "output_format_not_found", "message": str(error)}}
    if isinstance(error, MemoryNotFoundError):
        return 404, {"error": {"code": "memory_not_found", "message": str(error)}}
    if isinstance(error, SupplierNotFoundError):
        return 404, {"error": {"code": "supplier_not_found", "message": str(error)}}
    if isinstance(error, SupplierAlreadyExistsError):
        return 409, {"error": {"code": "supplier_already_exists", "message": str(error)}}
    if isinstance(error, ComparedProductNotFoundError):
        return 404, {"error": {"code": "compared_product_not_found", "message": str(error)}}
    if isinstance(error, PresentationNotFoundError):
        return 404, {"error": {"code": "presentation_not_found", "message": str(error)}}
    if isinstance(error, QuestionNotFoundError):
        return 404, {"error": {"code": "question_not_found", "message": str(error)}}
    if isinstance(error, AcceptedSuggestionConflictError):
        return 409, {"error": {"code": "accepted_suggestion_conflict", "message": str(error)}}
    if isinstance(error, InvalidMemoryTextError):
        return 422, {"error": {"code": "invalid_memory_text", "message": str(error)}}
    if isinstance(error, MemoryUnavailableError):
        return 503, {"error": {"code": "memory_unavailable", "message": str(error)}}
    if isinstance(error, EmbedderUnavailableError):
        return 503, {"error": {"code": "embedder_unavailable", "message": str(error)}}
    if isinstance(error, ModelError):
        return 503, {"error": {"code": "model_unavailable", "message": str(error)}}
    if isinstance(error, NoPreviousImportError):
        return 409, {"error": {"code": "no_previous_import", "message": str(error)}}
    if isinstance(error, NoAcceptedRowsError):
        return 409, {"error": {"code": "no_accepted_rows", "message": str(error)}}
    if isinstance(error, CandidatesChangedError):
        return 409, {"error": {"code": "candidates_changed", "message": str(error)}}
    if isinstance(error, StoreReviewChangedError):
        return 409, {"error": {"code": "store_review_changed", "message": str(error)}}
    if isinstance(error, InvalidOperationError):
        return 409, {"error": {"code": "invalid_operation", "message": str(error)}}
    if isinstance(error, InvalidInputError):
        return 422, {"error": {"code": "invalid_input", "message": str(error)}}
    if isinstance(error, ApplicationError):
        return 422, {"error": {"code": "application_error", "message": str(error)}}
    if isinstance(error, SpreadsheetError):
        status, code = _spreadsheet_status(error)
        if not isinstance(error, NotAPriceListError):
            return status, {"error": {"code": code, "message": str(error)}}
        events_logger.info(
            "pricor_event event=not_a_price_list verdict=%s reasons=%s",
            error.verdict,
            ",".join(error.reasons) or "-",
        )
        return status, {
            "error": {
                "code": code,
                "message": str(error),
                "details": {"verdict": error.verdict, "reasons": list(error.reasons)},
            }
        }
    return 500, {"error": {"code": "internal_error", "message": "unexpected server error"}}


def _install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(SessionNotFoundError)
    async def not_found(_: Request, error: SessionNotFoundError) -> JSONResponse:
        return _error(404, "session_not_found", str(error))

    @app.exception_handler(OutputFormatNotFoundError)
    async def output_format_not_found(_: Request, error: OutputFormatNotFoundError) -> JSONResponse:
        return _error(404, "output_format_not_found", str(error))

    @app.exception_handler(MemoryNotFoundError)
    async def memory_not_found(_: Request, error: MemoryNotFoundError) -> JSONResponse:
        return _error(404, "memory_not_found", str(error))

    @app.exception_handler(SupplierNotFoundError)
    async def supplier_not_found(_: Request, error: SupplierNotFoundError) -> JSONResponse:
        return _error(404, "supplier_not_found", str(error))

    @app.exception_handler(SupplierAlreadyExistsError)
    async def supplier_already_exists(
        _: Request, error: SupplierAlreadyExistsError
    ) -> JSONResponse:
        return _error(409, "supplier_already_exists", str(error))

    @app.exception_handler(ComparedProductNotFoundError)
    async def compared_product_not_found(
        _: Request, error: ComparedProductNotFoundError
    ) -> JSONResponse:
        return _error(404, "compared_product_not_found", str(error))

    @app.exception_handler(PresentationNotFoundError)
    async def presentation_not_found(_: Request, error: PresentationNotFoundError) -> JSONResponse:
        return _error(404, "presentation_not_found", str(error))

    @app.exception_handler(QuestionNotFoundError)
    async def question_not_found(_: Request, error: QuestionNotFoundError) -> JSONResponse:
        return _error(404, "question_not_found", str(error))

    @app.exception_handler(AcceptedSuggestionConflictError)
    async def suggestion_conflict(
        _: Request, error: AcceptedSuggestionConflictError
    ) -> JSONResponse:
        return _error(409, "accepted_suggestion_conflict", str(error))

    @app.exception_handler(InvalidMemoryTextError)
    async def invalid_memory_text(_: Request, error: InvalidMemoryTextError) -> JSONResponse:
        return _error(422, "invalid_memory_text", str(error))

    @app.exception_handler(MemoryUnavailableError)
    async def memory_unavailable(_: Request, error: MemoryUnavailableError) -> JSONResponse:
        return _error(503, "memory_unavailable", str(error))

    @app.exception_handler(EmbedderUnavailableError)
    async def embedder_unavailable(_: Request, error: EmbedderUnavailableError) -> JSONResponse:
        return _error(503, "embedder_unavailable", str(error))

    @app.exception_handler(ModelError)
    async def model_unavailable(_: Request, error: ModelError) -> JSONResponse:
        return _error(503, "model_unavailable", str(error))

    @app.exception_handler(NoPreviousImportError)
    async def no_previous_import(_: Request, error: NoPreviousImportError) -> JSONResponse:
        return _error(409, "no_previous_import", str(error))

    @app.exception_handler(NoAcceptedRowsError)
    async def no_accepted_rows(_: Request, error: NoAcceptedRowsError) -> JSONResponse:
        return _error(409, "no_accepted_rows", str(error))

    @app.exception_handler(CandidatesChangedError)
    async def candidates_changed(_: Request, error: CandidatesChangedError) -> JSONResponse:
        return _error(409, "candidates_changed", str(error))

    @app.exception_handler(StoreReviewChangedError)
    async def store_review_changed(_: Request, error: StoreReviewChangedError) -> JSONResponse:
        return _error(409, "store_review_changed", str(error))

    @app.exception_handler(InvalidOperationError)
    async def conflict(_: Request, error: InvalidOperationError) -> JSONResponse:
        return _error(409, "invalid_operation", str(error))

    @app.exception_handler(InvalidInputError)
    async def invalid(_: Request, error: InvalidInputError) -> JSONResponse:
        return _error(422, "invalid_input", str(error))

    @app.exception_handler(ApplicationError)
    async def application(_: Request, error: ApplicationError) -> JSONResponse:
        return _error(422, "application_error", str(error))

    @app.exception_handler(SpreadsheetError)
    async def spreadsheet(_: Request, error: SpreadsheetError) -> JSONResponse:
        status, code = _spreadsheet_status(error)
        if not isinstance(error, NotAPriceListError):
            return _error(status, code, str(error))
        events_logger.info(
            "pricor_event event=not_a_price_list verdict=%s reasons=%s",
            error.verdict,
            ",".join(error.reasons) or "-",
        )
        body = {
            "error": {
                "code": code,
                "message": str(error),
                "details": {"verdict": error.verdict, "reasons": list(error.reasons)},
            }
        }
        return JSONResponse(body, status_code=status)

    @app.exception_handler(RequestValidationError)
    async def validation(_: Request, error: RequestValidationError) -> JSONResponse:
        problems = "; ".join(
            f"{'.'.join(str(part) for part in item['loc'][1:]) or item['loc'][0]}: {item['msg']}"
            for item in error.errors()
        )
        return _error(422, "invalid_request", problems)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, __: Exception) -> JSONResponse:
        return _error(500, "internal_error", "unexpected server error")
