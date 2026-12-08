"""Response bodies for the price-change report and the home-screen activity."""

from decimal import Decimal
from typing import Any

from pricor.price_report.application.recent_activity import Activity
from pricor.price_report.application.report_price_changes import ImportComparison
from pricor.domain.price_report import PriceChange, ProductPrice, percent_text
from pricor.shared.ports.price_history import ImportSummary


def _money(value: Decimal) -> str:
    return format(value, "f")


def _change_item(item: PriceChange) -> dict[str, Any]:
    return {
        "supplier_code": item.supplier_code,
        "description": item.description,
        "currency": item.currency,
        "previous_cost": _money(item.previous_cost),
        "current_cost": _money(item.current_cost),
        "change": _money(item.change),
        "change_pct": None if item.change_ratio is None else percent_text(item.change_ratio),
        "anomaly": item.anomaly,
    }


def _product_item(item: ProductPrice) -> dict[str, Any]:
    return {
        "supplier_code": item.supplier_code,
        "description": item.description,
        "currency": item.currency,
        "unit_cost_net": _money(item.unit_cost_net),
    }


def _import_item(summary: ImportSummary) -> dict[str, Any]:
    return {
        "import_id": summary.import_id,
        "imported_at": summary.imported_at.isoformat(),
        "record_count": summary.record_count,
    }


def report_body(comparison: ImportComparison) -> dict[str, Any]:
    """The price-change report as JSON: money as exact strings, percentages rounded for display."""
    report, totals = comparison.report, comparison.report.summary
    return {
        "import_id": comparison.current.import_id,
        "supplier_name": comparison.current.supplier_name,
        "threshold": str(report.threshold),
        "previous_import": _import_item(comparison.previous),
        "current_import": _import_item(comparison.current),
        "summary": {
            "unchanged": totals.unchanged,
            "increases": totals.increases,
            "decreases": totals.decreases,
            "from_zero": totals.from_zero,
            "new_products": totals.new_products,
            "discontinued": totals.discontinued,
            "currency_changed": totals.currency_changed,
            "ambiguous": totals.ambiguous,
            "anomalies": totals.anomalies,
            "median_change_pct": None
            if totals.median_change is None
            else percent_text(totals.median_change),
        },
        "increases": [_change_item(item) for item in report.increases],
        "decreases": [_change_item(item) for item in report.decreases],
        "from_zero": [_change_item(item) for item in report.from_zero],
        "anomalies": [_change_item(item) for item in report.anomalies],
        "new_products": [_product_item(item) for item in report.new_products],
        "discontinued": [_product_item(item) for item in report.discontinued],
        "currency_changed": [
            {
                "supplier_code": item.supplier_code,
                "description": item.description,
                "previous_currency": item.previous_currency,
                "current_currency": item.current_currency,
                "previous_cost": _money(item.previous_cost),
                "current_cost": _money(item.current_cost),
            }
            for item in report.currency_changed
        ],
        "ambiguous_codes": [
            {
                "supplier_code": item.supplier_code,
                "previous_count": item.previous_count,
                "current_count": item.current_count,
            }
            for item in report.ambiguous_codes
        ],
    }


def _activity_import_item(summary: ImportSummary) -> dict[str, Any]:
    return {
        "import_id": summary.import_id,
        "approved_at": summary.imported_at.isoformat(),
        "product_count": summary.record_count,
    }


def activity_body(activity: Activity) -> dict[str, Any]:
    """Approved imports newest first and each supplier's last list; money as exact strings."""
    imports = []
    for item in activity.imports:
        changes = item.changes
        imports.append(
            {
                "import_id": item.current.import_id,
                "supplier_name": item.current.supplier_name,
                "approved_at": item.current.imported_at.isoformat(),
                "product_count": item.current.record_count,
                "previous_import": None
                if item.previous is None
                else _activity_import_item(item.previous),
                "changes": None
                if changes is None
                else {
                    "increases": changes.increases,
                    "decreases": changes.decreases,
                    "new_products": changes.new_products,
                    "discontinued": changes.discontinued,
                    "top_increases": [
                        {
                            "supplier_code": change.supplier_code,
                            "description": change.description,
                            "previous_cost": _money(change.previous_cost),
                            "current_cost": _money(change.current_cost),
                            "change_pct": None
                            if change.change_ratio is None
                            else percent_text(change.change_ratio),
                        }
                        for change in changes.top_increases
                    ],
                },
            }
        )
    return {
        "imports": imports,
        "suppliers": [
            {"supplier_name": name, "last_approved_at": at.isoformat()}
            for name, at in activity.suppliers
        ],
    }
