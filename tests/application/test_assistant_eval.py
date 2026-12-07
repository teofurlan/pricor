from copy import deepcopy
import json

import pytest

from pricor.adapters.ollama_client import OllamaClient
from pricor.domain.parsing import lookup_key
from pricor.ports.assistant import AssistantDraft, AssistantRequestContext

from tools.benchmark.assistant_eval import (
    EVAL_CASES,
    EvalCase,
    build_eval_workspace,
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
