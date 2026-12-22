from decimal import Decimal
from types import SimpleNamespace

from pricor.domain.plan import ApplyDiscounts, ConstantDiscounts
from pricor.domain.plan_builder import ConstantSource, FxChoice
from pricor.domain.roles import ColumnRole as R
from pricor.entrypoints.http.presenters import _question as present_question
from pricor.importing.adapters.memory_session_repository import InMemoryImportSessionRepository
from pricor.importing.application.import_first_time import ClassifierStage, ImportFirstTime
from pricor.memory.application.manage_memory import ManageMemory
from pricor.shared.ports.model_errors import ModelUnavailableError
from pricor.shared.ports.plan_advisor import Evidence, ParameterHypothesis, ParameterId, PlanProposal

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
    vat = _vat_question(session)
    assert vat in session.questions
    assert vat.suggestion.suggested_by == "note"
    assert vat.suggestion.cites_note is True
    assert vat.note_conflict is None


def test_file_only_fx_and_discount_hypotheses_are_dropped_deterministically():
    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(
                    ParameterId.DISCOUNTS, ConstantSource((Decimal("10"),)), 0.9
                ),
                ParameterHypothesis(
                    ParameterId.FX_CONVERSION, FxChoice("blue", "venta"), 0.9
                ),
            ),
            (),
        )
    )
    use_case = make(None, advisor)
    session = use_case.start("lista.xlsx", "Ferreteria Ejemplo")

    assert all(q.id is not ParameterId.DISCOUNTS for q in session.questions)
    session = use_case.answer(session.id, "price_includes_vat", "no")
    session = use_case.answer(session.id, "currency", "USD")
    fx = next(q for q in session.questions if q.id is ParameterId.FX_CONVERSION)
    assert fx.suggestion.suggested_by == "setting"
    assert fx.suggestion.option == "oficial:venta"


def test_note_prefills_fx_and_constant_discounts_and_applies_only_after_confirmation():
    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(
                    ParameterId.PRICE_INCLUDES_VAT, False, 0.9, memory_refs=(1,)
                ),
                ParameterHypothesis(
                    ParameterId.CURRENCY, ConstantSource("USD"), 0.9, memory_refs=(1,)
                ),
                ParameterHypothesis(
                    ParameterId.FX_CONVERSION, FxChoice("blue", "venta"), 0.9, memory_refs=(1,)
                ),
                ParameterHypothesis(
                    ParameterId.DISCOUNTS,
                    ConstantSource((Decimal("10"), Decimal("5"))),
                    0.9,
                    memory_refs=(1,),
                ),
            ),
            (),
        )
    )
    use_case = make(None, advisor)
    session = use_case.start(
        "lista.xlsx",
        "Ferreteria Ejemplo",
        note="Sin IVA, en dolares al blue venta, con 10+5 de descuento",
    )

    assert session.answers == {}
    discount_q = next(q for q in session.questions if q.id is ParameterId.DISCOUNTS)
    assert discount_q.suggestion.suggested_by == "note"
    assert discount_q.suggestion.option == "constant:10+5"
    assert discount_q.options[0].token == "constant:10+5"

    session = use_case.answer(session.id, "price_includes_vat", "no")
    session = use_case.answer(session.id, "currency", "USD")
    fx_q = next(q for q in session.questions if q.id is ParameterId.FX_CONVERSION)
    assert fx_q.suggestion.suggested_by == "note"
    assert fx_q.suggestion.option == "blue:venta"

    session = use_case.answer(session.id, "fx_conversion", "keep")
    assert session.plan is None  # discount still awaits explicit confirmation
    session = use_case.answer(session.id, "discounts", "constant:10+5")
    assert session.plan is not None
    discount_steps = [step for step in session.plan.steps if isinstance(step, ApplyDiscounts)]
    assert discount_steps == [ApplyDiscounts(ConstantDiscounts((Decimal("10"), Decimal("5"))))]


def test_deterministic_header_contradiction_creates_note_conflict_and_clears_suggestion():
    rows = [
        ("Codigo", "Descripcion", "PRECIO S/IVA", "IVA"),
        ("A1", "Tornillo", "1.000,00", "21%"),
        ("A2", "Tuerca", "800,00", "21%"),
    ]
    roles = {
        "Codigo": (R.CODE, 0.99),
        "Descripcion": (R.DESCRIPTION, 0.99),
        "PRECIO S/IVA": (R.COST_PRICE, 0.99),
        "IVA": (R.VAT_RATE, 0.99),
    }
    advisor = _vat_advisor(1)
    use_case = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        advisor,
        id_factory=iter("abcdef").__next__,
    )

    session = use_case.start("lista.xlsx", "Ferreteria", note="Los precios ya tienen IVA")
    vat = _vat_question(session)

    assert vat.suggestion is None
    assert vat.note_conflict is not None
    assert vat.note_conflict.note_option == "yes"
    assert vat.note_conflict.file_option == "no"
    assert vat.note_conflict.file_evidence == (Evidence(2, "PRECIO S/IVA"),)

    from pricor.domain.plan_builder import RoleAssignment
    from pricor.domain.profile import profile_sheet
    from pricor.importing.application.note_conflicts import detect_file_signal

    for header in ("PRECIO IVA INCL.", "PRECIO IVA INCLUYE", "PRECIO C/IVA"):
        prof = profile_sheet([("Cod", header), ("A1", "100")])
        signal = detect_file_signal(
            ParameterId.PRICE_INCLUDES_VAT, [RoleAssignment(prof.columns[1], R.COST_PRICE)]
        )
        assert signal is not None and signal[0] == "yes", header

    payload = present_question(vat)
    assert payload["suggestion"] is None
    assert payload["note_conflict"] == {
        "note_option": "yes",
        "file_option": "no",
        "file_evidence": [{"column_index": 2, "sample": "PRECIO S/IVA"}],
    }


def test_detected_currency_map_contradicting_note_becomes_note_conflict():
    rows = [
        ("Codigo", "Descripcion", "Precio", "Moneda"),
        ("A1", "Tornillo", "10,00", "u$s"),
        ("A2", "Tuerca", "20,00", "u$s"),
    ]
    roles = {
        "Codigo": (R.CODE, 0.99),
        "Descripcion": (R.DESCRIPTION, 0.99),
        "Precio": (R.COST_PRICE, 0.99),
        "Moneda": (R.CURRENCY, 0.99),
    }
    advisor = RecordingAdvisor(
        PlanProposal(
            (ParameterHypothesis(ParameterId.CURRENCY, ConstantSource("ARS"), 0.9, memory_refs=(1,)),),
            (),
        )
    )
    use_case = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        advisor,
        id_factory=iter("abcdef").__next__,
    )

    session = use_case.start("lista.xlsx", "Ferreteria", note="Estan en pesos")
    currency = next(q for q in session.questions if q.id is ParameterId.CURRENCY)

    assert currency.suggestion is None
    assert currency.note_conflict is not None
    assert currency.note_conflict.note_option == "ARS"
    assert currency.note_conflict.file_option == 'map:{"u$s":"USD"}'


def test_discount_column_contradicting_note_constant_discount_becomes_note_conflict():
    rows = [
        ("Codigo", "Descripcion", "Precio", "Descuento"),
        ("A1", "Tornillo", "100,00", "5%"),
        ("A2", "Tuerca", "200,00", "5%"),
    ]
    roles = {
        "Codigo": (R.CODE, 0.99),
        "Descripcion": (R.DESCRIPTION, 0.99),
        "Precio": (R.COST_PRICE, 0.99),
        "Descuento": (R.DISCOUNT, 0.99),
    }
    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(
                    ParameterId.DISCOUNTS, ConstantSource((Decimal("10"),)), 0.9, memory_refs=(1,)
                ),
            ),
            (),
        )
    )
    use_case = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        advisor,
        id_factory=iter("abcdef").__next__,
    )

    session = use_case.start("lista.xlsx", "Ferreteria", note="Tiene 10% de descuento")
    discount_q = next(q for q in session.questions if q.id is ParameterId.DISCOUNTS)

    assert discount_q.suggestion is None
    assert discount_q.note_conflict is not None
    assert discount_q.note_conflict.note_option == "constant:10"
    assert discount_q.note_conflict.file_option == "column"
    assert discount_q.note_conflict.file_evidence == (Evidence(3, "Descuento"),)


def test_model_reported_fx_conflict_is_not_overwritten_by_default_setting():
    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(
                    ParameterId.FX_CONVERSION,
                    FxChoice("blue", "venta"),
                    0.8,
                    evidence=(Evidence(2, "TC Oficial"),),
                    memory_refs=(1,),
                    conflicts_with_file=True,
                    file_value=FxChoice("oficial", "venta"),
                ),
            ),
            (),
        )
    )
    use_case = make(None, advisor)
    session = use_case.start("lista.xlsx", "Ferreteria", note="Dolar blue venta")
    session = use_case.answer(session.id, "price_includes_vat", "no")
    session = use_case.answer(session.id, "currency", "USD")
    fx_q = next(q for q in session.questions if q.id is ParameterId.FX_CONVERSION)

    assert fx_q.suggestion is None
    assert fx_q.note_conflict is not None
    assert fx_q.note_conflict.note_option == "blue:venta"
    assert fx_q.note_conflict.file_option == "oficial:venta"


def test_note_stating_per_pack_surfaces_question_even_without_pack_column():
    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(ParameterId.PRICE_IS_PER_PACK, True, 0.9, memory_refs=(1,)),
                ParameterHypothesis(
                    ParameterId.UNITS_PER_PACK, ConstantSource(Decimal("12")), 0.9, memory_refs=(1,)
                ),
            ),
            (),
        )
    )
    use_case = make(None, advisor)
    session = use_case.start("lista.xlsx", "Ferreteria", note="Precio por caja de 12")

    pack_q = next(q for q in session.questions if q.id is ParameterId.PRICE_IS_PER_PACK)
    assert pack_q.suggestion.suggested_by == "note"
    assert pack_q.suggestion.option == "yes"

    session = use_case.answer(session.id, "price_is_per_pack", "yes")
    units_q = next(q for q in session.questions if q.id is ParameterId.UNITS_PER_PACK)
    assert units_q.suggestion.suggested_by == "note"
    assert units_q.suggestion.option == "constant:12"


def test_deterministic_header_signal_outranks_model_evidence_in_note_conflict():
    rows = [
        ("Codigo", "Descripcion", "PRECIO S/IVA", "IVA"),
        ("A1", "Tornillo", "1.000,00", "21%"),
    ]
    roles = {
        "Codigo": (R.CODE, 0.99),
        "Descripcion": (R.DESCRIPTION, 0.99),
        "PRECIO S/IVA": (R.COST_PRICE, 0.99),
        "IVA": (R.VAT_RATE, 0.99),
    }
    hypothesis = ParameterHypothesis(
        ParameterId.PRICE_INCLUDES_VAT,
        True,
        0.8,
        evidence=(Evidence(3, "21%"),),
        memory_refs=(1,),
    )
    use_case = ImportFirstTime(
        FakeReader(rows),
        InMemoryImportSessionRepository(),
        [ClassifierStage("heuristics", FakeClassifier(roles))],
        RecordingAdvisor(PlanProposal((hypothesis,), ())),
        id_factory=iter("abcdef").__next__,
    )

    vat = _vat_question(use_case.start("lista.xlsx", "Ferreteria", note="Precios con IVA"))

    assert vat.note_conflict is not None
    assert vat.note_conflict.file_option == "no"
    assert vat.note_conflict.file_evidence == (Evidence(2, "PRECIO S/IVA"),)


def test_answer_rejects_an_option_the_pending_question_does_not_offer():
    from pricor.shared.application.errors import InvalidInputError

    advisor = RecordingAdvisor(
        PlanProposal(
            (
                ParameterHypothesis(
                    ParameterId.DISCOUNTS, ConstantSource((Decimal("15"),)), 0.9, memory_refs=(1,)
                ),
            ),
            (),
        )
    )
    use_case = make(None, advisor)
    session = use_case.start("lista.xlsx", "Ferreteria", note="Con 15% de descuento")
    discount_q = next(q for q in session.questions if q.id is ParameterId.DISCOUNTS)
    assert "column" not in {option.token for option in discount_q.options}

    try:
        use_case.answer(session.id, "discounts", "column")
    except InvalidInputError:
        pass
    else:
        raise AssertionError("'column' must be rejected when the file has no discount column")

    session = use_case.answer(session.id, "discounts", "constant:15")
    assert session.answers[ParameterId.DISCOUNTS] == "constant:15"
