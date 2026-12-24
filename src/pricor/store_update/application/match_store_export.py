"""Use case: what an approved supplier list would change in the shop's store.

It pairs the list with the store's products export, by the links made by hand and by exact code, and
works out each new selling price. It only reads: nothing is written, and the store's file is not
kept, so the caller sends it again.

Pricing: an import approved with a markup keeps it, as its downloads do. One approved without any
markup takes the one in force now, because there was nothing to freeze and the shop may not use an
output format at all.
"""

from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path

from pricor.domain.contract import ContractRecord
from pricor.domain.store_match import ListRow, StoreMatch, match_store
from pricor.domain.store_review import NoPrice, PriceReview, Quote, review_price
from pricor.shared.application.errors import InvalidOperationError
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.output_format import (
    OutputFormatStore,
    Pricing,
    add_vat,
    selling_price,
    with_supplier_markup,
)
from pricor.shared.ports.supplier_markup import SupplierMarkupStore
from pricor.store_update.ports.store_export_reader import StoreExportReader
from pricor.store_update.ports.store_links import StoreLinkStore

STORE_CURRENCY = "ARS"  # the export does not say it; Pricor converts to pesos only


@dataclass(frozen=True)
class StoreComparison:
    import_id: str
    supplier_name: str
    pricing: Pricing
    frozen: bool  # the pricing was fixed when the import was approved
    match: StoreMatch
    reviews: tuple[PriceReview, ...]  # one per `match.pairs`, in the same order


class MatchStoreExport:
    def __init__(
        self,
        get_session: Callable[[str], ImportSession],
        reader: StoreExportReader,
        output_formats: OutputFormatStore | None = None,
        supplier_markups: SupplierMarkupStore | None = None,
        store_links: StoreLinkStore | None = None,
    ):
        self._get_session = get_session
        self._reader = reader
        self._output_formats = output_formats
        self._supplier_markups = supplier_markups
        self._store_links = store_links

    def match(self, session_id: str, path: Path) -> StoreComparison:
        session = self._get_session(session_id)
        if not session.approved or session.approved_result is None:
            raise InvalidOperationError(
                f"the session is {session.status.value}; approve it before matching it with the store"
            )
        pricing, frozen = self._pricing(session)
        accepted = sorted(session.approved_result.accepted, key=lambda row: row.row_number)
        rows = [ListRow(row.row_number, row.record) for row in accepted]
        links = self._store_links.list(session.supplier_name) if self._store_links else ()
        match = match_store(rows, self._reader.read(path).items, links)
        reviews = tuple(review_price(pair.item, _quote(pair.row.record, pricing)) for pair in match.pairs)
        return StoreComparison(session.id, session.supplier_name, pricing, frozen, match, reviews)

    def _pricing(self, session: ImportSession) -> tuple[Pricing, bool]:
        approved = session.approved_output_format
        if approved is not None and approved.pricing.markup_percent is not None:
            return approved.pricing, True
        stored = self._output_formats.get() if self._output_formats else None
        markup = self._supplier_markups.get(session.supplier_name) if self._supplier_markups else None
        return with_supplier_markup(stored.pricing if stored else Pricing(), markup), False


def _quote(record: ContractRecord, pricing: Pricing) -> Quote:
    if record.unit_cost_net_converted is not None:
        net: Decimal = record.unit_cost_net_converted
    elif record.currency.strip().upper() == STORE_CURRENCY:
        net = record.unit_cost_net
    else:
        return Quote(None, None, NoPrice.OTHER_CURRENCY)
    # A promotion is a final price, so it is compared with a cost that carries VAT when prices do.
    cost = add_vat(net, pricing, record.vat_rate)
    price = selling_price(net, pricing, record.vat_rate)
    if price is None:
        return Quote(None, cost, NoPrice.NO_MARKUP)
    if price <= 0:
        return Quote(None, cost, NoPrice.NO_COST)
    return Quote(price, cost)
