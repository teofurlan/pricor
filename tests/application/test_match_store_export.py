"""The price each matched product would get, and which markup it comes from."""

from dataclasses import replace
from decimal import Decimal as D
from pathlib import Path

import pytest

from pricor.domain.store_export import StoreExport, StoreItem
from pricor.domain.store_review import NoPrice
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.export.application.manage_supplier_markup import ManageSupplierMarkup
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.store_update.application.match_store_export import MatchStoreExport

from ..persistence.sessions import Flow

SUPPLIER = "Ferreteria Ejemplo"


class OneProduct:
    """A store whose only product is the first of the list (net cost 1000, VAT 21 %)."""

    def read(self, path):
        item = StoreItem(2, "tornillo", "Tornillo", (), "00123", "", D("1500"), D("1100"), None, ())
        return StoreExport((), (item,), "cp1252", ";")


@pytest.fixture
def db():
    database = SqliteDatabase(":memory:")
    yield database
    database.close()


@pytest.fixture
def formats(db):
    return ManageOutputFormat(FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat())


@pytest.fixture
def markups(db):
    return ManageSupplierMarkup(db.supplier_markups, db.output_format)


class Shop:
    def __init__(self, db):
        self.db = db
        self.repository = InMemoryImportSessionRepository()

    def approve(self):
        return Flow(
            self.repository, supplier=SUPPLIER,
            output_formats=self.db.output_format, supplier_markups=self.db.supplier_markups,
        ).approved()  # fmt: skip

    def compare(self, session):
        use_case = MatchStoreExport(
            self.repository.get, OneProduct(), self.db.output_format, self.db.supplier_markups
        )
        return use_case.match(session.id, Path("store.csv"))


@pytest.fixture
def shop(db):
    return Shop(db)


def store_wide(formats, markup, round_up_to=None, vat=None):
    formats.define([("Costo", "field:unit_cost_net", None)])
    formats.set_pricing(D(markup), round_up_to, None if vat is None else D(vat))


def test_the_store_wide_markup_rounding_and_vat_are_applied(shop, formats):
    store_wide(formats, "50", 100, "21")
    comparison = shop.compare(shop.approve())

    [review] = comparison.reviews
    assert review.new_price == D("1900.00")  # 1000 x 1.5 x 1.21 = 1815, rounded up to 100
    assert (comparison.pricing.markup_from, comparison.frozen) == ("store", True)


def test_the_supplier_markup_wins_and_is_named(shop, formats, markups):
    store_wide(formats, "50")
    markups.set(SUPPLIER, D("80"))
    comparison = shop.compare(shop.approve())

    assert comparison.reviews[0].new_price == D("1800.00")
    assert (comparison.pricing.markup_from, comparison.frozen) == ("supplier", True)


def test_a_markup_fixed_at_approval_does_not_change_later(shop, formats, markups):
    store_wide(formats, "50")
    session = shop.approve()
    markups.set(SUPPLIER, D("80"))
    store_wide(formats, "10")

    assert shop.compare(session).reviews[0].new_price == D("1500.00")


def test_without_any_markup_no_price_is_proposed_and_it_says_why(shop):
    comparison = shop.compare(shop.approve())

    [review] = comparison.reviews
    assert (review.new_price, review.reason) == (None, NoPrice.NO_MARKUP)
    assert (comparison.pricing.markup_percent, comparison.pricing.markup_from) == (None, None)
    assert comparison.frozen is False


def test_an_import_approved_without_a_markup_takes_the_one_set_afterwards(shop, formats, markups):
    session = shop.approve()
    markups.set(SUPPLIER, D("80"))  # no output format is needed for this
    alone = shop.compare(session)
    store_wide(formats, "50", None, "21")
    with_store = shop.compare(session)

    assert (alone.reviews[0].new_price, alone.pricing.markup_from) == (D("1800.00"), "supplier")
    assert with_store.reviews[0].new_price == D("2178.00")  # supplier 80 %, store-wide VAT
    assert alone.frozen is with_store.frozen is False


def with_record(shop, session, **changes):
    row, *rest = session.approved_result.accepted
    record = replace(row.record, **changes)
    session.approved_result = replace(session.approved_result, accepted=(replace(row, record=record), *rest))
    shop.repository.save(session)
    return session


def test_a_cost_in_another_currency_gets_no_price_unless_it_was_converted(shop, markups):
    markups.set(SUPPLIER, D("50"))
    session = shop.approve()

    foreign = shop.compare(with_record(shop, session, currency="USD")).reviews[0]
    converted = shop.compare(
        with_record(shop, session, currency="USD", unit_cost_net_converted=D("2000"))
    ).reviews[0]

    assert (foreign.new_price, foreign.cost, foreign.reason) == (None, None, NoPrice.OTHER_CURRENCY)
    assert converted.new_price == D("3000.00")


@pytest.mark.parametrize("cost", ["0", "-5", "0.001"])
def test_a_product_is_never_given_away(shop, markups, cost):
    markups.set(SUPPLIER, D("50"))
    session = with_record(shop, shop.approve(), unit_cost_net=D(cost))

    review = shop.compare(session).reviews[0]
    assert (review.new_price, review.reason) == (None, NoPrice.NO_COST)


def test_the_cost_a_promotion_is_compared_with_carries_vat_when_prices_do(shop, formats, markups):
    markups.set(SUPPLIER, D("50"))
    session = shop.approve()
    assert shop.compare(session).reviews[0].cost == D("1000.00")

    store_wide(formats, "50", None, "10")
    assert shop.compare(session).reviews[0].cost == D("1210.00")  # the product's own 21 %
