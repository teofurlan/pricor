"""The text of a note saved from an accepted suggestion, in Spanish like the interface.

Notes used to be stored in English as "<supplier>: <question> -> <answer>". They are translated
when read, not rewritten: the stored text and its embedding stay as they are, so no model runs.
"""

from __future__ import annotations

from dataclasses import replace

from pricor.importing.application.questions import question_for
from pricor.memory.ports.memory import Memory
from pricor.shared.ports.plan_advisor import ParameterId
from pricor.shared.ports.question_model import LocalizedText, Option, Question

# Answers offered in the past that a stored note may still quote.
_FORMER_LABELS: dict[ParameterId, tuple[LocalizedText, ...]] = {
    ParameterId.PRICE_INCLUDES_VAT: (
        LocalizedText("No, prices are net of VAT", "No, son precios sin IVA"),
    ),
    ParameterId.CURRENCY: (LocalizedText("Euros (EUR)", "Euros (EUR)"),),
}


def suggestion_note(supplier_name: str, question: Question, option: Option) -> str:
    return f"{supplier_name}: {_statement(question, option.label)}"


def in_spanish(memory: Memory) -> Memory:
    """The note with its English text in Spanish; anything the store wrote or edited is unchanged."""
    prefix = f"{memory.supplier_name}: "
    if memory.source != "accepted_suggestion" or not memory.text.startswith(prefix):
        return memory
    spanish = _SPANISH_BY_ENGLISH.get(memory.text.removeprefix(prefix))
    return memory if spanish is None else replace(memory, text=prefix + spanish)


def _statement(question: Question, label: LocalizedText) -> str:
    return f"{question.text.es} {label.es}"


def _translations() -> dict[str, str]:
    table = {}
    for parameter in ParameterId:
        question = question_for(parameter)
        if question is None:
            continue
        labels = (*(option.label for option in question.options), *_FORMER_LABELS.get(parameter, ()))
        for label in labels:
            table[f"{question.text.en} -> {label.en}"] = _statement(question, label)
    return table


_SPANISH_BY_ENGLISH = _translations()
