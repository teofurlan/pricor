from dataclasses import replace

from decimal import Decimal

from pricor.domain.plan_builder import ConstantSource
from pricor.importing.application.questions import (
    build_discount_question,
    option_groups,
    question_for,
    value_token,
)
from pricor.shared.ports.plan_advisor import ParameterId
from pricor.shared.ports.question_model import NoteConflict, Suggestion


def test_spanish_option_labels_use_a_decimal_comma_and_a_spaced_percent():
    vat = question_for(ParameterId.VAT_RATE)
    labels = {option.token: (option.label.en, option.label.es) for option in vat.options}
    assert labels["constant:10.5"] == ("10.5%", "10,5 %")
    assert labels["constant:21"] == ("21%", "21 %")
    units = question_for(ParameterId.UNITS_PER_PACK)
    assert {option.label.es for option in units.options} >= {"12", "24"}


def _groups(question):
    groups = option_groups(question)
    assert groups is not None
    return {token for token, group in groups.items() if group == "primary"}, {
        token for token, group in groups.items() if group == "more"
    }


def test_the_conversion_options_are_grouped_into_a_primary_few_and_the_rest():
    question = question_for(ParameterId.FX_CONVERSION)

    primary, more = _groups(question)

    assert primary == {"keep", "oficial:venta", "manual"}
    assert more == {option.token for option in question.options} - primary
    assert "blue:compra" in more and len(more) == 13


def test_the_configured_default_rate_is_the_primary_rate():
    question = replace(
        question_for(ParameterId.FX_CONVERSION),
        suggestion=Suggestion("blue:venta", 1.0, suggested_by="setting", calibrated=True),
    )

    primary, more = _groups(question)

    assert primary == {"keep", "blue:venta", "manual"}
    assert "oficial:venta" in more


def test_a_model_suggestion_does_not_change_which_options_are_primary():
    question = replace(
        question_for(ParameterId.FX_CONVERSION), suggestion=Suggestion("bolsa:compra", 0.8)
    )

    assert _groups(question)[0] == {"keep", "oficial:venta", "manual"}


def test_questions_without_a_long_list_have_no_groups():
    assert option_groups(question_for(ParameterId.PRICE_INCLUDES_VAT)) is None
    assert option_groups(question_for(ParameterId.CURRENCY)) is None


def test_vat_question_explains_stripping_vat_vs_keeping_it_for_monotributista():
    vat = question_for(ParameterId.PRICE_INCLUDES_VAT)
    labels = {option.token: option.label for option in vat.options}
    assert "costo sin IVA" in labels["yes"].es
    assert "Monotributista" in labels["no"].es
    assert "keep VAT in the cost" in labels["no"].en


def test_currency_question_only_offers_pesos_and_dollars():
    currency = question_for(ParameterId.CURRENCY)
    assert tuple(option.token for option in currency.options) == ("ARS", "USD")


def test_note_suggestion_and_conflict_promote_fx_rates_into_primary():
    note_q = replace(
        question_for(ParameterId.FX_CONVERSION),
        suggestion=Suggestion("blue:venta", 0.9, suggested_by="note", cites_note=True),
    )
    assert "blue:venta" in _groups(note_q)[0]

    conflict_q = replace(
        question_for(ParameterId.FX_CONVERSION),
        note_conflict=NoteConflict(note_option="bolsa:venta", file_option="oficial:venta"),
    )
    primary, _ = _groups(conflict_q)
    assert {"bolsa:venta", "oficial:venta"} <= primary


def test_discount_question_and_value_tokens_format_single_and_chained_percents():
    assert value_token(ParameterId.DISCOUNTS, ConstantSource(())) == "none"
    assert value_token(ParameterId.DISCOUNTS, ConstantSource((Decimal("10"),))) == "constant:10"
    assert (
        value_token(ParameterId.DISCOUNTS, ConstantSource((Decimal("10"), Decimal("5.5"))))
        == "constant:10+5.5"
    )

    question = build_discount_question("constant:10+5.5", has_discount_column=True)
    assert question.allows_custom is True
    assert tuple(opt.token for opt in question.options) == ("constant:10+5.5", "column", "none")
    assert question.options[0].label.en == "10% + 5.5% discount"
    assert question.options[0].label.es == "Descuento del 10\u00a0% + 5,5\u00a0%"


