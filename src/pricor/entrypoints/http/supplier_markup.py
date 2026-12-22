"""The markup of one supplier: `/suppliers/markup`."""

from typing import Any

from fastapi import APIRouter

from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.output_format import parse_percent
from pricor.entrypoints.http.schemas import SupplierMarkupBody
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup, SupplierMarkup
from pricor.shared.application.errors import InvalidOperationError


def _body(markup: SupplierMarkup) -> dict[str, Any]:
    return {
        "supplier": markup.supplier,
        "markup_percent": None if markup.supplier_percent is None else format(markup.supplier_percent, "f"),
        "store_markup_percent": None if markup.store_percent is None else format(markup.store_percent, "f"),
    }


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def markups() -> ManageSupplierMarkup:
        if dependencies.supplier_markup is None:
            raise InvalidOperationError("supplier markup storage is not configured")
        return dependencies.supplier_markup

    # The name travels as a parameter, not in the path: supplier names can contain slashes.
    @router.get("/suppliers/markup")
    def get_markup(supplier: str) -> dict[str, Any]:
        return _body(markups().get(supplier))

    @router.put("/suppliers/markup")
    def set_markup(body: SupplierMarkupBody) -> dict[str, Any]:
        return _body(markups().set(body.supplier, parse_percent(body.markup_percent, "markup_percent")))

    return router
