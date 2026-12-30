"""SQLite adapters: the compared products, and the approved lists their costs come from."""

from collections.abc import Mapping, Sequence
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from decimal import Decimal
from sqlite3 import Connection
from typing import Protocol

from pricor.comparison.ports.compared_products import (
    ComparedProductNotFoundError,
    PresentationNotFoundError,
)
from pricor.domain.contract import ContractRecord
from pricor.domain.parsing import lookup_key
from pricor.domain.supplier_comparison import (
    ApprovedList,
    ComparedProduct,
    ListRow,
    Presentation,
    Unit,
)


class _Database(Protocol):
    def transaction(self) -> AbstractContextManager[Connection]: ...


def _require(connection: Connection, product_id: str) -> str:
    row = connection.execute(
        "select name from compared_products where id = ?", (product_id,)
    ).fetchone()
    if row is None:
        raise ComparedProductNotFoundError(f"no compared product {product_id!r}")
    return row[0]


def _put(connection: Connection, product_id: str, item: Presentation) -> None:
    connection.execute(
        "insert into compared_presentations (product_id, supplier_key, supplier_name, "
        "supplier_code, description, quantity, unit, equivalent) values (?, ?, ?, ?, ?, ?, ?, ?) "
        # An update keeps the row, and with it the supplier's place in the product.
        "on conflict(product_id, supplier_key) do update set "
        "supplier_name = excluded.supplier_name, supplier_code = excluded.supplier_code, "
        "description = excluded.description, quantity = excluded.quantity, "
        "unit = excluded.unit, equivalent = excluded.equivalent",
        (
            product_id,
            lookup_key(item.supplier),
            item.supplier,
            item.supplier_code,
            item.description,
            str(item.quantity),
            item.unit.value,
            int(item.equivalent),
        ),
    )


class SqliteComparedProductStore:
    def __init__(self, database: _Database):
        self._db = database

    def list(self) -> tuple[ComparedProduct, ...]:
        with self._db.transaction() as connection:
            products = connection.execute(
                "select id, name from compared_products order by rowid"
            ).fetchall()
            presentations: dict[str, list[Presentation]] = {}
            for product_id, item in self._presentations(connection):
                presentations.setdefault(product_id, []).append(item)
        return tuple(
            ComparedProduct(product_id, name, tuple(presentations.get(product_id, ())))
            for product_id, name in products
        )

    def get(self, product_id: str) -> ComparedProduct:
        with self._db.transaction() as connection:
            name = _require(connection, product_id)
            items = self._presentations(connection, "where product_id = ?", (product_id,))
        return ComparedProduct(product_id, name, tuple(item for _, item in items))

    def add(self, product: ComparedProduct) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert into compared_products (id, name, created_at) values (?, ?, ?)",
                (product.id, product.name, datetime.now(UTC).isoformat()),
            )
            for item in product.presentations:
                _put(connection, product.id, item)

    def rename(self, product_id: str, name: str) -> None:
        with self._db.transaction() as connection:
            _require(connection, product_id)
            connection.execute(
                "update compared_products set name = ? where id = ?", (name, product_id)
            )

    def put_presentation(self, product_id: str, presentation: Presentation) -> None:
        with self._db.transaction() as connection:
            _require(connection, product_id)
            _put(connection, product_id, presentation)

    def remove_presentation(self, product_id: str, supplier: str) -> None:
        with self._db.transaction() as connection:
            _require(connection, product_id)
            removed = connection.execute(
                "delete from compared_presentations where product_id = ? and supplier_key = ?",
                (product_id, lookup_key(supplier)),
            )
            if removed.rowcount == 0:
                raise PresentationNotFoundError(f"the product has no supplier {supplier!r}")

    def delete(self, product_id: str) -> None:
        with self._db.transaction() as connection:
            _require(connection, product_id)
            # The presentations go with it (on delete cascade).
            connection.execute("delete from compared_products where id = ?", (product_id,))

    @staticmethod
    def _presentations(
        connection: Connection, where: str = "", parameters: tuple[str, ...] = ()
    ) -> list[tuple[str, Presentation]]:
        rows = connection.execute(
            "select product_id, supplier_name, supplier_code, description, quantity, unit, "
            f"equivalent from compared_presentations {where} order by rowid",
            parameters,
        ).fetchall()
        return [
            (
                product_id,
                Presentation(supplier, code, text, Decimal(quantity), Unit(unit), bool(equivalent)),
            )
            for product_id, supplier, code, text, quantity, unit, equivalent in rows
        ]


class SqliteSupplierLists:
    def __init__(self, database: _Database):
        self._db = database

    def supplier_name(self, supplier: str) -> str | None:
        with self._db.transaction() as connection:
            row = connection.execute(
                "select supplier_name from price_imports where supplier_key = ? "
                "order by imported_at desc, rowid desc limit 1",
                (lookup_key(supplier),),
            ).fetchone()
        return None if row is None else row[0]

    def lists_with(
        self, supplier: str, codes: Sequence[str]
    ) -> Mapping[str, tuple[ApprovedList, ...]]:
        found: dict[str, list[ApprovedList]] = {lookup_key(code): [] for code in codes}
        pending = set(found)
        with self._db.transaction() as connection:
            imports = connection.execute(
                "select import_id, imported_at from price_imports where supplier_key = ? "
                "order by imported_at desc, rowid desc",
                (lookup_key(supplier),),
            ).fetchall()
            for import_id, imported_at in imports:
                if not pending:
                    break
                rows = self._rows(connection, import_id, pending)
                file_name = self._file_name(connection, import_id)
                listed_at = datetime.fromisoformat(imported_at)
                for code in pending:
                    found[code].append(
                        ApprovedList(import_id, file_name, listed_at, tuple(rows.get(code, ())))
                    )
                pending -= rows.keys()
        return {code: tuple(reversed(lists)) for code, lists in found.items()}

    @staticmethod
    def _rows(
        connection: Connection, import_id: str, codes: set[str]
    ) -> dict[str, list[ListRow]]:
        """The rows of a list with any of `codes`, in file order."""
        # Codes are compared normalized, which SQL cannot do. Reading only them uses the index,
        # so the list itself is not loaded.
        written = {
            code
            for (code,) in connection.execute(
                "select distinct supplier_code from price_records where import_id = ?", (import_id,)
            )
            if lookup_key(code) in codes
        }
        rows: dict[str, list[ListRow]] = {}
        for code in written:
            for number, description, cost, currency in connection.execute(
                "select row_number, description, unit_cost_net, currency from price_records "
                "where import_id = ? and supplier_code = ?",
                (import_id, code),
            ):
                record = ContractRecord(code, description, Decimal(cost), currency)
                rows.setdefault(lookup_key(code), []).append(ListRow(number, record))
        return {key: sorted(items, key=lambda row: row.row_number) for key, items in rows.items()}

    @staticmethod
    def _file_name(connection: Connection, import_id: str) -> str | None:
        """An import is stored under the id of its session, which is what knows the file."""
        row = connection.execute(
            "select json_extract(data, '$.f.file_name') from sessions where id = ?", (import_id,)
        ).fetchone()
        return None if row is None else row[0]
