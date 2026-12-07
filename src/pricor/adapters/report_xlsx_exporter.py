"""XLSX export of the price-change report (openpyxl).

The workbook opens on a summary sheet (median change and anomalies first), followed by one
sheet per non-empty section, each with only the columns that section uses. Same cell rules
as the product export (see `xlsx_exporter`): codes and descriptions are text cells, never
formulas, so leading zeros survive and a supplier's `=...` cannot run; costs and changes are
numeric cells showing their own decimals. Percentages are the display-rounded values (two
decimals, half away from zero), as numbers. Costs are in each side's own currency and are
never converted.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from openpyxl import Workbook

from pricor.export.adapters.xlsx_exporter import workbook_bytes, write_table
from pricor.domain.price_report import (
    AmbiguousCode,
    CurrencyChange,
    PriceChange,
    PriceReport,
    ProductPrice,
    percent_text,
)


@dataclass(frozen=True)
class _Words:
    summary: str
    metric: str
    value: str
    median: str
    anomalies: str
    threshold: str
    increases: str
    decreases: str
    from_zero: str
    new: str
    new_products: str
    discontinued: str
    currency_changed: str
    ambiguous: str
    unchanged: str
    code: str
    description: str
    currency: str
    previous_currency: str
    current_currency: str
    previous_cost: str
    current_cost: str
    change: str
    change_percent: str
    anomaly: str
    times_previous: str
    times_current: str
    yes: str
    no: str


_ENGLISH = _Words(
    summary="Summary",
    metric="Metric",
    value="Value",
    median="Median change %",
    anomalies="Anomalies",
    threshold="Anomaly threshold %",
    increases="Increases",
    decreases="Decreases",
    from_zero="From zero",
    new="New",
    new_products="New products",
    discontinued="Discontinued",
    currency_changed="Currency changed",
    ambiguous="Ambiguous codes",
    unchanged="Unchanged",
    code="Code",
    description="Description",
    currency="Currency",
    previous_currency="Previous currency",
    current_currency="Current currency",
    previous_cost="Previous cost",
    current_cost="Current cost",
    change="Change",
    change_percent="Change %",
    anomaly="Anomaly",
    times_previous="Times in the previous list",
    times_current="Times in the current list",
    yes="yes",
    no="no",
)

_SPANISH = _Words(
    summary="Resumen",
    metric="Indicador",
    value="Valor",
    median="Variación mediana %",
    anomalies="Anomalías",
    threshold="Umbral de anomalía %",
    increases="Aumentos",
    decreases="Bajas",
    from_zero="Desde cero",
    new="Nuevos",
    new_products="Productos nuevos",
    discontinued="Discontinuados",
    currency_changed="Cambio de moneda",
    ambiguous="Códigos ambiguos",
    unchanged="Sin cambios",
    code="Código",
    description="Descripción",
    currency="Moneda",
    previous_currency="Moneda anterior",
    current_currency="Moneda actual",
    previous_cost="Costo anterior",
    current_cost="Costo actual",
    change="Diferencia",
    change_percent="Variación %",
    anomaly="Anomalía",
    times_previous="Veces en la lista anterior",
    times_current="Veces en la lista actual",
    yes="sí",
    no="no",
)


def _percent(ratio: Decimal | None) -> Decimal | None:
    return None if ratio is None else Decimal(percent_text(ratio))


def _summary(report: PriceReport, w: _Words) -> list[list[object]]:
    s = report.summary
    return [
        [w.median, _percent(s.median_change)],
        [w.anomalies, s.anomalies],
        [w.threshold, _percent(report.threshold)],
        [w.increases, s.increases],
        [w.decreases, s.decreases],
        [w.from_zero, s.from_zero],
        [w.new_products, s.new_products],
        [w.discontinued, s.discontinued],
        [w.currency_changed, s.currency_changed],
        [w.ambiguous, s.ambiguous],
        [w.unchanged, s.unchanged],
    ]


def _changes(items: Sequence[PriceChange], w: _Words) -> tuple[list[str], list[list[object]]]:
    header = [w.code, w.description, w.currency, w.previous_cost, w.current_cost, w.change,
              w.change_percent, w.anomaly]
    rows: list[list[object]] = [
        [item.supplier_code, item.description, item.currency, item.previous_cost,
         item.current_cost, item.change, _percent(item.change_ratio),
         w.yes if item.anomaly else w.no]
        for item in items
    ]
    return header, rows


def _products(
    items: Sequence[ProductPrice], cost_header: str, w: _Words
) -> tuple[list[str], list[list[object]]]:
    header = [w.code, w.description, w.currency, cost_header]
    rows: list[list[object]] = [
        [item.supplier_code, item.description, item.currency, item.unit_cost_net]
        for item in items
    ]
    return header, rows


def _currency_changes(
    items: Sequence[CurrencyChange], w: _Words
) -> tuple[list[str], list[list[object]]]:
    header = [w.code, w.description, w.previous_currency, w.current_currency, w.previous_cost,
              w.current_cost]
    rows: list[list[object]] = [
        [item.supplier_code, item.description, item.previous_currency, item.current_currency,
         item.previous_cost, item.current_cost]
        for item in items
    ]
    return header, rows


def _ambiguous(items: Sequence[AmbiguousCode], w: _Words) -> tuple[list[str], list[list[object]]]:
    header = [w.code, w.times_previous, w.times_current]
    rows: list[list[object]] = [
        [item.supplier_code, item.previous_count, item.current_count] for item in items
    ]
    return header, rows


def _sections(report: PriceReport, w: _Words) -> list[tuple[str, list[str], list[list[object]]]]:
    """Every section in report order, as (sheet title, header, rows)."""
    return [
        (w.increases, *_changes(report.increases, w)),
        (w.decreases, *_changes(report.decreases, w)),
        (w.from_zero, *_changes(report.from_zero, w)),
        (w.new, *_products(report.new_products, w.current_cost, w)),
        (w.discontinued, *_products(report.discontinued, w.previous_cost, w)),
        (w.currency_changed, *_currency_changes(report.currency_changed, w)),
        (w.ambiguous, *_ambiguous(report.ambiguous_codes, w)),
    ]


class ReportXlsxExporter:
    format = "xlsx"
    media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    extension = ".xlsx"

    def export(self, report: PriceReport, language: str = "en") -> bytes:
        words = _SPANISH if language == "es" else _ENGLISH
        book = Workbook()
        summary = book.active
        summary.title = words.summary
        write_table(summary, [words.metric, words.value], _summary(report, words))
        for title, header, rows in _sections(report, words):
            if rows:
                write_table(book.create_sheet(title), header, rows)
        return workbook_bytes(book)
