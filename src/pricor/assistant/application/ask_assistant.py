"""`AskAssistant`: read-only in-app guidance and grounded Q&A over Pricor's data.

The use case follows a strict 3-step deterministic pipeline:
1. Classify intent and optional lookup filters (`AssistantModel.plan`).
2. Gather exact facts from Pricor's read-only ports (`ImportSession`, `PriceHistory`,
   `ReportPriceChanges`, `CompareProducts`, `PlanRepository`, `ManageMemory`), assigning
   stable citation IDs (`C1`, `C2`, ...). All numbers, costs, counts, and deltas are computed here.
3. Ask the model to phrase an answer grounded strictly on those facts, then strip
   any citation ID not present in the gathered evidence.

When the user asks who is cheaper about a product they do not compare, the reply also carries the rows
that may be it, for the screen (`propose_match`).
"""

from collections import Counter
from collections.abc import Callable, Sequence
from copy import deepcopy
from decimal import Decimal
import re
from typing import Any

from pricor.shared.application.errors import (
    EmbedderUnavailableError,
    InvalidInputError,
    InvalidOperationError,
    MemoryUnavailableError,
    NoPreviousImportError,
)
from pricor.assistant.application.comparison_facts import add_comparison_facts
from pricor.comparison.application.compare_products import CompareProducts, RateChoice
from pricor.comparison.application.search_products import SearchProducts
from pricor.importing.application.import_first_time import ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.price_report.application.report_price_changes import ReportPriceChanges
from pricor.domain.argentina_time import argentina_day, argentina_time
from pricor.domain.contract import ContractRecord
from pricor.domain.engine import AcceptedRow, ImportResult, RejectedRow, execute_numbered_rows
from pricor.domain.parsing import lookup_key
from pricor.domain.plan import (
    ApplyDiscounts,
    ColumnDiscounts,
    Constant,
    ConstantDiscounts,
    ConvertCurrency,
    FromColumn,
    FromConstant,
    FromField,
    ImportPlan,
    PerUnit,
    StripVat,
)
from pricor.domain.price_report import (
    DEFAULT_ANOMALY_THRESHOLD,
    PriceReport,
    compare_price_lists,
    percent_text,
)
from pricor.domain.profile import RowClass, section_categories
from pricor.assistant.ports.assistant import (
    ALLOWED_SCREENS,
    MAX_FACTS,
    MAX_HISTORY_TURNS,
    MAX_MESSAGE_LENGTH,
    MAX_REPLY_LENGTH,
    AssistantCitation,
    AssistantFact,
    AssistantModel,
    AssistantQueryPlan,
    AssistantReply,
    AssistantRequestContext,
    AssistantTurn,
    MatchProposal,
    CitationKind,
    RowStatus,
)
from pricor.shared.ports.import_session import ImportSession, SessionStatus
from pricor.memory.ports.memory import Memory
from pricor.shared.ports.model_errors import ModelError, ModelUnavailableError
from pricor.importing.ports.plan_repository import PlanRepository, StoredPlan
from pricor.shared.ports.price_history import ImportedRecord, ImportSummary, PriceHistory

SUPPORTED_LANGUAGES = frozenset({"en", "es"})

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOPWORDS = frozenset(
    {
        # Spanish
        "que", "como", "cual", "cuales", "cuanto", "cuanta", "cuando", "donde", "quien",
        "para", "por", "con", "sin", "sobre", "desde", "hasta", "entre", "este", "esta",
        "estos", "estas", "ese", "esa", "esos", "esas", "del", "las", "los", "una", "uno",
        "unos", "unas", "precio", "costo", "lista", "proveedor", "producto", "productos",
        "fila", "filas", "archivo", "tiene", "tienen", "cambio", "cambios", "subio", "bajo",
        "paso", "hacer", "aqui", "ahora", "fue", "son", "esta", "estoy", "vende", "ultimo",
        "ultima", "anterior", "historial", "plan", "memoria", "nota", "notas", "rechazadas",
        "rechazada", "rechazados",
        # English
        "what", "how", "which", "when", "where", "who", "why", "the", "this", "that",
        "these", "those", "for", "from", "with", "without", "about", "into", "next",
        "price", "cost", "list", "supplier", "product", "products", "row", "rows", "file",
        "change", "changes", "changed", "step", "here", "now", "was", "are", "sells",
        "last", "latest", "previous", "history", "plan", "memory", "note", "notes",
        "rejected", "accepted",
    }
)

_SCREEN_GUIDES: dict[str, dict[str, str]] = {
    "home": {
        "en": "Home screen: start a new supplier import, revisit recent imports, or open suppliers, the supplier comparison, saved notes and output format. It also tells which compared products changed their cheapest supplier in the last 7 days; press one to see its costs.",
        "es": "Pantalla de inicio: podés iniciar una nueva importación, revisar importaciones recientes o abrir proveedores, la comparación de proveedores, notas y formato de salida. También dice en qué productos comparados cambió el proveedor más barato en los últimos 7 días; tocá uno para ver sus costos.",
    },
    "upload": {
        "en": "Upload step: choose a supplier name and upload a CSV, Excel, or PDF price list.",
        "es": "Paso de carga: ingresá el proveedor y subí una lista de precios en CSV, Excel o PDF.",
    },
    "header": {
        "en": "Header confirmation step: pick the row that contains the column headers, or indicate that the sheet has no header row.",
        "es": "Paso de encabezado: elegí la fila que contiene los nombres de columnas o indicá que la hoja no tiene encabezado.",
    },
    "roles": {
        "en": "Column roles step: assign or confirm each column's role (supplier code, description, cost price, VAT, pack units, discount, currency, or ignore).",
        "es": "Paso de columnas: asigná o confirmá el rol de cada columna (código, descripción, precio de costo, IVA, unidades por bulto, descuento, moneda o ignorar).",
    },
    "questions": {
        "en": "Questions step: answer the remaining configuration questions (VAT, currency, number format, packs, discounts) so Pricor can build the import plan. If one currency is chosen for a list with rows in another, Pricor says how many rows and asks to confirm.",
        "es": "Paso de preguntas: respondé las preguntas pendientes (IVA, moneda, formato numérico, bultos, descuentos) para armar el plan de importación. Si elegís una sola moneda y la lista tiene filas en otra, Pricor te dice cuántas son y te pide confirmarlo.",
    },
    "fx": {
        "en": "Exchange rate step: refresh the live rate or enter a manual exchange rate to convert foreign-currency prices.",
        "es": "Paso de tipo de cambio: actualizá la cotización automática o ingresá un tipo de cambio manual para convertir precios en moneda extranjera.",
    },
    "preview": {
        "en": "Preview step: review accepted and rejected rows, inspect cost traces, resolve or ignore rejected rows, see the first rows of the exact file that will be downloaded, use Choose columns there to hide, rename or reorder the standard columns (remembered for later lists), read whether the list changes the cheapest supplier of a compared product, and approve the import when ready.",
        "es": "Vista previa: revisá filas aceptadas y rechazadas, inspeccioná el cálculo de costos, corregí o ignorá filas rechazadas, mirá las primeras filas del archivo tal como se va a descargar, usá Elegir columnas para ocultar, renombrar u ordenar las columnas estándar (se recuerda para las próximas listas), fijate si la lista cambia el proveedor más barato de un producto comparado y aprobá la importación.",
    },
    "approved": {
        "en": "Approved import: the plan and result are frozen; you can export products, download rejected rows, or inspect price changes against the previous import and changes of the cheapest supplier in compared products.",
        "es": "Importación aprobada: el plan y el resultado quedaron congelados; podés exportar productos, bajar filas rechazadas o ver cambios de precios y si cambió el proveedor más barato de un producto comparado.",
    },
    "memory": {
        "en": "Notes screen: view, add (general for all suppliers or scoped to one supplier), edit, or delete saved notes and accepted suggestions that Pricor reuses across imports.",
        "es": "Pantalla de notas: consultá, agregá (generales para todos los proveedores o de un proveedor), editá o eliminá notas guardadas y sugerencias aceptadas que Pricor reutiliza.",
    },
    "suppliers": {
        "en": "Suppliers screen: inspect saved suppliers with their last list, markup, and notes; the three-dot menu of each one changes its markup, opens its notes, renames it, merges it with another, or deletes all data associated with it.",
        "es": "Pantalla de proveedores: consultá tus proveedores guardados con su última lista, ganancia y notas; desde el menú de tres puntos de cada uno podés cambiar su ganancia, ver sus notas, renombrarlo, fusionarlo con otro o eliminar todo lo asociado.",
    },
    "comparison": {
        "en": "Compare suppliers screen: see the net cost per unit of the same product in each supplier's latest approved list, and which one is the cheapest according to those lists. Add a product searches the lists, suggests similar rows of other suppliers, where a cloud AI model may point out differences such as brand or color, and saves only what the user confirms: which rows are the same product or an equivalent, and how many units each cost covers. The menus change the units or the row, add or remove a supplier, and rename or delete the product. The exchange rate for costs in USD can be changed there. Costs are net, without VAT, freight, minimum orders or payment terms.",
        "es": "Pantalla Comparar proveedores: mirá el costo neto por unidad del mismo producto en la última lista aprobada de cada proveedor, y cuál es el más barato según esas listas. Con Agregar producto buscás en las listas, ves filas parecidas de otros proveedores, donde un modelo de IA en la nube puede sugerir diferencias como la marca o el color, y se guarda solo lo que confirmás: qué filas son el mismo producto o un equivalente y cuántas unidades cubre cada costo. Desde los menús podés cambiar las unidades o la fila, agregar o quitar un proveedor, y renombrar o eliminar el producto. Ahí también podés cambiar la cotización de los costos en USD. Los costos son netos, sin IVA, flete, pedidos mínimos ni plazos de pago.",
    },
    "output_format": {
        "en": "Output format screen: configure the store-wide columns, markup, VAT, rounding, and template style used for product exports. The selling price starts from the cost converted to pesos when the list was converted, and its currency can be a column too. Without columns of its own, the store uses the standard ones, which are chosen while reviewing a list.",
        "es": "Formato de salida: configurá las columnas, margen, IVA, redondeo y estilo de plantilla usados al exportar productos. El precio de venta parte del costo convertido a pesos cuando la lista se convirtió, y su moneda también puede ser una columna. Si no definís columnas propias, se usan las estándar, que se eligen al revisar una lista.",
    },
    "settings": {
        "en": "Profile and settings screen: change or create the password, link or unlink Google, choose the CSV separator, and delete the account or the saved work. The email cannot be changed. The privacy policy, at /privacidad, says what data is used, who receives it and how long it is kept. The terms of use are at /terminos.",
        "es": "Pantalla Mi perfil (Ajustes si no iniciaste sesión): podés cambiar o crear la contraseña, vincular o desvincular Google, elegir el separador CSV y borrar la cuenta o el trabajo guardado con Borrar cuenta o Borrar mi trabajo. El correo no se puede cambiar. La política de privacidad, en /privacidad, dice qué datos se usan, quién los recibe y cuánto se guardan. Los términos de uso están en /terminos.",
    },
    "other": {
        "en": "General Pricor screen: ask about any step, active import, product price history, saved plan, or memory note.",
        "es": "Pantalla general de Pricor: podés consultar sobre cualquier paso, la importación activa, historial de productos, planes guardados o memorias.",
    },
}

_STATUS_NEXT_STEP: dict[SessionStatus, dict[str, str]] = {
    SessionStatus.HEADER_CHOICE_REQUIRED: {
        "en": "Confirm which row is the column header (or mark the sheet as headerless).",
        "es": "Confirmar qué fila es el encabezado de columnas (o indicar que la hoja no tiene encabezado).",
    },
    SessionStatus.ROLE_CONFIRMATION_REQUIRED: {
        "en": "Confirm the undecided column roles and fix any listed role issues.",
        "es": "Confirmar los roles de las columnas pendientes y resolver los problemas de roles indicados.",
    },
    SessionStatus.QUESTIONS_PENDING: {
        "en": "Answer the pending configuration questions to build the import plan.",
        "es": "Responder las preguntas de configuración pendientes para generar el plan de importación.",
    },
    SessionStatus.FX_RATE_REQUIRED: {
        "en": "Provide a manual exchange rate or refresh the live exchange rate.",
        "es": "Ingresar un tipo de cambio manual o actualizar la cotización en vivo.",
    },
    SessionStatus.READY_FOR_PREVIEW: {
        "en": "Review accepted and rejected rows in preview and approve the import when everything looks right.",
        "es": "Revisar las filas aceptadas y rechazadas en la vista previa y aprobar la importación cuando esté correcta.",
    },
    SessionStatus.APPROVED: {
        "en": "This import is already approved; export products, export rejected rows, or review the price-change report.",
        "es": "Esta importación ya está aprobada; podés exportar productos, exportar rechazadas o ver el reporte de cambios de precio.",
    },
}


class _EvidenceCollector:
    """Bounded, deduplicated list of deterministic facts with stable IDs (C1..CN)."""

    def __init__(self, limit: int = MAX_FACTS):
        self._limit = limit
        self.proposal: MatchProposal | None = None
        self._facts: list[AssistantFact] = []
        self._seen: set[tuple[Any, ...]] = set()

    @property
    def facts(self) -> tuple[AssistantFact, ...]:
        return tuple(self._facts)

    @property
    def remaining(self) -> int:
        return max(0, self._limit - len(self._facts))

    def add(
        self,
        dedupe_key: tuple[Any, ...],
        *,
        kind: CitationKind,
        label: str,
        detail: str,
        data: dict[str, Any],
        supplier_name: str | None = None,
        session_id: str | None = None,
        file_name: str | None = None,
        sheet_name: str | None = None,
        row_number: int | None = None,
        row_status: RowStatus | None = None,
        supplier_code: str | None = None,
        plan_version: int | None = None,
        memory_id: str | None = None,
    ) -> str | None:
        if self.remaining <= 0 or dedupe_key in self._seen:
            return None
        self._seen.add(dedupe_key)
        citation_id = f"C{len(self._facts) + 1}"
        citation = AssistantCitation(
            id=citation_id,
            kind=kind,
            label=label,
            detail=detail,
            supplier_name=supplier_name,
            session_id=session_id,
            file_name=file_name,
            sheet_name=sheet_name,
            row_number=row_number,
            row_status=row_status,
            supplier_code=supplier_code,
            plan_version=plan_version,
            memory_id=memory_id,
        )
        self._facts.append(AssistantFact(citation=citation, data=data))
        return citation_id


class AskAssistant:
    def __init__(
        self,
        model: AssistantModel | None,
        get_session: Callable[[str], ImportSession] | None = None,
        *,
        history: PriceHistory | None = None,
        plans: PlanRepository | None = None,
        reports: ReportPriceChanges | None = None,
        memory: ManageMemory | None = None,
        memory_top_k: int = 4,
        comparison: CompareProducts | None = None,
        product_search: SearchProducts | None = None,
    ):
        self._model = model
        self._get_session = get_session
        self._history = history
        self._plans = plans
        self._reports = reports
        self._memory = memory
        self._memory_top_k = max(1, memory_top_k)
        self._comparison = comparison
        self._product_search = product_search

    def execute(
        self,
        context: AssistantRequestContext,
        message: str,
        history: Sequence[AssistantTurn] = (),
        rate: RateChoice = RateChoice(),
    ) -> AssistantReply:
        """`rate` is the one the user chose in the comparison, if they are asking from there."""
        cleaned = _validate_input(context, message, history)
        session = self._load_session(context.session_id)
        if self._model is None:
            raise ModelUnavailableError("assistant is not configured")

        effective_context = AssistantRequestContext(
            screen=context.screen,
            language=context.language,
            session_id=session.id if session is not None else context.session_id,
            supplier_name=context.supplier_name or (session.supplier_name if session is not None else None),
        )
        turns = tuple(history)
        query_plan = self._model.plan(deepcopy(effective_context), cleaned, turns)
        evidence = self._gather_facts(effective_context, session, query_plan, cleaned, rate)
        facts = evidence.facts
        draft = self._model.answer(deepcopy(effective_context), cleaned, deepcopy(facts), turns)
        citations = _resolve_citations(facts, draft.cited_ids)
        return AssistantReply(draft.reply.strip(), citations, evidence.proposal)

    def _load_session(self, session_id: str | None) -> ImportSession | None:
        if session_id is None:
            return None
        if self._get_session is None:
            raise InvalidOperationError("session lookup is not configured")
        return self._get_session(session_id)

    def _gather_facts(
        self,
        context: AssistantRequestContext,
        session: ImportSession | None,
        plan: AssistantQueryPlan,
        message: str,
        rate: RateChoice,
    ) -> _EvidenceCollector:
        collector = _EvidenceCollector(MAX_FACTS)
        result = _session_result_readonly(session) if session is not None else None
        self._add_screen_guide_fact(collector, context, session, result)

        if plan.intent == "guide_step":
            self._add_plan_facts(collector, context, plan, session, max_items=2)
            self._add_memory_facts(collector, context, plan, message, max_items=2)
        elif plan.intent == "session_rows":
            self._add_session_row_facts(collector, context, session, result, plan)
        elif plan.intent == "product_history":
            self._add_product_history_facts(collector, context, session, result, plan, message)
        elif plan.intent == "price_changes":
            self._add_price_change_facts(collector, context, session, result, plan)
        elif plan.intent == "supplier_comparison":
            collector.proposal = add_comparison_facts(
                collector,
                self._comparison,
                context.language,
                plan.product_query,
                plan.supplier_query,
                rate,
                self._product_search,
            )
        elif plan.intent == "plan_or_memory":
            self._add_plan_facts(collector, context, plan, session, max_items=5)
            self._add_memory_facts(collector, context, plan, message, max_items=self._memory_top_k)
        else:
            self._add_general_overview_facts(collector, context, plan, message)

        return collector

    def _add_screen_guide_fact(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        session: ImportSession | None,
        result: ImportResult | None,
    ) -> None:
        lang = context.language
        data: dict[str, Any] = {
            "screen": context.screen,
            "screen_guide": _SCREEN_GUIDES[context.screen][lang],
        }
        if session is not None:
            status = session.status
            data["session"] = {
                "session_id": session.id,
                "supplier_name": session.supplier_name,
                "file_name": session.file_name,
                "sheet_name": session.sheet_name,
                "status": status.value,
                "next_step": _STATUS_NEXT_STEP[status][lang],
                "mode": session.mode,
                "based_on_plan_version": session.based_on_plan_version,
                "total_data_rows": len(session.profile.indexes_of(RowClass.DATA)),
                "ignored_rows_count": len(session.ignored_rows),
                "columns": [
                    {
                        "index": col.index,
                        "header": col.header,
                        "role": col.role.value if col.role is not None else None,
                        "decided_by": col.decided_by,
                    }
                    for col in session.columns
                ],
                "role_issues": list(session.role_issues),
                "pending_questions": [
                    {"id": q.id.value, "text": getattr(q.text, lang)} for q in session.questions
                ],
                "answered_questions": {param.value: token for param, token in session.answers.items()},
                "changes_from_saved_plan": [
                    {"kind": ch.kind, "header": ch.header, "role": ch.role, "used_by_plan": ch.used_by_plan}
                    for ch in session.changes[:8]
                ],
                "notices": [n.message for n in session.notices[:6]],
            }
            if session.fx_error:
                data["session"]["fx_error"] = session.fx_error
            if session.fx_snapshot is not None:
                data["session"]["fx_snapshot"] = {
                    "from": session.fx_snapshot.from_currency,
                    "to": session.fx_snapshot.to_currency,
                    "rate": str(session.fx_snapshot.rate),
                    "rate_type": session.fx_snapshot.rate_type,
                    "side": session.fx_snapshot.side,
                    "date": session.fx_snapshot.date,
                }
            if result is not None:
                reasons = Counter(reason for row in result.rejected for reason in row.reasons)
                data["session"]["accepted_count"] = len(result.accepted)
                data["session"]["rejected_count"] = len(result.rejected)
                data["session"]["top_rejection_reasons"] = [
                    {"reason": reason, "count": count} for reason, count in reasons.most_common(6)
                ]
            label = f"{session.supplier_name} · {session.file_name}"
            detail = f"{session.sheet_name} ({status.value})"
            collector.add(
                ("screen_guide", context.screen, session.id),
                kind="screen_guide",
                label=label,
                detail=detail,
                data=data,
                supplier_name=session.supplier_name,
                session_id=session.id,
                file_name=session.file_name,
                sheet_name=session.sheet_name,
            )
            return

        label = "Pantalla actual" if lang == "es" else "Current screen"
        collector.add(
            ("screen_guide", context.screen, None),
            kind="screen_guide",
            label=label,
            detail=_SCREEN_GUIDES[context.screen][lang],
            data=data,
            supplier_name=context.supplier_name,
        )

    def _add_session_row_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        session: ImportSession | None,
        result: ImportResult | None,
        plan: AssistantQueryPlan,
    ) -> None:
        if session is None:
            return
        lang = context.language

        if plan.row_number is not None:
            self._add_specific_session_row(collector, session, result, plan.row_number, lang)

        query = (plan.product_query or "").strip()
        if result is not None:
            if plan.only_rejected:
                matched_rejected = [
                    row for row in result.rejected if not query or _rejected_matches(row, query)
                ]
                for row in matched_rejected[:10]:
                    self._add_rejected_row_fact(collector, session, row, lang)
                return

            if query:
                matched_accepted = [row for row in result.accepted if _record_matches(row.record, query)]
                matched_rejected = [row for row in result.rejected if _rejected_matches(row, query)]
                for row in matched_accepted[:8]:
                    self._add_accepted_row_fact(collector, session, row, lang)
                for row in matched_rejected[:5]:
                    self._add_rejected_row_fact(collector, session, row, lang)
                return

            for row in result.rejected[:5]:
                self._add_rejected_row_fact(collector, session, row, lang)
            for row in result.accepted[:5]:
                self._add_accepted_row_fact(collector, session, row, lang)
            return

        # Session has no ImportResult yet; inspect raw data rows read-only.
        data_indices = session.profile.indexes_of(RowClass.DATA)
        raw_matches: list[tuple[int, Sequence[Any]]] = []
        for idx in data_indices:
            row_num = idx + 1
            cells = ImportFirstTime._effective_row(session, row_num)
            if not query or _cells_match(cells, query):
                raw_matches.append((row_num, cells))
            if len(raw_matches) >= 6:
                break
        for row_num, cells in raw_matches:
            self._add_raw_row_fact(collector, session, row_num, cells, lang)

    def _add_specific_session_row(
        self,
        collector: _EvidenceCollector,
        session: ImportSession,
        result: ImportResult | None,
        row_number: int,
        lang: str,
    ) -> None:
        if result is not None:
            for accepted in result.accepted:
                if accepted.row_number == row_number:
                    self._add_accepted_row_fact(collector, session, accepted, lang)
                    return
            for rejected in result.rejected:
                if rejected.row_number == row_number:
                    self._add_rejected_row_fact(collector, session, rejected, lang)
                    return
        if 1 <= row_number <= len(session.rows):
            cells = ImportFirstTime._effective_row(session, row_number)
            self._add_raw_row_fact(collector, session, row_number, cells, lang)

    def _add_accepted_row_fact(
        self,
        collector: _EvidenceCollector,
        session: ImportSession,
        row: AcceptedRow,
        lang: str,
    ) -> None:
        rec = row.record
        row_word = "Fila" if lang == "es" else "Row"
        collector.add(
            ("session_row", session.id, row.row_number),
            kind="session_row",
            label=f"{session.file_name} · {row_word} {row.row_number}",
            detail=f"{rec.supplier_code} — {rec.description} ({rec.unit_cost_net} {rec.currency})",
            data={
                "status": "accepted",
                "row_number": row.row_number,
                "file_name": session.file_name,
                "sheet_name": session.sheet_name,
                "record": _record_dict(rec),
                "trace": [{"step": t.step, "value": str(t.value)} for t in row.trace],
            },
            supplier_name=session.supplier_name,
            session_id=session.id,
            file_name=session.file_name,
            sheet_name=session.sheet_name,
            row_number=row.row_number,
            row_status="accepted",
            supplier_code=rec.supplier_code,
        )

    def _add_rejected_row_fact(
        self,
        collector: _EvidenceCollector,
        session: ImportSession,
        row: RejectedRow,
        lang: str,
    ) -> None:
        row_word = "Fila" if lang == "es" else "Row"
        collector.add(
            ("session_row", session.id, row.row_number),
            kind="session_row",
            label=f"{session.file_name} · {row_word} {row.row_number}",
            detail="; ".join(row.reasons),
            data={
                "status": "rejected",
                "row_number": row.row_number,
                "file_name": session.file_name,
                "sheet_name": session.sheet_name,
                "cells": [str(cell) if cell is not None else "" for cell in row.cells],
                "reasons": list(row.reasons),
            },
            supplier_name=session.supplier_name,
            session_id=session.id,
            file_name=session.file_name,
            sheet_name=session.sheet_name,
            row_number=row.row_number,
            row_status="rejected",
        )

    def _add_raw_row_fact(
        self,
        collector: _EvidenceCollector,
        session: ImportSession,
        row_number: int,
        cells: Sequence[Any],
        lang: str,
    ) -> None:
        row_word = "Fila" if lang == "es" else "Row"
        raw_status: RowStatus = "ignored" if row_number in session.ignored_rows else "raw"
        preview = " | ".join(str(cell) for cell in cells[:5] if cell is not None and str(cell).strip())
        collector.add(
            ("session_row", session.id, row_number),
            kind="session_row",
            label=f"{session.file_name} · {row_word} {row_number}",
            detail=preview or f"{row_word} {row_number}",
            data={
                "status": raw_status,
                "row_number": row_number,
                "file_name": session.file_name,
                "sheet_name": session.sheet_name,
                "cells": [str(cell) if cell is not None else "" for cell in cells],
            },
            supplier_name=session.supplier_name,
            session_id=session.id,
            file_name=session.file_name,
            sheet_name=session.sheet_name,
            row_number=row_number,
            row_status=raw_status,
        )

    def _add_product_history_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        session: ImportSession | None,
        result: ImportResult | None,
        plan: AssistantQueryPlan,
        message: str,
    ) -> None:
        query = (plan.product_query or "").strip()
        fallback_tokens = () if query else _extract_query_tokens(message)
        lang = context.language

        # Include matching rows from the active session (if any) first.
        if session is not None and result is not None and (query or fallback_tokens):
            for row in result.accepted:
                if _record_matches(row.record, query, fallback_tokens):
                    self._add_accepted_row_fact(collector, session, row, lang)
                    if collector.remaining <= MAX_FACTS - 4:
                        break

        if self._history is None:
            return

        supplier_filter = (plan.supplier_query or context.supplier_name or "").strip()
        scoped_imports = _resolve_imports(self._history, supplier_filter) if supplier_filter else ()
        all_imports = self._history.all_imports()

        matches = _search_history(self._history, scoped_imports, query, fallback_tokens)
        if not matches and scoped_imports:
            # User may be on one supplier's screen asking which supplier sells another product.
            matches = _search_history(self._history, all_imports, query, fallback_tokens)
        elif not scoped_imports:
            matches = _search_history(self._history, all_imports, query, fallback_tokens)

        # Expand matched (supplier_key, code_key) pairs to their full approved history
        # before computing deltas, so description edits between imports never skip points.
        matched_keys = {
            (summary.supplier_key, lookup_key(imported.record.supplier_code))
            for summary, imported in matches
        }
        matched_suppliers = {supplier_key for supplier_key, _ in matched_keys}
        grouped: dict[tuple[str, str], list[tuple[ImportSummary, ImportedRecord]]] = {}
        if matched_keys:
            for summary in all_imports:
                if summary.supplier_key not in matched_suppliers:
                    continue
                for imported in self._history.records_of(summary.import_id):
                    key = (summary.supplier_key, lookup_key(imported.record.supplier_code))
                    if key in matched_keys:
                        grouped.setdefault(key, []).append((summary, imported))

        # Order product series by most recent import first, newest entries first within each series.
        series_list = sorted(
            grouped.values(),
            key=lambda items: items[-1][0].imported_at,
            reverse=True,
        )
        row_word = "Fila" if lang == "es" else "Row"
        for series in series_list[:6]:
            # `series` is oldest -> newest because `all_imports` / `imports_for` are oldest first.
            counts_by_import = Counter(summary.import_id for summary, _ in series)
            enriched: list[tuple[ImportSummary, ImportedRecord, dict[str, Any]]] = []
            prev_cost: Decimal | None = None
            prev_currency: str | None = None
            for summary, imported in series:
                rec = imported.record
                ambiguous = counts_by_import[summary.import_id] > 1
                entry: dict[str, Any] = {
                    "supplier_name": summary.supplier_name,
                    "import_id": summary.import_id,
                    "imported_at": argentina_time(summary.imported_at),
                    "row_number": imported.row_number,
                    "record": _record_dict(rec),
                }
                if ambiguous:
                    entry["ambiguous_in_import"] = True
                    # Multiple rows share this code inside one import: never compute a delta
                    # within the same import or across an ambiguous boundary.
                    prev_cost = None
                    prev_currency = None
                else:
                    currency = rec.currency.strip().upper()
                    if prev_cost is not None and prev_currency == currency:
                        diff = rec.unit_cost_net - prev_cost
                        entry["previous_cost"] = str(prev_cost)
                        entry["change"] = str(diff)
                        if prev_cost != 0:
                            entry["change_pct"] = percent_text(diff / abs(prev_cost))
                    prev_cost = rec.unit_cost_net
                    prev_currency = currency
                enriched.append((summary, imported, entry))

            # Emit newest points first (up to 4 per product series).
            for summary, imported, entry in reversed(enriched[-4:]):
                rec = imported.record
                date_str = argentina_day(summary.imported_at)
                collector.add(
                    ("price_record", summary.import_id, imported.row_number, rec.supplier_code),
                    kind="price_record",
                    label=f"{summary.supplier_name} · {date_str} · {row_word} {imported.row_number}",
                    detail=f"{rec.supplier_code} — {rec.description}: {rec.unit_cost_net} {rec.currency}",
                    data=entry,
                    supplier_name=summary.supplier_name,
                    session_id=summary.import_id,
                    row_number=imported.row_number,
                    supplier_code=rec.supplier_code,
                )

    def _add_price_change_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        session: ImportSession | None,
        result: ImportResult | None,
        plan: AssistantQueryPlan,
    ) -> None:
        lang = context.language
        comparison_report: PriceReport | None = None
        current_summary: ImportSummary | None = None
        previous_summary: ImportSummary | None = None

        explicit_supplier = (plan.supplier_query or "").strip()
        override_session = session is not None and _supplier_overrides_session(
            explicit_supplier, session.supplier_name, self._history
        )

        if session is not None and self._reports is not None and not override_session:
            try:
                comparison = self._reports.compare_session(session, result=result)
                comparison_report = comparison.report
                current_summary = comparison.current
                previous_summary = comparison.previous
            except (NoPreviousImportError, InvalidOperationError) as error:
                collector.add(
                    ("price_changes_unavailable", session.id),
                    kind="screen_guide",
                    label=f"{session.supplier_name} · {session.file_name}",
                    detail=str(error),
                    data={"price_changes_status": "unavailable", "reason": str(error)},
                    supplier_name=session.supplier_name,
                    session_id=session.id,
                    file_name=session.file_name,
                    sheet_name=session.sheet_name,
                )
                return
        elif self._history is not None:
            supplier = (
                explicit_supplier
                if override_session
                else (explicit_supplier or context.supplier_name or "").strip()
            )
            imports = _resolve_imports(self._history, supplier) if supplier else self._history.all_imports()
            by_supplier: dict[str, list[ImportSummary]] = {}
            for item in imports:
                by_supplier.setdefault(item.supplier_key, []).append(item)

            if supplier and len(by_supplier) > 1:
                matching_names = [group[-1].supplier_name for group in by_supplier.values()]
                detail = (
                    f"Varios proveedores coinciden con {supplier!r}: {', '.join(matching_names)}"
                    if lang == "es"
                    else f"Multiple suppliers match {supplier!r}: {', '.join(matching_names)}"
                )
                collector.add(
                    ("price_changes_ambiguous_supplier", lookup_key(supplier)),
                    kind="screen_guide",
                    label="Proveedor ambiguo" if lang == "es" else "Ambiguous supplier",
                    detail=detail,
                    data={
                        "price_changes_status": "ambiguous_supplier",
                        "supplier_query": supplier,
                        "matching_suppliers": matching_names,
                    },
                )
                return

            supplier_imports: list[ImportSummary] = []
            if not supplier and imports:
                # Pick the supplier of the most recent approved import when none was named.
                supplier_imports = by_supplier[imports[-1].supplier_key]
            elif len(by_supplier) == 1:
                supplier_imports = next(iter(by_supplier.values()))

            if len(supplier_imports) >= 2:
                previous_summary, current_summary = supplier_imports[-2], supplier_imports[-1]
                comparison_report = compare_price_lists(
                    [item.record for item in self._history.records_of(previous_summary.import_id)],
                    [item.record for item in self._history.records_of(current_summary.import_id)],
                    DEFAULT_ANOMALY_THRESHOLD,
                )

        if comparison_report is None or current_summary is None or previous_summary is None:
            return

        summary = comparison_report.summary
        summary_data: dict[str, Any] = {
            "supplier_name": current_summary.supplier_name,
            "current_import_id": current_summary.import_id,
            "current_imported_at": argentina_time(current_summary.imported_at),
            "previous_import_id": previous_summary.import_id,
            "previous_imported_at": argentina_time(previous_summary.imported_at),
            "threshold_pct": percent_text(comparison_report.threshold),
            "unchanged": summary.unchanged,
            "increases": summary.increases,
            "decreases": summary.decreases,
            "from_zero": summary.from_zero,
            "new_products": summary.new_products,
            "discontinued": summary.discontinued,
            "currency_changed": summary.currency_changed,
            "ambiguous": summary.ambiguous,
            "anomalies": summary.anomalies,
            "median_change_pct": (
                None if summary.median_change is None else percent_text(summary.median_change)
            ),
        }
        report_label = (
            f"{current_summary.supplier_name} · Cambios de precios"
            if lang == "es"
            else f"{current_summary.supplier_name} · Price changes"
        )
        summary_detail = (
            f"+{summary.increases} / -{summary.decreases}, "
            f"{summary.anomalies} anomalías, {summary.new_products} nuevos, {summary.discontinued} discontinuados"
            if lang == "es"
            else (
                f"+{summary.increases} / -{summary.decreases}, "
                f"{summary.anomalies} anomalies, {summary.new_products} new, {summary.discontinued} discontinued"
            )
        )
        collector.add(
            ("price_report_summary", current_summary.import_id, previous_summary.import_id),
            kind="price_record",
            label=report_label,
            detail=summary_detail,
            data=summary_data,
            supplier_name=current_summary.supplier_name,
            session_id=current_summary.import_id,
        )

        query = (plan.product_query or "").strip()
        items = list(comparison_report.anomalies) + list(comparison_report.increases) + list(comparison_report.decreases)
        if query:
            items = [item for item in items if _change_matches(item.supplier_code, item.description, query)]
        for change in items[:10]:
            pct = None if change.change_ratio is None else percent_text(change.change_ratio)
            collector.add(
                ("price_change_item", current_summary.import_id, change.supplier_code),
                kind="price_record",
                label=f"{current_summary.supplier_name} · {change.supplier_code}",
                detail=(
                    f"{change.description}: {change.previous_cost} -> {change.current_cost} "
                    f"{change.currency}" + (f" ({pct}%)" if pct is not None else "")
                ),
                data={
                    "supplier_code": change.supplier_code,
                    "description": change.description,
                    "currency": change.currency,
                    "previous_cost": str(change.previous_cost),
                    "current_cost": str(change.current_cost),
                    "change": str(change.change),
                    "change_pct": pct,
                    "anomaly": change.anomaly,
                },
                supplier_name=current_summary.supplier_name,
                session_id=current_summary.import_id,
                supplier_code=change.supplier_code,
            )

        new_products = (
            [
                product
                for product in comparison_report.new_products
                if _change_matches(product.supplier_code, product.description, query)
            ]
            if query
            else list(comparison_report.new_products)
        )
        for product in new_products[:3]:
            new_prefix = "Nuevo" if lang == "es" else "New"
            collector.add(
                ("price_change_new", current_summary.import_id, product.supplier_code),
                kind="price_record",
                label=f"{current_summary.supplier_name} · {product.supplier_code}",
                detail=f"{new_prefix}: {product.description} ({product.unit_cost_net} {product.currency})",
                data={
                    "kind": "new_product",
                    "supplier_code": product.supplier_code,
                    "description": product.description,
                    "currency": product.currency,
                    "unit_cost_net": str(product.unit_cost_net),
                },
                supplier_name=current_summary.supplier_name,
                session_id=current_summary.import_id,
                supplier_code=product.supplier_code,
            )

        discontinued_products = (
            [
                product
                for product in comparison_report.discontinued
                if _change_matches(product.supplier_code, product.description, query)
            ]
            if query
            else list(comparison_report.discontinued)
        )
        for product in discontinued_products[:3]:
            disc_prefix = "Discontinuado" if lang == "es" else "Discontinued"
            collector.add(
                ("price_change_disc", previous_summary.import_id, product.supplier_code),
                kind="price_record",
                label=f"{current_summary.supplier_name} · {product.supplier_code}",
                detail=f"{disc_prefix}: {product.description} ({product.unit_cost_net} {product.currency})",
                data={
                    "kind": "discontinued",
                    "supplier_code": product.supplier_code,
                    "description": product.description,
                    "currency": product.currency,
                    "previous_cost": str(product.unit_cost_net),
                },
                supplier_name=current_summary.supplier_name,
                session_id=previous_summary.import_id,
                supplier_code=product.supplier_code,
            )

    def _add_plan_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        plan: AssistantQueryPlan,
        session: ImportSession | None,
        *,
        max_items: int,
    ) -> None:
        if self._plans is None:
            return
        supplier = (
            plan.supplier_query
            or context.supplier_name
            or (session.supplier_name if session is not None else "")
        ).strip()
        stored_plans = _resolve_plans(self._plans, supplier, limit=max_items)
        for stored, total_versions in stored_plans:
            date_iso = argentina_day(stored.created_at)
            if context.language == "es":
                v_word = "versión" if total_versions == 1 else "versiones"
                plan_detail = f"Aprobado el {date_iso} ({total_versions} {v_word})"
            else:
                v_word = "version" if total_versions == 1 else "versions"
                plan_detail = f"Approved {date_iso} ({total_versions} {v_word})"
            collector.add(
                ("plan", stored.supplier_key, stored.version),
                kind="plan",
                label=f"Plan · {stored.supplier_name} v{stored.version}",
                detail=plan_detail,
                data={
                    "supplier_name": stored.supplier_name,
                    "version": stored.version,
                    "total_versions": total_versions,
                    "created_at": argentina_time(stored.created_at),
                    "sheet_name": stored.fingerprint.sheet_name,
                    "columns": [col.header for col in stored.fingerprint.columns],
                    "rules": _summarize_plan(stored.plan),
                },
                supplier_name=stored.supplier_name,
                sheet_name=stored.fingerprint.sheet_name,
                plan_version=stored.version,
            )

    def _add_memory_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        plan: AssistantQueryPlan,
        message: str,
        *,
        max_items: int,
    ) -> None:
        if self._memory is None or max_items <= 0:
            return
        supplier = (plan.supplier_query or context.supplier_name or "").strip()
        query_parts = [part for part in (supplier, plan.product_query, message) if part]
        query = " ".join(query_parts).strip()
        memories: list[Memory] = []
        try:
            if query:
                memories = self._memory.relevant(query, max_items)
        except (EmbedderUnavailableError, MemoryUnavailableError, ModelError):
            memories = _fallback_memory_search(self._memory.list(), supplier, query, max_items)

        if not memories:
            memories = _fallback_memory_search(self._memory.list(), supplier, query, max_items)

        for mem in memories[:max_items]:
            scope = mem.supplier_name or "General"
            collector.add(
                ("memory", mem.id),
                kind="memory",
                label=f"Memoria · {scope}" if context.language == "es" else f"Memory · {scope}",
                detail=mem.text[:140],
                data={
                    "memory_id": mem.id,
                    "supplier_name": mem.supplier_name,
                    "source": mem.source,
                    "text": mem.text,
                    "updated_at": argentina_time(mem.updated_at),
                },
                supplier_name=mem.supplier_name,
                memory_id=mem.id,
            )

    def _add_general_overview_facts(
        self,
        collector: _EvidenceCollector,
        context: AssistantRequestContext,
        plan: AssistantQueryPlan,
        message: str,
    ) -> None:
        self._add_plan_facts(collector, context, plan, None, max_items=3)
        if self._history is not None:
            recent = self._history.all_imports()[-4:]
            for item in reversed(recent):
                prod_label = (
                    f"{item.record_count} producto" if item.record_count == 1 else f"{item.record_count} productos"
                ) if context.language == "es" else (
                    f"{item.record_count} product" if item.record_count == 1 else f"{item.record_count} products"
                )
                collector.add(
                    ("recent_import", item.import_id),
                    kind="price_record",
                    label=f"{item.supplier_name} · {argentina_day(item.imported_at)}",
                    detail=prod_label,
                    data={
                        "supplier_name": item.supplier_name,
                        "import_id": item.import_id,
                        "imported_at": argentina_time(item.imported_at),
                        "record_count": item.record_count,
                    },
                    supplier_name=item.supplier_name,
                    session_id=item.import_id,
                )
        self._add_memory_facts(collector, context, plan, message, max_items=3)


def _validate_input(
    context: AssistantRequestContext,
    message: str,
    history: Sequence[AssistantTurn],
) -> str:
    if context.language not in SUPPORTED_LANGUAGES:
        raise InvalidInputError(
            f"unsupported language {context.language!r}; use one of: {', '.join(sorted(SUPPORTED_LANGUAGES))}"
        )
    if context.screen not in ALLOWED_SCREENS:
        raise InvalidInputError(
            f"unsupported screen {context.screen!r}; use one of: {', '.join(sorted(ALLOWED_SCREENS))}"
        )
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= MAX_MESSAGE_LENGTH:
        raise InvalidInputError(f"message must have 1 to {MAX_MESSAGE_LENGTH} characters after trimming")
    if len(history) > MAX_HISTORY_TURNS or any(
        turn.role not in ("user", "model")
        or not isinstance(turn.text, str)
        or len(turn.text) > MAX_REPLY_LENGTH
        for turn in history
    ):
        raise InvalidInputError(
            f"history must contain at most {MAX_HISTORY_TURNS} user/model turns, "
            f"each at most {MAX_REPLY_LENGTH} characters"
        )
    return message.strip()


def _resolve_citations(
    facts: Sequence[AssistantFact], cited_ids: Sequence[str]
) -> tuple[AssistantCitation, ...]:
    by_id = {fact.citation.id: fact.citation for fact in facts}
    resolved: list[AssistantCitation] = []
    seen: set[str] = set()
    for cid in cited_ids:
        if cid in by_id and cid not in seen:
            seen.add(cid)
            resolved.append(by_id[cid])
    return tuple(resolved)


def _session_result_readonly(session: ImportSession) -> ImportResult | None:
    if session.approved and session.approved_result is not None:
        return session.approved_result
    if session.result is not None:
        return session.result
    if session.plan is None or session.status not in (
        SessionStatus.READY_FOR_PREVIEW,
        SessionStatus.APPROVED,
    ):
        return None
    profile = session.profile
    headers = [column.plan_header for column in profile.columns]
    data = [
        (index + 1, ImportFirstTime._effective_row(session, index + 1))
        for index in profile.indexes_of(RowClass.DATA)
        if (index + 1) not in session.ignored_rows
    ]
    categories = section_categories(session.rows, profile)
    return execute_numbered_rows(
        session.plan, headers, data, session.fx_snapshot, categories=categories
    )


def _record_dict(rec: ContractRecord) -> dict[str, Any]:
    data: dict[str, Any] = {
        "supplier_code": rec.supplier_code,
        "description": rec.description,
        "unit_cost_net": str(rec.unit_cost_net),
        "currency": rec.currency,
    }
    if rec.vat_rate is not None:
        data["vat_rate"] = str(rec.vat_rate)
    if rec.units_per_pack is not None:
        data["units_per_pack"] = str(rec.units_per_pack)
    if rec.barcode is not None:
        data["barcode"] = rec.barcode
    if rec.suggested_retail_price is not None:
        data["suggested_retail_price"] = str(rec.suggested_retail_price)
    if rec.unit_cost_net_converted is not None:
        data["unit_cost_net_converted"] = str(rec.unit_cost_net_converted)
    if rec.fx_rate is not None:
        data["fx_rate"] = str(rec.fx_rate)
        data["fx_date"] = rec.fx_date
    if rec.category is not None:
        data["category"] = rec.category
    return data


def _extract_query_tokens(text: str) -> tuple[str, ...]:
    tokens = [
        token for token in _TOKEN_RE.findall(lookup_key(text)) if token not in _STOPWORDS
    ]
    return tuple(dict.fromkeys(tokens))[:4]


def _record_matches(
    record: ContractRecord, query: str, fallback_tokens: Sequence[str] = ()
) -> bool:
    haystack = lookup_key(
        f"{record.supplier_code} {record.description} {record.barcode or ''}"
    )
    if query:
        needle = lookup_key(query)
        if needle in haystack:
            return True
        tokens = _extract_query_tokens(query)
        return bool(tokens) and all(token in haystack for token in tokens)
    if fallback_tokens:
        return any(token in haystack for token in fallback_tokens)
    return False


def _rejected_matches(row: RejectedRow, query: str) -> bool:
    return _cells_match(row.cells, query) or lookup_key(query) in lookup_key(" ".join(row.reasons))


def _cells_match(cells: Sequence[Any], query: str) -> bool:
    needle = lookup_key(query)
    if not needle:
        return True
    joined = lookup_key(" ".join(str(cell) for cell in cells if cell is not None))
    return needle in joined


def _change_matches(code: str, description: str, query: str) -> bool:
    needle = lookup_key(query)
    haystack = lookup_key(f"{code} {description}")
    return needle in haystack


def _supplier_overrides_session(
    explicit_supplier: str, session_supplier: str, history: PriceHistory | None
) -> bool:
    needle = lookup_key(explicit_supplier)
    if not needle:
        return False
    session_key = lookup_key(session_supplier)
    if needle == session_key:
        return False
    if history is not None and history.imports_for(explicit_supplier):
        return True
    return needle not in session_key


def _resolve_imports(history: PriceHistory, supplier: str) -> tuple[ImportSummary, ...]:
    exact = history.imports_for(supplier)
    if exact:
        return exact
    needle = lookup_key(supplier)
    if not needle:
        return ()
    return tuple(
        item
        for item in history.all_imports()
        if needle in item.supplier_key or needle in lookup_key(item.supplier_name)
    )


def _search_history(
    history: PriceHistory,
    imports: Sequence[ImportSummary],
    query: str,
    fallback_tokens: Sequence[str],
) -> list[tuple[ImportSummary, ImportedRecord]]:
    if not imports:
        return []
    exact_code_matches: list[tuple[ImportSummary, ImportedRecord]] = []
    fuzzy_matches: list[tuple[ImportSummary, ImportedRecord]] = []
    query_key = lookup_key(query) if query else ""
    for summary in imports:
        for imported in history.records_of(summary.import_id):
            rec = imported.record
            if query_key and lookup_key(rec.supplier_code) == query_key:
                exact_code_matches.append((summary, imported))
            elif query or fallback_tokens:
                if _record_matches(rec, query, fallback_tokens):
                    fuzzy_matches.append((summary, imported))
            else:
                fuzzy_matches.append((summary, imported))
    return exact_code_matches if exact_code_matches else fuzzy_matches


def _resolve_plans(
    plans: PlanRepository, supplier: str, *, limit: int
) -> list[tuple[StoredPlan, int]]:
    if supplier:
        versions = plans.versions_for(supplier)
        if versions:
            return [(versions[-1], len(versions))]
        needle = lookup_key(supplier)
        matched: list[tuple[StoredPlan, int]] = []
        for name in plans.list_suppliers():
            if needle in lookup_key(name):
                vs = plans.versions_for(name)
                if vs:
                    matched.append((vs[-1], len(vs)))
            if len(matched) >= limit:
                break
        if matched:
            return matched

    result: list[tuple[StoredPlan, int]] = []
    for name in plans.list_suppliers()[:limit]:
        vs = plans.versions_for(name)
        if vs:
            result.append((vs[-1], len(vs)))
    return result


def _summarize_plan(plan: ImportPlan) -> list[str]:
    rules: list[str] = []
    for step in plan.steps:
        if isinstance(step, Constant):
            rules.append(f"{step.field.value} = {step.value}")
        elif isinstance(step, StripVat):
            if isinstance(step.rate_from, FromConstant):
                rules.append(f"strip VAT ({step.rate_from.value}%)")
            elif isinstance(step.rate_from, FromColumn):
                rules.append(f"strip VAT from column {step.rate_from.column.header!r}")
            elif isinstance(step.rate_from, FromField):
                rules.append(f"strip VAT from field {step.rate_from.field.value}")
        elif isinstance(step, ApplyDiscounts):
            if isinstance(step.source, ConstantDiscounts):
                pcts = "+".join(str(p) for p in step.source.percents)
                rules.append(f"constant discount {pcts}%")
            elif isinstance(step.source, ColumnDiscounts):
                rules.append(f"discount from column {step.source.column.header!r}")
        elif isinstance(step, PerUnit):
            if isinstance(step.units_from, FromConstant):
                rules.append(f"divide by {step.units_from.value} units/pack")
            elif isinstance(step.units_from, FromColumn):
                rules.append(f"divide by units in column {step.units_from.column.header!r}")
        elif isinstance(step, ConvertCurrency):
            rules.append(
                f"convert {step.from_currency}->{step.to_currency} ({step.rate_type}/{step.side})"
            )
    return rules


def _fallback_memory_search(
    all_memories: Sequence[Memory], supplier: str, query: str, limit: int
) -> list[Memory]:
    supplier_key = lookup_key(supplier) if supplier else ""
    tokens = _extract_query_tokens(query)
    scored: list[tuple[int, Memory]] = []
    for mem in all_memories:
        score = 0
        mem_supplier = lookup_key(mem.supplier_name or "")
        mem_text = lookup_key(mem.text)
        if supplier_key and supplier_key in mem_supplier:
            score += 3
        for token in tokens:
            if token in mem_text or token in mem_supplier:
                score += 1
        if score > 0 or not (supplier_key or tokens):
            scored.append((score, mem))
    scored.sort(key=lambda item: (item[0], item[1].updated_at), reverse=True)
    return [mem for _, mem in scored[:limit]]
