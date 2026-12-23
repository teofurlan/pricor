"""Use case: match an approved supplier list with the products export of the shop's store.

It only reads. The store's file is not kept: the caller sends it again when it is needed.
"""

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from pricor.domain.store_match import ListRow, StoreMatch, match_store
from pricor.shared.application.errors import InvalidOperationError
from pricor.shared.ports.import_session import ImportSession
from pricor.store_update.ports.store_export_reader import StoreExportReader


@dataclass(frozen=True)
class StoreComparison:
    import_id: str
    supplier_name: str
    match: StoreMatch


class MatchStoreExport:
    def __init__(self, get_session: Callable[[str], ImportSession], reader: StoreExportReader):
        self._get_session = get_session
        self._reader = reader

    def match(self, session_id: str, path: Path) -> StoreComparison:
        session = self._get_session(session_id)
        if not session.approved or session.approved_result is None:
            raise InvalidOperationError(
                f"the session is {session.status.value}; approve it before matching it with the store"
            )
        accepted = sorted(session.approved_result.accepted, key=lambda row: row.row_number)
        rows = [ListRow(row.row_number, row.record) for row in accepted]
        return StoreComparison(
            session.id, session.supplier_name, match_store(rows, self._reader.read(path).items)
        )
