"""Use case: say by hand which store products a supplier code belongs to.

The link is remembered for the supplier, not for the import, so its next list uses it too. It only
changes how the list is matched: no price is written.
"""

from collections.abc import Callable, Sequence

from pricor.domain.parsing import lookup_key
from pricor.shared.application.errors import InvalidInputError, InvalidOperationError
from pricor.shared.ports.import_session import ImportSession
from pricor.store_update.ports.store_links import StoreItemId, StoreLinkStore


class LinkStoreProducts:
    def __init__(self, get_session: Callable[[str], ImportSession], links: StoreLinkStore):
        self._get_session = get_session
        self._links = links

    def set(self, session_id: str, supplier_code: str, items: Sequence[StoreItemId]) -> None:
        """Link the code to exactly these items; none goes back to matching it by code."""
        session = self._get_session(session_id)
        if not session.approved or session.approved_result is None:
            raise InvalidOperationError(
                f"the session is {session.status.value}; approve it before linking its products"
            )
        code = lookup_key(supplier_code)
        if not any(lookup_key(row.record.supplier_code) == code for row in session.approved_result.accepted):
            raise InvalidInputError(f"the approved list has no product with the code {supplier_code!r}")
        self._links.replace(session.supplier_name, supplier_code, items)
