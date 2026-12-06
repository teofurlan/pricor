from copy import deepcopy
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from pricor.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.adapters.sqlite_store import SqliteDatabase
from pricor.application.ask_assistant import AskAssistant
from pricor.application.errors import EmbedderUnavailableError, InvalidInputError
from pricor.application.import_first_time import ImportFirstTime
from pricor.application.manage_memory import ManageMemory
from pricor.application.report_price_changes import ReportPriceChanges
from pricor.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.application.cascade import ClassifierStage
from pricor.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.domain.contract import ContractRecord
from pricor.ports.assistant import (
    AssistantDraft,
    AssistantQueryPlan,
    AssistantRequestContext,
    AssistantTurn,
)
from pricor.ports.import_session_repository import SessionNotFoundError
from pricor.ports.model_errors import ModelUnavailableError
from pricor.ports.price_history import ImportedRecord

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


def _setup_workspace(tmp_path):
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
