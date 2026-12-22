from types import SimpleNamespace

from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.application.import_first_time import ClassifierStage, ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.shared.ports.model_errors import ModelUnavailableError
from pricor.shared.ports.plan_advisor import ParameterHypothesis, ParameterId, PlanProposal

from .fakes import FakeAdvisor, FakeClassifier, FakeReader
from .test_import_first_time import HEADER, ROLES, ROWS


class FakeMemory:
    def __init__(self, items=(), error=None):
        self.items = list(items)
        self.error = error
        self.calls = []

    def relevant(self, query, k):
        self.calls.append((query, k))
        if self.error is not None:
            raise self.error
        return self.items[:k]


class RecordingAdvisor(FakeAdvisor):
    def __init__(self, proposal):
        super().__init__(proposal)
        self.memory_contexts = []
        self.user_notes = []

    def propose(self, sheet, classifications, memory_context=None, language="en", user_note=None):
        self.memory_contexts.append(memory_context)
        self.user_notes.append(user_note)
        return super().propose(sheet, classifications, memory_context, language, user_note)


class OfflineEmbedder:
    def embed(self, texts):
        raise ModelUnavailableError("embedding service is down")


class UnusedStore:
    def list(self):
        return [SimpleNamespace(id="memory-a", text="VAT is included")]

    def search(self, vector, k):
        raise AssertionError("search must not run without an embedding")


def make(memory, advisor):
    repository = InMemoryImportSessionRepository()
    use_case = ImportFirstTime(
        FakeReader(ROWS),
        repository,
        [ClassifierStage("heuristics", FakeClassifier(ROLES))],
        advisor,
        id_factory=iter("abcdef").__next__,
        memory=memory,
        memory_top_k=2,
    )
    return use_case


def test_relevant_memories_use_supplier_and_normalized_headers_and_map_refs_to_ids():
    memories = [
        SimpleNamespace(id="memory-a", text="VAT is included"),
        SimpleNamespace(id="memory-b", text="Prices are per unit"),
    ]
    memory = FakeMemory(memories)
    hypothesis = ParameterHypothesis(
        ParameterId.PRICE_INCLUDES_VAT, True, 0.8, memory_refs=(2, 1)
    )
    advisor = RecordingAdvisor(PlanProposal((hypothesis,), ()))

    session = make(memory, advisor).start("lista.xlsx", "Ferreteria Ejemplo")

    assert memory.calls == [
        ("Ferreteria Ejemplo codigo descripcion precio lista iva", 2)
    ]
    assert advisor.memory_contexts == [["VAT is included", "Prices are per unit"]]
    question = next(item for item in session.questions if item.id is ParameterId.PRICE_INCLUDES_VAT)
    assert question.suggestion.memory_ids == ["memory-b", "memory-a"]


def test_memory_failure_falls_back_to_gemma_and_records_a_notice():
    memory = ManageMemory(UnusedStore(), OfflineEmbedder(), lambda _: None)
    hypothesis = ParameterHypothesis(ParameterId.PRICE_INCLUDES_VAT, True, 0.8)
    advisor = FakeAdvisor(PlanProposal((hypothesis,), ()))

    session = make(memory, advisor).start("lista.xlsx", "Ferreteria Ejemplo")

    assert [notice.code for notice in session.notices] == ["memory_unavailable"]
    assert advisor.calls == 1
    question = next(item for item in session.questions if item.id is ParameterId.PRICE_INCLUDES_VAT)
    assert question.suggestion.option == "yes"


def _vat_advisor(*refs):
    hypothesis = ParameterHypothesis(ParameterId.PRICE_INCLUDES_VAT, True, 0.8, memory_refs=refs)
    return RecordingAdvisor(PlanProposal((hypothesis,), ()))


def _vat_question(session):
    return next(item for item in session.questions if item.id is ParameterId.PRICE_INCLUDES_VAT)


def test_the_note_reaches_the_model_after_the_saved_memories():
    memory = FakeMemory([SimpleNamespace(id="memory-a", text="VAT is included")])
    advisor = _vat_advisor()

    session = make(memory, advisor).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="  Prices have VAT  "
    )

    assert session.note == "Prices have VAT"
    assert advisor.memory_contexts == [["VAT is included"]]
    assert advisor.user_notes == ["Prices have VAT"]


def test_a_blank_note_is_no_note_and_is_not_sent():
    advisor = _vat_advisor()

    session = make(None, advisor).start("lista.xlsx", "Ferreteria Ejemplo", note="   ")

    assert session.note is None
    assert advisor.user_notes == [None]


def test_the_note_reaches_the_model_without_a_memory_store():
    advisor = _vat_advisor()

    make(None, advisor).start("lista.xlsx", "Ferreteria Ejemplo", note="Prices have VAT")

    assert advisor.memory_contexts == [None]
    assert advisor.user_notes == ["Prices have VAT"]


def test_the_note_reaches_the_model_when_memory_retrieval_fails():
    memory = FakeMemory(error=ModelUnavailableError("down"))
    advisor = _vat_advisor()

    session = make(memory, advisor).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="Prices have VAT"
    )

    assert [notice.code for notice in session.notices] == ["memory_unavailable"]
    assert advisor.user_notes == ["Prices have VAT"]


def test_a_ref_to_the_note_marks_the_suggestion_and_keeps_memory_ids_for_saved_memories():
    memories = [SimpleNamespace(id="memory-a", text="VAT is included")]
    advisor = _vat_advisor(1, 2)

    session = make(FakeMemory(memories), advisor).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="Prices have VAT"
    )

    suggestion = _vat_question(session).suggestion
    assert suggestion.cites_note is True
    assert suggestion.memory_ids == ["memory-a"]


def test_a_ref_to_the_note_alone_does_not_raise_without_memories():
    session = make(None, _vat_advisor(1)).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="Prices have VAT"
    )

    suggestion = _vat_question(session).suggestion
    assert (suggestion.cites_note, suggestion.memory_ids) == (True, [])


def test_refs_to_saved_memories_do_not_cite_the_note():
    memories = [SimpleNamespace(id="memory-a", text="VAT is included")]
    session = make(FakeMemory(memories), _vat_advisor(1)).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="Prices have VAT"
    )

    suggestion = _vat_question(session).suggestion
    assert (suggestion.cites_note, suggestion.memory_ids) == (False, ["memory-a"])


def test_a_note_never_answers_a_question_by_itself():
    session = make(None, _vat_advisor(1)).start(
        "lista.xlsx", "Ferreteria Ejemplo", note="Prices include VAT, all of them"
    )

    assert session.answers == {}
    assert _vat_question(session) in session.questions
