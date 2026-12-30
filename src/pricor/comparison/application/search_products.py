"""`SearchProducts`: rows of the approved lists that have what the user typed."""

from pricor.comparison.ports.compared_products import SupplierLists
from pricor.domain.product_search import ProductMatches, search_products
from pricor.shared.application.errors import InvalidInputError


class SearchProducts:
    def __init__(self, lists: SupplierLists):
        self._lists = lists

    def search(self, query: str, supplier: str | None, limit: int) -> ProductMatches:
        """In the latest list of every supplier, or only of one."""
        if supplier is not None and self._lists.supplier_name(supplier) is None:
            raise InvalidInputError(f"no approved list of the supplier {supplier!r}")
        return search_products(query, self._lists.latest_lists(only=supplier), limit)
