"""Store-wide output template and closed, declarative column sources.

Sources are data, never expressions. Proposals do not become active until the
user confirms every column. Field order matches the complete products file.
"""

import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, ROUND_HALF_UP, Decimal
from typing import Protocol

from pricor.domain.contract import ContractRecord
from pricor.domain.fx import TARGET_CURRENCY
from pricor.shared.ports.exporter import (
    CATEGORY_COLUMNS,
    CONTRACT_COLUMNS,
    CONVERTED_COLUMNS,
    TRACEABILITY_COLUMNS,
    UNIT_PRICE_COLUMNS,
    Exporter,
    ImportExport,
)
from pricor.shared.ports.template_style import FILE_STYLE_STANDARD, TemplateStyle

OUTPUT_FIELDS = (
    CONTRACT_COLUMNS
    + CATEGORY_COLUMNS
    + UNIT_PRICE_COLUMNS
    + CONVERTED_COLUMNS
    + TRACEABILITY_COLUMNS
)

# Opt-in sources, deliberately outside OUTPUT_FIELDS: they are never offered to a proposer,
# only a user can map a column to them, and only while a markup is set.
SELLING_PRICE_FIELD = "selling_price"
SELLING_PRICE_SOURCE = f"field:{SELLING_PRICE_FIELD}"
SELLING_PRICE_CURRENCY_SOURCE = "field:selling_price_currency"
SELLING_PRICE_SOURCES = (SELLING_PRICE_SOURCE, SELLING_PRICE_CURRENCY_SOURCE)
MAX_MARKUP_PERCENT = Decimal("1000")
MAX_VAT_PERCENT = Decimal("100")
ROUND_UP_STEPS = (1, 10, 50, 100)
_CENTS = Decimal("0.01")

OUTPUT_KINDS = ("text", "description", "code", "number", "price")
_KIND_BY_FIELD = {
    "description": "description",
    "supplier_code": "code",
    "barcode": "code",
    "unit_cost_net": "price",
    SELLING_PRICE_FIELD: "price",
    "unit_price": "price",
    "suggested_retail_price": "price",
    "unit_cost_net_converted": "price",
    "vat_rate": "number",
    "units_per_pack": "number",
    "fx_rate": "number",
    "source_row": "number",
}
_CONSTANT_NUMBER = re.compile(r"[+-]?(?:\d+(?:[.,]\d*)?|[.,]\d+)")
MIN_MATCHED = 2
MATCH_CONFIDENCE = 0.5


def default_kind(source: str) -> str:
    """The column type a source suggests; anything that is not a known field is text."""
    if source.startswith("field:"):
        return _KIND_BY_FIELD.get(source.removeprefix("field:"), "text")
    return "text"


def validate_kind(kind: str) -> str:
    if isinstance(kind, str) and kind in OUTPUT_KINDS:
        return kind
    raise ValueError(f"kind must be one of: {', '.join(OUTPUT_KINDS)}")


def parse_decimal_text(text: str) -> Decimal | None:
    """A plain decimal with `,` or `.` as separator; no thousands separators or exponents."""
    candidate = text.strip()
    if not _CONSTANT_NUMBER.fullmatch(candidate):
        return None
    return Decimal(candidate.replace(",", "."))


class OutputFormatNotFoundError(Exception):
    """There is no saved output format."""


def validate_source(source: str) -> str:
    """Validate without coercion or evaluating any part of the source."""
    if isinstance(source, str):
        if source == "empty" or source in SELLING_PRICE_SOURCES or source in {f"field:{name}" for name in OUTPUT_FIELDS}:
            return source
        if source.startswith("constant:"):
            text = source.removeprefix("constant:")
            if text.strip() and 1 <= len(text) <= 200:
                return source
    raise ValueError("source must be field:<allowed field>, empty, or constant:<1–200 characters>")


@dataclass(frozen=True)
class TemplateColumn:
    index: int
    name: str
    samples: tuple[str, ...]


@dataclass(frozen=True)
class OutputProposal:
    source: str
    proposed_by: str
    confidence: float


@dataclass(frozen=True)
class OutputColumn:
    index: int
    name: str
    samples: tuple[str, ...]
    proposal: OutputProposal
    source: str | None = None
    kind: str | None = None  # None: legacy column, the value is written exactly as before
    template_index: int | None = None  # the template column it comes from; None: hand-added


@dataclass(frozen=True)
class Pricing:
    """Store-wide selling-price setting: markup on net cost, optional VAT and an optional round-up step.

    `vat_percent` turns VAT on: it is the rate of the products whose list does not give one.
    `None` means VAT is not added, whatever the list says.
    """

    markup_percent: Decimal | None = None
    round_up_to: int | None = None
    vat_percent: Decimal | None = None
    # Which markup it is, "store" or "supplier"; None without one, or when it was not recorded.
    markup_from: str | None = None


def with_supplier_markup(pricing: Pricing, supplier_percent: Decimal | None) -> Pricing:
    """The pricing of one supplier's lists: its own markup replaces the store-wide one."""
    if supplier_percent is not None:
        return replace(pricing, markup_percent=supplier_percent, markup_from="supplier")
    return replace(pricing, markup_from=None if pricing.markup_percent is None else "store")


def validate_pricing(
    markup_percent: Decimal | None, round_up_to: int | None, vat_percent: Decimal | None = None
) -> Pricing:
    """A markup is above 0 and at most 1000 %, VAT above 0 and at most 100 %; the step is 1, 10, 50, 100 or none."""
    if markup_percent is not None:
        if not markup_percent.is_finite() or not Decimal(0) < markup_percent <= MAX_MARKUP_PERCENT:
            raise ValueError(f"markup_percent must be greater than 0 and at most {MAX_MARKUP_PERCENT}")
    if round_up_to is not None and (
        isinstance(round_up_to, bool) or not isinstance(round_up_to, int) or round_up_to not in ROUND_UP_STEPS
    ):
        raise ValueError(f"round_up_to must be one of: {', '.join(str(step) for step in ROUND_UP_STEPS)}")
    if vat_percent is not None:
        if not vat_percent.is_finite() or not Decimal(0) < vat_percent <= MAX_VAT_PERCENT:
            raise ValueError(f"vat_percent must be greater than 0 and at most {MAX_VAT_PERCENT}")
    return Pricing(markup_percent, round_up_to, vat_percent)


def cost_to_price(record: ContractRecord) -> tuple[Decimal, str]:
    """The net cost a selling price starts from and its currency.

    That is the converted cost when the list was converted, or else the supplier's own. Every
    selling price starts here, so a file and a store update cannot disagree.
    """
    if record.unit_cost_net_converted is not None:
        return record.unit_cost_net_converted, TARGET_CURRENCY  # plans convert to this one only
    return record.unit_cost_net, record.currency


def add_vat(amount: Decimal, pricing: Pricing, vat_rate: Decimal | None = None) -> Decimal:
    """The amount with VAT when it is on; the product's own rate wins over the store's."""
    if pricing.vat_percent is None:
        return amount
    return amount * (1 + (pricing.vat_percent if vat_rate is None else vat_rate) / 100)


def selling_price(cost: Decimal, pricing: Pricing, vat_rate: Decimal | None = None) -> Decimal | None:
    """Net cost plus markup, plus VAT when it is on; None without a markup.

    `vat_rate` is the product's own rate (0 for an exempt one) and wins over the store's.
    Rounding happens once, after VAT: UP to the step when set, else half-up to cents.
    """
    if pricing.markup_percent is None:
        return None
    price = add_vat(cost * (1 + pricing.markup_percent / 100), pricing, vat_rate)
    if pricing.round_up_to is not None:
        step = Decimal(pricing.round_up_to)
        price = (price / step).to_integral_value(rounding=ROUND_CEILING) * step
    return price.quantize(_CENTS, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class OutputFormat:
    name: str
    state: str
    columns: tuple[OutputColumn, ...]
    pricing: Pricing = Pricing()
    file_style: str = FILE_STYLE_STANDARD
    template_style: TemplateStyle | None = None  # captured from an XLSX template; never sent to clients

    def template_style_available(self) -> bool:
        """The template look can be used: a captured style and a confirmed column from the template."""
        return (
            self.template_style is not None
            and self.state == "confirmed"
            and any(column.template_index is not None for column in self.columns)
        )

    def uses_selling_price(self) -> bool:
        return any(column.source in SELLING_PRICE_SOURCES for column in self.columns)


@dataclass(frozen=True)
class OutputFit:
    matched: int
    total: int
    unmatched: tuple[str, ...]
    mismatch: bool


def check_fit(output_format: OutputFormat) -> OutputFit:
    """How many template columns the proposals recognise as product fields.

    A column matches when its proposal is a `field:*` source with enough confidence.
    Only a still-proposed template can mismatch: a confirmed one was already accepted.
    """
    unmatched = tuple(
        column.name for column in output_format.columns
        if not (column.proposal.source.startswith("field:") and column.proposal.confidence >= MATCH_CONFIDENCE)
    )
    total = len(output_format.columns)
    matched = total - len(unmatched)
    mismatch = output_format.state == "proposed" and matched < max(MIN_MATCHED, math.ceil(total / 2))
    return OutputFit(matched, total, unmatched, mismatch)


class OutputFormatProposer(Protocol):
    def propose(self, columns: Sequence[TemplateColumn]) -> tuple[OutputProposal, ...]: ...


class OutputFormatStore(Protocol):
    def get(self) -> OutputFormat | None: ...

    def save(self, output_format: OutputFormat) -> None: ...

    def delete(self) -> None: ...


class OutputFormatExporter(Exporter, Protocol):
    def export_formatted(self, data: ImportExport, output_format: OutputFormat) -> bytes:
        """Render products using a confirmed output format; keep rejections unchanged."""
        ...
