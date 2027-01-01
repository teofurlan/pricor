"""Deterministic questions for the plan parameters the builder could not resolve.

Every unresolved parameter becomes a question with closed options, a stable id
(a `ParameterId`) and text in English and Spanish. A model may only *decorate*
a question: its hypothesis becomes a `Suggestion` (never applied) and its own
wording is kept as `model_phrasing`. The question exists whether or not a
model said anything.
"""

from collections.abc import Mapping, Sequence
from dataclasses import replace
from decimal import Decimal

from pricor.shared.application.errors import InvalidInputError
from pricor.domain.fx import MANUAL, MARKET_RATE_TYPES, SIDES
from pricor.domain.plan_builder import (
    ColumnSource,
    ConstantSource,
    FxChoice,
    KeepOriginalCurrency,
    RoleAssignment,
    UnresolvedParameter,
)
from pricor.domain.roles import ColumnRole
from pricor.importing.application.note_conflicts import detect_file_signal, detected_map_agrees
from pricor.shared.ports.plan_advisor import (
    CURRENCY_MAP_PREFIX,
    ParameterHypothesis,
    ParameterId,
    ParameterValue,
    PlanProposal,
    SeparatorChoice,
    currency_map_token,
    parse_value,
)
from pricor.shared.ports.question_model import LocalizedText, NoteConflict, Option, Question, Suggestion


def _text(en: str, es: str) -> LocalizedText:
    return LocalizedText(en, es)


def _yes_no(yes: LocalizedText, no: LocalizedText) -> tuple[Option, ...]:
    return Option("yes", yes), Option("no", no)


def _constants(values: Sequence[str], suffix: str = "") -> tuple[Option, ...]:
    return tuple(
        # Spanish writes a decimal comma and spaces the percent sign: "10,5 %".
        Option(
            f"constant:{value}",
            _text(f"{value}{suffix}", value.replace(".", ",") + (f" {suffix}" if suffix else "")),
        )
        for value in values
    )


_RATE_NAMES = {
    "oficial": _text("Official", "Oficial"),
    "blue": _text("Blue", "Blue"),
    "bolsa": _text("MEP (bolsa)", "MEP (bolsa)"),
    "contadoconliqui": _text("CCL (contado con liqui)", "CCL (contado con liqui)"),
    "mayorista": _text("Wholesale (mayorista)", "Mayorista"),
    "cripto": _text("Crypto", "Cripto"),
    "tarjeta": _text("Card (tarjeta)", "Tarjeta"),
}
_SIDE_NAMES = {
    "venta": _text("sell rate (venta)", "venta"),
    "compra": _text("buy rate (compra)", "compra"),
}


def _fx_options() -> tuple[Option, ...]:
    keep = Option(
        "keep",
        _text(
            "Keep the original currency (no conversion)",
            "Mantener la moneda original (sin conversión)",
        ),
    )
    rates = tuple(
        Option(
            f"{rate}:{side}",
            _text(
                f"Convert to ARS: {_RATE_NAMES[rate].en}, {_SIDE_NAMES[side].en}",
                f"Convertir a ARS: {_RATE_NAMES[rate].es}, {_SIDE_NAMES[side].es}",
            ),
        )
        for rate in MARKET_RATE_TYPES
        for side in SIDES
    )
    manual = Option(
        MANUAL,
        _text("Convert to ARS with a rate I type in", "Convertir a ARS con una cotización que escribo yo"),
    )
    return (keep, *rates, manual)


_TEXTS: dict[ParameterId, LocalizedText] = {
    ParameterId.NUMBER_FORMAT: _text(
        "How are decimals written in the price column?",
        "¿Cómo se escriben los decimales en la columna de precios?",
    ),
    ParameterId.PRICE_INCLUDES_VAT: _text(
        "Do the prices in this list already include VAT?",
        "¿Los precios de esta lista ya incluyen IVA y querés descontarlo?",
    ),
    ParameterId.VAT_RATE: _text(
        "Which VAT rate is included in the prices?",
        "¿Qué alícuota de IVA incluyen los precios?",
    ),
    ParameterId.PRICE_IS_PER_PACK: _text(
        "Is the price for a whole pack or for a single unit?",
        "¿El precio es por bulto completo o por unidad?",
    ),
    ParameterId.UNITS_PER_PACK: _text(
        "How many units does each pack contain?",
        "¿Cuántas unidades trae cada bulto?",
    ),
    ParameterId.DISCOUNTS: _text(
        "Should a discount be applied to the prices?",
        "¿Se aplica algún descuento sobre los precios?",
    ),
    ParameterId.CURRENCY: _text(
        "In which currency are the prices?",
        "¿En qué moneda están los precios?",
    ),
    ParameterId.FX_CONVERSION: _text(
        "Some prices are in a foreign currency. Convert them to ARS, and with which exchange rate?",
        "Hay precios en moneda extranjera. ¿Se convierten a ARS y con qué cotización?",
    ),
}

_OPTIONS: dict[ParameterId, tuple[Option, ...]] = {
    ParameterId.NUMBER_FORMAT: (
        Option("decimal_comma", _text("Decimal comma (1.234,56)", "Coma decimal (1.234,56)")),
        Option("decimal_point", _text("Decimal point (1,234.56)", "Punto decimal (1,234.56)")),
    ),
    ParameterId.PRICE_INCLUDES_VAT: _yes_no(
        _text(
            "Yes, VAT is included",
            "Sí, incluyen IVA: descontarlo para obtener el costo sin IVA (Responsable Inscripto)",
        ),
        _text(
            "No: prices are net of VAT, or keep VAT in the cost",
            "No: son precios sin IVA, o mantener el IVA en el costo (Monotributista)",
        ),
    ),
    ParameterId.VAT_RATE: _constants(("21", "10.5"), "%"),
    ParameterId.PRICE_IS_PER_PACK: _yes_no(
        _text("Per pack: divide by the units in the pack", "Por bulto: dividir por las unidades"),
        _text("Per unit: use the price as it is", "Por unidad: usar el precio tal cual"),
    ),
    ParameterId.UNITS_PER_PACK: _constants(("2", "6", "10", "12", "24", "50", "100")),
    ParameterId.DISCOUNTS: (
        Option("none", _text("No discount", "Sin descuento")),
        Option(
            "column",
            _text("Use the discount column from the file", "Usar la columna de descuento del archivo"),
        ),
    ),
    ParameterId.CURRENCY: (
        Option("ARS", _text("Argentine pesos (ARS)", "Pesos argentinos (ARS)")),
        Option("USD", _text("US dollars (USD)", "Dólares estadounidenses (USD)")),
    ),
    ParameterId.FX_CONVERSION: _fx_options(),
}

_CUSTOM = frozenset({ParameterId.VAT_RATE, ParameterId.UNITS_PER_PACK, ParameterId.DISCOUNTS})


def discount_label(percents: Sequence[Decimal]) -> LocalizedText:
    """Format one or more chained discount percentages in English and Spanish."""
    en = " + ".join(f"{format(p.normalize(), 'f')}%" for p in percents)
    es = " + ".join(f"{format(p.normalize(), 'f').replace('.', ',')}\u00a0%" for p in percents)
    return _text(f"{en} discount", f"Descuento del {es}")


def build_discount_question(
    proposed_token: str | None = None,
    *,
    has_discount_column: bool = False,
    reason: str = "your import note mentions a discount",
) -> Question:
    """Build a confirmation question for a discount proposed by the user's import note."""
    options: list[Option] = []
    if proposed_token is not None and proposed_token.startswith("constant:"):
        parsed = parse_value(ParameterId.DISCOUNTS, proposed_token)
        if isinstance(parsed, ConstantSource) and isinstance(parsed.value, tuple) and parsed.value:
            options.append(Option(proposed_token, discount_label(parsed.value)))
    if has_discount_column:
        options.append(
            Option(
                "column",
                _text(
                    "Use the discount column from the file",
                    "Usar la columna de descuento del archivo",
                ),
            )
        )
    options.append(Option("none", _text("No discount", "Sin descuento")))
    return Question(
        ParameterId.DISCOUNTS,
        _TEXTS[ParameterId.DISCOUNTS],
        tuple(options),
        reason,
        allows_custom=True,
    )


def build_questions(
    unresolved: Sequence[UnresolvedParameter],
) -> tuple[tuple[Question, ...], tuple[str, ...]]:
    """Split the builder's unresolved parameters into questions and role issues.

    A parameter that is not a plan parameter (a missing or duplicated column)
    cannot be answered with a closed option: it is returned as an issue that
    the user fixes by changing column roles.
    """
    questions: dict[ParameterId, Question] = {}
    issues: list[str] = []
    for item in unresolved:
        try:
            parameter = ParameterId(item.parameter)
        except ValueError:
            issues.append(item.reason)
            continue
        if parameter not in _OPTIONS:
            issues.append(item.reason)
            continue
        question = Question(
            parameter,
            _TEXTS[parameter],
            _OPTIONS[parameter],
            item.reason,
            allows_custom=parameter in _CUSTOM,
        )
        if item.detected_map:
            question = _with_detected_map(question, item.detected_map)
        questions.setdefault(parameter, question)
    return tuple(questions.values()), tuple(issues)


def _with_detected_map(question: Question, detected: Mapping[str, str]) -> Question:
    """Offer what the column's values read as: a labeled option, suggested but never applied."""
    option = _map_option(detected)
    return replace(
        question,
        options=(option, *question.options),
        suggestion=Suggestion(option.token, 1.0, suggested_by="detected", calibrated=True),
    )


def _map_option(table: Mapping[str, str]) -> Option:
    listing = ", ".join(f'"{key}" → {code}' for key, code in table.items())
    return Option(currency_map_token(dict(table)), _text(f"Detected: {listing}", f"Detectado: {listing}"))


_DEFAULT_PRIMARY_RATE = "oficial:venta"


def option_groups(question: Question) -> dict[str, str] | None:
    """Presentation groups for a question with a long list: token -> "primary" | "more".

    Only the exchange-rate question has them. Primary options are keeping the
    original currency, the manual rate and the configured default rate (the
    suggestion that comes from the setting, else the official sell rate); the
    other market rates are "more". Purely presentational: the set of valid
    answers does not depend on it.
    """
    if question.id is not ParameterId.FX_CONVERSION:
        return None
    suggestion = question.suggestion
    default = (
        suggestion.option
        if suggestion is not None and suggestion.suggested_by == "setting"
        else _DEFAULT_PRIMARY_RATE
    )
    primary = {"keep", MANUAL, default}
    if suggestion is not None and suggestion.suggested_by == "note":
        primary.add(suggestion.option)
    if question.note_conflict is not None:
        primary.add(question.note_conflict.note_option)
        if question.note_conflict.file_option is not None:
            primary.add(question.note_conflict.file_option)
    return {option.token: "primary" if option.token in primary else "more" for option in question.options}


def question_for(parameter: ParameterId) -> Question | None:
    """The undecorated question for a plan parameter, if it can be asked at all."""
    if parameter not in _OPTIONS:
        return None
    return Question(
        parameter,
        _TEXTS[parameter],
        _OPTIONS[parameter],
        "",
        allows_custom=parameter in _CUSTOM,
    )


def answered_question(parameter: ParameterId, token: str) -> Question | None:
    """The question behind an answer, with a readable option for a currency map.

    The map comes from the file, so the generic question does not offer it.
    """
    question = question_for(parameter)
    if question is None or parameter is not ParameterId.CURRENCY:
        return question
    value = accepted_value(question, token)
    if not isinstance(value, ColumnSource) or not value.value_map:
        return question
    option = replace(_map_option({key: str(code) for key, code in value.value_map.items()}), token=token)
    return replace(question, options=(option, *question.options))


def value_token(parameter: ParameterId, value: ParameterValue) -> str | None:
    """Inverse of `parse_value`; `None` when the value has no token form."""
    match value:
        case bool():
            return "yes" if value else "no"
        case SeparatorChoice(decimal_sep=",", thousands_sep="."):
            return "decimal_comma"
        case SeparatorChoice(decimal_sep=".", thousands_sep=","):
            return "decimal_point"
        case ConstantSource(value=Decimal() as number):
            return f"constant:{format(number.normalize(), 'f')}"
        case ConstantSource(value=()) if parameter is ParameterId.DISCOUNTS:
            return "none"
        case ConstantSource(value=tuple() as percents) if parameter is ParameterId.DISCOUNTS and percents:
            return "constant:" + "+".join(format(p.normalize(), "f") for p in percents)
        case ConstantSource(value=str() as text):
            return text
        case ColumnSource(value_map=table) if parameter is ParameterId.CURRENCY and table:
            return currency_map_token({key: str(code) for key, code in table.items()})
        case ColumnSource():
            return "column"
        case KeepOriginalCurrency():
            return "keep"
        case FxChoice(rate_type=rate_type) if rate_type == MANUAL:
            return MANUAL
        case FxChoice(rate_type=rate_type, side=side):
            return f"{rate_type}:{side}"
    return None


def accepted_value(question: Question, token: str) -> ParameterValue | None:
    """The typed value for `token` if the question accepts it, else `None`."""
    listed = any(option.token == token for option in question.options)
    custom = question.allows_custom and token.startswith("constant:")
    edited_map = question.id is ParameterId.CURRENCY and token.startswith(CURRENCY_MAP_PREFIX)
    if not (listed or custom or edited_map):
        return None
    try:
        return parse_value(question.id, token)
    except ValueError:
        return None


def parse_answer(question: Question, token: str) -> ParameterValue:
    value = accepted_value(question, token)
    if value is None:
        allowed = ", ".join(option.token for option in question.options)
        extra = " or a constant such as constant:<number>" if question.allows_custom else ""
        raise InvalidInputError(
            f"'{token}' is not an option for '{question.id.value}'; use one of: {allowed}{extra}"
        )
    return value


_NOTE_ONLY_PARAMETERS = frozenset({ParameterId.FX_CONVERSION, ParameterId.DISCOUNTS})


def _cites_note(proposal: PlanProposal, memory_refs: Sequence[int]) -> bool:
    return proposal.has_note and (len(proposal.memory_ids) + 1) in memory_refs


def note_driven_questions(
    proposal: PlanProposal | None,
    assignments: Sequence[RoleAssignment],
    answers: Mapping[ParameterId, str],
) -> tuple[Question, ...]:
    """Extra confirmation questions triggered only when the user's import note states them.

    Normal imports without a note (or whose note mentions neither discounts nor per-pack
    pricing without a pack column) are completely unaffected.
    """
    if proposal is None or not proposal.has_note:
        return ()
    has_discount_column = any(item.role is ColumnRole.DISCOUNT for item in assignments)
    has_units_column = any(item.role is ColumnRole.UNITS_PER_PACK for item in assignments)
    extra: list[Question] = []
    for hypothesis in proposal.hypotheses:
        if not _cites_note(proposal, hypothesis.memory_refs):
            continue
        if hypothesis.parameter in answers:
            continue
        if hypothesis.parameter is ParameterId.DISCOUNTS:
            token = value_token(ParameterId.DISCOUNTS, hypothesis.value)
            if token is None:
                continue
            if token.startswith("constant:") or (token == "none" and has_discount_column):
                extra.append(
                    build_discount_question(token, has_discount_column=has_discount_column)
                )
        elif (
            hypothesis.parameter is ParameterId.PRICE_IS_PER_PACK
            and not has_units_column
            and hypothesis.value is True
        ):
            base = question_for(ParameterId.PRICE_IS_PER_PACK)
            if base is not None:
                extra.append(replace(base, reason="your import note states prices are per pack"))
    return tuple(extra)


def _unsupported_per_pack(
    hypothesis: ParameterHypothesis, assignments: Sequence[RoleAssignment]
) -> bool:
    """True for a "the price is per pack" guess that nothing but the model backs.

    Accepting it divides every cost by the pack size, and a units-per-pack column does not say
    what the price is for: lists priced per unit have one too. It takes a price header that says
    so, or a saved memory the header does not contradict. The question itself is still asked.
    """
    if hypothesis.parameter is not ParameterId.PRICE_IS_PER_PACK or hypothesis.value is not True:
        return False
    signal = detect_file_signal(ParameterId.PRICE_IS_PER_PACK, assignments)
    if signal is None:
        return not hypothesis.memory_refs
    return signal[0] != "yes"


def decorate(
    questions: Sequence[Question],
    proposal: PlanProposal | None,
    assignments: Sequence[RoleAssignment] = (),
) -> tuple[Question, ...]:
    """Attach model/note suggestions, conflicts and phrasing; never adds, removes or reorders options.

    The currency question never carries the model's phrasing: reworded as "which currency do you
    want?", it reads as choosing the result's currency instead of describing the file.
    """
    if proposal is None:
        return tuple(questions)
    hypotheses = {item.parameter: item for item in proposal.hypotheses}
    phrasings = {item.id: item.text for item in proposal.questions}
    saved = len(proposal.memory_ids)
    decorated = []
    for question in questions:
        suggestion = question.suggestion  # a deterministic suggestion outranks a plain model's
        note_conflict = question.note_conflict
        hypothesis = hypotheses.get(question.id)
        if hypothesis is not None:
            cites_note = _cites_note(proposal, hypothesis.memory_refs)
            if not cites_note and (
                question.id in _NOTE_ONLY_PARAMETERS
                or _unsupported_per_pack(hypothesis, assignments)
            ):
                hypothesis = None
        if hypothesis is not None:
            cites_note = _cites_note(proposal, hypothesis.memory_refs)
            token = value_token(question.id, hypothesis.value)
            valid = token is not None and accepted_value(question, token) is not None
            if valid and token is not None:
                memory_ids = [
                    proposal.memory_ids[reference - 1]
                    for reference in hypothesis.memory_refs
                    if reference <= saved
                ]
                if suggestion is not None and suggestion.suggested_by == "detected" and cites_note:
                    if not detected_map_agrees(suggestion.option, token):
                        note_conflict = NoteConflict(
                            note_option=token,
                            file_option=suggestion.option,
                            file_evidence=hypothesis.evidence,
                        )
                        suggestion = None
                elif suggestion is None and cites_note:
                    file_signal = detect_file_signal(question.id, assignments)
                    file_option: str | None = None
                    file_evidence = hypothesis.evidence
                    has_conflict = hypothesis.conflicts_with_file
                    if hypothesis.file_value is not None:
                        candidate = value_token(question.id, hypothesis.file_value)
                        if (
                            candidate is not None
                            and candidate != token
                            and accepted_value(question, candidate) is not None
                        ):
                            file_option = candidate
                    if file_signal is not None:
                        sig_token, sig_evidence = file_signal
                        if sig_token != token and accepted_value(question, sig_token) is not None:
                            # The verified file signal outranks what the model claims about the file.
                            has_conflict = True
                            file_option = sig_token
                            file_evidence = sig_evidence
                    if has_conflict:
                        note_conflict = NoteConflict(
                            note_option=token,
                            file_option=file_option,
                            file_evidence=file_evidence,
                        )
                    else:
                        suggestion = Suggestion(
                            token,
                            hypothesis.confidence,
                            hypothesis.evidence,
                            suggested_by="note",
                            memory_ids=memory_ids,
                            cites_note=True,
                        )
                elif suggestion is None:
                    suggestion = Suggestion(
                        token,
                        hypothesis.confidence,
                        hypothesis.evidence,
                        memory_ids=memory_ids,
                        cites_note=False,
                    )
        decorated.append(
            replace(
                question,
                suggestion=suggestion,
                model_phrasing=None
                if question.id is ParameterId.CURRENCY
                else phrasings.get(question.id),
                note_conflict=note_conflict,
            )
        )
    return tuple(decorated)
