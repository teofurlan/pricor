from decimal import Decimal as D

import pytest

from pricor.domain.store_export import StoreItem
from pricor.domain.store_review import NoPrice, PriceStatus, Promotion, Quote, review_price


def item(price="100.00", promotional=None):
    return StoreItem(
        2, "p", "P", (), "A1", "", None if price is None else D(price),
        None if promotional is None else D(promotional), None, (),
    )  # fmt: skip


def quote(price="120.00", cost="60.00"):
    return Quote(D(price), D(cost))


@pytest.mark.parametrize(
    ("current", "new", "status", "ratio", "large"),
    [
        ("100.00", "120.00", PriceStatus.UP, D("0.2"), False),
        ("100.00", "130.00", PriceStatus.UP, D("0.3"), False),  # exactly the limit is not large
        ("100.00", "130.01", PriceStatus.UP, D("0.3001"), True),
        ("100.00", "80.00", PriceStatus.DOWN, D("-0.2"), False),
        ("100.00", "15.00", PriceStatus.DOWN, D("-0.85"), True),
        ("100", "100.00", PriceStatus.SAME, D(0), False),
        ("0.00", "100.00", PriceStatus.UP, None, True),  # there is no percentage from zero
        (None, "100.00", PriceStatus.NEW, None, False),
    ],
)
def test_the_new_price_is_compared_with_the_one_in_the_store(current, new, status, ratio, large):
    review = review_price(item(current), quote(new))

    assert (review.status, review.new_price) == (status, D(new))
    assert (review.change_ratio, review.large_change) == (ratio, large)


@pytest.mark.parametrize("reason", list(NoPrice))
def test_without_a_new_price_nothing_is_compared_and_the_reason_is_kept(reason):
    review = review_price(item(), Quote(None, None, reason))

    assert (review.status, review.reason, review.new_price) == (PriceStatus.NO_PRICE, reason, None)
    assert (review.change_ratio, review.large_change) == (None, False)


@pytest.mark.parametrize(
    ("promotional", "expected"),
    [
        (None, None),
        ("59.99", Promotion.BELOW_COST),
        ("60.00", Promotion.ACTIVE),
        ("119.99", Promotion.ACTIVE),
        ("120.00", Promotion.NOT_BELOW_PRICE),  # it would no longer be a discount
        ("150.00", Promotion.NOT_BELOW_PRICE),
    ],
)
def test_a_promotional_price_is_always_reported(promotional, expected):
    assert review_price(item(promotional=promotional), quote()).promotion == expected


def test_a_promotion_below_the_cost_is_seen_without_a_new_price():
    without_markup = Quote(None, D("60"), NoPrice.NO_MARKUP)
    unknown_cost = Quote(None, None, NoPrice.OTHER_CURRENCY)

    assert review_price(item(promotional="50"), without_markup).promotion == Promotion.BELOW_COST
    assert review_price(item(promotional="50"), unknown_cost).promotion == Promotion.ACTIVE
