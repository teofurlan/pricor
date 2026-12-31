"""One product across suppliers, and who is the cheapest: `/compared-products`.

Also what a new list changes in them: `/imports/{id}/cheapest-changes`.
"""

from decimal import Decimal
from typing import Annotated, Any

from fastapi import APIRouter, Query, Response

from pricor.comparison.application.comment_candidates import Comment, CommentCandidates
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
from pricor.comparison.application.report_cheapest_changes import (
    CheapestChanges,
    ReportCheapestChanges,
)
from pricor.comparison.application.search_products import SearchProducts
from pricor.comparison.application.suggest_candidates import (
    SeenCandidates,
    SuggestCandidates,
    Suggestions,
)
from pricor.domain.fx import TARGET_CURRENCY
from pricor.domain.product_search import ProductMatches
from pricor.domain.supplier_comparison import (
    ApprovedList,
    ComparedProduct,
    Comparison,
    ListRow,
    Presentation,
    SavedCost,
    SupplierCost,
    Unit,
)
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.presenters import fx_snapshot_body
from pricor.entrypoints.http.schemas import (
    CandidateCommentsBody,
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
        "saving_percent": comparison.saving_percent,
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


def _changes(found: CheapestChanges) -> dict[str, Any]:
    return {
        "exchange_rate": _rate(found.rate),
        "changes": [
            {
                "import_id": item.source.import_id,
                "supplier": item.source.supplier,
                "listed_at": item.source.listed_at.isoformat(),
                "previous_cheapest": list(item.change.before),
                "lost": None
                if item.change.lost is None
                else {
                    "supplier": item.change.lost.presentation.supplier,
                    "blockers": [blocker.value for blocker in item.change.lost.blockers],
                },
                "product": _compared(item.product, item.change.after),
            }
            for item in found.changes
        ],
    }


def _found_row(
    supplier: str, source: ApprovedList, row: ListRow, pieces: Decimal | None
) -> dict[str, Any]:
    saved = SavedCost(
        source.import_id, source.file_name, source.listed_at, row.row_number, row.record
    )
    proposed = None if pieces is None else {"quantity": _exact(pieces), "unit": Unit.PIECE.value}
    return {
        "supplier": supplier,
        "supplier_code": row.record.supplier_code,
        "cost": _cost(saved),
        "proposed": proposed,
    }


def _suggestions(found: Suggestions) -> dict[str, Any]:
    return {
        "version": found.version,
        "product": _found_row(found.supplier, found.source, found.row, found.pieces),
        "candidates": [
            {
                **_found_row(item.supplier, item.source, item.row, item.pieces),
                "reasons": [reason.value for reason in item.reasons],
                "differences": {
                    "product": list(item.differences.product),
                    "candidate": list(item.differences.candidate),
                },
            }
            for item in found.candidates
        ],
    }


def _comment(comment: Comment) -> dict[str, Any]:
    candidate, differences = comment
    return {
        "import_id": candidate.source.import_id,
        "row_number": candidate.row.row_number,
        "differences": [
            {"kind": item.kind.value, "product": item.product, "candidate": item.candidate}
            for item in differences
        ],
    }


def matches_body(found: ProductMatches) -> dict[str, Any]:
    return {
        "total": found.total,
        "products": [
            {
                **_found_row(item.supplier, item.source, item.row, item.pieces),
                "repeated_code": item.repeated_code,
            }
            for item in found.matches
        ],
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

    def reporter() -> ReportCheapestChanges:
        if dependencies.cheapest_changes is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.cheapest_changes

    @router.get("/imports/{session_id}/cheapest-changes")
    def changes_of_import(session_id: str) -> dict[str, Any]:
        return _changes(reporter().of_import(session_id))

    def suggester() -> SuggestCandidates:
        if dependencies.candidates is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.candidates

    def commenter() -> CommentCandidates:
        if dependencies.candidate_comments is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.candidate_comments

    def searcher() -> SearchProducts:
        if dependencies.product_search is None:
            raise InvalidOperationError("comparing products is not configured")
        return dependencies.product_search

    # Before `/{product_id}`, which would take "changes", "search" and "candidates" as ids.
    @router.get("/compared-products/changes")
    def recent_changes() -> dict[str, Any]:
        return _changes(reporter().recent())

    @router.get("/compared-products/search")
    def search(
        q: Annotated[str, Query(max_length=200)],
        supplier: str | None = None,
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> dict[str, Any]:
        return matches_body(searcher().search(q, supplier, limit))

    @router.get("/compared-products/candidates")
    def suggest(supplier: str, supplier_code: str) -> dict[str, Any]:
        return _suggestions(suggester().suggest(supplier, supplier_code))

    # A POST, although it saves nothing: each request costs a model call.
    @router.post("/compared-products/candidates/comments")
    def comment(body: CandidateCommentsBody) -> dict[str, Any]:
        found = commenter().comment(body.supplier, body.supplier_code)
        return {"comments": [_comment(item) for item in found]}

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
        seen = body.seen and SeenCandidates(
            body.seen.supplier, body.seen.supplier_code, body.seen.version
        )
        items = [_input(item) for item in body.presentations]
        return _product(manager().create(body.name, items, seen))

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
