"""SQLite adapter for atomic supplier listing, rename, merge and delete."""

import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from sqlite3 import Connection
from typing import Protocol

from pricor.domain.parsing import lookup_key
from pricor.suppliers.ports.supplier_store import (
    SupplierAlreadyExistsError,
    SupplierMerge,
    SupplierNote,
    SupplierNotFoundError,
    SupplierSummary,
)


class _Database(Protocol):
    def transaction(self) -> AbstractContextManager[Connection]: ...

    def after_commit(self, action: Callable[[], None]) -> None: ...


def _session_supplier_name(doc: object) -> str | None:
    if not isinstance(doc, dict):
        return None
    fields = doc.get("f")
    if not isinstance(fields, dict):
        return None
    name = fields.get("supplier_name")
    return name if isinstance(name, str) else None


def _rename_session_doc(
    doc: dict, new_name: str, *, clear_unapproved_reuse: bool = False
) -> None:
    fields = doc["f"]
    fields["supplier_name"] = new_name
    for plan_key in ("plan", "approved_plan"):
        plan_node = fields.get(plan_key)
        if isinstance(plan_node, dict):
            plan_fields = plan_node.get("f")
            if isinstance(plan_fields, dict) and isinstance(plan_fields.get("supplier"), str):
                plan_fields["supplier"] = new_name
    if clear_unapproved_reuse and not fields.get("approved"):
        fields.pop("based_on_plan_version", None)
        fields.pop("based_on_approved_at", None)
        fields.pop("reused_answers", None)
        fields.pop("mode", None)


def _rewrite_plan_json(plan_json: str, new_name: str) -> str:
    data = json.loads(plan_json)
    if isinstance(data, dict) and "supplier" in data:
        data["supplier"] = new_name
    return json.dumps(data, ensure_ascii=False)


class SqliteSupplierStore:
    """Reads and mutates supplier data across every table that names a supplier."""

    def __init__(
        self,
        database: _Database,
        forget_session: Callable[[str], None] | None = None,
    ):
        self._db = database
        self._forget_session = forget_session

    def list_summaries(self) -> tuple[SupplierSummary, ...]:
        with self._db.transaction() as connection:
            return self._load_summaries(connection)

    def rename(self, supplier: str, new_name: str) -> SupplierSummary:
        old_key = lookup_key(supplier)
        new_key = lookup_key(new_name)
        with self._db.transaction() as connection:
            names = self._saved_supplier_names(connection)
            if old_key not in names:
                raise SupplierNotFoundError(f"no supplier {supplier!r}")
            if new_key != old_key and new_key in names:
                raise SupplierAlreadyExistsError(f"supplier {new_name!r} already exists")

            self._rename_plans(connection, old_key, new_key, new_name)
            connection.execute(
                "update price_imports set supplier_key = ?, supplier_name = ? "
                "where supplier_key = ?",
                (new_key, new_name, old_key),
            )
            self._rename_markup(connection, old_key, new_key, new_name)
            self._rename_store_links(connection, old_key, new_key)
            # `or replace`: a deleted supplier may have left a presentation under the new name.
            connection.execute(
                "update or replace compared_presentations "
                "set supplier_key = ?, supplier_name = ? where supplier_key = ?",
                (new_key, new_name, old_key),
            )
            self._rename_memories(connection, old_key, new_name)
            self._rename_sessions(connection, old_key, new_name)

            return self._require_summary(connection, new_key)

    def merge(self, source: str, target: str) -> SupplierMerge:
        source_key = lookup_key(source)
        target_key = lookup_key(target)
        with self._db.transaction() as connection:
            names = self._saved_supplier_names(connection)
            if source_key not in names:
                raise SupplierNotFoundError(f"no supplier {source!r}")
            if target_key not in names:
                raise SupplierNotFoundError(f"no supplier {target!r}")
            target_name = names[target_key]

            target_has_plans = (
                connection.execute(
                    "select 1 from plans where supplier_key = ? limit 1", (target_key,)
                ).fetchone()
                is not None
            )
            if target_has_plans:
                connection.execute(
                    "delete from plan_columns where plan_id in "
                    "(select id from plans where supplier_key = ?)",
                    (source_key,),
                )
                connection.execute("delete from plans where supplier_key = ?", (source_key,))
            else:
                self._rename_plans(connection, source_key, target_key, target_name)

            connection.execute(
                "update price_imports set supplier_key = ?, supplier_name = ? "
                "where supplier_key = ?",
                (target_key, target_name, source_key),
            )

            target_has_markup = (
                connection.execute(
                    "select 1 from supplier_markups where supplier_key = ?", (target_key,)
                ).fetchone()
                is not None
            )
            if target_has_markup:
                connection.execute(
                    "delete from supplier_markups where supplier_key = ?", (source_key,)
                )
            else:
                connection.execute(
                    "update supplier_markups set supplier_key = ?, supplier_name = ? "
                    "where supplier_key = ?",
                    (target_key, target_name, source_key),
                )

            connection.execute(
                "insert or ignore into store_links "
                "(supplier_key, url_id, variant, code_key, supplier_code) "
                "select ?, url_id, variant, code_key, supplier_code "
                "from store_links where supplier_key = ?",
                (target_key, source_key),
            )
            connection.execute("delete from store_links where supplier_key = ?", (source_key,))

            # `or ignore` skips the products that already have the target: its presentation stays.
            connection.execute(
                "update or ignore compared_presentations "
                "set supplier_key = ?, supplier_name = ? where supplier_key = ?",
                (target_key, target_name, source_key),
            )
            compared_products_kept = connection.execute(
                "delete from compared_presentations where supplier_key = ?", (source_key,)
            ).rowcount

            self._rename_memories(connection, source_key, target_name)
            self._rename_sessions(
                connection, source_key, target_name, clear_unapproved_reuse=target_has_plans
            )

            return SupplierMerge(
                supplier=self._require_summary(connection, target_key),
                compared_products_kept=compared_products_kept,
            )

    def delete(self, supplier: str) -> None:
        key = lookup_key(supplier)
        with self._db.transaction() as connection:
            names = self._saved_supplier_names(connection)
            if key not in names:
                raise SupplierNotFoundError(f"no supplier {supplier!r}")

            connection.execute(
                "delete from plan_columns where plan_id in "
                "(select id from plans where supplier_key = ?)",
                (key,),
            )
            connection.execute("delete from plans where supplier_key = ?", (key,))
            connection.execute(
                "delete from price_records where import_id in "
                "(select import_id from price_imports where supplier_key = ?)",
                (key,),
            )
            connection.execute(
                "delete from price_import_fx where import_id in "
                "(select import_id from price_imports where supplier_key = ?)",
                (key,),
            )
            connection.execute("delete from price_imports where supplier_key = ?", (key,))
            connection.execute("delete from supplier_markups where supplier_key = ?", (key,))
            connection.execute("delete from store_links where supplier_key = ?", (key,))
            connection.execute("delete from compared_presentations where supplier_key = ?", (key,))

            memory_ids = [
                row[0]
                for row in connection.execute(
                    "select id, supplier_name from memories where supplier_name is not null"
                ).fetchall()
                if lookup_key(row[1]) == key
            ]
            if memory_ids:
                connection.executemany(
                    "delete from memories where id = ?",
                    [(memory_id,) for memory_id in memory_ids],
                )

            session_ids = self._matching_session_ids(connection, key)
            for session_id in session_ids:
                connection.execute("delete from sessions where id = ?", (session_id,))
                if self._forget_session is not None:
                    self._forget_session(session_id)
                    forget = self._forget_session
                    self._db.after_commit(lambda sid=session_id, fn=forget: fn(sid))

    # -- internal helpers -----------------------------------------------------------

    @staticmethod
    def _saved_supplier_names(connection: Connection) -> dict[str, str]:
        names: dict[str, str] = {}
        import_rows = connection.execute(
            "select supplier_key, supplier_name from price_imports "
            "order by imported_at asc, rowid asc"
        ).fetchall()
        for key, name in import_rows:
            names[key] = name
        plan_rows = connection.execute(
            "select p.supplier_key, p.supplier_name "
            "from plans p "
            "inner join ("
            "  select supplier_key, max(version) as max_version "
            "  from plans group by supplier_key"
            ") latest on p.supplier_key = latest.supplier_key and p.version = latest.max_version"
        ).fetchall()
        for key, name in plan_rows:
            names[key] = name
        return names

    def _load_summaries(self, connection: Connection) -> tuple[SupplierSummary, ...]:
        names = self._saved_supplier_names(connection)
        if not names:
            return ()

        plan_counts = {
            row[0]: int(row[1])
            for row in connection.execute(
                "select supplier_key, count(*) from plans group by supplier_key"
            ).fetchall()
        }
        import_stats: dict[str, tuple[int, datetime | None]] = {
            row[0]: (int(row[1]), datetime.fromisoformat(row[2]) if row[2] else None)
            for row in connection.execute(
                "select supplier_key, count(*), max(imported_at) "
                "from price_imports group by supplier_key"
            ).fetchall()
        }
        markups = {
            row[0]: Decimal(row[1])
            for row in connection.execute(
                "select supplier_key, markup_percent from supplier_markups"
            ).fetchall()
        }
        store_link_counts = {
            row[0]: int(row[1])
            for row in connection.execute(
                "select supplier_key, count(*) from store_links group by supplier_key"
            ).fetchall()
        }

        compared_product_counts = {
            row[0]: int(row[1])
            for row in connection.execute(
                "select supplier_key, count(*) from compared_presentations group by supplier_key"
            ).fetchall()
        }

        notes_by_key: dict[str, list[SupplierNote]] = {}
        for mem_id, text, supplier_name, source, created_at, updated_at in connection.execute(
            "select id, text, supplier_name, source, created_at, updated_at "
            "from memories where supplier_name is not null "
            "order by updated_at desc, id desc"
        ).fetchall():
            key = lookup_key(supplier_name)
            if key in names:
                notes_by_key.setdefault(key, []).append(
                    SupplierNote(
                        id=mem_id,
                        text=text,
                        source=source,
                        created_at=datetime.fromisoformat(created_at),
                        updated_at=datetime.fromisoformat(updated_at),
                    )
                )

        session_counts: dict[str, int] = {}
        for (data,) in connection.execute("select data from sessions").fetchall():
            try:
                doc = json.loads(data)
            except json.JSONDecodeError:
                continue
            session_supplier = _session_supplier_name(doc)
            if session_supplier is not None:
                key = lookup_key(session_supplier)
                if key in names:
                    session_counts[key] = session_counts.get(key, 0) + 1

        summaries = []
        for key in sorted(names):
            import_count, last_import_at = import_stats.get(key, (0, None))
            summaries.append(
                SupplierSummary(
                    name=names[key],
                    last_import_at=last_import_at,
                    import_count=import_count,
                    plan_versions=plan_counts.get(key, 0),
                    markup_percent=markups.get(key),
                    store_links_count=store_link_counts.get(key, 0),
                    notes=tuple(notes_by_key.get(key, ())),
                    sessions_count=session_counts.get(key, 0),
                    compared_products_count=compared_product_counts.get(key, 0),
                )
            )
        return tuple(summaries)

    def _require_summary(self, connection: Connection, key: str) -> SupplierSummary:
        for summary in self._load_summaries(connection):
            if lookup_key(summary.name) == key:
                return summary
        raise SupplierNotFoundError(f"no supplier for key {key!r}")

    @staticmethod
    def _rename_plans(
        connection: Connection, old_key: str, new_key: str, new_name: str
    ) -> None:
        rows = connection.execute(
            "select id, plan_json from plans where supplier_key = ?", (old_key,)
        ).fetchall()
        for plan_id, plan_json in rows:
            connection.execute(
                "update plans set supplier_key = ?, supplier_name = ?, plan_json = ? "
                "where id = ?",
                (new_key, new_name, _rewrite_plan_json(plan_json, new_name), plan_id),
            )

    @staticmethod
    def _rename_markup(
        connection: Connection, old_key: str, new_key: str, new_name: str
    ) -> None:
        if old_key == new_key:
            connection.execute(
                "update supplier_markups set supplier_name = ? where supplier_key = ?",
                (new_name, old_key),
            )
            return
        connection.execute(
            "delete from supplier_markups where supplier_key = ?", (new_key,)
        )
        connection.execute(
            "update supplier_markups set supplier_key = ?, supplier_name = ? "
            "where supplier_key = ?",
            (new_key, new_name, old_key),
        )

    @staticmethod
    def _rename_store_links(connection: Connection, old_key: str, new_key: str) -> None:
        if old_key == new_key:
            return
        connection.execute(
            "insert or replace into store_links "
            "(supplier_key, url_id, variant, code_key, supplier_code) "
            "select ?, url_id, variant, code_key, supplier_code "
            "from store_links where supplier_key = ?",
            (new_key, old_key),
        )
        connection.execute("delete from store_links where supplier_key = ?", (old_key,))

    @staticmethod
    def _rename_memories(connection: Connection, old_key: str, new_name: str) -> None:
        ids = [
            row[0]
            for row in connection.execute(
                "select id, supplier_name from memories where supplier_name is not null"
            ).fetchall()
            if lookup_key(row[1]) == old_key
        ]
        if ids:
            connection.executemany(
                "update memories set supplier_name = ? where id = ?",
                [(new_name, mem_id) for mem_id in ids],
            )

    @staticmethod
    def _rename_sessions(
        connection: Connection,
        old_key: str,
        new_name: str,
        *,
        clear_unapproved_reuse: bool = False,
    ) -> None:
        for session_id, data in connection.execute("select id, data from sessions").fetchall():
            try:
                doc = json.loads(data)
            except json.JSONDecodeError:
                continue
            session_supplier = _session_supplier_name(doc)
            if session_supplier is not None and lookup_key(session_supplier) == old_key:
                _rename_session_doc(
                    doc, new_name, clear_unapproved_reuse=clear_unapproved_reuse
                )
                connection.execute(
                    "update sessions set data = ? where id = ?",
                    (json.dumps(doc, ensure_ascii=False, separators=(",", ":")), session_id),
                )

    @staticmethod
    def _matching_session_ids(connection: Connection, key: str) -> list[str]:
        matched: list[str] = []
        for session_id, data in connection.execute("select id, data from sessions").fetchall():
            try:
                doc = json.loads(data)
            except json.JSONDecodeError:
                continue
            session_supplier = _session_supplier_name(doc)
            if session_supplier is not None and lookup_key(session_supplier) == key:
                matched.append(session_id)
        return matched
