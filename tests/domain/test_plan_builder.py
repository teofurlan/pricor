from decimal import Decimal

import pytest

from pricor.domain.engine import PlanIncompatibleError, execute_numbered_rows
from pricor.domain.plan import PlanValidationError, parse_plan, plan_to_dict
from pricor.domain.plan_builder import (
    ColumnSource,
    ConstantSource,
    KeepOriginalCurrency,
    PlanParameters,
    RoleAssignment,
    build_plan,
)
from pricor.domain.plan_roles import column_roles
from pricor.domain.profile import engine_input, profile_sheet
from pricor.domain.roles import ColumnRole as R

from .golden import GOLDEN_HEADERS, golden_plan_dict

GOLDEN_ROW = ["00123 ", "  TORNILLO AUTOP.   8x1  ", "$ 12.100,00", "10", "10+5", "21%"]
GOLDEN_ROWS = [
    GOLDEN_ROW,
    ["00124", "ARANDELA PLANA", "$ 1.500,50", "50", "", "10,5%"],
    ["00125", "TUERCA M8", "$ 980,00", "1", "5", "21%"],
]
GOLDEN_ROLES = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.DISCOUNT, R.VAT_RATE]
GOLDEN_CONFIRMATIONS = ("C incluye IVA", "C es precio por caja", "moneda ARS")


def assignments_for(rows, roles, headers=GOLDEN_HEADERS):
    profile = profile_sheet([headers, *rows])
    return profile, [RoleAssignment(c, r) for c, r in zip(profile.columns, roles, strict=True)]


def golden_parameters(**overrides):
    values = {
        "supplier": "Ferretería Ejemplo",
        "price_includes_vat": True,
        "vat_source": ColumnSource(value_map={"21%": Decimal(21), "10,5%": Decimal("10.5")}),
        "price_is_per_pack": True,
        "currency": ConstantSource("ARS"),
        "confirmations": GOLDEN_CONFIRMATIONS,
    }
    values.update(overrides)
    return PlanParameters(**values)


def build(roles=GOLDEN_ROLES, rows=GOLDEN_ROWS, headers=GOLDEN_HEADERS, **overrides):
    profile, assignments = assignments_for(rows, roles, headers)
    return profile, build_plan(assignments, golden_parameters(**overrides))


def unresolved_ids(result):
    return [item.parameter for item in result.unresolved]


def op_names(result):
    return [step.op.value for step in result.plan.steps]


def test_golden_case_builds_the_note_plan_exactly():
    _, result = build()

    assert result.unresolved == ()
    assert result.plan == parse_plan(golden_plan_dict())


def test_golden_plan_executes_to_855():
    profile, result = build()
    headers, numbered = engine_input([GOLDEN_HEADERS, *GOLDEN_ROWS], profile)

    run = execute_numbered_rows(result.plan, headers, numbered)

    assert run.rejected == ()
    assert run.accepted[0].record.unit_cost_net == Decimal("855.00")


def test_separators_come_from_the_profiler_unless_overridden():
    rows = [["A1", "X", "1.500,50", "10", "", "21"]]
    _, detected = build(rows=rows, vat_source=None)
    _, overridden = build(rows=rows, vat_source=None, decimal_sep=".", thousands_sep=",")

    assert detected.plan.steps[2].decimal_sep == ","
    assert detected.plan.steps[2].thousands_sep == "."
    assert overridden.plan.steps[2].decimal_sep == "."
    assert overridden.plan.steps[2].thousands_sep == ","


def test_ambiguous_separators_are_unresolved_not_guessed():
    rows = [["A1", "X", "1.234", "10", "", "21"], ["A2", "Y", "2.500", "5", "", "21"]]

    _, result = build(rows=rows)

    assert result.plan is None
    assert "number_format" in unresolved_ids(result)


def test_unknown_vat_treatment_is_unresolved():
    _, result = build(price_includes_vat=None)

    assert result.plan is None
    assert unresolved_ids(result) == ["price_includes_vat"]


def test_prices_without_vat_skip_the_strip_vat_step():
    _, result = build(price_includes_vat=False, vat_source=None)

    assert result.unresolved == ()
    assert "strip_vat" not in op_names(result)


def test_vat_included_without_any_rate_source_is_unresolved():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.DISCOUNT, R.IGNORE]

    _, result = build(roles=roles, vat_source=None)

    assert unresolved_ids(result) == ["vat_rate"]


def test_constant_vat_rate_replaces_the_column():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.DISCOUNT, R.IGNORE]

    _, result = build(roles=roles, vat_source=ConstantSource(Decimal(21)))

    strip = next(s for s in result.plan.steps if s.op.value == "strip_vat")
    assert strip.rate_from.value == Decimal(21)


def test_vat_column_without_value_map_is_read_directly():
    _, result = build(vat_source=ColumnSource())

    strip = next(s for s in result.plan.steps if s.op.value == "strip_vat")
    assert strip.rate_from.column.header == "IVA"
    assert "map_values" not in op_names(result)


def test_unknown_currency_is_unresolved():
    _, result = build(currency=None)

    assert unresolved_ids(result) == ["currency"]


def test_currency_column_needs_a_value_map():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.DISCOUNT, R.CURRENCY]
    rows = [["A1", "X", "100,50", "10", "", "pesos"]]
    common = {"roles": roles, "rows": rows, "price_includes_vat": False, "vat_source": None}

    _, unmapped = build(currency=ColumnSource(), **common)
    _, mapped = build(currency=ColumnSource({"pesos": "ARS"}), **common)

    assert unresolved_ids(unmapped) == ["currency"]
    step = next(s for s in mapped.plan.steps if s.op.value == "map_values")
    assert step.to.value == "currency"
    assert dict(step.table) == {"pesos": "ARS"}


def test_per_pack_without_units_source_is_unresolved():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.IGNORE, R.DISCOUNT, R.VAT_RATE]

    _, result = build(roles=roles)

    assert unresolved_ids(result) == ["units_per_pack"]


def test_units_column_with_unknown_pack_meaning_is_unresolved():
    _, result = build(price_is_per_pack=None)

    assert unresolved_ids(result) == ["price_is_per_pack"]


def test_unit_prices_skip_the_per_unit_step():
    _, result = build(price_is_per_pack=False)

    assert result.unresolved == ()
    assert "per_unit" not in op_names(result)


def test_constant_units_per_pack():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.IGNORE, R.DISCOUNT, R.VAT_RATE]

    _, result = build(roles=roles, units_source=ConstantSource(Decimal(12)))

    step = next(s for s in result.plan.steps if s.op.value == "per_unit")
    assert step.units_from.value == Decimal(12)


def test_constant_discounts_replace_the_column():
    _, result = build(discounts=ConstantSource((Decimal(10), Decimal(5))))

    step = next(s for s in result.plan.steps if s.op.value == "apply_discounts")
    assert step.source.percents == (Decimal(10), Decimal(5))


def test_no_discount_source_omits_the_step():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.IGNORE, R.VAT_RATE]

    _, result = build(roles=roles)

    assert "apply_discounts" not in op_names(result)


def test_missing_required_columns_are_all_reported_together():
    roles = [R.IGNORE] * 6

    _, result = build(roles=roles)

    assert unresolved_ids(result)[:3] == ["code_column", "description_column", "cost_price_column"]


def test_two_cost_columns_are_ambiguous():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.COST_PRICE, R.DISCOUNT, R.VAT_RATE]

    _, result = build(roles=roles)

    assert "cost_price_column" in unresolved_ids(result)


def test_every_unresolved_parameter_carries_a_reason():
    _, result = build(price_includes_vat=None, currency=None)

    assert result.unresolved
    assert all(item.reason for item in result.unresolved)


def test_headerless_columns_use_synthesized_headers_that_the_engine_accepts():
    headers = ["Código", "Descripción", "", "IVA"]
    rows = [["A1", "TORNILLO", "100,50", "21%"], ["A2", "ARANDELA", "20,00", "21%"]]
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.VAT_RATE]
    profile, assignments = assignments_for(rows, roles, headers)
    params = golden_parameters(
        price_is_per_pack=False, vat_source=ColumnSource(), confirmations=()
    )

    result = build_plan(assignments, params)

    cost = next(s for s in result.plan.steps if s.op.value == "parse_number")
    assert cost.column.header == "column_2"
    engine_headers, numbered = engine_input([headers, *rows], profile)
    run = execute_numbered_rows(result.plan, engine_headers, numbered)
    assert run.rejected == ()
    assert run.accepted[0].record.unit_cost_net == Decimal("83.06")


def test_barcode_column_is_normalized_into_the_barcode_field():
    roles = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.BARCODE, R.VAT_RATE]

    _, result = build(roles=roles)

    targets = [
        s.to.value for s in result.plan.steps if s.op.value == "normalize_text"
    ]
    assert targets == ["supplier_code", "description", "barcode"]


def test_built_plan_always_passes_through_parse_plan():
    # A parameter combination the catalog rejects surfaces as a validation
    # error rather than being silently repaired.
    with pytest.raises(PlanValidationError):
        build(decimal_sep=",", thousands_sep=",")


def test_explicit_empty_discounts_omit_the_step_even_with_a_discount_column():
    _, result = build(discounts=ConstantSource(()))

    assert result.unresolved == ()
    assert "apply_discounts" not in op_names(result)


def test_cost_column_typed_text_leaves_number_format_unresolved():
    rows = [
        ["A1", "X", "12.100,00", "10", "", "21"],
        ["A2", "Y", "1.500,50", "5", "", "21"],
        ["A3", "Z", "980,00", "1", "", "21"],
        ["A4", "W", "consultar", "1", "", "21"],
    ]

    profile, result = build(rows=rows)

    assert profile.columns[2].apparent_type.value == "text"
    assert result.plan is None
    assert "number_format" in unresolved_ids(result)


def test_numeric_cost_column_without_any_separator_still_builds():
    rows = [["A1", "X", "100", "10", "", "21"], ["A2", "Y", "250", "5", "", "21"]]

    _, result = build(rows=rows)

    assert result.plan is not None


# -- currency column: detected values are proposed, never applied --

CURRENCY_ROLES = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.UNITS_PER_PACK, R.DISCOUNT, R.CURRENCY]


def currency_rows(*values):
    return [[f"A{i}", "Item", "100,50", "10", "", value] for i, value in enumerate(values)]


def build_currency(values, currency=None, **extra):
    return build(
        roles=CURRENCY_ROLES,
        rows=currency_rows(*values),
        price_includes_vat=False,
        vat_source=None,
        price_is_per_pack=False,
        currency=currency,
        **extra,
    )[1]


def currency_question(result):
    return next(item for item in result.unresolved if item.parameter == "currency")


def test_a_recognized_currency_column_is_proposed_not_applied():
    result = build_currency(["$", "u$s", "$", "u$s"])

    assert result.plan is None
    assert unresolved_ids(result) == ["currency"]
    assert currency_question(result).detected_map == {"$": "ARS", "u$s": "USD"}


def test_confirming_the_detected_map_builds_the_plan_with_it():
    detected = currency_question(build_currency(["$", "u$s"])).detected_map

    result = build_currency(["$", "u$s"], currency=ColumnSource(detected), fx=KeepOriginalCurrency())

    step = next(s for s in result.plan.steps if s.op.value == "map_values")
    assert step.to.value == "currency"
    assert dict(step.table) == {"$": "ARS", "u$s": "USD"}


def test_an_unrecognized_value_gets_a_question_without_a_proposal():
    result = build_currency(["$", "u$s", "guaranies"])

    assert unresolved_ids(result) == ["currency"]
    assert currency_question(result).detected_map is None


def test_the_proposal_covers_every_distinct_value_not_just_the_samples():
    known = ["$", "u$s", "usd", "ars", "eur", "pesos"]  # more than the profiler's samples hold
    result = build_currency(known * 3)

    assert currency_question(result).detected_map == {
        "$": "ARS",
        "u$s": "USD",
        "usd": "USD",
        "ars": "ARS",
        "eur": "EUR",
        "pesos": "ARS",
    }


def test_a_rare_unknown_value_among_many_known_ones_blocks_the_proposal():
    values = ["$", "u$s", "usd", "ars", "eur", "pesos"] * 3 + ["guaranies"]

    assert currency_question(build_currency(values)).detected_map is None


def test_a_confirmed_map_that_misses_a_value_is_asked_again_without_a_proposal():
    result = build_currency(["$", "u$s", "usd"], currency=ColumnSource({"$": "ARS", "u$s": "USD"}))

    assert result.plan is None
    assert currency_question(result).detected_map is None


def test_a_confirmed_map_matches_values_ignoring_case_and_spacing():
    result = build_currency(["  U$S", "$ "], currency=ColumnSource({"$": "ARS", "u$s": "USD"}), fx=KeepOriginalCurrency())

    assert result.plan is not None


VAT_ROLES = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.VAT_RATE]
VAT_HEADERS = ["Código", "Descripción", "Costo", "IVA"]


def run_vat_rows(*rates, **overrides):
    rows = [[f"A{i}", f"PRODUCTO {i}", "$ 121,00", rate] for i, rate in enumerate(rates, 1)]
    options = {"price_is_per_pack": False, "vat_source": None, "confirmations": (), **overrides}
    profile, result = build(roles=VAT_ROLES, rows=rows, headers=VAT_HEADERS, **options)
    headers, numbered = engine_input([VAT_HEADERS, *rows], profile)
    return result, execute_numbered_rows(result.plan, headers, numbered)


def test_prices_without_vat_still_keep_the_rate_of_each_product():
    _, run = run_vat_rows("10,5", "21%", "0", price_includes_vat=False)

    assert run.rejected == ()
    assert [row.record.vat_rate for row in run.accepted] == [Decimal("10.5"), Decimal(21), Decimal(0)]
    assert {row.record.unit_cost_net for row in run.accepted} == {Decimal("121.00")}


def test_a_blank_rate_stays_unknown_when_the_cost_does_not_need_it():
    _, run = run_vat_rows("10,5", "", price_includes_vat=False)

    assert run.rejected == ()
    assert run.accepted[1].record.vat_rate is None


def test_an_unreadable_rate_goes_to_review_instead_of_being_ignored():
    _, run = run_vat_rows("10,5", "consultar", price_includes_vat=False)

    assert [row.row_number for row in run.accepted] == [2]
    assert run.rejected[0].reasons == ("IVA: unreadable VAT rate: 'consultar'",)


def test_the_rate_removed_from_the_cost_is_kept_on_the_record():
    _, from_column = run_vat_rows("10,5", "21", price_includes_vat=True, vat_source=ColumnSource())
    _, constant = run_vat_rows(
        "10,5", price_includes_vat=True, vat_source=ConstantSource(Decimal(21))
    )

    assert [row.record.vat_rate for row in from_column.accepted] == [Decimal("10.5"), Decimal(21)]
    assert constant.accepted[0].record.vat_rate == Decimal(21)


def test_a_plan_that_only_reads_the_rate_survives_saving_and_remembers_the_column():
    result, _ = run_vat_rows("10,5", price_includes_vat=False)

    assert parse_plan(plan_to_dict(result.plan)) == result.plan
    assert column_roles(result.plan)[3] is R.VAT_RATE


def test_a_plan_reads_the_rate_only_once():
    result, _ = run_vat_rows("10,5", price_includes_vat=False)
    data = plan_to_dict(result.plan)
    data["steps"].append(next(s for s in data["steps"] if s["op"] == "parse_vat_rate"))

    with pytest.raises(PlanValidationError, match="parse_vat_rate appears more than once"):
        parse_plan(data)


RETAIL_ROLES = [R.CODE, R.DESCRIPTION, R.COST_PRICE, R.DISCOUNT, R.RETAIL_PRICE]
RETAIL_HEADERS = ["Código", "Descripción", "Precio lista", "Bonif.", "Precio venta"]


def run_retail_rows(*prices, roles=RETAIL_ROLES, **overrides):
    rows = [[f"A{i}", f"PRODUCTO {i}", "$ 1.210,00", "10", price] for i, price in enumerate(prices, 1)]
    options = {
        "vat_source": ConstantSource(Decimal(21)),
        "units_source": ConstantSource(Decimal(10)),
        "confirmations": (),
        **overrides,
    }
    profile, result = build(roles=roles, rows=rows, headers=RETAIL_HEADERS, **options)
    headers, numbered = engine_input([RETAIL_HEADERS, *rows], profile)
    return result, execute_numbered_rows(result.plan, headers, numbered)


def test_the_suggested_retail_price_is_kept_as_listed_and_never_touches_the_cost():
    _, run = run_retail_rows("$ 1.999,90", "$ 2.500,00")
    _, without = run_retail_rows("$ 1.999,90", "$ 2.500,00", roles=[*RETAIL_ROLES[:4], R.IGNORE])

    assert run.rejected == ()
    assert [row.record.suggested_retail_price for row in run.accepted] == [
        Decimal("1999.90"),
        Decimal("2500.00"),
    ]
    assert [row.record.unit_cost_net for row in run.accepted] == [Decimal("90.00")] * 2
    assert [row.trace for row in run.accepted] == [row.trace for row in without.accepted]
    assert {row.record.suggested_retail_price for row in without.accepted} == {None}


def test_a_blank_suggested_retail_price_leaves_the_product_without_one():
    _, run = run_retail_rows("$ 1.999,90", " ")

    assert run.rejected == ()
    assert run.accepted[1].record.suggested_retail_price is None


def test_an_unreadable_suggested_retail_price_goes_to_review():
    _, run = run_retail_rows("$ 1.999,90", "$ 2.500,00", "$ 3.100,50", "#N/A")

    assert len(run.accepted) == 3
    assert run.rejected[0].reasons == ("Precio venta: not a number: '#N/A'",)


def test_the_suggested_retail_price_is_read_with_its_own_number_format():
    _, run = run_retail_rows("1,999.90", "2,500.00")

    assert run.accepted[0].record.suggested_retail_price == Decimal("1999.90")
    assert run.accepted[0].record.unit_cost_net == Decimal("90.00")


def test_two_suggested_retail_price_columns_must_be_reduced_to_one():
    _, result = build(roles=[*GOLDEN_ROLES[:4], R.RETAIL_PRICE, R.RETAIL_PRICE])

    assert result.plan is None
    issue = next(item for item in result.unresolved if item.parameter == "retail_price_column")
    assert issue.reason == "2 columns were identified as the retail price"


def test_a_plan_with_a_suggested_retail_price_survives_saving():
    result, _ = run_retail_rows("$ 1.999,90")

    assert parse_plan(plan_to_dict(result.plan)) == result.plan


def test_a_plan_reads_the_suggested_retail_price_only_once():
    result, _ = run_retail_rows("$ 1.999,90")
    data = plan_to_dict(result.plan)
    data["steps"].append(next(s for s in data["steps"] if s["op"] == "parse_retail_price"))

    with pytest.raises(PlanValidationError, match="parse_retail_price appears more than once"):
        parse_plan(data)


def test_a_renamed_suggested_retail_price_column_makes_the_plan_incompatible():
    result, _ = run_retail_rows("$ 1.999,90")

    with pytest.raises(PlanIncompatibleError, match="expects 'Precio venta'"):
        execute_numbered_rows(result.plan, [*RETAIL_HEADERS[:4], "Otra"], [])


def test_the_suggested_retail_price_of_a_formula_cell_is_rounded_like_the_cost():
    result, _ = run_retail_rows("$ 1.999,90")
    row = ["A1", "PRODUCTO 1", 1210.0, "10", 518.0383999999999]

    run = execute_numbered_rows(result.plan, RETAIL_HEADERS, [(2, row)])

    assert run.accepted[0].record.suggested_retail_price == Decimal("518.04")
