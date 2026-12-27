"""Use case: the file that takes the prices the user approved to the shop's store.

The user approves prices they saw in the review. The review is worked out again here from the same
list and the same store file, and any difference stops the update: the markup, a link or the file
may have changed since, and nobody approved the new result.
"""

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

from pricor.domain.store_review import PriceStatus
from pricor.export.application.export_import import ExportedFile, slug
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.store_update.application.match_store_export import MatchStoreExport
from pricor.store_update.ports.store_update_writer import StoreUpdateWriter

CHANGES = frozenset({PriceStatus.UP, PriceStatus.DOWN, PriceStatus.NEW})
_ID_CHARS = 8


class StoreReviewChangedError(InvalidOperationError):
    """What the user approved is not what the review says now."""


class PrepareStoreUpdate:
    def __init__(self, matcher: MatchStoreExport, writer: StoreUpdateWriter):
        self._matcher = matcher
        self._writer = writer

    def prepare(self, session_id: str, export: Path, approved: Mapping[int, Decimal]) -> ExportedFile:
        """`approved` holds the new prices by row number of the store's file."""
        if not approved:
            raise InvalidInputError("no price was approved, so there is nothing to update")
        comparison = self._matcher.match(session_id, export)
        proposed = {
            pair.item.row_number: review.new_price
            for pair, review in zip(comparison.match.pairs, comparison.reviews, strict=True)
            if review.status in CHANGES
        }
        for row_number, price in sorted(approved.items()):
            if proposed.get(row_number) != price:
                raise StoreReviewChangedError(
                    f"the new price of row {row_number} is not the one you reviewed; compare again"
                )
        name = f"pricor-{slug(comparison.supplier_name)}-{comparison.import_id[:_ID_CHARS]}-tiendanube"
        content = self._writer.write(export, approved)
        return ExportedFile(name + self._writer.extension, self._writer.media_type, content)
