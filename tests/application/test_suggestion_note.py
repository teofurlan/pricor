"""Notes saved from an accepted suggestion read in Spanish, including the ones stored in English (#189)."""

from dataclasses import replace
from datetime import UTC, datetime
from types import SimpleNamespace

import pytest

from pricor.importing.application.questions import question_for
from pricor.memory.application.manage_memory import ManageMemory
from pricor.memory.application.suggestion_note import in_spanish, suggestion_note
from pricor.memory.ports.memory import Memory
from pricor.shared.ports.plan_advisor import ParameterId

NOW = datetime(2026, 12, 28, tzinfo=UTC)
ENGLISH = "Acme: How are decimals written in the price column? -> Decimal comma (1.234,56)"
SPANISH = "Acme: ¿Cómo se escriben los decimales en la columna de precios? Coma decimal (1.234,56)"


def note(text, *, supplier="Acme", source="accepted_suggestion"):
    return Memory("m1", text, supplier, source, NOW, NOW)


def every_option():
    for parameter in ParameterId:
        question = question_for(parameter)
        for option in question.options if question else ():
            yield pytest.param(question, option, id=f"{parameter.value}-{option.token}")


@pytest.mark.parametrize(("question", "option"), list(every_option()))
def test_every_english_note_pricor_could_have_saved_reads_like_a_new_one(question, option):
    stored = note(f"Acme: {question.text.en} -> {option.label.en}")

    shown = in_spanish(stored)

    assert shown == replace(stored, text=suggestion_note("Acme", question, option))
    assert shown.text == f"Acme: {question.text.es} {option.label.es}"


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        (
            "Do the prices in this list already include VAT? -> No, prices are net of VAT",
            "¿Los precios de esta lista ya incluyen IVA y querés descontarlo? No, son precios sin IVA",
        ),
        (
            "In which currency are the prices? -> Euros (EUR)",
            "¿En qué moneda están los precios? Euros (EUR)",
        ),
    ],
)
def test_answers_with_a_label_no_longer_offered_are_translated_too(answer, expected):
    assert in_spanish(note(f"Acme: {answer}")).text == f"Acme: {expected}"


@pytest.mark.parametrize(
    "untouched",
    [
        note(ENGLISH, source="user_note"),
        note(ENGLISH + ", except screws"),  # edited by the store
        note(SPANISH),
        note(ENGLISH, supplier="Other"),
    ],
)
def test_text_the_store_wrote_or_edited_is_left_as_it_is(untouched):
    assert in_spanish(untouched) == untouched


def test_listed_and_retrieved_notes_are_in_spanish_without_calling_the_model_to_rewrite_them():
    stored = note(ENGLISH)
    embedded = []

    class Embedder:
        def embed(self, texts):
            embedded.extend(texts)
            return [[1.0] for _ in texts]

    store = SimpleNamespace(list=lambda: [stored], search=lambda vector, k: [stored])
    memory = ManageMemory(store, Embedder(), None)

    assert [item.text for item in memory.list()] == [SPANISH]
    assert embedded == []
    assert [item.text for item in memory.relevant("Acme", 3)] == [SPANISH]
    assert embedded == ["Acme"]
