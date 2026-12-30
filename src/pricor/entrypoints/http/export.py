"""Downloads of an approved import: `/imports/{id}/export`, `/imports/combined-export`, `/imports/{id}/rejected`.

`/imports/{id}/output-preview` shows the start of the products file, also before approval.
"""

from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from pricor.shared.application.errors import InvalidOperationError
from pricor.export.application.export_import import ExportImport
from pricor.entrypoints.http.presenters import _download
from pricor.entrypoints.http.schemas import CombinedExportBody


def build_router(configured: ExportImport | None) -> APIRouter:
    router = APIRouter()

    def exports() -> ExportImport:
        if configured is None:
            raise InvalidOperationError("exports are not configured")
        return configured

    @router.get("/imports/{session_id}/export")
    def export_products(session_id: str, format: str = "csv", delimiter: str = "comma") -> Response:
        return _download(exports().products(session_id, format, delimiter))

    @router.get("/imports/{session_id}/output-preview")
    def preview_products(session_id: str, limit: int = 10) -> dict[str, Any]:
        preview = exports().preview(session_id, limit)
        return {"header": preview.header, "rows": preview.rows, "total": preview.total}

    @router.post("/imports/combined-export")
    def export_combined(body: CombinedExportBody) -> Response:
        return _download(exports().combined(body.session_ids, body.format, body.kind, body.delimiter))

    @router.get("/imports/{session_id}/rejected")
    def export_rejected(session_id: str, format: str = "csv", delimiter: str = "comma") -> Response:
        return _download(exports().rejected(session_id, format, delimiter))

    return router
