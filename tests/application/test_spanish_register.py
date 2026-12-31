"""Spanish text from the backend addresses the reader as "vos", like the interface (#181)."""

import re

import pytest

from pricor.assistant.application.ask_assistant import _SCREEN_GUIDES, _STATUS_NEXT_STEP
from pricor.export.adapters.reason_text import UNKNOWN_REASON_ES
from pricor.importing.application.questions import question_for
from pricor.shared.adapters.prompt_safety import LANGUAGES
from pricor.shared.ports.plan_advisor import ParameterId
from pricor.workspaces.adapters.password_reset_mailer import (
    PASSWORD_RESET_SUBJECT,
    build_password_reset_html,
    build_password_reset_text,
)

# "usted" and "tú" forms. Third person that is not an address ("Pricor reutiliza") is left out.
_NOT_VOSEO = re.compile(
    r"\b(usted|tú|puedes|quieres|tienes|quiere|revise|elija|ingrese|confirme|cargue"
    r"|ingresa|sube|elige|indica|asigna|confirma|responde|actualiza|revisa|corrige|aprueba|consulta|agrega|configura)\b",
    re.IGNORECASE,
)

_QUESTIONS = [question for parameter in ParameterId if (question := question_for(parameter)) is not None]
_TEXTS = [
    *(guide["es"] for guide in _SCREEN_GUIDES.values()),
    *(step["es"] for step in _STATUS_NEXT_STEP.values()),
    *(question.text.es for question in _QUESTIONS),
    *(option.label.es for question in _QUESTIONS for option in question.options),
    UNKNOWN_REASON_ES,
    PASSWORD_RESET_SUBJECT,
    build_password_reset_text("https://pricor.app/ingresar#reset=ejemplo"),
    re.sub(r"<[^>]+>", " ", build_password_reset_html("https://pricor.app/ingresar#reset=ejemplo")),
]


@pytest.mark.parametrize("text", _TEXTS)
def test_backend_spanish_addresses_the_reader_as_vos(text):
    assert _NOT_VOSEO.search(text) is None


def test_models_are_asked_to_write_with_voseo():
    assert '"vos"' in LANGUAGES["es"]
