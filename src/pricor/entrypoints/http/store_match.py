"""An approved import against the shop's store products: `/imports/{id}/store-match`."""

import shutil
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, UploadFile

from pricor.domain.store_export import StoreItem
from pricor.domain.store_match import ListRow
from pricor.entrypoints.http.dependencies import ApiDependencies
from pricor.entrypoints.http.uploads import _store_upload
from pricor.shared.application.errors import InvalidOperationError
from pricor.store_update.application.match_store_export import StoreComparison

STORE_EXPORT_EXTENSIONS = frozenset({".csv"})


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


def _item(item: StoreItem) -> dict[str, Any]:
    return {
        "row_number": item.row_number,
        "url_id": item.url_id,
        "name": item.name,
        "variant": [{"property": name, "value": value} for name, value in item.variant],
        "sku": item.sku,
        "barcode": item.barcode,
        "price": _money(item.price),
        "promotional_price": _money(item.promotional_price),
        "cost": _money(item.cost),
    }


def store_match_body(comparison: StoreComparison) -> dict[str, Any]:
    match = comparison.match
    return {
        "import_id": comparison.import_id,
        "supplier_name": comparison.supplier_name,
        "summary": {
            "matched": len(match.pairs),
            "unmatched_rows": len(match.unmatched_rows),
            "unmatched_items": len(match.unmatched_items),
        },
        "matched": [
            {
                "row": _row(pair.row),
                "item": _item(pair.item),
                "matched_by": [field.value for field in pair.matched_by],
                "barcode_differs": pair.barcode_differs,
            }
            for pair in match.pairs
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

    return router
