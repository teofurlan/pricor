"""What a new selling price would change in the store, one matched product at a time.

It compares and flags; it never decides. A change is *large* when it is strictly beyond the same
limit the price report uses for anomalies (30 % of the current price). Rises and falls count the
same: a price ten times too low hurts as much as one ten times too high.
"""

from dataclasses import dataclass
from decimal import Decimal, localcontext
from enum import StrEnum

from .price_report import DEFAULT_ANOMALY_THRESHOLD
from .store_export import StoreItem

_PRECISION = 60


class NoPrice(StrEnum):
    """Why no selling price is proposed."""

    NO_MARKUP = "no_markup"
    OTHER_CURRENCY = "other_currency"  # the cost is not in pesos and was not converted
    NO_COST = "no_cost"  # the cost would make the price zero or less


class PriceStatus(StrEnum):
    UP = "up"
    DOWN = "down"
    SAME = "same"
    NEW = "new"  # the store has no price for it yet
    NO_PRICE = "no_price"


class Promotion(StrEnum):
    """The state of a promotional price, which is never changed."""

    ACTIVE = "active"
    NOT_BELOW_PRICE = "not_below_price"  # no longer a discount against the new price
    BELOW_COST = "below_cost"


@dataclass(frozen=True)
class Quote:
    """The new selling price and the cost it can be compared with, both in the store's currency."""

    price: Decimal | None
    cost: Decimal | None  # None when it is not known in the store's currency
    reason: NoPrice | None = None  # set exactly when `price` is None


@dataclass(frozen=True)
class PriceReview:
    status: PriceStatus
    new_price: Decimal | None
    cost: Decimal | None
    change_ratio: Decimal | None  # None without a new price or with nothing to compare it to
    large_change: bool
    promotion: Promotion | None  # None when the product has no promotional price
    reason: NoPrice | None


def _promotion(item: StoreItem, quote: Quote) -> Promotion | None:
    promotional = item.promotional_price
    if promotional is None:
        return None
    if quote.cost is not None and promotional < quote.cost:
        return Promotion.BELOW_COST
    if quote.price is not None and promotional >= quote.price:
        return Promotion.NOT_BELOW_PRICE
    return Promotion.ACTIVE


def review_price(item: StoreItem, quote: Quote) -> PriceReview:
    promotion, current, new = _promotion(item, quote), item.price, quote.price
    if new is None:
        return PriceReview(PriceStatus.NO_PRICE, None, quote.cost, None, False, promotion, quote.reason)
    if current is None:
        return PriceReview(PriceStatus.NEW, new, quote.cost, None, False, promotion, None)
    with localcontext() as context:
        context.prec = _PRECISION
        change = new - current
        ratio = change / current if current else None
        large = abs(change) > DEFAULT_ANOMALY_THRESHOLD * current
    status = PriceStatus.SAME if not change else PriceStatus.UP if change > 0 else PriceStatus.DOWN
    return PriceReview(status, new, quote.cost, ratio, large, promotion, None)
