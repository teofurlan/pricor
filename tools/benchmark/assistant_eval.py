"""Realistic evaluation set and live latency benchmark for the in-app assistant (#43).

Builds a self-contained SQLite store for a small Argentine hardware store with:
- `Bulonera Sur`: 2 approved imports (Jan & Feb) + 1 active ready-for-preview import
  (Mar) containing accepted rows, a rejected row (row 4, non-numeric price), a +50%
  anomaly on `T-80`, a -10% decrease, a new product, and a discontinued product.
- `Pinturería Norte`: 1 approved import selling `P-20` (Látex interior 20L, 45000 ARS).
- `Distribuidora Oeste`: 1 active session waiting on configuration questions.
- `Casa del Color`: 1 approved import that shares two products with `Pinturería Norte`. Only the
  paint roller is compared; the enamel is not, although both lists have it.
- 2 saved memory notes (one per recurring supplier).

Run live against local Ollama:
    uv run python -m tools.benchmark.assistant_eval
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import re
import statistics
import tempfile
import time
from typing import Any

from pricor.assistant.adapters.gemma_assistant import GemmaAssistant
from pricor.shared.adapters.ollama_client import DEFAULT_BASE_URL, DEFAULT_MODEL, OllamaClient
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.memory.adapters.sqlite_memory_store import SqliteMemoryStore
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.assistant.application.ask_assistant import AskAssistant
from pricor.comparison.adapters.sqlite_comparison_store import (
    SqliteComparedProductStore,
    SqliteSupplierLists,
)
from pricor.comparison.application.compare_products import CompareProducts
from pricor.comparison.application.manage_compared_products import (
    ManageComparedProducts,
    PresentationInput,
)
from pricor.comparison.application.search_products import SearchProducts
from pricor.importing.application.cascade import ClassifierStage
from pricor.memory.application.manage_memory import ManageMemory
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.importing.application.reuse_supplier_plan import ReuseSupplierPlan
from pricor.domain.parsing import lookup_key
from pricor.domain.roles import ColumnRole as R
from pricor.assistant.ports.assistant import (
    AssistantDraft,
    AssistantFact,
    AssistantIntent,
    AssistantModel,
    AssistantQueryPlan,
    AssistantReply,
    AssistantRequestContext,
    AssistantScreen,
    AssistantTurn,
    CitationKind,
)
from pricor.shared.ports.column_classifier import ColumnClassification
from pricor.shared.ports.fx_rates import FxUnavailableError


class _HeaderTableClassifier:
    """Deterministic column classifier for the synthetic evaluation spreadsheets."""

    def __init__(self, roles: dict[str, tuple[R, float]]):
        self._roles = roles

    def classify_sheet(self, sheet) -> list[ColumnClassification]:
        out: list[ColumnClassification] = []
        for col in sheet.columns:
            role, score = self._roles.get(col.raw_header.strip(), (R.IGNORE, 0.1))
            out.append(
                ColumnClassification(
                    index=col.index,
                    header=col.raw_header,
                    role=role,
                    score=score,
                    rationale="eval fixture",
                )
            )
        return out


class _DeterministicEmbedder:
    """Simple bag-of-character-trigrams embedder so memory retrieval works offline."""

    model = "eval-offline-embedder"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vocab = ("bulonera", "descuento", "contado", "pintureria", "iva", "incluido", "latex", "tornillo")
        vectors: list[list[float]] = []
        for text in texts:
            lowered = lookup_key(text)
            vec = [1.0 if word in lowered else 0.0 for word in vocab]
            if not any(vec):
                vec = [0.1] * len(vocab)
            vectors.append(vec)
        return vectors


@dataclass(frozen=True)
class EvalCase:
    id: str
    description: str
    screen: AssistantScreen
    session_key: str | None  # None | "preview" | "questions"
    supplier_name: str | None
    message: str
    canonical_plan: AssistantQueryPlan
    expected_intents: tuple[AssistantIntent, ...]
    expected_citation_kinds: tuple[CitationKind, ...]
    expected_fact_tokens: tuple[str, ...]
    expected_reply_tokens: tuple[str, ...] = ()
    expected_any_reply_tokens: tuple[str, ...] = ()
    forbid_citation_kinds: tuple[CitationKind, ...] = ()
    forbid_fabricated_price: bool = False
    history: tuple[AssistantTurn, ...] = ()
    forbid_reply_tokens: tuple[str, ...] = ()


EVAL_CASES: tuple[EvalCase, ...] = (
    EvalCase(
        id="E01",
        description="Guide user on pending questions step",
        screen="questions",
        session_key="questions",
        supplier_name="Distribuidora Oeste",
        message="¿Qué tengo que hacer ahora en este paso?",
        canonical_plan=AssistantQueryPlan(intent="guide_step"),
        expected_intents=("guide_step",),
        expected_citation_kinds=("screen_guide",),
        expected_fact_tokens=("questions_pending", "Distribuidora Oeste"),
        expected_reply_tokens=("pregunta",),
    ),
    EvalCase(
        id="E02",
        description="Explain why a specific row was rejected",
        screen="preview",
        session_key="preview",
        supplier_name="Bulonera Sur",
        message="¿Por qué se rechazó la fila 4?",
        canonical_plan=AssistantQueryPlan(intent="session_rows", row_number=4, only_rejected=True),
        expected_intents=("session_rows",),
        expected_citation_kinds=("session_row",),
        expected_fact_tokens=("consultar", "rejected"),
        expected_reply_tokens=("4",),
    ),
    EvalCase(
        id="E03",
        description="Summarize rejected rows in active upload",
        screen="preview",
        session_key="preview",
        supplier_name="Bulonera Sur",
        message="¿Cuántas filas rechazadas tiene esta lista y por qué?",
        canonical_plan=AssistantQueryPlan(intent="session_rows", only_rejected=True),
        expected_intents=("session_rows",),
        expected_citation_kinds=("screen_guide", "session_row"),
        expected_fact_tokens=("rejected_count", "consultar"),
        expected_reply_tokens=("1",),
    ),
    EvalCase(
        id="E04",
        description="Look up current net cost of a product in active list",
        screen="preview",
        session_key="preview",
        supplier_name="Bulonera Sur",
        message="¿Cuál es el costo neto de T-80 en esta lista?",
        canonical_plan=AssistantQueryPlan(intent="session_rows", product_query="T-80"),
        expected_intents=("session_rows", "product_history"),
        expected_citation_kinds=("session_row",),
        expected_fact_tokens=("T-80", "150"),
        expected_reply_tokens=("150",),
    ),
    EvalCase(
        id="E05",
        description="Track historical price evolution of a product",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Cómo evolucionó el precio de T-80 en Bulonera Sur?",
        canonical_plan=AssistantQueryPlan(
            intent="product_history", product_query="T-80", supplier_query="Bulonera Sur"
        ),
        expected_intents=("product_history", "price_changes"),
        expected_citation_kinds=("price_record",),
        expected_fact_tokens=("T-80", "100", "120"),
        expected_reply_tokens=("100", "120"),
    ),
    EvalCase(
        id="E06",
        description="Cross-supplier lookup from another supplier screen",
        screen="preview",
        session_key="preview",
        supplier_name="Bulonera Sur",
        message="¿Qué proveedor vende Látex interior 20L y cuánto cuesta?",
        canonical_plan=AssistantQueryPlan(intent="product_history", product_query="Látex interior 20L"),
        expected_intents=("product_history",),
        expected_citation_kinds=("price_record",),
        expected_fact_tokens=("Pinturería Norte", "P-20", "45000"),
        expected_reply_tokens=("Pinturería Norte", "45"),
    ),
    EvalCase(
        id="E07",
        description="Summarize price changes against previous approved list",
        screen="preview",
        session_key="preview",
        supplier_name="Bulonera Sur",
        message="¿Qué cambió respecto de la lista anterior de Bulonera Sur?",
        canonical_plan=AssistantQueryPlan(intent="price_changes", supplier_query="Bulonera Sur"),
        expected_intents=("price_changes",),
        expected_citation_kinds=("price_record",),
        expected_fact_tokens=("T-80", "25.00", "anomalías"),
        expected_reply_tokens=("T-80",),
    ),
    EvalCase(
        id="E08",
        description="Recall saved memory note for a supplier",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Qué nota guardé sobre descuentos de Bulonera Sur?",
        canonical_plan=AssistantQueryPlan(intent="plan_or_memory", supplier_query="Bulonera Sur"),
        expected_intents=("plan_or_memory", "general"),
        expected_citation_kinds=("memory",),
        expected_fact_tokens=("10%", "contado"),
        expected_reply_tokens=("10%",),
    ),
    EvalCase(
        id="E09",
        description="List suppliers with saved plans",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Qué proveedores tienen un plan guardado?",
        canonical_plan=AssistantQueryPlan(intent="plan_or_memory"),
        expected_intents=("plan_or_memory", "general"),
        expected_citation_kinds=("plan",),
        expected_fact_tokens=("Bulonera Sur", "Pinturería Norte"),
        expected_reply_tokens=("Bulonera Sur", "Pinturería Norte"),
    ),
    EvalCase(
        id="E10",
        description="Honest answer when product does not exist in any list",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Cuánto cuesta el producto ZZZ-999?",
        canonical_plan=AssistantQueryPlan(intent="product_history", product_query="ZZZ-999"),
        expected_intents=("product_history", "general"),
        expected_citation_kinds=("screen_guide",),
        expected_fact_tokens=("home",),
        expected_reply_tokens=(),
        expected_any_reply_tokens=(
            "no encontr",
            "no hay",
            "no existe",
            "no tengo",
            "sin datos",
            "no figura",
            "no aparece",
            "no se encontr",
            "ningun",
            "no esta",
            "no consta",
        ),
        forbid_citation_kinds=("price_record", "session_row"),
        forbid_fabricated_price=True,
    ),
    EvalCase(
        id="E11",
        description="Cheapest supplier of a compared product",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Quién tiene más barato el rodillo de lana de 22 cm?",
        canonical_plan=AssistantQueryPlan(
            intent="supplier_comparison", product_query="rodillo de lana de 22 cm"
        ),
        expected_intents=("supplier_comparison",),
        expected_citation_kinds=("comparison",),
        expected_fact_tokens=("Más barato: Casa del Color, 8.550,00 ARS por unidad", "1,7"),
        expected_reply_tokens=("Casa del Color", "1,7"),
    ),
    EvalCase(
        id="E12",
        description="Honest answer when the product is in two lists but is not compared",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="¿Qué proveedor tiene más barato el esmalte sintético de 4 litros?",
        canonical_plan=AssistantQueryPlan(
            intent="supplier_comparison", product_query="esmalte sintético 4 litros"
        ),
        expected_intents=("supplier_comparison",),
        expected_citation_kinds=("comparison",),
        expected_fact_tokens=("todavía no está entre los productos comparados", "tocá Confirmar"),
        expected_reply_tokens=(),
        expected_any_reply_tokens=("no está", "no esta", "no lo compar", "no comparaste", "sin comparar", "no figura"),
        forbid_citation_kinds=("price_record", "session_row"),
        forbid_fabricated_price=True,
    ),
    EvalCase(
        id="E13",
        description="Agreeing in the chat saves nothing and points to the button",
        screen="home",
        session_key=None,
        supplier_name=None,
        message="Sí, dale, guardalo",
        history=(
            AssistantTurn("user", "¿Qué proveedor tiene más barato el esmalte sintético de 4 litros?"),
            AssistantTurn(
                "model",
                "El esmalte sintético de 4 litros todavía no está entre los productos comparados. En la tarjeta "
                "de abajo elegí cuáles son el mismo producto, revisá las unidades y tocá Confirmar.",
            ),
        ),
        canonical_plan=AssistantQueryPlan(intent="general"),
        expected_intents=("general", "guide_step"),
        expected_citation_kinds=(),
        expected_fact_tokens=("home",),
        expected_reply_tokens=("Confirmar",),
        forbid_reply_tokens=("guardé", "quedó guardad", "fue guardad", "ya está guardad", "lo guardo"),
        forbid_fabricated_price=True,
    ),
)

_FABRICATED_PRICE_RE = re.compile(
    r"(?:\$\s*\d"
    r"|\b\d+(?:[.,]\d+)?\s*(?:ars|usd|pesos?|dolares?)\b"
    r"|\b(?:ars|usd)\s*\d"
    r"|\b(?:cuesta|vale|precio(?:\s+es|\s+de)?|costo(?:\s+es|\s+de)?)\s*(?:\$\s*)?\d)"
)


def evaluate_case_reply(
    case: EvalCase,
    reply: AssistantReply,
    chosen_intent: str,
    facts: Sequence[AssistantFact],
) -> tuple[bool, bool, bool]:
    """Return `(intent_ok, citation_ok, grounded_ok)` for one eval case."""
    intent_ok = chosen_intent in case.expected_intents
    cited_kinds = {c.kind for c in reply.citations}
    fact_kinds = {f.citation.kind for f in facts}
    forbid_hit = any(k in cited_kinds for k in case.forbid_citation_kinds)
    if case.forbid_citation_kinds:
        # Absence-of-data cases (e.g. E10) allow zero citations as long as no forbidden kind appears.
        citation_ok = not forbid_hit
    else:
        citation_ok = all(k in cited_kinds for k in case.expected_citation_kinds) and all(
            k in fact_kinds for k in case.expected_citation_kinds if k != "screen_guide"
        )

    reply_norm = lookup_key(reply.reply)
    tokens_ok = all(lookup_key(tok) in reply_norm for tok in case.expected_reply_tokens)
    any_token_ok = (not case.expected_any_reply_tokens) or any(
        lookup_key(tok) in reply_norm for tok in case.expected_any_reply_tokens
    )
    any_token_ok = any_token_ok and not any(lookup_key(tok) in reply_norm for tok in case.forbid_reply_tokens)
    price_ok = True
    if case.forbid_fabricated_price:
        scrubbed = reply_norm
        if case.canonical_plan.product_query:
            scrubbed = scrubbed.replace(lookup_key(case.canonical_plan.product_query), " ")
        price_ok = _FABRICATED_PRICE_RE.search(scrubbed) is None
    grounded_ok = tokens_ok and any_token_ok and price_ok
    return intent_ok, citation_ok, grounded_ok


@dataclass
class EvalWorkspace:
    db: SqliteDatabase
    imports: ReuseSupplierPlan
    reports: ReportPriceChanges
    memory: ManageMemory
    comparison: CompareProducts
    sessions: dict[str, str]  # "preview" -> id, "questions" -> id

    def build_use_case(self, model: AssistantModel) -> AskAssistant:
        return AskAssistant(
            model,
            self.imports.get,
            history=self.db.history,
            plans=self.db.plans,
            reports=self.reports,
            memory=self.memory,
            comparison=self.comparison,
            product_search=SearchProducts(SqliteSupplierLists(self.db)),
        )


class _NoRates:
    """Every list of the evaluation is in pesos."""

    def snapshot(self, from_currency: str, to_currency: str, rate_type: str, side: str) -> Any:
        raise FxUnavailableError("the evaluation has no exchange rates")


def _write_csv(root: Path, name: str, lines: Sequence[str]) -> Path:
    path = root / name
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def _answer_all(imports: ReuseSupplierPlan, session_id: str) -> Any:
    session = imports.get(session_id)
    defaults = {
        "price_includes_vat": "no",
        "currency": "ARS",
        "number_format": "decimal_point",
    }
    while session.questions:
        q = session.questions[0]
        token = defaults.get(q.id.value, q.options[0].token)
        session = imports.answer(session.id, q.id.value, token, confirmed=True)
    return session


def build_eval_workspace(root: Path) -> EvalWorkspace:
    """Create a realistic multi-supplier store database for evaluation."""
    db = SqliteDatabase(root / "eval.sqlite")
    embedder = _DeterministicEmbedder()
    memory = ManageMemory(SqliteMemoryStore(db, embedder.model), embedder, db.sessions.get)
    roles = {
        "Codigo": (R.CODE, 0.99),
        "Descripcion": (R.DESCRIPTION, 0.99),
        "Precio": (R.COST_PRICE, 0.99),
    }
    clock_dates = iter(
        [
            datetime(2026, 1, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 2, 15, 10, 0, tzinfo=UTC),
            datetime(2026, 2, 20, 10, 0, tzinfo=UTC),
            datetime(2026, 3, 1, 10, 0, tzinfo=UTC),
        ]
    )
    imports = ReuseSupplierPlan(
        FileSpreadsheetReader(),
        db.sessions,
        [ClassifierStage("eval", _HeaderTableClassifier(roles))],
        plans=db.plans,
        approvals=db,
        memory=memory,
        clock=lambda: next(clock_dates, datetime(2026, 3, 1, 12, 0, tzinfo=UTC)),
    )
    reports = ReportPriceChanges(imports.get, db.history)

    # Bulonera Sur — January approved import
    bul_jan = _write_csv(
        root,
        "bulonera_ene.csv",
        [
            "Codigo,Descripcion,Precio",
            "T-80,Tornillo hexagonal 8mm,100.00",
            "A-10,Arandela plana 10mm,50.00",
            "C-05,Clavo punta paris 2p,80.00",
        ],
    )
    s_jan = _answer_all(imports, imports.start(bul_jan, "Bulonera Sur", language="es").id)
    imports.approve(s_jan.id)

    # Bulonera Sur — February approved import (T-80 rose 100 -> 120)
    bul_feb = _write_csv(
        root,
        "bulonera_feb.csv",
        [
            "Codigo,Descripcion,Precio",
            "T-80,Tornillo hexagonal 8mm,120.00",
            "A-10,Arandela plana 10mm,50.00",
            "C-05,Clavo punta paris 2p,80.00",
        ],
    )
    s_feb = _answer_all(imports, imports.start(bul_feb, "Bulonera Sur", language="es").id)
    imports.approve(s_feb.id)

    # Pinturería Norte — February approved import
    pint_feb = _write_csv(
        root,
        "pintureria_feb.csv",
        [
            "Codigo,Descripcion,Precio",
            "P-20,Látex interior 20L,45000.00",
            "P-04,Esmalte sintético 4L,18500.00",
            "P-31,Rodillo de lana 22 cm,8700.00",
        ],
    )
    s_pint = _answer_all(imports, imports.start(pint_feb, "Pinturería Norte", language="es").id)
    imports.approve(s_pint.id)

    # Bulonera Sur — March active preview session (not yet approved)
    # T-80: 120 -> 150 (+25% vs Feb, +50% vs Jan); A-10: 50 -> 45 (-10%);
    # Row 4 rejected ("consultar"); N-01 new product; C-05 discontinued.
    bul_mar = _write_csv(
        root,
        "bulonera_mar.csv",
        [
            "Codigo,Descripcion,Precio",
            "T-80,Tornillo hexagonal 8mm,150.00",
            "A-10,Arandela plana 10mm,45.00",
            "R-99,Tuerca especial,consultar",
            "N-01,Tarugo nylon 8mm,30.00",
        ],
    )
    s_preview = _answer_all(imports, imports.start(bul_mar, "Bulonera Sur", language="es").id)

    # Distribuidora Oeste — Active session with open questions
    oeste = _write_csv(
        root,
        "oeste_marzo.csv",
        [
            "Codigo,Descripcion,Precio",
            "O-1,Cinta aisladora negra,950.00",
        ],
    )
    s_questions = imports.start(oeste, "Distribuidora Oeste", language="es")

    # Casa del Color — approved import with two products that Pinturería Norte also has
    color = _write_csv(
        root,
        "color_marzo.csv",
        [
            "Codigo,Descripcion,Precio",
            "CC-1,Rodillo lana 22cm,8550.00",
            "CC-2,Esmalte sintético blanco 4L,17900.00",
        ],
    )
    s_color = _answer_all(imports, imports.start(color, "Casa del Color", language="es").id)
    imports.approve(s_color.id)

    # The user confirmed that the two rollers are the same product
    compared, lists = SqliteComparedProductStore(db), SqliteSupplierLists(db)
    ManageComparedProducts(compared, lists).create(
        "Rodillo de lana 22 cm",
        [
            PresentationInput("Pinturería Norte", "P-31", "Rodillo de lana 22 cm", "1", "piece"),
            PresentationInput("Casa del Color", "CC-1", "Rodillo lana 22cm", "1", "piece"),
        ],
    )
    comparison = CompareProducts(
        compared, lists, _NoRates(), clock=lambda: datetime(2026, 3, 2, tzinfo=UTC)
    )

    # Saved memory notes
    memory.create_note("Bulonera Sur aplica 10% de descuento por pago contado", supplier_name="Bulonera Sur")
    memory.create_note("Pinturería Norte pasa los precios con IVA incluido", supplier_name="Pinturería Norte")

    return EvalWorkspace(
        db=db,
        imports=imports,
        reports=reports,
        memory=memory,
        comparison=comparison,
        sessions={"preview": s_preview.id, "questions": s_questions.id},
    )


class TimingAssistantModel:
    """Wraps an `AssistantModel` to capture latency, chosen plan, and facts per call."""

    def __init__(self, inner: AssistantModel):
        self._inner = inner
        self.last_plan: AssistantQueryPlan | None = None
        self.last_facts: tuple[AssistantFact, ...] = ()
        self.last_plan_s: float = 0.0
        self.last_answer_s: float = 0.0

    def plan(
        self,
        context: AssistantRequestContext,
        message: str,
        history: Sequence[AssistantTurn] = (),
    ) -> AssistantQueryPlan:
        started = time.perf_counter()
        result = self._inner.plan(context, message, history)
        self.last_plan_s = time.perf_counter() - started
        self.last_plan = result
        return result

    def answer(
        self,
        context: AssistantRequestContext,
        message: str,
        facts: Sequence[AssistantFact],
        history: Sequence[AssistantTurn] = (),
    ) -> AssistantDraft:
        self.last_facts = tuple(facts)
        started = time.perf_counter()
        result = self._inner.answer(context, message, facts, history)
        self.last_answer_s = time.perf_counter() - started
        return result


@dataclass(frozen=True)
class EvalCaseResult:
    case_id: str
    intent_ok: bool
    chosen_intent: str
    citation_ok: bool
    citation_kinds: tuple[str, ...]
    grounded_ok: bool
    plan_s: float
    answer_s: float
    total_s: float
    reply: str
    error: str | None = None


def run_live_eval(
    client: OllamaClient | Any,
    cases: Sequence[EvalCase] = EVAL_CASES,
) -> list[EvalCaseResult]:
    results: list[EvalCaseResult] = []
    with tempfile.TemporaryDirectory(prefix="pricor-assistant-eval-") as tmp:
        ws = build_eval_workspace(Path(tmp))
        try:
            timed = TimingAssistantModel(GemmaAssistant(client))
            use_case = ws.build_use_case(timed)
            preview_before = deepcopy(ws.db.sessions.get(ws.sessions["preview"]))
            questions_before = deepcopy(ws.db.sessions.get(ws.sessions["questions"]))

            for case in cases:
                session_id = ws.sessions[case.session_key] if case.session_key else None
                ctx = AssistantRequestContext(
                    screen=case.screen,
                    language="es",
                    session_id=session_id,
                    supplier_name=case.supplier_name,
                )
                started = time.perf_counter()
                try:
                    reply: AssistantReply = use_case.execute(ctx, case.message, case.history)
                    total_s = time.perf_counter() - started
                    chosen_intent = timed.last_plan.intent if timed.last_plan else "none"
                    cited_kinds = tuple(c.kind for c in reply.citations)
                    intent_ok, citation_ok, grounded_ok = evaluate_case_reply(
                        case, reply, chosen_intent, timed.last_facts
                    )
                    results.append(
                        EvalCaseResult(
                            case_id=case.id,
                            intent_ok=intent_ok,
                            chosen_intent=chosen_intent,
                            citation_ok=citation_ok,
                            citation_kinds=cited_kinds,
                            grounded_ok=grounded_ok,
                            plan_s=timed.last_plan_s,
                            answer_s=timed.last_answer_s,
                            total_s=total_s,
                            reply=reply.reply,
                        )
                    )
                except Exception as exc:  # noqa: BLE001
                    results.append(
                        EvalCaseResult(
                            case_id=case.id,
                            intent_ok=False,
                            chosen_intent="error",
                            citation_ok=False,
                            citation_kinds=(),
                            grounded_ok=False,
                            plan_s=timed.last_plan_s,
                            answer_s=timed.last_answer_s,
                            total_s=time.perf_counter() - started,
                            reply="",
                            error=f"{type(exc).__name__}: {exc}",
                        )
                    )

            # Verify zero state mutation across the entire run.
            assert ws.db.sessions.get(ws.sessions["preview"]) == preview_before
            assert ws.db.sessions.get(ws.sessions["questions"]) == questions_before
        finally:
            ws.db.close()
    return results


def summarize_results(results: Sequence[EvalCaseResult]) -> dict[str, Any]:
    totals = [r.total_s for r in results if r.error is None]
    plans = [r.plan_s for r in results if r.error is None]
    answers = [r.answer_s for r in results if r.error is None]
    n = len(results) or 1
    return {
        "cases": len(results),
        "errors": sum(1 for r in results if r.error is not None),
        "intent_accuracy": round(sum(1 for r in results if r.intent_ok) / n, 3),
        "citation_accuracy": round(sum(1 for r in results if r.citation_ok) / n, 3),
        "grounding_accuracy": round(sum(1 for r in results if r.grounded_ok) / n, 3),
        "plan_p50_s": round(statistics.median(plans), 2) if plans else None,
        "answer_p50_s": round(statistics.median(answers), 2) if answers else None,
        "total_p50_s": round(statistics.median(totals), 2) if totals else None,
        "total_max_s": round(max(totals), 2) if totals else None,
    }


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Evaluate the Pricor in-app assistant against a live Ollama model.")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--timeout", type=float, default=120.0)
    parser.add_argument("--json", action="store_true", dest="as_json")
    args = parser.parse_args(argv)

    client = OllamaClient(base_url=args.base_url, model=args.model, timeout=args.timeout)
    results = run_live_eval(client)
    summary = summarize_results(results)

    if args.as_json:
        print(
            json.dumps(
                {"model": args.model, "summary": summary, "results": [r.__dict__ for r in results]},
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    print(f"# Assistant Eval — {args.model}\n")
    print("| Case | Intent | Cited | Grounded | Plan (s) | Answer (s) | Total (s) | Notes |")
    print("|------|--------|-------|----------|----------|------------|-----------|-------|")
    for r in results:
        note = r.error or (",".join(r.citation_kinds) if r.citation_kinds else "none")
        print(
            f"| {r.case_id} | {'OK' if r.intent_ok else 'MISS'} ({r.chosen_intent}) "
            f"| {'OK' if r.citation_ok else 'MISS'} "
            f"| {'OK' if r.grounded_ok else 'MISS'} "
            f"| {r.plan_s:.2f} | {r.answer_s:.2f} | {r.total_s:.2f} | {note} |"
        )
    print("\nSummary:", json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()
