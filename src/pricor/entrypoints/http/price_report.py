"""The price-change report of an approved import: `/imports/{id}/report` and its export."""

from typing import Any

from fastapi import APIRouter
from fastapi.responses import Response

from pricor.shared.application.errors import InvalidOperationError
from pricor.price_report.application.report_price_changes import ReportPriceChanges, parse_threshold
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import _download
from pricor.entrypoints.http.report_presenters import report_body


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def reporter() -> ReportPriceChanges:
        if dependencies.reports is None:
            raise InvalidOperationError("the price history is not available")
        return dependencies.reports

    @router.get("/imports/{session_id}/report")
    def price_report(session_id: str, threshold: str | None = None) -> dict[str, Any]:
        return report_body(reporter().compare(session_id, parse_threshold(threshold)))

    @router.get("/imports/{session_id}/report/export")
    def export_report(
        session_id: str, threshold: str | None = None, format: str = "csv", delimiter: str = "comma"
    ) -> Response:
        return _download(
            reporter().export(session_id, parse_threshold(threshold), format, delimiter)
        )

    return router
