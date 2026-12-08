"""Allow-listed conditional formatting of the template is kept over the exported data rows."""

import io
import json
from dataclasses import asdict, replace

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.heuristic_output_format import HeuristicOutputFormat
from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader
from pricor.importing.adapters.spreadsheet_reader import FileSpreadsheetReader
from pricor.importing.adapters.sqlite_store import SqliteDatabase
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.export.application.manage_output_format import ManageOutputFormat
from pricor.shared.ports.price_history import ImportedRecord
from pricor.shared.ports.template_style import MAX_RULES, conditional_rule_from_data, template_style_from_data

from .exports import FULL, sample
from .test_template_table_theme import parts
from .template_rules import (
    above_average,
    cell_is,
    color_scale,
    data_bar,
    formula_rule,
    icon_set,
    rules_template,
    top10,
)


def read(path):
    return OpenpyxlTemplateStyleReader().read(path, "Lista", 1, 3)


def rules_of(path):
    return read(path).rules


def make_manager(path):
    db = SqliteDatabase(":memory:")
    manager = ManageOutputFormat(
        FileSpreadsheetReader(), db.output_format, HeuristicOutputFormat(),
        style_reader=OpenpyxlTemplateStyleReader(),
    )
    manager.upload(path)
    return db, manager


@pytest.fixture
def manager_for(tmp_path):
    dbs = []

    def make(rules, columns=None):
        db, manager = make_manager(rules_template(tmp_path / "t.xlsx", rules))
        dbs.append(db)
        # Sheet layout: Code (A), Hand-added (B), Price (C), Note (D)
        manager.define(columns or [
            ("Code", "field:supplier_code", 0), ("Hand", "field:description", None),
            ("Price", "field:unit_cost_net", 1), ("Note", "field:currency", 2),
        ])
        return manager

    yield make
    for db in dbs:
        db.close()


def many(count):
    return sample(accepted=[ImportedRecord(n + 2, FULL) for n in range(count)], rejected=[])


def export(manager, count=4, option="template"):
    fmt = manager.set_file_style(option)
    return load_workbook(io.BytesIO(XlsxExporter().export_formatted(many(count), fmt)))["Products"]


def exported(sheet):
    """`{range: [rule, ...]}` of the sheet's conditional formatting."""
    return {str(cf.sqref): list(cf.rules) for cf in sheet.conditional_formatting}


# --- capture ---------------------------------------------------------------------------------

def test_cell_is_rule_is_captured_with_its_format_and_columns(tmp_path):
    (rule,) = rules_of(rules_template(tmp_path / "t.xlsx", [("B2:B4", cell_is("between", ("10", "20")))]))
    assert (rule.kind, rule.columns, rule.operator, rule.operands) == ("cellIs", (1,), "between", ("10", "20"))
    assert rule.format.fill_color == "FF0000"


def test_string_constant_operand_is_kept(tmp_path):
    (rule,) = rules_of(rules_template(tmp_path / "t.xlsx", [("C2:C4", cell_is("equal", ('"x"',)))]))
    assert rule.operands == ('"x"',)


def test_colour_scale_data_bar_icon_set_top10_and_above_average_are_captured(tmp_path):
    path = rules_template(tmp_path / "t.xlsx", [
        ("B2:B4", color_scale()), ("B2:B4", data_bar()), ("B2:B4", icon_set("3Arrows")),
        ("B2:B4", top10(2, bottom=True)), ("B2:B4", above_average(False)),
    ])
    rules = rules_of(path)
    assert sorted(rule.kind for rule in rules) == ["aboveAverage", "colorScale", "dataBar", "iconSet", "top10"]
    by_kind = {rule.kind: rule for rule in rules}
    assert [point.type for point in by_kind["colorScale"].points] == ["min", "percentile", "max"]
    assert by_kind["colorScale"].colors == ("F8696B", "FFEB84", "63BE7B")
    assert by_kind["dataBar"].show_value is False and by_kind["dataBar"].colors == ("638EC6",)
    assert (by_kind["iconSet"].icon_set, by_kind["iconSet"].reverse) == ("3Arrows", True)
    assert (by_kind["top10"].rank, by_kind["top10"].bottom) == (2, True)
    assert by_kind["aboveAverage"].above is False


def test_expression_rule_is_dropped_but_its_neighbour_stays(tmp_path):
    rules = rules_of(rules_template(tmp_path / "t.xlsx", [("B2:B4", formula_rule()), ("B2:B4", cell_is())]))
    assert [rule.kind for rule in rules] == ["cellIs"]


@pytest.mark.parametrize("operand", ["$D$1", "SUM(A1:A3)", "Sheet2!A1", "NamedValue", "1+1", "TODAY()"])
def test_non_constant_operand_drops_the_whole_rule(tmp_path, operand):
    assert rules_of(rules_template(tmp_path / "t.xlsx", [("B2:B4", cell_is(formula=(operand,)))])) == ()


def test_between_with_one_non_constant_operand_is_dropped(tmp_path):
    path = rules_template(tmp_path / "t.xlsx", [("B2:B4", cell_is("between", ("10", "$D$1")))])
    assert rules_of(path) == ()


@pytest.mark.parametrize("cells", ["B1:B4", "A1:C4", "D2:D4", "B2:D4", "B2:B4 E2:E4"])
def test_ranges_off_the_template_data_are_dropped(tmp_path, cells):
    assert rules_of(rules_template(tmp_path / "t.xlsx", [(cells, cell_is())])) == ()


def test_multi_range_rule_keeps_every_template_column(tmp_path):
    (rule,) = rules_of(rules_template(tmp_path / "t.xlsx", [("A2:A4 C2:C4", cell_is())]))
    assert rule.columns == (0, 2)


def test_rules_follow_the_template_priority(tmp_path):
    path = rules_template(tmp_path / "t.xlsx", [
        ("B2:B4", cell_is("lessThan", ("5",))), ("B2:B4", cell_is("greaterThan", ("100",))),
    ])
    rules = rules_of(path)
    assert [rule.operator for rule in rules] == ["lessThan", "greaterThan"]  # priorities 1 and 2


def test_template_without_rules_captures_none(tmp_path):
    assert rules_of(rules_template(tmp_path / "t.xlsx")) == ()


# --- validation of stored data ---------------------------------------------------------------

def _cell_is(**changes):
    return {"kind": "cellIs", "columns": [0], "operator": "greaterThan", "operands": ["5"],
            "format": {"fill_color": "FF0000"}, **changes}


def test_valid_stored_rule_is_accepted():
    assert conditional_rule_from_data(_cell_is()).operands == ("5",)


@pytest.mark.parametrize(
    "data",
    [
        _cell_is(operator="contains"),
        _cell_is(operator="between"),  # needs two operands
        _cell_is(operands=["5", "6"]),  # needs one
        _cell_is(operands=["$A$1"]),
        _cell_is(operands=["=A1"]),
        _cell_is(format=None),
        _cell_is(columns=[]),
        _cell_is(columns=[-1]),
        _cell_is(columns=[True]),
        {"kind": "expression", "columns": [0], "operands": ["A1>1"]},
        {"kind": "iconSet", "columns": [0], "icon_set": "9Arrows",
         "points": [{"type": "percent", "value": v} for v in (0, 33, 67)]},
        {"kind": "iconSet", "columns": [0], "icon_set": "3Arrows",  # three icons need three points
         "points": [{"type": "percent", "value": v} for v in (0, 50)]},
        {"kind": "colorScale", "columns": [0], "points": [{"type": "min"}, {"type": "max"}], "colors": ["FF0000"]},
        {"kind": "colorScale", "columns": [0], "points": [{"type": "num", "value": "$A$1"}, {"type": "max"}],
         "colors": ["FF0000", "00FF00"]},
        {"kind": "dataBar", "columns": [0], "points": [{"type": "formula", "value": 1}, {"type": "max"}],
         "colors": ["638EC6"]},
        {"kind": "top10", "columns": [0], "rank": 0, "format": {"bold": True}},
        {"kind": "top10", "columns": [0], "rank": 1001, "format": {"bold": True}},
        {"kind": "top10", "columns": [0], "rank": 101, "percent": True, "format": {"bold": True}},
        {"kind": "top10", "columns": [0], "rank": 3},  # no format
        {"kind": "aboveAverage", "columns": [0], "std_dev": 4, "format": {"bold": True}},
        "not a mapping",
    ],
)
def test_malformed_stored_rules_are_rejected(data):
    assert conditional_rule_from_data(data) is None


def test_invalid_rules_are_filtered_and_the_rest_kept_in_order():
    data = {"columns": [{"index": 0}], "rules": [_cell_is(operator="nope"), _cell_is(operands=["7"]), 5, _cell_is(operands=["8"])]}
    assert [rule.operands for rule in template_style_from_data(data).rules] == [("7",), ("8",)]


def test_stored_rules_are_capped():
    data = {"columns": [{"index": 0}], "rules": [_cell_is(operands=[str(n)]) for n in range(MAX_RULES + 5)]}
    rules = template_style_from_data(data).rules
    assert len(rules) == MAX_RULES and rules[0].operands == ("0",)


def test_scan_skips_invalid_rules_before_the_cap():
    bad = [_cell_is(operator="nope")] * 30
    data = {"columns": [{"index": 0}], "rules": bad + [_cell_is(operands=["9"])]}
    assert [rule.operands for rule in template_style_from_data(data).rules] == [("9",)]


def test_legacy_row_has_no_rules():
    assert template_style_from_data({"columns": [{"index": 0}]}).rules == ()


def test_template_with_more_than_the_cap_keeps_the_first_rules(tmp_path):
    path = rules_template(tmp_path / "t.xlsx", [("B2:B4", cell_is(formula=(str(n),))) for n in range(MAX_RULES + 6)])
    rules = rules_of(path)
    assert len(rules) == MAX_RULES and rules[0].operands == ("0",)


# --- store round trip ------------------------------------------------------------------------

def test_rules_survive_the_store_round_trip(manager_for):
    manager = manager_for([("B2:B4", cell_is("between", ("10", "20"))), ("B2:B4", color_scale()), ("B2:B4", icon_set())])
    stored = manager.get().template_style.rules
    assert [rule.kind for rule in stored] == ["cellIs", "colorScale", "iconSet"]
    # the serialised form is plain JSON and rebuilds the same rules
    rebuilt = template_style_from_data(json.loads(json.dumps(asdict(manager.get().template_style))))
    assert rebuilt.rules == stored


# --- export ----------------------------------------------------------------------------------

def test_cell_is_rule_lands_on_the_data_rows_of_the_linked_column(manager_for):
    sheet = export(manager_for([("B2:B4", cell_is("greaterThan", ("100",)))]), count=4)
    (rule,) = exported(sheet)["C2:C5"]  # Price moved to sheet column C, 4 data rows
    assert (rule.type, rule.operator, rule.formula) == ("cellIs", "greaterThan", ["100"])
    assert rule.dxf.fill.bgColor.rgb.endswith("FF0000")


def test_every_allowed_kind_round_trips_to_the_export(manager_for):
    manager = manager_for([
        ("B2:B4", color_scale()), ("B2:B4", data_bar()), ("B2:B4", icon_set()),
        ("B2:B4", top10(2, percent=True)), ("B2:B4", above_average(False)),
        ("B2:B4", cell_is("notBetween", ("1", "2"))),
    ])
    rules = exported(export(manager, count=3))["C2:C4"]
    by_type = {rule.type: rule for rule in rules}
    assert set(by_type) == {"colorScale", "dataBar", "iconSet", "top10", "aboveAverage", "cellIs"}
    scale = by_type["colorScale"].colorScale
    assert [(p.type, p.val) for p in scale.cfvo] == [("min", None), ("percentile", 50), ("max", None)]
    assert [c.rgb for c in scale.color] == ["FFF8696B", "FFFFEB84", "FF63BE7B"]
    bar = by_type["dataBar"].dataBar
    assert bar.showValue is False and bar.color.rgb == "FF638EC6"
    assert [(p.type, p.val) for p in bar.cfvo] == [("num", 0), ("max", None)]
    icons = by_type["iconSet"].iconSet
    assert (icons.iconSet, icons.reverse) == ("3Arrows", True)
    assert [(p.type, p.val) for p in icons.cfvo] == [("percent", 0), ("percent", 33), ("percent", 67)]
    assert (by_type["top10"].rank, by_type["top10"].percent) == (2, True)
    assert by_type["aboveAverage"].aboveAverage is False
    assert by_type["cellIs"].formula == ["1", "2"]


def test_export_keeps_the_template_priority_order(manager_for):
    rules = exported(export(manager_for([
        ("B2:B4", cell_is("lessThan", ("5",))), ("B2:B4", cell_is("greaterThan", ("100",))),
    ])))["C2:C5"]
    assert [rule.operator for rule in sorted(rules, key=lambda r: r.priority)] == ["lessThan", "greaterThan"]


def test_unsupported_rules_leave_no_trace_in_the_export(manager_for):
    sheet = export(manager_for([("B2:B4", formula_rule()), ("B2:B4", cell_is(formula=("$D$1",))), ("B1:B4", cell_is())]))
    assert exported(sheet) == {}


def test_rule_over_a_column_that_is_not_exported_is_skipped(manager_for):
    manager = manager_for(
        [("B2:B4", cell_is()), ("C2:C4", cell_is("lessThan", ("3",)))],
        columns=[("Code", "field:supplier_code", 0), ("Note", "field:currency", 2)],
    )
    ranges = exported(export(manager))
    assert list(ranges) == ["B2:B5"]  # Note moved to sheet column B; the Price rule has no column left
    assert [rule.operator for rule in ranges["B2:B5"]] == ["lessThan"]


def test_rule_over_several_columns_covers_each_linked_data_range(manager_for):
    manager = manager_for([("A2:A4 C2:C4", cell_is())])
    assert list(exported(export(manager, count=3))) == ["A2:A4 D2:D4"]  # Code and Note, past the hand column


def test_adjacent_linked_columns_share_one_range(manager_for):
    manager = manager_for([("A2:C4", cell_is())], columns=[
        ("Code", "field:supplier_code", 0), ("Price", "field:unit_cost_net", 1), ("Note", "field:currency", 2),
    ])
    assert set(exported(export(manager, count=3))) == {"A2:C4"}


def test_standard_option_and_csv_are_unchanged(manager_for):
    manager = manager_for([("B2:B4", cell_is()), ("B2:B4", color_scale())])
    assert exported(export(manager, option="standard")) == {}
    standard = manager.set_file_style("standard")
    template = manager.set_file_style("template")
    assert CsvExporter().export_formatted(many(3), template) == CsvExporter().export_formatted(many(3), standard)
    # Whole files differ only in docProps/core.xml, which stamps the save time (#91).
    assert parts(XlsxExporter().export_formatted(many(3), replace(template, template_style=None))) == \
        parts(XlsxExporter().export_formatted(many(3), replace(standard, template_style=None)))


def test_export_without_data_rows_has_no_rules(manager_for):
    manager = manager_for([("B2:B4", cell_is())])
    fmt = manager.set_file_style("template")
    sheet = load_workbook(io.BytesIO(XlsxExporter().export_formatted(sample(accepted=[], rejected=[]), fmt)))["Products"]
    assert exported(sheet) == {}


def test_combined_export_shifts_the_rule_past_the_supplier_column(manager_for):
    manager = manager_for([("B2:B4", cell_is("greaterThan", ("100",)))])
    fmt = manager.set_file_style("template")
    sheet = load_workbook(io.BytesIO(XlsxExporter().export_combined([many(2), many(3)], fmt)))["Products"]
    ranges = exported(sheet)
    assert list(ranges) == ["D2:D6"]  # supplier column first: Price is column D, 5 data rows
    assert sheet["D1"].value == "Price"
