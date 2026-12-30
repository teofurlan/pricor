"""Tests for `ManageSuppliers` and `SqliteSupplierStore` (issue #191)."""

from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pricor.comparison.adapters.sqlite_comparison_store import SqliteComparedProductStore
from pricor.domain.contract import ContractRecord, TargetField
from pricor.domain.fx import FxSnapshot
from pricor.domain.plan import (
    ColumnRef,
    Constant,
    ImportPlan,
    NormalizeText,
    ParseNumber,
    Rounding,
)
from pricor.domain.profile import SheetProfile
from pricor.domain.store_match import StoreLink
from pricor.domain.supplier_comparison import ComparedProduct, Presentation, Unit
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.importing.ports.plan_repository import ColumnFingerprint, SheetFingerprint
from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.memory.ports.memory import Memory
from pricor.shared.application.errors import InvalidInputError
from pricor.shared.ports.import_session import ImportSession
from pricor.shared.ports.output_format import OutputFormat, Pricing
from pricor.shared.ports.price_history import ImportedRecord
from pricor.suppliers.adapters.sqlite_supplier_store import SqliteSupplierStore
from pricor.suppliers.application.manage_suppliers import ManageSuppliers
from pricor.suppliers.ports.supplier_store import (
    SupplierAlreadyExistsError,
    SupplierNotFoundError,
)


def _sample_plan(supplier: str) -> ImportPlan:
    return ImportPlan(
        contract_version="1",
        engine_version="1",
        supplier=supplier,
        steps=(
            NormalizeText(ColumnRef(0, "Codigo"), TargetField.SUPPLIER_CODE),
            NormalizeText(ColumnRef(1, "Descripcion"), TargetField.DESCRIPTION),
            ParseNumber(ColumnRef(2, "Precio"), ".", ","),
            Constant(TargetField.CURRENCY, "ARS"),
        ),
        rounding=Rounding(2, "half_up"),
    )


def _fingerprint() -> SheetFingerprint:
    return SheetFingerprint(
        sheet_name="Hoja1",
        header_row=0,
        columns=(
            ColumnFingerprint(0, "Codigo", "text"),
            ColumnFingerprint(1, "Descripcion", "text"),
            ColumnFingerprint(2, "Precio", "number"),
        ),
    )


def _record(code: str, cost: str) -> ImportedRecord:
    return ImportedRecord(
        row_number=2,
        record=ContractRecord(
            supplier_code=code,
            description=f"Producto {code}",
            unit_cost_net=Decimal(cost),
            currency="ARS",
        ),
    )


def _session(session_id: str, supplier_name: str, *, approved: bool = False) -> ImportSession:
    plan = _sample_plan(supplier_name)
    return ImportSession(
        id=session_id,
        supplier_name=supplier_name,
        file_name="lista.xlsx",
        sheet_name="Hoja1",
        language="es",
        rows=(("Codigo", "Descripcion", "Precio"), ("A1", "Tornillo", "100")),
        profile=SheetProfile(0, 1.0, False, (), (), ()),
        header_confirmed=True,
        plan=plan,
        approved=approved,
        approved_plan=plan if approved else None,
    )


def _memory(memory_id: str, text: str, supplier_name: str | None, at: datetime) -> Memory:
    return Memory(
        id=memory_id,
        text=text,
        supplier_name=supplier_name,
        source="user_note",
        created_at=at,
        updated_at=at,
    )


def _setup_db():
    db = SqliteDatabase(":memory:")
    memories = SqliteMemoryStore(db, embedding_model="test-embed")
    store = SqliteSupplierStore(db, forget_session=db.sessions.forget)
    use_case = ManageSuppliers(store, db.output_format)
    return db, memories, use_case


def _seed_supplier(
    db: SqliteDatabase,
    memories: SqliteMemoryStore,
    name: str,
    *,
    import_id: str,
    at: datetime,
    markup: Decimal | None = None,
    links: list[tuple[str, str, tuple[tuple[str, str], ...]]] | None = None,
    note_texts: list[tuple[str, str]] | None = None,
    session_id: str | None = None,
    with_fx: bool = False,
) -> None:
    db.plans.save(name, _sample_plan(name), _fingerprint(), at)
    fx = (
        FxSnapshot(
            rate=Decimal("1000"),
            rate_type="oficial",
            side="venta",
            source="dolarapi",
            quoted_at=at,
            from_currency="USD",
            to_currency="ARS",
            stale=False,
        )
        if with_fx
        else None
    )
    db.history.record_import(import_id, name, at, [_record("A1", "100.00")], fx=fx)
    if markup is not None:
        db.supplier_markups.save(name, markup)
    if links:
        for code, url_id, variant in links:
            db.store_links.replace(name, code, [(url_id, variant)])
    if note_texts:
        for mem_id, text in note_texts:
            memories.add(_memory(mem_id, text, name, at), [0.1, 0.2])
    if session_id:
        db.sessions.add(_session(session_id, name, approved=True))


def test_list_returns_saved_suppliers_with_last_list_markup_notes_and_counts():
    db, memories, use_case = _setup_db()
    db.output_format.save(
        OutputFormat(
            name="Tienda",
            state="ready",
            columns=(),
            pricing=Pricing(markup_percent=Decimal("40")),
        )
    )
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 10, 15, 30, tzinfo=UTC)
    _seed_supplier(
        db,
        memories,
        "Ferretería Norte",
        import_id="imp-1",
        at=t1,
        markup=Decimal("35.5"),
        links=[("A1", "prod-1", (("Talle", "M"),))],
        note_texts=[("m1", "Trae IVA incluido")],
        session_id="sess-1",
    )
    db.plans.save("Ferretería Norte", _sample_plan("Ferretería Norte"), _fingerprint(), t2)
    db.history.record_import("imp-2", "Ferretería Norte", t2, [_record("A1", "120.00")])
    _seed_supplier(db, memories, "Acero Sur", import_id="imp-3", at=t1)
    memories.add(_memory("m-general", "Redondear siempre a 100", None, t2), [0.3, 0.4])

    overview = use_case.list()

    assert overview.store_markup_percent == Decimal("40")
    assert [s.name for s in overview.suppliers] == ["Acero Sur", "Ferretería Norte"]
    norte = overview.suppliers[1]
    assert norte.last_import_at == t2
    assert norte.import_count == 2
    assert norte.plan_versions == 2
    assert norte.markup_percent == Decimal("35.5")
    assert norte.store_links_count == 1
    assert norte.sessions_count == 1
    assert [n.text for n in norte.notes] == ["Trae IVA incluido"]
    sur = overview.suppliers[0]
    assert sur.markup_percent is None
    assert sur.notes == ()


def test_rename_updates_all_tables_and_preserves_general_notes():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    _seed_supplier(
        db,
        memories,
        "Acero Sur",
        import_id="imp-1",
        at=t1,
        markup=Decimal("25"),
        links=[("A1", "prod-1", ())],
        note_texts=[("m1", "Lista en dólares")],
        session_id="sess-1",
    )
    memories.add(_memory("m-gen", "Nota general", None, t1), [0.1, 0.2])

    renamed = use_case.rename("Acero Sur", "  Acero del Sur  ")

    assert renamed.name == "Acero del Sur"
    assert renamed.import_count == 1
    assert renamed.markup_percent == Decimal("25")
    assert renamed.store_links_count == 1
    assert [n.text for n in renamed.notes] == ["Lista en dólares"]
    assert db.plans.list_suppliers() == ("Acero del Sur",)
    assert db.plans.latest_for("Acero Sur") is None
    latest = db.plans.latest_for("Acero del Sur")
    assert latest is not None
    assert latest.plan.supplier == "Acero del Sur"
    assert db.supplier_markups.get("Acero Sur") is None
    assert db.supplier_markups.get("Acero del Sur") == Decimal("25")
    assert db.store_links.list("Acero Sur") == ()
    assert db.store_links.list("Acero del Sur") == (StoreLink("A1", "prod-1", ()),)
    assert db.history.imports_for("Acero Sur") == ()
    assert len(db.history.imports_for("Acero del Sur")) == 1
    loaded_session = db.sessions.get("sess-1")
    assert loaded_session.supplier_name == "Acero del Sur"
    assert loaded_session.plan is not None and loaded_session.plan.supplier == "Acero del Sur"
    assert (
        loaded_session.approved_plan is not None
        and loaded_session.approved_plan.supplier == "Acero del Sur"
    )
    by_id = {m.id: m for m in memories.list()}
    assert by_id["m1"].supplier_name == "Acero del Sur"
    assert by_id["m-gen"].supplier_name is None


def test_rename_allows_case_only_change_and_rejects_collision_with_existing_supplier():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)
    _seed_supplier(db, memories, "acero sur", import_id="imp-1", at=t1, note_texts=[("m1", "Nota")])
    _seed_supplier(db, memories, "Distribuidora Norte", import_id="imp-2", at=t1)

    renamed = use_case.rename("acero sur", "Acero Sur")
    assert renamed.name == "Acero Sur"
    assert db.plans.list_suppliers() == ("Acero Sur", "Distribuidora Norte")
    assert memories.get("m1").supplier_name == "Acero Sur"

    with pytest.raises(SupplierAlreadyExistsError):
        use_case.rename("Acero Sur", "distribuidora norte")

    with pytest.raises(SupplierNotFoundError):
        use_case.rename("No Existe", "Nuevo")

    with pytest.raises(InvalidInputError):
        use_case.rename("Acero Sur", "   ")


def test_merge_combines_history_and_notes_with_target_winning_conflicts():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    t2 = datetime(2026, 12, 10, 10, 0, tzinfo=UTC)
    _seed_supplier(
        db,
        memories,
        "Acero Sur Duplicado",
        import_id="imp-src",
        at=t2,
        markup=Decimal("50"),
        links=[
            ("SRC-CONFLICT", "shared-url", ()),
            ("SRC-ONLY", "src-only-url", ()),
        ],
        note_texts=[("m-src", "Nota del duplicado")],
        session_id="sess-src",
    )
    _seed_supplier(
        db,
        memories,
        "Acero Sur",
        import_id="imp-tgt",
        at=t1,
        markup=Decimal("30"),
        links=[("TGT-WINS", "shared-url", ())],
        note_texts=[("m-tgt", "Nota del principal")],
        session_id="sess-tgt",
    )

    merged = use_case.merge("Acero Sur Duplicado", "Acero Sur").supplier

    assert merged.name == "Acero Sur"
    assert merged.import_count == 2
    assert merged.last_import_at == t2
    assert merged.plan_versions == 1  # target's plan kept; source's plan dropped
    assert merged.markup_percent == Decimal("30")  # target's markup wins
    assert merged.store_links_count == 2  # target link kept + non-conflicting source link inherited
    assert {n.text for n in merged.notes} == {"Nota del duplicado", "Nota del principal"}
    assert db.plans.list_suppliers() == ("Acero Sur",)
    links_by_url = {link.url_id: link.supplier_code for link in db.store_links.list("Acero Sur")}
    assert links_by_url == {"shared-url": "TGT-WINS", "src-only-url": "SRC-ONLY"}
    assert db.sessions.get("sess-src").supplier_name == "Acero Sur"
    assert db.sessions.get("sess-tgt").supplier_name == "Acero Sur"


def test_merge_inherits_source_markup_when_target_has_none_and_rejects_self_merge():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    _seed_supplier(db, memories, "Dup", import_id="imp-1", at=t1, markup=Decimal("42"))
    _seed_supplier(db, memories, "Main", import_id="imp-2", at=t1, markup=None)

    merged = use_case.merge("Dup", "Main").supplier
    assert merged.markup_percent == Decimal("42")
    assert db.supplier_markups.get("Main") == Decimal("42")
    assert db.supplier_markups.get("Dup") is None

    with pytest.raises(InvalidInputError):
        use_case.merge("Main", "main")

    with pytest.raises(SupplierNotFoundError):
        use_case.merge("Fantasma", "Main")


def test_merge_clears_reuse_plan_reference_on_unapproved_source_session():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    _seed_supplier(db, memories, "Dup", import_id="imp-1", at=t1)
    _seed_supplier(db, memories, "Main", import_id="imp-2", at=t1)
    unapproved = _session("sess-draft", "Dup", approved=False)
    unapproved.mode = "reuse"
    unapproved.based_on_plan_version = 1
    unapproved.based_on_approved_at = t1.isoformat()
    db.sessions.add(unapproved)

    use_case.merge("Dup", "Main")

    reloaded = db.sessions.get("sess-draft")
    assert reloaded.supplier_name == "Main"
    assert reloaded.mode == "first_import"
    assert reloaded.based_on_plan_version is None
    assert reloaded.based_on_approved_at is None


def test_delete_removes_all_associated_data_and_keeps_general_notes_and_others():
    db, memories, use_case = _setup_db()
    t1 = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    _seed_supplier(
        db,
        memories,
        "Acero Sur",
        import_id="imp-1",
        at=t1,
        markup=Decimal("25"),
        links=[("A1", "prod-1", ())],
        note_texts=[("m-sur", "Nota de Acero Sur")],
        session_id="sess-sur",
        with_fx=True,
    )
    # Warm the session LRU caches before deleting
    assert db.sessions.get("sess-sur").supplier_name == "Acero Sur"
    _seed_supplier(
        db,
        memories,
        "Ferretería Norte",
        import_id="imp-2",
        at=t1,
        markup=Decimal("30"),
        note_texts=[("m-norte", "Nota de Norte")],
        session_id="sess-norte",
    )
    memories.add(_memory("m-gen", "Nota general de la tienda", None, t1), [0.5, 0.6])

    use_case.delete("Acero Sur")

    assert db.plans.list_suppliers() == ("Ferretería Norte",)
    assert db.plans.latest_for("Acero Sur") is None
    assert db.history.imports_for("Acero Sur") == ()
    assert db.supplier_markups.get("Acero Sur") is None
    assert db.store_links.list("Acero Sur") == ()
    remaining_memories = {m.id for m in memories.list()}
    assert remaining_memories == {"m-norte", "m-gen"}
    assert db.sessions.get("sess-norte").supplier_name == "Ferretería Norte"
    with pytest.raises(Exception):
        db.sessions.get("sess-sur")
    with db.transaction() as conn:
        assert conn.execute("select count(*) from price_records where import_id = 'imp-1'").fetchone()[0] == 0
        assert conn.execute("select count(*) from price_import_fx where import_id = 'imp-1'").fetchone()[0] == 0
        assert conn.execute("select count(*) from session_rows where session_id = 'sess-sur'").fetchone()[0] == 0
        assert conn.execute("select count(*) from session_approved_results where session_id = 'sess-sur'").fetchone()[0] == 0

    with pytest.raises(SupplierNotFoundError):
        use_case.delete("Acero Sur")


def _presentation(supplier: str, code: str) -> Presentation:
    return Presentation(supplier, code, f"Producto {code}", Decimal("1"), Unit.PIECE)


def _setup_compared(*suppliers: str):
    db, memories, use_case = _setup_db()
    at = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
    for number, name in enumerate(suppliers):
        _seed_supplier(db, memories, name, import_id=f"imp-{number}", at=at)
    return use_case, SqliteComparedProductStore(db)


def test_summary_counts_the_compared_products_a_supplier_is_in():
    use_case, compared = _setup_compared("Dup", "Main", "Otro")
    compared.add(ComparedProduct("p1", "Tornillo", (_presentation("Dup", "D1"), _presentation("Main", "M1"))))
    compared.add(ComparedProduct("p2", "Clavo", (_presentation("Dup", "D2"),)))

    counts = {item.name: item.compared_products_count for item in use_case.list().suppliers}

    assert counts == {"Dup": 2, "Main": 1, "Otro": 0}


def test_rename_keeps_the_presentations_and_their_place():
    use_case, compared = _setup_compared("Acero Sur", "Main")
    compared.add(
        ComparedProduct("p1", "Tornillo", (_presentation("Acero Sur", "A1"), _presentation("Main", "M1")))
    )

    renamed = use_case.rename("acero sur", "Acero del Sur")

    assert renamed.compared_products_count == 1
    assert compared.get("p1").presentations == (
        _presentation("Acero del Sur", "A1"),
        _presentation("Main", "M1"),
    )
    # The new name also reaches them when only its case changes.
    use_case.rename("Acero del Sur", "ACERO DEL SUR")
    assert compared.get("p1").presentations[0] == _presentation("ACERO DEL SUR", "A1")


def test_rename_replaces_what_a_deleted_supplier_of_that_name_left_behind():
    # Before presentations followed their supplier, deleting one left them in the product.
    use_case, compared = _setup_compared("Acero Sur")
    compared.add(
        ComparedProduct(
            "p1", "Tornillo", (_presentation("Acero Sur", "A1"), _presentation("Borrado", "B1"))
        )
    )

    use_case.rename("Acero Sur", "Borrado")

    assert compared.get("p1").presentations == (_presentation("Borrado", "A1"),)


def test_merge_moves_the_presentations_and_the_target_keeps_its_own():
    use_case, compared = _setup_compared("Dup", "Main", "Otro")
    compared.add(
        ComparedProduct("shared", "Tornillo", (_presentation("Dup", "D1"), _presentation("Main", "M1")))
    )
    compared.add(
        ComparedProduct("moved", "Clavo", (_presentation("Dup", "D2"), _presentation("Otro", "O2")))
    )

    result = use_case.merge("dup", "Main")

    assert result.supplier.name == "Main"
    assert result.supplier.compared_products_count == 2
    assert result.compared_products_kept == 1
    assert compared.get("shared").presentations == (_presentation("Main", "M1"),)
    assert compared.get("moved").presentations == (
        _presentation("Main", "D2"),
        _presentation("Otro", "O2"),
    )


def test_merge_without_shared_products_reports_none_kept():
    use_case, compared = _setup_compared("Dup", "Main")
    compared.add(ComparedProduct("p1", "Clavo", (_presentation("Dup", "D2"),)))

    assert use_case.merge("Dup", "Main").compared_products_kept == 0


def test_delete_removes_only_the_presentations_of_that_supplier():
    use_case, compared = _setup_compared("Dup", "Main")
    compared.add(
        ComparedProduct("p1", "Tornillo", (_presentation("Dup", "D1"), _presentation("Main", "M1")))
    )

    use_case.delete("Dup")

    assert compared.get("p1").presentations == (_presentation("Main", "M1"),)
