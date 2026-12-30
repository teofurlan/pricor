"""One product across suppliers, and who is the cheapest: `/compared-products`."""

from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Response

from pricor.comparison.application.compare_products import (
    FOREIGN_CURRENCY,
    CompareProducts,
    RateChoice,
    TableRate,
)
from pricor.comparison.application.manage_compared_products import (
    ManageComparedProducts,
    PresentationInput,
)
from pricor.domain.fx import TARGET_CURRENCY
from pricor.domain.supplier_comparison import (
    ComparedProduct,
    Comparison,
    Presentation,
    SavedCost,
    SupplierCost,
)
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import fx_snapshot_body
from pricor.entrypoints.http.schemas import (
    ComparedProductBody,
    ComparedProductNameBody,
    PresentationBody,
)
from pricor.shared.application.errors import InvalidOperationError


def _exact(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _presentation(item: Presentation) -> dict[str, Any]:
    return {
        "supplier": item.supplier,
        "supplier_code": item.supplier_code,
        "description": item.description,
        "quantity": _exact(item.quantity),
        "unit": item.unit.value,
        "equivalent": item.equivalent,
    }


def _product(product: ComparedProduct) -> dict[str, Any]:
    return {
        "id": product.id,
        "name": product.name,
        "presentations": [_presentation(item) for item in product.presentations],
    }


def _cost(cost: SavedCost) -> dict[str, Any]:
    return {
        "import_id": cost.import_id,
        "file_name": cost.file_name,
        "row_number": cost.row_number,
        "listed_at": cost.listed_at.isoformat(),
        "description": cost.record.description,
        "unit_cost_net": _exact(cost.record.unit_cost_net),
        "currency": cost.record.currency,
    }


def _supplier(line: SupplierCost) -> dict[str, Any]:
    return {
        "presentation": _presentation(line.presentation),
        "cost": None if line.cost is None else _cost(line.cost),
        "repeated_rows": list(line.repeated_rows),
        "unit_cost": _exact(line.unit_cost),
        "currency": line.currency,
        "comparable_cost": _exact(line.comparable_cost),
        "old_list": line.old_list,
        "blockers": [blocker.value for blocker in line.blockers],
    }


def _compared(product: ComparedProduct, comparison: Comparison) -> dict[str, Any]:
    return {
        "id": product.id,
        "name": product.name,
        "currency": comparison.currency,
        "unit": None if comparison.unit is None else comparison.unit.value,
        "cheapest": list(comparison.cheapest),
        "tie": comparison.tie,
        "suppliers": [_supplier(line) for line in comparison.suppliers],
    }


def _rate(rate: TableRate | None) -> dict[str, Any] | None:
    if rate is None:
        return None
    return {
        "from": FOREIGN_CURRENCY,
        "to": TARGET_CURRENCY,
        "rate_type": rate.rate_type,
        "side": rate.side,
        "error": rate.error,
        "snapshot": fx_snapshot_body(rate.snapshot),
    }


def _input(body: PresentationBody) -> PresentationInput:
    return PresentationInput(
        body.supplier,
        body.supplier_code,
        body.description,
        str(body.quantity),
        body.unit,
        body.equivalent,
    )


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    def manager() -> ManageComparedProducts:
        if dependencies.compared_products is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.compared_products

    def comparison() -> CompareProducts:
        if dependencies.comparison is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.comparison

    @router.get("/compared-products")
    def compare_all(
        rate_type: str | None = None, side: str | None = None, rate: str | None = None
    ) -> dict[str, Any]:
        table = comparison().all(RateChoice(rate_type, side, rate))
        return {
            "exchange_rate": _rate(table.rate),
            "products": [_compared(product, result) for product, result in table.products],
        }

    @router.get("/compared-products/{product_id}")
    def compare_one(
        product_id: str,
        rate_type: str | None = None,
        side: str | None = None,
        rate: str | None = None,
    ) -> dict[str, Any]:
        table = comparison().one(product_id, RateChoice(rate_type, side, rate))
        ((product, result),) = table.products
        return {"exchange_rate": _rate(table.rate), "product": _compared(product, result)}

    @router.post("/compared-products", status_code=201)
    def create(body: ComparedProductBody) -> dict[str, Any]:
        return _product(manager().create(body.name, [_input(item) for item in body.presentations]))

    @router.patch("/compared-products/{product_id}")
    def rename(product_id: str, body: ComparedProductNameBody) -> dict[str, Any]:
        return _product(manager().rename(product_id, body.name))

    @router.delete("/compared-products/{product_id}", status_code=204)
    def delete(product_id: str) -> Response:
        manager().delete(product_id)
        return Response(status_code=204)

    @router.put("/compared-products/{product_id}/presentation")
    def set_presentation(product_id: str, body: PresentationBody) -> dict[str, Any]:
        return _product(manager().set_presentation(product_id, _input(body)))

    # The supplier travels as a query parameter, not a path segment: names can contain slashes.
    @router.delete("/compared-products/{product_id}/presentation")
    def remove_supplier(product_id: str, supplier: str) -> dict[str, Any]:
        return _product(manager().remove_supplier(product_id, supplier))

    return router
