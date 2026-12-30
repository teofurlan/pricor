"""Manage saved suppliers: `/suppliers/details`, `/suppliers/rename`, `/suppliers/merge`, `DELETE /suppliers`."""

from typing import Any

from fastapi import APIRouter, Response

from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.schemas import SupplierMergeBody, SupplierRenameBody
from pricor.shared.application.errors import InvalidOperationError
from pricor.suppliers.application.manage_suppliers import ManageSuppliers
from pricor.suppliers.ports.supplier_store import SupplierSummary


def _summary_body(summary: SupplierSummary) -> dict[str, Any]:
    return {
        "name": summary.name,
        "last_import_at": None
        if summary.last_import_at is None
        else summary.last_import_at.isoformat(),
        "import_count": summary.import_count,
        "plan_versions": summary.plan_versions,
        "markup_percent": None
        if summary.markup_percent is None
        else format(summary.markup_percent, "f"),
        "store_links_count": summary.store_links_count,
        "sessions_count": summary.sessions_count,
        "compared_products_count": summary.compared_products_count,
        "notes": [
            {
                "id": note.id,
                "text": note.text,
                "source": note.source,
                "created_at": note.created_at.isoformat(),
                "updated_at": note.updated_at.isoformat(),
            }
            for note in summary.notes
        ],
    }


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def manager() -> ManageSuppliers:
        if dependencies.suppliers is None:
            raise InvalidOperationError("supplier management is not configured")
        return dependencies.suppliers

    @router.get("/suppliers/details")
    def list_supplier_details() -> dict[str, Any]:
        overview = manager().list()
        return {
            "store_markup_percent": None
            if overview.store_markup_percent is None
            else format(overview.store_markup_percent, "f"),
            "suppliers": [_summary_body(item) for item in overview.suppliers],
        }

    @router.post("/suppliers/rename")
    def rename_supplier(body: SupplierRenameBody) -> dict[str, Any]:
        return _summary_body(manager().rename(body.supplier, body.new_name))

    @router.post("/suppliers/merge")
    def merge_suppliers(body: SupplierMergeBody) -> dict[str, Any]:
        merged = manager().merge(body.source, body.target)
        return {
            **_summary_body(merged.supplier),
            "compared_products_kept": merged.compared_products_kept,
        }

    # Supplier name travels as a query parameter, not a path segment: names can contain slashes.
    @router.delete("/suppliers", status_code=204)
    def delete_supplier(supplier: str) -> Response:
        manager().delete(supplier)
        return Response(status_code=204)

    return router
