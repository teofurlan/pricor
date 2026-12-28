"""A model's "per pack" guess is only suggested when something other than the guess supports it.

Accepting it divides every cost by the pack size, and a units-per-pack column alone does not say
what the price is for (issue #180).
"""

from types import SimpleNamespace

import pytest

from pricor.domain.roles import ColumnRole as R
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.application.ask_about_question import AskAboutQuestion
from pricor.importing.application.import_first_time import ClassifierStage, ImportFirstTime
from pricor.importing.ports.question_helper import QuestionReply
from pricor.memory.application.manage_memory import ManageMemory
from pricor.shared.application.errors import AcceptedSuggestionConflictError
from pricor.shared.ports.plan_advisor import ParameterHypothesis, ParameterId, PlanProposal

from .fakes import FakeAdvisor, FakeClassifier, FakeReader

PER_PACK = ParameterId.PRICE_IS_PER_PACK


class FakeMemory:
    def relevant(self, query, k):
        return [SimpleNamespace(id="memory-a", text="Ferreteria: prices are per pack")]


def start(price_header="Precio", *, value=True, memory_refs=(), memory=None):
    """Import a synthetic hardware list with a pack-quantity column and a confident model."""
    header = ("Codigo", "Descripcion", price_header, "Unid x bulto")
    rows = [
        header,
        ("A1", "Tornillo 6x40", "85,50", "100"),
        ("A2", "Pinza universal", "9.450,00", "6"),
        ("A3", "Martillo", "12.300,00", "12"),
    ]
    roles = dict(zip(header, [(r, 0.95) for r in (R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK)]))
    advisor = FakeAdvisor(
        PlanProposal((ParameterHypothesis(PER_PACK, value, 0.95, memory_refs=memory_refs),), ())
    )
    imports = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        advisor,
        memory=memory,
    )
    return imports, imports.start("lista.xlsx", "Ferreteria")


def per_pack_question(session):
    return next(q for q in session.questions if q.id is PER_PACK)


@pytest.mark.parametrize("price_header", ["Precio", "Precio unitario", "Precio x unidad"])
def test_a_pack_quantity_column_alone_does_not_support_a_per_pack_suggestion(price_header):
    _, session = start(price_header)

    question = per_pack_question(session)

    assert question.suggestion is None
    assert [option.token for option in question.options] == ["yes", "no"]  # still asked


@pytest.mark.parametrize("price_header", ["Precio x bulto", "Precio por caja", "PRECIO BULTO"])
def test_a_price_header_that_says_per_pack_keeps_the_suggestion(price_header):
    _, session = start(price_header)

    suggestion = per_pack_question(session).suggestion

    assert (suggestion.option, suggestion.confidence) == ("yes", 0.95)


def test_a_per_unit_suggestion_is_kept():
    _, session = start(value=False)

    assert per_pack_question(session).suggestion.option == "no"


def test_a_saved_memory_supports_the_suggestion_unless_the_header_says_per_unit():
    _, supported = start(memory_refs=(1,), memory=FakeMemory())
    _, contradicted = start("Precio unitario", memory_refs=(1,), memory=FakeMemory())

    assert per_pack_question(supported).suggestion.memory_ids == ["memory-a"]
    assert per_pack_question(contradicted).suggestion is None


@pytest.mark.parametrize(("price_header", "expected"), [("Precio", None), ("Precio x bulto", "yes")])
def test_the_question_assistant_sees_the_same_suggestion_after_the_answer(price_header, expected):
    imports, session = start(price_header)
    imports.answer(session.id, PER_PACK.value, "yes")
    contexts = []

    class Helper:
        def ask(self, context, message, history=()):
            contexts.append(context)
            return QuestionReply("Check it with your supplier.", None)

    AskAboutQuestion(imports.get, Helper()).execute(session.id, PER_PACK.value, "Why?")

    suggestion = contexts[0].question.suggestion
    assert (suggestion.option if suggestion else None) == expected


def test_only_a_suggestion_that_was_shown_can_be_saved_as_accepted():
    class Embedder:
        def embed(self, texts):
            return [[1.0] for _ in texts]

    saved = []
    store = SimpleNamespace(add=lambda memory, embedding: saved.append(memory))

    def remember(price_header):
        imports, session = start(price_header)
        imports.answer(session.id, PER_PACK.value, "yes")
        ManageMemory(store, Embedder(), imports.get).create_accepted_suggestion(
            session.id, PER_PACK.value
        )

    remember("Precio x bulto")
    with pytest.raises(AcceptedSuggestionConflictError):
        remember("Precio")
    assert len(saved) == 1
