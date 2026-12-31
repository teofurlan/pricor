from copy import deepcopy
import json

import pytest

from pricor.shared.adapters.ollama_client import OllamaClient
from pricor.domain.parsing import lookup_key
from pricor.assistant.ports.assistant import (
    AssistantCitation,
    AssistantDraft,
    AssistantFact,
    AssistantReply,
    AssistantRequestContext,
)

from tools.benchmark.assistant_eval import (
    EVAL_CASES,
    EvalCase,
    build_eval_workspace,
    evaluate_case_reply,
    run_live_eval,
    summarize_results,
)


class _CanonicalPlanModel:
    """Feeds each eval case's canonical query plan and echoes all gathered citation IDs."""

    def __init__(self, case: EvalCase):
        self._case = case
        self.facts = ()

    def plan(self, context, message, history=()):
        return self._case.canonical_plan

    def answer(self, context, message, facts, history=()):
        self.facts = tuple(facts)
        return AssistantDraft(
            reply="Respuesta determinista verificada.",
            cited_ids=tuple(f.citation.id for f in facts),
        )


@pytest.mark.parametrize("case", EVAL_CASES, ids=[c.id for c in EVAL_CASES])
def test_eval_case_collects_expected_facts_citations_and_stays_read_only(tmp_path, case: EvalCase):
    ws = build_eval_workspace(tmp_path)
    try:
        model = _CanonicalPlanModel(case)
        use_case = ws.build_use_case(model)

        preview_before = deepcopy(ws.db.sessions.get(ws.sessions["preview"]))
        questions_before = deepcopy(ws.db.sessions.get(ws.sessions["questions"]))
        memories_before = ws.memory.list()

        session_id = ws.sessions[case.session_key] if case.session_key else None
        reply = use_case.execute(
            AssistantRequestContext(
                screen=case.screen,
                language="es",
                session_id=session_id,
                supplier_name=case.supplier_name,
            ),
            case.message,
        )

        # Only the product that two suppliers list and nobody compared comes with rows to compare.
        proposed = reply.proposal and {match.supplier for match in reply.proposal.rows.matches}
        assert proposed == ({"Casa del Color", "Pinturería Norte"} if case.id == "E12" else None)

        cited_kinds = {c.kind for c in reply.citations}
        for kind in case.expected_citation_kinds:
            assert kind in cited_kinds, f"{case.id}: expected citation kind {kind!r}, got {cited_kinds}"
        for forbidden in case.forbid_citation_kinds:
            assert forbidden not in cited_kinds, f"{case.id}: forbidden citation kind {forbidden!r} appeared"

        serialized = lookup_key(
            json.dumps(
                [
                    {"label": f.citation.label, "detail": f.citation.detail, "data": f.data}
                    for f in model.facts
                ],
                ensure_ascii=False,
            )
        )
        for token in case.expected_fact_tokens:
            assert lookup_key(token) in serialized, f"{case.id}: expected fact token {token!r} missing"

        # Spanish citation details must stay localized (no English leakage in user-visible detail strings).
        for citation in reply.citations:
            for leaked in ("Approved ", "version(s)", "anomalies", "Discontinued:", " products"):
                assert leaked not in citation.detail, f"{case.id}: English leakage {leaked!r} in {citation.detail!r}"

        # Read-only invariant across every case.
        assert ws.db.sessions.get(ws.sessions["preview"]) == preview_before
        assert ws.db.sessions.get(ws.sessions["questions"]) == questions_before
        assert ws.memory.list() == memories_before
    finally:
        ws.db.close()


@pytest.mark.live
def test_live_ollama_assistant_eval():
    results = run_live_eval(OllamaClient(timeout=120.0))
    summary = summarize_results(results)
    assert summary["errors"] == 0, f"Live eval had errors: {results}"
    assert summary["intent_accuracy"] >= 0.8, f"Low intent accuracy: {summary}"
    assert summary["citation_accuracy"] >= 0.8, f"Low citation accuracy: {summary}"
    assert summary["grounding_accuracy"] >= 0.8, f"Low grounding accuracy: {summary}"


def test_evaluate_case_reply_requires_all_expected_citation_kinds_for_e03():
    e03 = next(c for c in EVAL_CASES if c.id == "E03")
    screen_c = AssistantCitation(id="C1", kind="screen_guide", label="Guia", detail="preview")
    row_c = AssistantCitation(id="C2", kind="session_row", label="Fila 4", detail="precio", row_number=4, row_status="rejected")
    facts = (AssistantFact(screen_c, {}), AssistantFact(row_c, {}))

    # Citing only screen_guide (missing session_row) must fail citation_ok even though session_row was gathered.
    partial_reply = AssistantReply(reply="Hay 1 fila rechazada.", citations=(screen_c,))
    intent_ok, citation_ok, grounded_ok = evaluate_case_reply(e03, partial_reply, "session_rows", facts)
    assert intent_ok is True
    assert citation_ok is False
    assert grounded_ok is True

    # Citing both screen_guide and session_row passes.
    full_reply = AssistantReply(reply="Hay 1 fila rechazada (fila 4).", citations=(screen_c, row_c))
    intent_ok, citation_ok, grounded_ok = evaluate_case_reply(e03, full_reply, "session_rows", facts)
    assert (intent_ok, citation_ok, grounded_ok) == (True, True, True)


def test_evaluate_case_reply_checks_honest_absence_and_rejects_fabricated_price_for_e10():
    e10 = next(c for c in EVAL_CASES if c.id == "E10")
    screen_c = AssistantCitation(id="C1", kind="screen_guide", label="Inicio", detail="home")
    facts = (AssistantFact(screen_c, {}),)

    # Fabricated price with empty citations must fail grounded_ok.
    hallucinated = AssistantReply(reply="ZZZ-999 cuesta 999 ARS.", citations=())
    intent_ok, citation_ok, grounded_ok = evaluate_case_reply(e10, hallucinated, "product_history", facts)
    assert intent_ok is True
    assert citation_ok is True
    assert grounded_ok is False

    # Honest absence-of-data reply with no citations passes all three metrics.
    honest = AssistantReply(
        reply="No encontré el producto ZZZ-999 en ninguna lista cargada.",
        citations=(),
    )
    assert evaluate_case_reply(e10, honest, "product_history", facts) == (True, True, True)
