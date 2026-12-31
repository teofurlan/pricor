from copy import deepcopy
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.shared.application.errors import EmbedderUnavailableError, InvalidInputError
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.importing.application.cascade import ClassifierStage
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.domain.contract import ContractRecord
from pricor.assistant.ports.assistant import (
    AssistantDraft,
    AssistantQueryPlan,
    AssistantRequestContext,
    AssistantTurn,
)
from pricor.importing.ports.import_session_repository import SessionNotFoundError
from pricor.shared.ports.model_errors import ModelUnavailableError
from pricor.shared.ports.price_history import ImportedRecord

from .fakes import FakeClassifier
from .test_manage_memory import FakeEmbedder
from pricor.domain.roles import ColumnRole as R


class StubAssistantModel:
    def __init__(self, plan: AssistantQueryPlan, draft: AssistantDraft):
        self.next_plan = plan
        self.next_draft = draft
        self.plan_calls = []
        self.answer_calls = []

    def plan(self, context, message, history=()):
        self.plan_calls.append((context, message, history))
        return self.next_plan

    def answer(self, context, message, facts, history=()):
        self.answer_calls.append((context, message, facts, history))
        return self.next_draft


ROLES = {
    "Code": (R.CODE, 0.99),
    "Description": (R.DESCRIPTION, 0.99),
    "Price": (R.COST_PRICE, 0.99),
}


def _write_csv(tmp_path, name, lines):
    path = tmp_path / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _setup_workspace(tmp_path, clock=None):
    db = SqliteDatabase(tmp_path / "pricor.sqlite")
    embedder = FakeEmbedder()
    memory = ManageMemory(SqliteMemoryStore(db, embedder.model), embedder, db.sessions.get)
    imports = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        db.sessions,
        [ClassifierStage("fake", FakeClassifier(ROLES))],
        plans=db.plans,
        approvals=db,
        memory=memory,
        clock=clock,
    )
    reports = ReportPriceChanges(imports.get, db.history)
    return db, imports, reports, memory


def _complete_import(imports, csv_path, supplier="Acme"):
    session = imports.start(csv_path, supplier, language="es")
    answers = {
        "price_includes_vat": "no",
        "currency": "ARS",
        "number_format": "decimal_point",
    }
    while session.questions:
        question = session.questions[0]
        token = answers.get(question.id.value, question.options[0].token)
        session = imports.answer(session.id, question.id.value, token)
    return session


def test_unconfigured_model_raises_model_unavailable(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    use_case = AskAssistant(None, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    with pytest.raises(ModelUnavailableError, match="not configured"):
        use_case.execute(AssistantRequestContext(screen="home", language="es"), "Help")


@pytest.mark.parametrize(
    "context,message,history",
    [
        (AssistantRequestContext(screen="home", language="fr"), "Hi", ()),
        (AssistantRequestContext(screen="unknown", language="es"), "Hi", ()),  # type: ignore[arg-type]
        (AssistantRequestContext(screen="home", language="es"), "   ", ()),
        (AssistantRequestContext(screen="home", language="es"), "x" * 501, ()),
        (
            AssistantRequestContext(screen="home", language="es"),
            "Hi",
            tuple(AssistantTurn("user", "hi") for _ in range(7)),
        ),
        (
            AssistantRequestContext(screen="home", language="es"),
            "Hi",
            (AssistantTurn("user", "x" * 1501),),
        ),
    ],
)
def test_invalid_inputs_rejected_before_model(context, message, history):
    model = StubAssistantModel(AssistantQueryPlan("general"), AssistantDraft("ok", ()))
    use_case = AskAssistant(model)
    with pytest.raises(InvalidInputError):
        use_case.execute(context, message, history)
    assert model.plan_calls == []


def test_unknown_session_id_raises_not_found(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    model = StubAssistantModel(AssistantQueryPlan("guide_step"), AssistantDraft("ok", ()))
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    with pytest.raises(SessionNotFoundError):
        use_case.execute(AssistantRequestContext(screen="preview", language="es", session_id="missing"), "Help")
    assert model.plan_calls == []


def test_guide_step_collects_session_status_and_strips_hallucinated_citations(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    csv_path = _write_csv(tmp_path, "acme.csv", ["Code,Description,Price", "A1,Bolt,100", "A2,Nut,200"])
    session = imports.start(csv_path, "Acme", language="es")
    snapshot_before = deepcopy(db.sessions.get(session.id))

    model = StubAssistantModel(
        AssistantQueryPlan(intent="guide_step"),
        AssistantDraft("Responde las preguntas pendientes.", ("C1", "C99", "C1")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    reply = use_case.execute(
        AssistantRequestContext(screen="questions", language="es", session_id=session.id),
        "¿Qué tengo que hacer ahora?",
    )

    assert reply.reply == "Responde las preguntas pendientes."
    # Duplicate and hallucinated citation IDs are strictly stripped.
    assert [c.id for c in reply.citations] == ["C1"]
    assert reply.citations[0].kind == "screen_guide"
    assert reply.citations[0].session_id == session.id
    facts = model.answer_calls[0][2]
    assert facts[0].data["session"]["status"] == "questions_pending"
    assert len(facts[0].data["session"]["pending_questions"]) >= 1
    # Read-only guarantee: session state untouched.
    assert db.sessions.get(session.id) == snapshot_before


def test_session_rows_inspects_rejected_rows_and_specific_row_number(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    csv_path = _write_csv(
        tmp_path,
        "acme.csv",
        ["Code,Description,Price", "A1,Bolt,100", "A2,Broken,not_a_price", "A3,Nut,250"],
    )
    session = _complete_import(imports, csv_path, "Acme")

    model = StubAssistantModel(
        AssistantQueryPlan(intent="session_rows", row_number=3, only_rejected=True),
        AssistantDraft("La fila 3 fue rechazada porque el precio no es numérico.", ("C2",)),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    reply = use_case.execute(
        AssistantRequestContext(screen="preview", language="es", session_id=session.id),
        "¿Por qué se rechazó la fila 3?",
    )

    facts = model.answer_calls[0][2]
    assert facts[0].data["session"]["accepted_count"] == 2
    assert facts[0].data["session"]["rejected_count"] == 1
    row_facts = [f for f in facts if f.citation.kind == "session_row"]
    assert len(row_facts) == 1
    assert row_facts[0].citation.row_number == 3
    assert row_facts[0].data["status"] == "rejected"
    assert reply.citations[0].row_number == 3


def test_product_history_computes_deterministic_deltas_and_falls_back_across_suppliers(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    db.history.record_import(
        "imp-1",
        "Beta",
        datetime(2026, 1, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("B-10", "Hammer 500g", Decimal("100.00"), "ARS"))],
    )
    db.history.record_import(
        "imp-2",
        "Beta",
        datetime(2026, 2, 10, tzinfo=UTC),
        [ImportedRecord(4, ContractRecord("B-10", "Hammer 500g", Decimal("125.00"), "ARS"))],
    )

    model = StubAssistantModel(
        AssistantQueryPlan(intent="product_history", product_query="Hammer"),
        AssistantDraft("Beta vende Hammer 500g a 125.00 ARS (+25.00%).", ("C2", "C3")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    # Ask while scoped to another supplier ("Acme"): must fall back to all suppliers and find Beta.
    reply = use_case.execute(
        AssistantRequestContext(screen="home", language="es", supplier_name="Acme"),
        "¿Quién vende Hammer y cuánto subió?",
    )

    facts = model.answer_calls[0][2]
    price_facts = [f for f in facts if f.citation.kind == "price_record"]
    assert len(price_facts) == 2
    newest = price_facts[0]
    assert newest.citation.supplier_name == "Beta"
    assert newest.citation.row_number == 4
    assert newest.data["record"]["unit_cost_net"] == "125.00"
    assert newest.data["previous_cost"] == "100.00"
    assert newest.data["change"] == "25.00"
    assert newest.data["change_pct"] == "25.00"
    assert len(reply.citations) == 2


def test_price_changes_uses_report_price_changes_deterministically(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    v1 = _write_csv(tmp_path, "acme_v1.csv", ["Code,Description,Price", "A1,Bolt,100", "A2,Nut,200"])
    s1 = _complete_import(imports, v1, "Acme")
    imports.approve(s1.id)

    v2 = _write_csv(tmp_path, "acme_v2.csv", ["Code,Description,Price", "A1,Bolt,150", "A2,Nut,180", "A3,Washer,50"])
    s2 = _complete_import(imports, v2, "Acme")

    model = StubAssistantModel(
        AssistantQueryPlan(intent="price_changes"),
        AssistantDraft("Subió A1 un 50% (anomalía), bajó A2 un 10% y apareció A3.", ("C2", "C3")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    reply = use_case.execute(
        AssistantRequestContext(screen="preview", language="es", session_id=s2.id),
        "¿Qué cambió respecto de la lista anterior?",
    )

    facts = model.answer_calls[0][2]
    report_summary = next(f for f in facts if "increases" in f.data)
    assert report_summary.data["increases"] == 1
    assert report_summary.data["decreases"] == 1
    assert report_summary.data["anomalies"] == 1
    assert report_summary.data["new_products"] == 1
    bolt_fact = next(f for f in facts if f.data.get("supplier_code") == "A1")
    assert bolt_fact.data["change_pct"] == "50.00"
    assert bolt_fact.data["anomaly"] is True
    assert [c.id for c in reply.citations] == ["C2", "C3"]


def test_plan_or_memory_gathers_plan_and_falls_back_when_embedder_unavailable(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    v1 = _write_csv(tmp_path, "acme_v1.csv", ["Code,Description,Price", "A1,Bolt,100"])
    s1 = _complete_import(imports, v1, "Acme")
    imports.approve(s1.id)
    saved = memory.create_note("Acme aplica 10% de descuento contado", supplier_name="Acme")

    # Simulate an embedder outage during search: saved notes must still be retrieved deterministically.
    class BrokenEmbedderMemory:
        def relevant(self, query, k):
            raise EmbedderUnavailableError("embedder down")

        def list(self):
            return memory.list()

    model = StubAssistantModel(
        AssistantQueryPlan(intent="plan_or_memory", supplier_query="Acme"),
        AssistantDraft("Acme tiene plan v1 y una nota de descuento.", ("C2", "C3")),
    )
    use_case = AskAssistant(
        model,
        imports.get,
        history=db.history,
        plans=db.plans,
        reports=reports,
        memory=BrokenEmbedderMemory(),  # type: ignore[arg-type]
    )
    reply = use_case.execute(
        AssistantRequestContext(screen="memory", language="es"),
        "¿Qué reglas y notas tengo guardadas para Acme?",
    )

    facts = model.answer_calls[0][2]
    kinds = [f.citation.kind for f in facts]
    assert "plan" in kinds
    assert "memory" in kinds
    mem_fact = next(f for f in facts if f.citation.kind == "memory")
    assert mem_fact.citation.memory_id == saved.id
    assert len(reply.citations) == 2


def test_product_history_expands_full_code_history_when_description_changes(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    db.history.record_import(
        "imp-1",
        "Beta",
        datetime(2026, 1, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Martillo", Decimal("100.00"), "ARS"))],
    )
    db.history.record_import(
        "imp-2",
        "Beta",
        datetime(2026, 2, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Herramienta manual", Decimal("150.00"), "ARS"))],
    )
    db.history.record_import(
        "imp-3",
        "Beta",
        datetime(2026, 3, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Martillo", Decimal("200.00"), "ARS"))],
    )

    model = StubAssistantModel(
        AssistantQueryPlan(intent="product_history", product_query="Martillo"),
        AssistantDraft("X7 pasó de 150 a 200 ARS (+33.33%).", ("C2", "C3", "C4")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(
        AssistantRequestContext(screen="home", language="es"),
        "¿Cómo evolucionó el precio de Martillo?",
    )

    facts = [f for f in model.answer_calls[0][2] if f.citation.kind == "price_record"]
    assert [f.data["import_id"] for f in facts] == ["imp-3", "imp-2", "imp-1"]
    assert facts[0].data["previous_cost"] == "150.00"
    assert facts[0].data["change"] == "50.00"
    assert facts[0].data["change_pct"] == "33.33"
    assert facts[1].data["previous_cost"] == "100.00"
    assert facts[1].data["change"] == "50.00"
    assert facts[1].data["change_pct"] == "50.00"


def test_product_history_skips_deltas_for_duplicate_codes_within_same_import(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    db.history.record_import(
        "imp-1",
        "Beta",
        datetime(2026, 1, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Martillo", Decimal("100.00"), "ARS"))],
    )
    db.history.record_import(
        "imp-2",
        "Beta",
        datetime(2026, 2, 10, tzinfo=UTC),
        [
            ImportedRecord(2, ContractRecord("X7", "Martillo A", Decimal("150.00"), "ARS")),
            ImportedRecord(3, ContractRecord("X7", "Martillo B", Decimal("200.00"), "ARS")),
        ],
    )
    db.history.record_import(
        "imp-3",
        "Beta",
        datetime(2026, 3, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Martillo", Decimal("250.00"), "ARS"))],
    )
    db.history.record_import(
        "imp-4",
        "Beta",
        datetime(2026, 4, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X7", "Martillo", Decimal("300.00"), "ARS"))],
    )

    model = StubAssistantModel(
        AssistantQueryPlan(intent="product_history", product_query="X7"),
        AssistantDraft("Historial de X7.", ("C2",)),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(AssistantRequestContext(screen="home", language="es"), "¿Cuánto salió X7?")

    facts = [f for f in model.answer_calls[0][2] if f.citation.kind == "price_record"]
    by_import = {}
    for f in facts:
        by_import.setdefault(f.data["import_id"], []).append(f.data)

    # imp-4 vs imp-3: both unique -> valid delta.
    assert by_import["imp-4"][0]["previous_cost"] == "250.00"
    assert by_import["imp-4"][0]["change_pct"] == "20.00"
    # imp-3 follows ambiguous imp-2 -> no delta fabricated across ambiguous boundary.
    assert "previous_cost" not in by_import["imp-3"][0]
    assert "change_pct" not in by_import["imp-3"][0]
    # imp-2 had two rows for X7 -> marked ambiguous, no intra-import delta.
    assert len(by_import["imp-2"]) == 2
    for item in by_import["imp-2"]:
        assert item["ambiguous_in_import"] is True
        assert "previous_cost" not in item
        assert "change_pct" not in item


def test_price_changes_respects_explicit_supplier_query_over_active_session(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    # Active session belongs to Acme and is not even ready_for_preview yet.
    acme_csv = _write_csv(tmp_path, "acme.csv", ["Code,Description,Price", "A1,Bolt,100"])
    acme_session = imports.start(acme_csv, "Acme", language="es")

    db.history.record_import(
        "beta-1",
        "Beta",
        datetime(2026, 1, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("B1", "Paint", Decimal("100.00"), "ARS"))],
    )
    db.history.record_import(
        "beta-2",
        "Beta",
        datetime(2026, 2, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("B1", "Paint", Decimal("140.00"), "ARS"))],
    )

    model = StubAssistantModel(
        AssistantQueryPlan(intent="price_changes", supplier_query="Beta"),
        AssistantDraft("En Beta subió B1 un 40%.", ("C2", "C3")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(
        AssistantRequestContext(screen="questions", language="es", session_id=acme_session.id),
        "¿Qué cambió en la última lista de Beta?",
    )

    facts = model.answer_calls[0][2]
    report_summary = next(f for f in facts if "increases" in f.data)
    assert report_summary.data["supplier_name"] == "Beta"
    assert report_summary.data["increases"] == 1
    assert report_summary.data["anomalies"] == 1


def test_price_changes_uses_same_session_snapshot_across_facts_and_comparison(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    v1 = _write_csv(tmp_path, "acme_v1.csv", ["Code,Description,Price", "A1,Bolt,100", "A2,Nut,200"])
    s1 = _complete_import(imports, v1, "Acme")
    imports.approve(s1.id)

    v2 = _write_csv(tmp_path, "acme_v2.csv", ["Code,Description,Price", "A1,Bolt,120", "A2,Nut,220"])
    s2 = _complete_import(imports, v2, "Acme")

    # Simulate another tab ignoring row 3 (A2) during the model's `plan()` call.
    class MutatingDuringPlanModel(StubAssistantModel):
        def plan(self, context, message, history=()):
            imports.resolve_rows(s2.id, "ignore_row", row_number=3)
            return super().plan(context, message, history)

    model = MutatingDuringPlanModel(
        AssistantQueryPlan(intent="price_changes"),
        AssistantDraft("Subieron A1 y A2.", ("C1", "C2")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(
        AssistantRequestContext(screen="preview", language="es", session_id=s2.id),
        "¿Qué cambió respecto de la lista anterior?",
    )

    facts = model.answer_calls[0][2]
    screen_session = facts[0].data["session"]
    report_summary = next(f for f in facts if "increases" in f.data)
    # Both screen_guide and price_changes must reflect the exact same pre-mutation snapshot:
    # 2 accepted rows and 0 discontinued products.
    assert screen_session["accepted_count"] == 2
    assert report_summary.data["increases"] == 2
    assert report_summary.data["discontinued"] == 0


def test_price_changes_does_not_compare_session_against_its_own_concurrent_approval(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    v1 = _write_csv(tmp_path, "acme_v1.csv", ["Code,Description,Price", "A1,Bolt,100"])
    s1 = _complete_import(imports, v1, "Acme")
    imports.approve(s1.id)

    v2 = _write_csv(tmp_path, "acme_v2.csv", ["Code,Description,Price", "A1,Bolt,120"])
    s2 = _complete_import(imports, v2, "Acme")

    # Simulate another tab approving s2 while `plan()` is in flight.
    class ApprovingDuringPlanModel(StubAssistantModel):
        def plan(self, context, message, history=()):
            imports.approve(s2.id)
            return super().plan(context, message, history)

    model = ApprovingDuringPlanModel(
        AssistantQueryPlan(intent="price_changes"),
        AssistantDraft("A1 subió un 20%.", ("C2", "C3")),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(
        AssistantRequestContext(screen="preview", language="es", session_id=s2.id),
        "¿Qué cambió respecto de la lista anterior?",
    )

    facts = model.answer_calls[0][2]
    report_summary = next(f for f in facts if "increases" in f.data)
    assert report_summary.data["previous_import_id"] == s1.id
    assert report_summary.data["increases"] == 1
    assert report_summary.data["unchanged"] == 0


def test_price_changes_never_compares_imports_across_different_suppliers(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    db.history.record_import(
        "norte-1",
        "Acme Norte",
        datetime(2026, 1, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X1", "Bolt", Decimal("100.00"), "ARS"))],
    )
    db.history.record_import(
        "sur-1",
        "Acme Sur",
        datetime(2026, 2, 10, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("X1", "Bolt", Decimal("200.00"), "ARS"))],
    )

    model = StubAssistantModel(
        AssistantQueryPlan(intent="price_changes", supplier_query="Acme"),
        AssistantDraft("Hay varios proveedores que coinciden con Acme.", ("C2",)),
    )
    use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
    use_case.execute(
        AssistantRequestContext(screen="home", language="es"),
        "¿Qué cambió en Acme?",
    )

    facts = model.answer_calls[0][2]
    assert not any(f.citation.kind == "price_record" for f in facts)
    ambiguous = next(f for f in facts if f.data.get("price_changes_status") == "ambiguous_supplier")
    assert set(ambiguous.data["matching_suppliers"]) == {"Acme Norte", "Acme Sur"}


def test_price_changes_filters_new_and_discontinued_products_before_slicing(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    db.history.record_import(
        "beta-1",
        "Beta",
        datetime(2026, 1, 10, tzinfo=UTC),
        [
            ImportedRecord(2, ContractRecord("D1", "Old 1", Decimal("10.00"), "ARS")),
            ImportedRecord(3, ContractRecord("D2", "Old 2", Decimal("20.00"), "ARS")),
            ImportedRecord(4, ContractRecord("D3", "Old 3", Decimal("30.00"), "ARS")),
            ImportedRecord(5, ContractRecord("D4", "Old Target Four", Decimal("40.00"), "ARS")),
        ],
    )
    db.history.record_import(
        "beta-2",
        "Beta",
        datetime(2026, 2, 10, tzinfo=UTC),
        [
            ImportedRecord(2, ContractRecord("N1", "New 1", Decimal("10.00"), "ARS")),
            ImportedRecord(3, ContractRecord("N2", "New 2", Decimal("20.00"), "ARS")),
            ImportedRecord(4, ContractRecord("N3", "New 3", Decimal("30.00"), "ARS")),
            ImportedRecord(5, ContractRecord("N4", "New Target Four", Decimal("40.00"), "ARS")),
        ],
    )

    use_case_new = AskAssistant(
        StubAssistantModel(
            AssistantQueryPlan(intent="price_changes", supplier_query="Beta", product_query="N4"),
            AssistantDraft("N4 es nuevo.", ("C2", "C3")),
        ),
        imports.get,
        history=db.history,
        plans=db.plans,
        reports=reports,
        memory=memory,
    )
    use_case_new.execute(AssistantRequestContext(screen="home", language="es"), "¿N4 es nuevo en Beta?")
    new_facts = use_case_new._model.answer_calls[0][2]  # type: ignore[union-attr]
    assert any(f.data.get("kind") == "new_product" and f.data.get("supplier_code") == "N4" for f in new_facts)

    use_case_disc = AskAssistant(
        StubAssistantModel(
            AssistantQueryPlan(intent="price_changes", supplier_query="Beta", product_query="D4"),
            AssistantDraft("D4 fue discontinuado.", ("C2", "C3")),
        ),
        imports.get,
        history=db.history,
        plans=db.plans,
        reports=reports,
        memory=memory,
    )
    use_case_disc.execute(AssistantRequestContext(screen="home", language="es"), "¿D4 fue discontinuado?")
    disc_facts = use_case_disc._model.answer_calls[0][2]  # type: ignore[union-attr]
    assert any(f.data.get("kind") == "discontinued" and f.data.get("supplier_code") == "D4" for f in disc_facts)


def test_session_row_citations_expose_row_status_for_accepted_rejected_ignored_and_header(tmp_path):
    db, imports, reports, memory = _setup_workspace(tmp_path)
    csv_path = _write_csv(
        tmp_path,
        "acme.csv",
        ["Code,Description,Price", "A1,Bolt,100", "A2,Broken,not_a_price", "A3,Ignored,250"],
    )
    session = _complete_import(imports, csv_path, "Acme")
    imports.resolve_rows(session.id, "ignore_row", row_number=4)

    for row_number, expected_status in [(1, "raw"), (2, "accepted"), (3, "rejected"), (4, "ignored")]:
        model = StubAssistantModel(
            AssistantQueryPlan(intent="session_rows", row_number=row_number),
            AssistantDraft(f"Fila {row_number}.", ("C2",)),
        )
        use_case = AskAssistant(model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=memory)
        reply = use_case.execute(
            AssistantRequestContext(screen="preview", language="es", session_id=session.id),
            f"¿Qué hay en la fila {row_number}?",
        )
        assert len(reply.citations) == 1
        assert reply.citations[0].row_number == row_number
        assert reply.citations[0].row_status == expected_status


@pytest.mark.parametrize(("language", "words"), [("es", ("contraseña", "Google", "Borrar")), ("en", ("password", "Google", "delete"))])
def test_the_settings_screen_has_its_own_guide(language, words):
    model = StubAssistantModel(AssistantQueryPlan(intent="guide_step"), AssistantDraft(reply="ok", cited_ids=()))
    AskAssistant(model).execute(AssistantRequestContext(screen="settings", language=language), "?")
    guide = model.answer_calls[0][2][0].data["screen_guide"]
    assert all(word in guide for word in words)


@pytest.mark.parametrize(
    ("language", "words"),
    [("es", ("más barato", "unidades", "cotización", "Agregar producto")), ("en", ("cheapest", "units", "exchange rate", "Add a product"))],
)
def test_the_comparison_screen_has_its_own_guide(language, words):
    model = StubAssistantModel(AssistantQueryPlan(intent="guide_step"), AssistantDraft(reply="ok", cited_ids=()))
    AskAssistant(model).execute(AssistantRequestContext(screen="comparison", language=language), "?")
    guide = model.answer_calls[0][2][0].data["screen_guide"]
    assert all(word in guide for word in words)


# -- dates: the same day as the screen (issue #303) --

LATE = datetime(2026, 12, 31, 1, 0, tzinfo=UTC)  # 22:00 on December 30 in Argentina
LATE_TIME = "2026-12-30T22:00:00-03:00"


class _LateMemory:
    def __init__(self, memory):
        self._memory = memory

    def list(self):
        return [replace(note, updated_at=LATE) for note in self._memory.list()]

    def relevant(self, query, k):
        return self.list()


def _facts_of_a_late_list(tmp_path, query_plan, screen="home"):
    """The facts about a supplier whose last list, plan and note are from after 21:00."""
    db, imports, reports, memory = _setup_workspace(tmp_path, clock=lambda: LATE)
    db.history.record_import(
        "imp-old",
        "Acme",
        datetime(2026, 12, 1, 2, 59, tzinfo=UTC),
        [ImportedRecord(2, ContractRecord("A1", "Bolt", Decimal("90"), "ARS"))],
    )
    session = _complete_import(
        imports, _write_csv(tmp_path, "acme.csv", ["Code,Description,Price", "A1,Bolt,100"]), "Acme"
    )
    imports.approve(session.id)
    memory.create_note("Acme aplica 10% de descuento", supplier_name="Acme")
    model = StubAssistantModel(query_plan, AssistantDraft("ok", ()))
    use_case = AskAssistant(
        model, imports.get, history=db.history, plans=db.plans, reports=reports, memory=_LateMemory(memory)
    )
    use_case.execute(AssistantRequestContext(screen=screen, language="es"), "¿De qué día es?")
    return model.answer_calls[0][2]


def test_price_history_gives_the_day_in_argentina(tmp_path):
    facts = _facts_of_a_late_list(tmp_path, AssistantQueryPlan("product_history", product_query="Bolt"))

    newest, oldest = [fact for fact in facts if fact.citation.kind == "price_record"]
    assert newest.citation.label == "Acme · 2026-12-30 · Fila 2"
    assert newest.data["imported_at"] == LATE_TIME
    assert oldest.citation.label == "Acme · 2026-11-30 · Fila 2"


def test_price_changes_give_the_day_in_argentina(tmp_path):
    facts = _facts_of_a_late_list(tmp_path, AssistantQueryPlan("price_changes", supplier_query="Acme"))

    summary = next(fact for fact in facts if "increases" in fact.data)
    assert summary.data["current_imported_at"] == LATE_TIME
    assert summary.data["previous_imported_at"] == "2026-11-30T23:59:00-03:00"


def test_plans_and_notes_give_the_day_in_argentina(tmp_path):
    facts = _facts_of_a_late_list(tmp_path, AssistantQueryPlan("plan_or_memory", supplier_query="Acme"))

    plan = next(fact for fact in facts if fact.citation.kind == "plan")
    assert plan.citation.detail == "Aprobado el 2026-12-30 (1 versión)"
    assert plan.data["created_at"] == LATE_TIME
    note = next(fact for fact in facts if fact.citation.kind == "memory")
    assert note.data["updated_at"] == LATE_TIME


def test_the_overview_gives_the_day_in_argentina(tmp_path):
    facts = _facts_of_a_late_list(tmp_path, AssistantQueryPlan("general"))

    newest = next(fact for fact in facts if fact.citation.kind == "price_record")
    assert newest.citation.label == "Acme · 2026-12-30"
    assert newest.data["imported_at"] == LATE_TIME
