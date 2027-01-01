"""A single currency never overwrites the currencies of the file without the user's confirmation (#319)."""

import pytest

from pricor.domain.currency_mismatch import CurrencyMismatch
from pricor.domain.roles import ColumnRole
from pricor.shared.ports.import_session import SessionStatus
from pricor.shared.ports.plan_advisor import ParameterId

from .test_currency_confirmation import DETECTED_TOKEN, WEEK1, WEEK2_NEW_VALUE, Harness, question

ONE_OF_THREE = CurrencyMismatch("ARS", 1, 3, ("USD",))
MONEDA = 2


@pytest.fixture
def harness():
    harness = Harness()
    yield harness
    harness.database.close()


def confirm(harness, session, option="ARS"):
    return harness.use_case.answer(session.id, "currency", option, confirmed=True)


def test_a_contradicting_answer_is_held_back_until_confirmed(harness):
    session = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")

    assert session.status is SessionStatus.QUESTIONS_PENDING
    assert session.plan is None
    assert ParameterId.CURRENCY not in session.answers
    assert session.currency_mismatch == ONE_OF_THREE
    assert question(session, "currency").suggestion.option == DETECTED_TOKEN


def test_the_warning_stays_while_other_questions_are_answered(harness):
    session = harness.answer(harness.start(), currency="ARS", price_includes_vat="no")

    assert session.currency_mismatch == ONE_OF_THREE
    assert ParameterId.CURRENCY not in session.answers


def test_confirming_applies_the_answer_and_keeps_the_warning_for_the_approval(harness):
    session = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")

    session = confirm(harness, session)

    assert session.status is SessionStatus.READY_FOR_PREVIEW
    assert session.currency_mismatch == ONE_OF_THREE
    approved = harness.use_case.approve(session.id)
    assert harness.use_case.get(approved.id).currency_mismatch == ONE_OF_THREE


def test_choosing_the_currencies_of_the_file_clears_the_warning(harness):
    session = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")

    session = harness.answer(session, currency=DETECTED_TOKEN, fx_conversion="keep")

    assert session.status is SessionStatus.READY_FOR_PREVIEW
    assert session.currency_mismatch is None


def test_changing_a_confirmed_answer_to_another_contradiction_asks_again(harness):
    session = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")
    confirm(harness, session)

    session = harness.answer(session, currency="USD")

    assert ParameterId.CURRENCY not in session.answers
    assert session.currency_mismatch == CurrencyMismatch("USD", 2, 3, ("ARS",))


def test_a_list_in_one_currency_is_answered_without_a_warning(harness):
    rows = [WEEK1[0], ["A1", "Antenna", "$", "1846"], ["A2", "Cable", "$", "10"]]

    session = harness.answer(harness.start(rows), price_includes_vat="no", currency="ARS")

    assert session.status is SessionStatus.READY_FOR_PREVIEW
    assert session.currency_mismatch is None


def test_an_unknown_value_does_not_hide_the_rows_that_do_contradict(harness):
    session = harness.answer(harness.start(WEEK2_NEW_VALUE), price_includes_vat="no", currency="ARS")

    assert session.currency_mismatch == CurrencyMismatch("ARS", 1, 4, ("USD",))


def test_the_held_answer_applies_when_the_column_is_no_longer_the_currency(harness):
    session = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")

    session = harness.use_case.set_roles(session.id, {MONEDA: ColumnRole.IGNORE})

    assert session.currency_mismatch is None
    assert session.answers[ParameterId.CURRENCY] == "ARS"
    assert session.status is SessionStatus.READY_FOR_PREVIEW


def test_the_next_list_asks_again_instead_of_repeating_the_answer(harness):
    first = harness.answer(harness.start(), price_includes_vat="no", currency="ARS")
    confirm(harness, first)
    harness.use_case.approve(first.id)

    second = harness.start()

    assert second.mode == "reuse"
    assert second.status is SessionStatus.QUESTIONS_PENDING
    assert second.currency_mismatch == ONE_OF_THREE
    assert [item.id for item in second.questions] == [ParameterId.CURRENCY]
    second = confirm(harness, second)
    assert second.status is SessionStatus.READY_FOR_PREVIEW
    assert second.reused_answers == {ParameterId.PRICE_INCLUDES_VAT}
