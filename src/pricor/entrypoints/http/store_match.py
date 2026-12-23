"""An approved import against the shop's store products: `/imports/{id}/store-match` and `store-links`."""

import shutil
import tempfile
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, UploadFile

from pricor.domain.store_export import StoreItem
from pricor.domain.price_report import percent_text
from pricor.domain.store_match import ListRow, MatchedPair
from pricor.domain.store_review import PriceReview, PriceStatus, Promotion
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.schemas import StoreLinksBody
from pricor.entrypoints.http.uploads import _store_upload
from pricor.shared.application.errors import InvalidOperationError
from pricor.store_update.application.match_store_export import StoreComparison

STORE_EXPORT_EXTENSIONS = frozenset({".csv"})
_CENTS = Decimal("0.01")


def _money(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")


def _row(row: ListRow) -> dict[str, Any]:
    record = row.record
    return {
        "row_number": row.row_number,
        "supplier_code": record.supplier_code,
        "description": record.description,
        "barcode": record.barcode,
        "unit_cost_net": _money(record.unit_cost_net),
        "currency": record.currency,
    }


def _variant(variant: tuple[tuple[str, str], ...]) -> list[dict[str, str]]:
    return [{"property": name, "value": value} for name, value in variant]


def _item(item: StoreItem) -> dict[str, Any]:
    return {
        "row_number": item.row_number,
        "url_id": item.url_id,
        "name": item.name,
        "variant": _variant(item.variant),
        "sku": item.sku,
        "barcode": item.barcode,
        "price": _money(item.price),
        "promotional_price": _money(item.promotional_price),
        "cost": _money(item.cost),
    }


def _pair(pair: MatchedPair, review: PriceReview) -> dict[str, Any]:
    ratio = review.change_ratio
    return {
        "row": _row(pair.row),
        "item": _item(pair.item),
        "matched_by": [field.value for field in pair.matched_by],
        "barcode_differs": pair.barcode_differs,
        "status": review.status.value,
        "new_price": _money(review.new_price),
        "cost": None if review.cost is None else _money(review.cost.quantize(_CENTS)),
        "change_pct": None if ratio is None else percent_text(ratio),
        "large_change": review.large_change,
        "promotion": review.promotion.value if review.promotion else None,
        "no_price_reason": review.reason.value if review.reason else None,
    }


def _pricing(comparison: StoreComparison) -> dict[str, Any]:
    pricing = comparison.pricing

    def percent(value: Decimal | None) -> str | None:
        return None if value is None else format(value, "f")

    return {
        "markup_percent": percent(pricing.markup_percent),
        "markup_from": pricing.markup_from,
        "round_up_to": pricing.round_up_to,
        "vat_percent": percent(pricing.vat_percent),
        "frozen": comparison.frozen,
    }


def store_match_body(comparison: StoreComparison) -> dict[str, Any]:
    match, reviews = comparison.match, comparison.reviews
    statuses = Counter(review.status for review in reviews)
    promotions = Counter(review.promotion for review in reviews if review.promotion)
    return {
        "import_id": comparison.import_id,
        "supplier_name": comparison.supplier_name,
        "summary": {
            "matched": len(match.pairs),
            "unmatched_rows": len(match.unmatched_rows),
            "unmatched_items": len(match.unmatched_items),
            **{status.value: statuses[status] for status in PriceStatus},
            "large_changes": sum(review.large_change for review in reviews),
            "promotions": promotions.total(),
            "promotions_below_cost": promotions[Promotion.BELOW_COST],
        },
        "pricing": _pricing(comparison),
        "matched": [
            _pair(pair, review) for pair, review in zip(match.pairs, reviews, strict=True)
        ],
        "unmatched_rows": [
            {
                "row": _row(entry.row),
                "reason": entry.reason.value,
                "candidates": [_item(item) for item in entry.candidates],
            }
            for entry in match.unmatched_rows
        ],
        "unmatched_items": [
            {"item": _item(entry.item), "reason": entry.reason.value} for entry in match.unmatched_items
        ],
        "missing_links": [
            {"supplier_code": link.supplier_code, "url_id": link.url_id, "variant": _variant(link.variant)}
            for link in match.missing_links
        ],
    }


def build_router(dependencies: ApiDependencies) -> APIRouter:
    router = APIRouter()

    @router.post("/imports/{session_id}/store-match")
    def match_store(session_id: str, file: UploadFile = File(...)) -> dict[str, Any]:
        if dependencies.store_match is None:
            raise InvalidOperationError("matching with a store is not available")
        parent = None if dependencies.upload_dir is None else str(dependencies.upload_dir)
        directory = Path(tempfile.mkdtemp(prefix="pricor-store-", dir=parent))
        try:
            path = _store_upload(
                file, directory, dependencies.max_upload_bytes, STORE_EXPORT_EXTENSIONS
            )
            return store_match_body(dependencies.store_match.match(session_id, path))
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    @router.put("/imports/{session_id}/store-links")
    def link_products(session_id: str, body: StoreLinksBody) -> dict[str, Any]:
        if dependencies.store_links is None:
            raise InvalidOperationError("linking products of a store is not available")
        items = [
            (item.url_id, tuple((entry.property, entry.value) for entry in item.variant)) for item in body.items
        ]
        dependencies.store_links.set(session_id, body.supplier_code, items)
        return body.model_dump()

    return router
