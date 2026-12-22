"""Labeled evaluation suite for note-based pre-filled answers (#47).

Runs every labeled Argentine supplier import note in
`tests/fixtures/note_extraction_cases.json` through `GemmaPlanAdvisor` schema
validation, deterministic conflict detection, and `ImportFirstTime`, verifying:
- No note assumption is ever applied silently (`session.answers == {}` on start).
- Uncontested note assumptions become `suggested_by="note"` pre-fills with the exact token.
- Ambiguous / non-assumption / out-of-scope notes leave zero pre-fills and zero conflicts.
- File-vs-note contradictions clear `suggestion` and populate `note_conflict`.

Set `PRICOR_LIVE_NOTE_EVAL=1` to additionally measure real local Ollama/Gemma accuracy
against the same labeled dataset.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest

from pricor.domain.roles import ColumnRole as R
from pricor.importing.adapters.gemma_advisor import GemmaPlanAdvisor
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.application.import_first_time import ClassifierStage, ImportFirstTime
from tests.adapters.gemma_fakes import FakeClient

from .fakes import FakeClassifier, FakeReader

FIXTURE_PATH = Path(__file__).resolve().parent.parent / "fixtures" / "note_extraction_cases.json"
CASES = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

SHEETS = {
    "standard": (
        [
            ("Codigo", "Descripcion", "Precio Lista", "IVA"),
            ("A1", "Tornillo 8mm", "1.210,00", "21%"),
            ("A2", "Tuerca 8mm", "968,00", "21%"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "Precio Lista": (R.COST_PRICE, 0.99),
            "IVA": (R.VAT_RATE, 0.99),
        },
    ),
    "no_vat_col": (
        [
            ("Codigo", "Descripcion", "Precio Lista"),
            ("A1", "Tornillo 8mm", "1.210,00"),
            ("A2", "Tuerca 8mm", "968,00"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "Precio Lista": (R.COST_PRICE, 0.99),
        },
    ),
    "with_pack_col": (
        [
            ("Codigo", "Descripcion", "Precio", "Unidades x bulto"),
            ("A1", "Tornillo 8mm", "1.210,00", "12"),
            ("A2", "Tuerca 8mm", "968,00", "24"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "Precio": (R.COST_PRICE, 0.99),
            "Unidades x bulto": (R.UNITS_PER_PACK, 0.99),
        },
    ),
    "header_sin_iva": (
        [
            ("Codigo", "Descripcion", "PRECIO S/IVA", "IVA"),
            ("A1", "Tornillo 8mm", "1.000,00", "21%"),
            ("A2", "Tuerca 8mm", "800,00", "21%"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "PRECIO S/IVA": (R.COST_PRICE, 0.99),
            "IVA": (R.VAT_RATE, 0.99),
        },
    ),
    "header_con_iva": (
        [
            ("Codigo", "Descripcion", "PRECIO C/IVA", "IVA"),
            ("A1", "Tornillo 8mm", "1.210,00", "21%"),
            ("A2", "Tuerca 8mm", "968,00", "21%"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "PRECIO C/IVA": (R.COST_PRICE, 0.99),
            "IVA": (R.VAT_RATE, 0.99),
        },
    ),
    "detected_usd_col": (
        [
            ("Codigo", "Descripcion", "Precio", "Moneda"),
            ("A1", "Tornillo 8mm", "10,00", "u$s"),
            ("A2", "Tuerca 8mm", "20,00", "u$s"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "Precio": (R.COST_PRICE, 0.99),
            "Moneda": (R.CURRENCY, 0.99),
        },
    ),
    "with_discount_col": (
        [
            ("Codigo", "Descripcion", "Precio", "Descuento"),
            ("A1", "Tornillo 8mm", "100,00", "5%"),
            ("A2", "Tuerca 8mm", "200,00", "5%"),
        ],
        {
            "Codigo": (R.CODE, 0.99),
            "Descripcion": (R.DESCRIPTION, 0.99),
            "Precio": (R.COST_PRICE, 0.99),
            "Descuento": (R.DISCOUNT, 0.99),
        },
    ),
}


def test_labeled_eval_dataset_covers_all_required_categories():
    categories = {case["category"] for case in CASES}
    assert len(CASES) >= 18
    assert categories == {
        "clear_single",
        "multi_assumption",
        "ambiguous_or_plain_context",
        "conflict",
    }


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_labeled_note_case_prefill_conflict_and_no_silent_apply(case):
    rows, roles = SHEETS[case["sheet"]]
    advisor = GemmaPlanAdvisor(FakeClient(case["advisor_reply"]))
    use_case = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        advisor,
        id_factory=iter("abcdef").__next__,
    )

    session = use_case.start("lista.xlsx", "Distribuidora Sur", language="es", note=case["note"])
    assert session.answers == {}, "note assumptions must never apply without explicit confirmation"

    seen_prefills: dict[str, str] = {}
    seen_conflicts: dict[str, dict[str, str | None]] = {}

    def record_questions(current):
        for q in current.questions:
            if q.suggestion is not None and q.suggestion.suggested_by == "note":
                assert q.suggestion.cites_note is True
                assert q.note_conflict is None
                seen_prefills[q.id.value] = q.suggestion.option
            if q.note_conflict is not None:
                assert q.suggestion is None
                seen_conflicts[q.id.value] = {
                    "note_option": q.note_conflict.note_option,
                    "file_option": q.note_conflict.file_option,
                }

    record_questions(session)
    for question_id, option in case.get("confirm_sequence", ()):
        session = use_case.answer(session.id, question_id, option)
        record_questions(session)

    assert seen_prefills == case["expected_prefills"]
    assert seen_conflicts == case["expected_conflicts"]


@pytest.mark.skipif(
    not os.getenv("PRICOR_LIVE_NOTE_EVAL"),
    reason="Set PRICOR_LIVE_NOTE_EVAL=1 to evaluate live local Ollama/Gemma accuracy",
)
def test_live_ollama_note_extraction_accuracy():
    from pricor.shared.adapters.ollama_client import OllamaChatClient

    client = OllamaChatClient(
        base_url=os.getenv("PRICOR_OLLAMA_URL", "http://localhost:11434"),
        model=os.getenv("PRICOR_GEMMA_MODEL", "gemma4:e4b"),
    )
    advisor = GemmaPlanAdvisor(client)
    exact_matches = 0
    for case in CASES:
        rows, roles = SHEETS[case["sheet"]]
        use_case = ImportFirstTime(
            FakeReader(rows),
            InMemoryImportSessionRepository(),
            [ClassifierStage("heuristics", FakeClassifier(roles))],
            advisor,
            id_factory=iter("abcdef").__next__,
        )
        session = use_case.start("lista.xlsx", "Distribuidora Sur", language="es", note=case["note"])
        seen_prefills = {
            q.id.value: q.suggestion.option
            for q in session.questions
            if q.suggestion is not None and q.suggestion.suggested_by == "note"
        }
        if seen_prefills == {
            k: v
            for k, v in case["expected_prefills"].items()
            if k in {q.id.value for q in session.questions}
        }:
            exact_matches += 1
    assert exact_matches / len(CASES) >= 0.8
