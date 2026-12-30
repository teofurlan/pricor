"""SQLite persistence: sessions, supplier plans and price history in one file.

Standard library `sqlite3` only. One `SqliteDatabase` owns the connection and
hands out the three repositories; `approval()` opens a single transaction that
all of them join, so an approval is all-or-nothing. Money is stored as TEXT
decimals (`str(Decimal)`), never REAL.

Schema changes are numbered migrations applied at startup inside one
transaction; opening a database that is already current does nothing, and a
database written by a newer Pricor is refused instead of guessed at.

The connection is shared by FastAPI worker threads, so every operation holds
one re-entrant lock.
"""

import json
import sqlite3
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from collections import OrderedDict
from dataclasses import asdict, replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from pricor.importing.adapters.session_codec import decode, decode_rows, encode, encode_rows
from pricor.domain.contract import ContractRecord
from pricor.domain.fx import FxSnapshot
from pricor.domain.parsing import lookup_key
from pricor.domain.plan import ImportPlan, parse_plan, plan_to_dict
from pricor.domain.store_match import StoreLink
from pricor.shared.ports.fx_rates import CachedQuote
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.output_format import OutputColumn, OutputFormat, OutputProposal, Pricing
from pricor.shared.ports.standard_columns import StandardColumns
from pricor.shared.ports.template_style import FILE_STYLE_STANDARD, FILE_STYLES, template_style_from_data
from pricor.importing.ports.import_session_repository import SessionNotFoundError, UnfinishedImport
from pricor.importing.ports.plan_repository import ColumnFingerprint, SheetFingerprint, StoredPlan
from pricor.shared.ports.price_history import (
    DuplicateImportError,
    ImportedRecord,
    ImportNotFoundError,
    ImportSummary,
)

Migration = tuple[int, Sequence[str]]

MIGRATIONS: tuple[Migration, ...] = (
    (
        1,
        [
            """create table plans (
                id integer primary key autoincrement,
                supplier_key text not null,
                supplier_name text not null,
                version integer not null,
                contract_version text not null,
                engine_version text not null,
                plan_json text not null,
                sheet_name text not null,
                header_row integer,
                created_at text not null,
                unique (supplier_key, version)
            )""",
            """create table plan_columns (
                plan_id integer not null references plans(id),
                col_index integer not null,
                header text not null,
                apparent_type text not null,
                primary key (plan_id, col_index)
            )""",
            """create table price_imports (
                import_id text primary key,
                supplier_key text not null,
                supplier_name text not null,
                imported_at text not null
            )""",
            "create index price_imports_supplier on price_imports (supplier_key, imported_at)",
            """create table price_records (
                import_id text not null references price_imports(import_id),
                row_number integer not null,
                supplier_code text not null,
                description text not null,
                unit_cost_net text not null,
                currency text not null,
                vat_rate text,
                units_per_pack text,
                barcode text,
                suggested_retail_price text,
                primary key (import_id, row_number)
            )""",
            "create index price_records_code on price_records (import_id, supplier_code)",
            """create table sessions (
                id text primary key,
                data text not null,
                updated_at text not null
            )""",
        ],
    ),
    (
        2,
        [
            "alter table price_records add column unit_cost_net_converted text",
            "alter table price_records add column fx_rate text",
            "alter table price_records add column fx_source text",
            "alter table price_records add column fx_date text",
            """create table price_import_fx (
                import_id text primary key references price_imports(import_id),
                rate text not null,
                rate_type text not null,
                side text not null,
                source text not null,
                quoted_at text not null,
                from_currency text not null,
                to_currency text not null,
                stale integer not null
            )""",
            """create table fx_quotes (
                rate_type text primary key,
                compra text not null,
                venta text not null,
                quoted_at text not null,
                saved_at text not null
            )""",
        ],
    ),
    (
        3,
        [
            """create table memories (
                id text primary key,
                text text not null,
                supplier_name text,
                source text not null check (source in ('user_note', 'accepted_suggestion')),
                created_at text not null,
                updated_at text not null,
                embedding text not null,
                embedding_model text not null
            )""",
        ],
    ),
    (
        4,
        [
            """create table output_format (
                id integer primary key check (id = 1),
                data text not null
            )""",
        ],
    ),
    (
        5,
        [
            "alter table price_records add column unit_price text",
        ],
    ),
    (
        6,
        [
            "alter table price_records add column category text",
        ],
    ),
    (
        7,
        [
            """create table session_rows (
                session_id text primary key references sessions(id) on delete cascade,
                data text not null
            )""",
        ],
    ),
    (
        8,
        [
            """create table session_approved_results (
                session_id text primary key references sessions(id) on delete cascade,
                data text not null
            )""",
        ],
    ),
    (
        9,
        [
            """create table supplier_markups (
                supplier_key text primary key,
                supplier_name text not null,
                markup_percent text not null
            )""",
        ],
    ),
    (
        10,
        [
            # The key is the store's item, so linking it to another code moves it.
            """create table store_links (
                supplier_key text not null,
                url_id text not null,
                variant text not null,
                code_key text not null,
                supplier_code text not null,
                primary key (supplier_key, url_id, variant)
            )""",
            "create index store_links_code on store_links (supplier_key, code_key)",
        ],
    ),
    (
        11,
        [
            """create table preferences (
                id integer primary key check (id = 1),
                csv_delimiter text
            )""",
        ],
    ),
    (
        12,
        [
            """create table compared_products (
                id text primary key,
                name text not null,
                created_at text not null
            )""",
            # The key allows one presentation per supplier in each product.
            """create table compared_presentations (
                product_id text not null references compared_products(id) on delete cascade,
                supplier_key text not null,
                supplier_name text not null,
                supplier_code text not null,
                description text not null,
                quantity text not null,
                unit text not null,
                equivalent integer not null,
                primary key (product_id, supplier_key)
            )""",
            "create index compared_presentations_supplier on compared_presentations (supplier_key)",
        ],
    ),
    (
        13,
        [
            """create table standard_columns (
                id integer primary key check (id = 1),
                data text not null
            )""",
        ],
    ),
)


class SchemaVersionError(Exception):
    """The database was written by a newer Pricor than this one."""


def _now() -> str:
    return datetime.now(UTC).isoformat()


class SqliteDatabase:
    def __init__(self, path: str | Path, migrations: Sequence[Migration] = MIGRATIONS):
        self._lock = threading.RLock()
        self._depth = 0
        self._after_commit: list[Callable[[], None]] = []
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Autocommit mode: transactions are explicit (`transaction()`).
        self._connection = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        try:
            self._connection.execute("pragma foreign_keys = on")
            self._migrate(migrations)
        except BaseException:
            self._connection.close()
            raise
        self.sessions = SqliteImportSessionRepository(self)
        self.plans = SqlitePlanRepository(self)
        self.history = SqlitePriceHistory(self)
        self.fx_quotes = SqliteFxQuoteCache(self)
        self.output_format = SqliteOutputFormatStore(self)
        self.standard_columns = SqliteStandardColumnsStore(self)
        self.supplier_markups = SqliteSupplierMarkupStore(self)
        self.preferences = SqlitePreferenceStore(self)
        self.store_links = SqliteStoreLinkStore(self)

    def close(self) -> None:
        with self._lock:
            self._connection.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """One transaction; a nested call joins the outer one."""
        with self._lock:
            if self._depth:
                yield self._connection
                return
            self._connection.execute("begin immediate")
            self._depth = 1
            try:
                yield self._connection
                self._connection.execute("commit")
            except BaseException:
                self._connection.execute("rollback")
                self._after_commit.clear()
                raise
            finally:
                self._depth = 0
            # Still under the lock, so these run in commit order.
            actions, self._after_commit = self._after_commit, []
            for action in actions:
                action()

    def after_commit(self, action: Callable[[], None]) -> None:
        """Run `action` once the outermost transaction commits, or now if none is open.

        A rolled-back transaction drops its actions. In-memory caches use this so
        they never publish data that did not reach the database.
        """
        with self._lock:
            if self._depth:
                self._after_commit.append(action)
            else:
                action()

    @contextmanager
    def approval(self) -> Iterator["SqliteDatabase"]:
        """Plans, history and sessions written inside this block commit together."""
        with self.transaction():
            yield self

    def schema_version(self) -> int:
        with self.transaction() as connection:
            return self._current_version(connection)

    @staticmethod
    def _current_version(connection: sqlite3.Connection) -> int:
        row = connection.execute("select max(version) from schema_version").fetchone()
        return row[0] or 0

    def _migrate(self, migrations: Sequence[Migration]) -> None:
        with self.transaction() as connection:
            connection.execute(
                "create table if not exists schema_version "
                "(version integer primary key, applied_at text not null)"
            )
            current = self._current_version(connection)
            latest = max((version for version, _ in migrations), default=0)
            if current > latest:
                raise SchemaVersionError(
                    f"the database is at schema version {current}, "
                    f"but this Pricor only knows up to {latest}"
                )
            for version, statements in sorted(migrations, key=lambda item: item[0]):
                if version <= current:
                    continue
                for statement in statements:
                    connection.execute(statement)
                connection.execute(
                    "insert into schema_version (version, applied_at) values (?, ?)",
                    (version, _now()),
                )


# -- store-wide output format -------------------------------------------------------


def _pricing_of(data: dict | None) -> Pricing:
    """Rows saved before a setting existed do not have its key: read as unset."""
    if not data:
        return Pricing()
    markup = data.get("markup_percent")
    vat = data.get("vat_percent")
    return Pricing(
        Decimal(markup) if markup is not None else None,
        data.get("round_up_to"),
        Decimal(vat) if vat is not None else None,
    )


def _file_style_of(value: object) -> str:
    """Legacy rows have no `file_style`: read as the standard look."""
    return value if isinstance(value, str) and value in FILE_STYLES else FILE_STYLE_STANDARD


def _template_index_of(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _output_format_json(output_format: OutputFormat) -> dict:
    data = asdict(output_format)
    markup = output_format.pricing.markup_percent
    vat = output_format.pricing.vat_percent
    data["pricing"] = {
        "markup_percent": None if markup is None else str(markup),
        "round_up_to": output_format.pricing.round_up_to,
        "vat_percent": None if vat is None else str(vat),
    }
    return data


class SqliteOutputFormatStore:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def get(self) -> OutputFormat | None:
        with self._db.transaction() as connection:
            row = connection.execute("select data from output_format where id = 1").fetchone()
        if row is None:
            return None
        data = json.loads(row[0])
        return OutputFormat(data["name"], data["state"], tuple(
            OutputColumn(
                column["index"], column["name"], tuple(column["samples"]),
                OutputProposal(**column["proposal"]), column["source"], column.get("kind"),
                _template_index_of(column.get("template_index")),
            )
            for column in data["columns"]
        ), _pricing_of(data.get("pricing")), _file_style_of(data.get("file_style")),
            template_style_from_data(data.get("template_style")))

    def save(self, output_format: OutputFormat) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert into output_format (id, data) values (1, ?) "
                "on conflict(id) do update set data = excluded.data",
                (json.dumps(_output_format_json(output_format), ensure_ascii=False),),
            )

    def delete(self) -> None:
        with self._db.transaction() as connection:
            connection.execute("delete from output_format where id = 1")


class SqliteStandardColumnsStore:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def get(self) -> StandardColumns:
        with self._db.transaction() as connection:
            row = connection.execute("select data from standard_columns where id = 1").fetchone()
        if row is None:
            return StandardColumns()
        data = json.loads(row[0])
        return StandardColumns(
            tuple(data["hidden"]), tuple((field, name) for field, name in data["names"]), tuple(data["order"])
        )

    def save(self, columns: StandardColumns) -> None:
        with self._db.transaction() as connection:
            if columns == StandardColumns():
                connection.execute("delete from standard_columns where id = 1")
                return
            connection.execute(
                "insert into standard_columns (id, data) values (1, ?) "
                "on conflict(id) do update set data = excluded.data",
                (json.dumps(asdict(columns), ensure_ascii=False),),
            )


# -- preferences --------------------------------------------------------------------


class SqlitePreferenceStore:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def csv_delimiter(self) -> str | None:
        with self._db.transaction() as connection:
            row = connection.execute("select csv_delimiter from preferences where id = 1").fetchone()
        return None if row is None else row[0]

    def save_csv_delimiter(self, delimiter: str) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert into preferences (id, csv_delimiter) values (1, ?) "
                "on conflict(id) do update set csv_delimiter = excluded.csv_delimiter",
                (delimiter,),
            )


# -- markup per supplier ------------------------------------------------------------


class SqliteSupplierMarkupStore:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def get(self, supplier: str) -> Decimal | None:
        with self._db.transaction() as connection:
            row = connection.execute(
                "select markup_percent from supplier_markups where supplier_key = ?", (lookup_key(supplier),)
            ).fetchone()
        return None if row is None else Decimal(row[0])

    def save(self, supplier: str, markup_percent: Decimal) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert into supplier_markups (supplier_key, supplier_name, markup_percent) values (?, ?, ?) "
                "on conflict(supplier_key) do update set "
                "supplier_name = excluded.supplier_name, markup_percent = excluded.markup_percent",
                (lookup_key(supplier), supplier, str(markup_percent)),
            )

    def delete(self, supplier: str) -> None:
        with self._db.transaction() as connection:
            connection.execute("delete from supplier_markups where supplier_key = ?", (lookup_key(supplier),))


# -- links with the store's products ------------------------------------------------


class SqliteStoreLinkStore:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def list(self, supplier: str) -> tuple[StoreLink, ...]:
        with self._db.transaction() as connection:
            rows = connection.execute(
                "select supplier_code, url_id, variant from store_links where supplier_key = ? order by rowid",
                (lookup_key(supplier),),
            ).fetchall()
        return tuple(
            StoreLink(code, url_id, tuple((name, value) for name, value in json.loads(variant)))
            for code, url_id, variant in rows
        )

    def replace(
        self, supplier: str, supplier_code: str, items: Sequence[tuple[str, tuple[tuple[str, str], ...]]]
    ) -> None:
        supplier_key, code_key = lookup_key(supplier), lookup_key(supplier_code)
        with self._db.transaction() as connection:
            connection.execute(
                "delete from store_links where supplier_key = ? and code_key = ?", (supplier_key, code_key)
            )
            connection.executemany(
                "insert into store_links (supplier_key, url_id, variant, code_key, supplier_code) "
                "values (?, ?, ?, ?, ?) on conflict(supplier_key, url_id, variant) do update set "
                "code_key = excluded.code_key, supplier_code = excluded.supplier_code",
                [
                    (supplier_key, url_id, json.dumps(variant, ensure_ascii=False), code_key, supplier_code)
                    for url_id, variant in items
                ],
            )


# -- sessions -----------------------------------------------------------------------


_ROWS_CACHE_SIZE = 4


class _Lru:
    """A tiny thread-safe LRU of values that never change once stored."""

    def __init__(self, size: int):
        self._size = size
        self._items: OrderedDict[str, Any] = OrderedDict()
        self._lock = threading.Lock()

    def put(self, key: str, value: Any) -> None:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._size:
                self._items.popitem(last=False)

    def get(self, key: str) -> Any | None:
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def discard(self, key: str) -> None:
        with self._lock:
            self._items.pop(key, None)

    def __len__(self) -> int:
        return len(self._items)


class SqliteImportSessionRepository:
    """Sessions as a blob without the bulky, write-once parts, which live in their own tables.

    - `rows` never change after a session is created: `session_rows`, written by `add`
      (or by the first `save` of a legacy session whose blob still carried them).
    - `approved_result` goes from None to a value once, at approval, and never changes:
      `session_approved_results`, written by the first `save` or `add` that sees it.
    - `result` is a recomputable cache and is not stored: a loaded session has
      `result=None`.

    Small LRUs keep the decoded rows and approved results of the latest sessions.
    Both are immutable (tuples, frozen dataclasses), so they are shared as they are.
    Only a non-None approved result is cached, and it never changes, so the cache
    stays correct even if another repository instance wrote it.
    """

    def __init__(self, database: SqliteDatabase):
        self._db = database
        self._rows_cache = _Lru(_ROWS_CACHE_SIZE)
        self._approved_cache = _Lru(_ROWS_CACHE_SIZE)

    @staticmethod
    def _blob(session: ImportSession) -> str:
        return encode(replace(session, rows=(), result=None, approved_result=None))

    @staticmethod
    def _store_approved_once(connection: sqlite3.Connection, session: ImportSession) -> None:
        if session.approved_result is None:
            return
        exists = connection.execute(
            "select 1 from session_approved_results where session_id = ?", (session.id,)
        ).fetchone()
        if exists is None:  # immutable once set: never rewritten
            connection.execute(
                "insert or ignore into session_approved_results (session_id, data) values (?, ?)",
                (session.id, encode(session.approved_result)),
            )

    def add(self, session: ImportSession) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert or replace into sessions (id, data, updated_at) values (?, ?, ?)",
                (session.id, self._blob(session), _now()),
            )
            connection.execute(
                "insert or replace into session_rows (session_id, data) values (?, ?)",
                (session.id, encode_rows(session.rows)),
            )
            # a replaced session starts over: drop any approved result of the old one
            connection.execute(
                "delete from session_approved_results where session_id = ?", (session.id,)
            )
            self._store_approved_once(connection, session)
            # Forget the old values now, so a read later in this same transaction goes to
            # the database; publish the new ones only if this write commits.
            self._forget(session.id)
            self._db.after_commit(
                lambda: self._publish(session.id, session.rows, session.approved_result, replace=True)
            )

    def _publish(self, session_id: str, rows: Any, approved: Any, *, replace: bool = False) -> None:
        self._rows_cache.put(session_id, rows)
        if replace:
            self._approved_cache.discard(session_id)
        if approved is not None:
            self._approved_cache.put(session_id, approved)

    def get(self, session_id: str) -> ImportSession:
        # Reading and publishing to the caches happen under the database lock, so a
        # concurrent `add` that replaces this session cannot slip in between and have
        # its rows overwritten in the cache by this older read.
        with self._db.transaction() as connection:
            row = connection.execute(
                "select data from sessions where id = ?", (session_id,)
            ).fetchone()
            if row is None:
                raise SessionNotFoundError(f"no import session {session_id!r}")
            rows = self._rows_cache.get(session_id)
            stored_rows = None
            if rows is None:
                stored_rows = connection.execute(
                    "select data from session_rows where session_id = ?", (session_id,)
                ).fetchone()
            approved = self._approved_cache.get(session_id)
            stored_approved = None
            if approved is None:
                stored_approved = connection.execute(
                    "select data from session_approved_results where session_id = ?",
                    (session_id,),
                ).fetchone()
            session = decode(row[0])
            if rows is None and stored_rows is not None:
                rows = decode_rows(stored_rows[0])
            if rows is not None:
                session.rows = rows
            # else: a legacy blob, which decoded with its own rows
            if approved is None and stored_approved is not None:
                approved = decode(stored_approved[0])
            if approved is not None:
                session.approved_result = approved
            # else: a legacy blob, which decoded with its own approved result (or none)
            loaded_rows, loaded_approved = session.rows, session.approved_result
            self._db.after_commit(lambda: self._publish(session_id, loaded_rows, loaded_approved))
        return session

    def save(self, session: ImportSession) -> None:
        with self._db.transaction() as connection:
            updated = connection.execute(
                "update sessions set data = ?, updated_at = ? where id = ?",
                (self._blob(session), _now(), session.id),
            )
            if updated.rowcount == 0:
                raise SessionNotFoundError(f"no import session {session.id!r}")
            has_rows = connection.execute(
                "select 1 from session_rows where session_id = ?", (session.id,)
            ).fetchone()
            if has_rows is None:  # a legacy session: its rows leave the blob now
                connection.execute(
                    "insert or ignore into session_rows (session_id, data) values (?, ?)",
                    (session.id, encode_rows(session.rows)),
                )
            self._store_approved_once(connection, session)

    def list_unfinished(self, limit: int) -> list[UnfinishedImport]:
        found: list[UnfinishedImport] = []
        with self._db.transaction() as connection:
            # Ids first: sorting the rows whole would carry every blob through the sort.
            newest = connection.execute(
                "select id, updated_at from sessions where not exists "
                "(select 1 from session_approved_results where session_id = sessions.id) "
                "order by updated_at desc, rowid desc"
            ).fetchall()
            for session_id, updated_at in newest:
                (data,) = connection.execute(
                    "select data from sessions where id = ?", (session_id,)
                ).fetchone()
                # The profile grows with the sheet and neither the summary nor `status` reads it.
                session = decode(data, without=("profile",))
                if session.approved:  # a legacy blob: approved without a result row
                    continue
                found.append(UnfinishedImport.of(session, updated_at))
                if len(found) == limit:
                    break
        return found

    def delete_unapproved(self, session_id: str) -> bool:
        with self._db.transaction() as connection:
            row = connection.execute(
                "select data from sessions where id = ?", (session_id,)
            ).fetchone()
            if row is None:
                raise SessionNotFoundError(f"no import session {session_id!r}")
            approved = connection.execute(
                "select 1 from session_approved_results where session_id = ?", (session_id,)
            ).fetchone()
            if approved is not None or decode(row[0]).approved:
                return False
            # session_rows goes with it (on delete cascade)
            connection.execute("delete from sessions where id = ?", (session_id,))
            self._forget(session_id)
            # again after commit: an earlier write in this transaction may still publish
            self._db.after_commit(lambda: self._forget(session_id))
        return True

    def forget(self, session_id: str) -> None:
        """Drop any cached rows or approved result for `session_id`."""
        self._forget(session_id)

    def _forget(self, session_id: str) -> None:
        self._rows_cache.discard(session_id)
        self._approved_cache.discard(session_id)


# -- plans --------------------------------------------------------------------------

_PLAN_COLUMNS = (
    "id, supplier_key, supplier_name, version, plan_json, sheet_name, header_row, created_at"
)


class SqlitePlanRepository:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def save(
        self, supplier: str, plan: ImportPlan, fingerprint: SheetFingerprint, created_at: datetime
    ) -> StoredPlan:
        key = lookup_key(supplier)
        with self._db.transaction() as connection:
            version = connection.execute(
                "select coalesce(max(version), 0) + 1 from plans where supplier_key = ?", (key,)
            ).fetchone()[0]
            plan_id = connection.execute(
                "insert into plans (supplier_key, supplier_name, version, contract_version, "
                "engine_version, plan_json, sheet_name, header_row, created_at) "
                "values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    supplier,
                    version,
                    plan.contract_version,
                    plan.engine_version,
                    json.dumps(plan_to_dict(plan), ensure_ascii=False),
                    fingerprint.sheet_name,
                    fingerprint.header_row,
                    created_at.isoformat(),
                ),
            ).lastrowid
            connection.executemany(
                "insert into plan_columns (plan_id, col_index, header, apparent_type) "
                "values (?, ?, ?, ?)",
                [
                    (plan_id, column.index, column.header, column.apparent_type)
                    for column in fingerprint.columns
                ],
            )
        return StoredPlan(key, supplier, version, plan, fingerprint, created_at)

    def latest_for(self, supplier: str) -> StoredPlan | None:
        versions = self._load(supplier, newest_only=True)
        return versions[0] if versions else None

    def versions_for(self, supplier: str) -> tuple[StoredPlan, ...]:
        return tuple(self._load(supplier, newest_only=False))

    def list_suppliers(self) -> tuple[str, ...]:
        with self._db.transaction() as connection:
            rows = connection.execute(
                "select p.supplier_name "
                "from plans p "
                "inner join ("
                "  select supplier_key, max(version) as max_version "
                "  from plans group by supplier_key"
                ") latest on p.supplier_key = latest.supplier_key and p.version = latest.max_version "
                "order by p.supplier_key asc"
            ).fetchall()
        return tuple(row[0] for row in rows)

    def _load(self, supplier: str, *, newest_only: bool) -> list[StoredPlan]:
        order = "desc limit 1" if newest_only else "asc"
        with self._db.transaction() as connection:
            rows = connection.execute(
                f"select {_PLAN_COLUMNS} from plans where supplier_key = ? "
                f"order by version {order}",
                (lookup_key(supplier),),
            ).fetchall()
            stored = []
            for plan_id, key, name, version, plan_json, sheet, header_row, created in rows:
                columns = connection.execute(
                    "select col_index, header, apparent_type from plan_columns "
                    "where plan_id = ? order by col_index",
                    (plan_id,),
                ).fetchall()
                stored.append(
                    StoredPlan(
                        key,
                        name,
                        version,
                        parse_plan(json.loads(plan_json)),
                        SheetFingerprint(
                            sheet, header_row, tuple(ColumnFingerprint(*item) for item in columns)
                        ),
                        datetime.fromisoformat(created),
                    )
                )
        return stored


# -- price history ------------------------------------------------------------------


def _text(value: Decimal | None) -> str | None:
    return None if value is None else str(value)


def _decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


class SqlitePriceHistory:
    def __init__(self, database: SqliteDatabase):
        self._db = database

    def record_import(
        self,
        import_id: str,
        supplier: str,
        imported_at: datetime,
        records: Sequence[ImportedRecord],
        fx: FxSnapshot | None = None,
    ) -> None:
        with self._db.transaction() as connection:
            try:
                connection.execute(
                    "insert into price_imports (import_id, supplier_key, supplier_name, imported_at) "
                    "values (?, ?, ?, ?)",
                    (import_id, lookup_key(supplier), supplier, imported_at.isoformat()),
                )
            except sqlite3.IntegrityError as error:
                raise DuplicateImportError(f"import {import_id!r} is already stored") from error
            connection.executemany(
                "insert into price_records (import_id, row_number, supplier_code, description, "
                "unit_cost_net, currency, vat_rate, units_per_pack, barcode, "
                "suggested_retail_price, unit_cost_net_converted, fx_rate, fx_source, fx_date, "
                "unit_price, category) "
                "values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        import_id,
                        item.row_number,
                        item.record.supplier_code,
                        item.record.description,
                        str(item.record.unit_cost_net),
                        item.record.currency,
                        _text(item.record.vat_rate),
                        _text(item.record.units_per_pack),
                        item.record.barcode,
                        _text(item.record.suggested_retail_price),
                        _text(item.record.unit_cost_net_converted),
                        _text(item.record.fx_rate),
                        item.record.fx_source,
                        item.record.fx_date,
                        _text(item.record.unit_price),
                        item.record.category,
                    )
                    for item in records
                ],
            )
            if fx is not None:
                connection.execute(
                    "insert into price_import_fx (import_id, rate, rate_type, side, source, "
                    "quoted_at, from_currency, to_currency, stale) values (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        import_id,
                        str(fx.rate),
                        fx.rate_type,
                        fx.side,
                        fx.source,
                        fx.quoted_at.isoformat(),
                        fx.from_currency,
                        fx.to_currency,
                        int(fx.stale),
                    ),
                )

    def fx_of(self, import_id: str) -> FxSnapshot | None:
        with self._db.transaction() as connection:
            if connection.execute(
                "select 1 from price_imports where import_id = ?", (import_id,)
            ).fetchone() is None:
                raise ImportNotFoundError(f"no stored import {import_id!r}")
            row = connection.execute(
                "select rate, rate_type, side, source, quoted_at, from_currency, to_currency, "
                "stale from price_import_fx where import_id = ?",
                (import_id,),
            ).fetchone()
        if row is None:
            return None
        rate, rate_type, side, source, quoted_at, source_currency, target_currency, stale = row
        return FxSnapshot(
            Decimal(rate),
            rate_type,
            side,
            source,
            datetime.fromisoformat(quoted_at),
            source_currency,
            target_currency,
            bool(stale),
        )

    def imports_for(self, supplier: str) -> tuple[ImportSummary, ...]:
        with self._db.transaction() as connection:
            rows = connection.execute(
                "select i.import_id, i.supplier_key, i.supplier_name, i.imported_at, "
                "(select count(*) from price_records r where r.import_id = i.import_id) "
                "from price_imports i where i.supplier_key = ? "
                "order by i.imported_at, i.rowid",
                (lookup_key(supplier),),
            ).fetchall()
        return tuple(
            ImportSummary(import_id, key, name, datetime.fromisoformat(at), count)
            for import_id, key, name, at, count in rows
        )

    def all_imports(self) -> tuple[ImportSummary, ...]:
        with self._db.transaction() as connection:
            rows = connection.execute(
                "select i.import_id, i.supplier_key, i.supplier_name, i.imported_at, "
                "(select count(*) from price_records r where r.import_id = i.import_id) "
                "from price_imports i order by i.imported_at, i.rowid"
            ).fetchall()
        return tuple(
            ImportSummary(import_id, key, name, datetime.fromisoformat(at), count)
            for import_id, key, name, at, count in rows
        )

    def records_of(self, import_id: str) -> tuple[ImportedRecord, ...]:
        with self._db.transaction() as connection:
            if connection.execute(
                "select 1 from price_imports where import_id = ?", (import_id,)
            ).fetchone() is None:
                raise ImportNotFoundError(f"no stored import {import_id!r}")
            rows = connection.execute(
                "select row_number, supplier_code, description, unit_cost_net, currency, "
                "vat_rate, units_per_pack, barcode, suggested_retail_price, "
                "unit_cost_net_converted, fx_rate, fx_source, fx_date, unit_price, category "
                "from price_records where import_id = ? order by row_number",
                (import_id,),
            ).fetchall()
        return tuple(
            ImportedRecord(
                number,
                ContractRecord(
                    code,
                    description,
                    Decimal(cost),
                    currency,
                    _decimal(vat),
                    _decimal(units),
                    barcode,
                    _decimal(retail),
                    _decimal(converted),
                    _decimal(fx_rate),
                    fx_source,
                    fx_date,
                    _decimal(unit_price),
                    category,
                ),
            )
            for (
                number,
                code,
                description,
                cost,
                currency,
                vat,
                units,
                barcode,
                retail,
                converted,
                fx_rate,
                fx_source,
                fx_date,
                unit_price,
                category,
            ) in rows
        )


# -- exchange-rate quote cache ------------------------------------------------------


class SqliteFxQuoteCache:
    """The last successful quote per rate type, for offline conversions."""

    def __init__(self, database: SqliteDatabase):
        self._db = database

    def save(self, quote: CachedQuote) -> None:
        with self._db.transaction() as connection:
            connection.execute(
                "insert or replace into fx_quotes (rate_type, compra, venta, quoted_at, saved_at) "
                "values (?, ?, ?, ?, ?)",
                (
                    quote.rate_type,
                    str(quote.compra),
                    str(quote.venta),
                    quote.quoted_at.isoformat(),
                    _now(),
                ),
            )

    def last(self, rate_type: str) -> CachedQuote | None:
        with self._db.transaction() as connection:
            row = connection.execute(
                "select compra, venta, quoted_at from fx_quotes where rate_type = ?", (rate_type,)
            ).fetchone()
        if row is None:
            return None
        return CachedQuote(
            rate_type, Decimal(row[0]), Decimal(row[1]), datetime.fromisoformat(row[2])
        )
