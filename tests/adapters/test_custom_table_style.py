"""Custom (non built-in) Excel table styles: capture from the template, definition in the export."""

import io
import re
from dataclasses import replace

import pytest
from openpyxl import load_workbook

from pricor.export.adapters.csv_exporter import CsvExporter
from pricor.export.adapters.xlsx_exporter import XlsxExporter
from pricor.shared.ports.template_style import MAX_TABLE_ELEMENTS, TableStyle, table_style_from_data

from .exports import sample
from .template_tables import custom_table_template, custom_theme, table_template
from .test_template_table_theme import define, make_manager, parts, read, sheet_of

NAME = "Pricor Verde"


@pytest.fixture
def custom_manager(tmp_path):
    db, manager = make_manager(custom_table_template(tmp_path / "t.xlsx", theme=custom_theme()))
    yield manager
    db.close()


def styles_xml(content):
    return parts(content)["xl/styles.xml"].decode()


def test_custom_definition_is_captured_with_resolved_colours(tmp_path):
    table = read(custom_table_template(tmp_path / "t.xlsx", theme=custom_theme())).table
    assert table.name == NAME and table.custom
    by_type = {e.type: e for e in table.elements}
    assert set(by_type) == {"headerRow", "firstRowStripe", "wholeTable"}
    header = by_type["headerRow"].format
    assert header.bold and header.font_color == "FFFFFF" and header.fill_color == "008800"
    stripe = by_type["firstRowStripe"]
    assert stripe.size == 2 and stripe.format.fill_color == "00AA55"  # theme accent1 of the template, as RGB
    whole = by_type["wholeTable"].format
    assert whole.font_name == "Calibri" and whole.horizontal.style == "thin" and whole.horizontal.color == "888888"
    assert whole.left.style == "thin"


def test_custom_style_survives_the_store_round_trip(custom_manager):
    assert custom_manager.get().template_style.table.custom


def test_export_defines_the_style_and_remaps_dxf_ids(custom_manager):
    content = XlsxExporter().export_formatted(sample(), define(custom_manager))
    xml = styles_xml(content)
    definition = re.search(rf'<tableStyle name="{NAME}".*?</tableStyle>', xml, re.S).group(0)
    ids = {m.group(1): int(m.group(2)) for m in re.finditer(r'type="(\w+)"[^>]*?dxfId="(\d+)"', definition)}
    dxfs = re.findall(r"<dxf>.*?</dxf>", xml, re.S)
    assert set(ids) == {"headerRow", "firstRowStripe", "wholeTable"}
    assert "FF008800" in dxfs[ids["headerRow"]] and "FFFFFFFF" in dxfs[ids["headerRow"]]
    assert "FF00AA55" in dxfs[ids["firstRowStripe"]]
    assert "FF888888" in dxfs[ids["wholeTable"]] and "FF222222" in dxfs[ids["wholeTable"]]
    sheet = sheet_of(content)
    assert sheet.tables["Products"].tableStyleInfo.name == NAME
    assert not sheet.auto_filter.ref and sheet.freeze_panes == "A2"
    archive = parts(content)
    assert NAME.encode() in archive["xl/tables/table1.xml"] and "xl/theme/theme1.xml" in archive


def test_export_reopens_and_combined_and_zero_rows_still_work(custom_manager):
    fmt = define(custom_manager)
    load_workbook(io.BytesIO(XlsxExporter().export_formatted(sample(), fmt)))
    combined = sheet_of(XlsxExporter().export_combined([sample(), sample()], fmt))
    assert next(iter(combined.tables.values())).tableStyleInfo.name == NAME
    empty = sheet_of(XlsxExporter().export_formatted(sample(accepted=[], rejected=[]), fmt))
    assert next(iter(empty.tables.values())).ref == "A1:D2"


def test_every_dxf_id_points_at_a_defined_dxf(custom_manager):
    xml = styles_xml(XlsxExporter().export_formatted(sample(), define(custom_manager)))
    count = len(re.findall(r"<dxf>", xml))
    assert count >= 3 and all(int(i) < count for i in re.findall(r'dxfId="(\d+)"', xml))


def test_standard_option_and_csv_do_not_define_the_style(custom_manager):
    standard = define(custom_manager, "standard")
    content = XlsxExporter().export_formatted(sample(), standard)
    assert NAME not in styles_xml(content) and not sheet_of(content).tables
    assert parts(XlsxExporter().export_formatted(sample(), replace(standard, template_style=None))) == parts(content)
    template = custom_manager.set_file_style("template")
    assert CsvExporter().export_formatted(sample(), template) == CsvExporter().export_formatted(sample(), standard)


def test_built_in_style_export_is_unchanged(tmp_path):
    db, manager = make_manager(table_template(tmp_path / "t.xlsx"))
    try:
        content = XlsxExporter().export_formatted(sample(), define(manager))
        assert "<tableStyle " not in styles_xml(content)
        assert sheet_of(content).tables["Products"].tableStyleInfo.name == "TableStyleMedium9"
    finally:
        db.close()


def test_missing_definition_falls_back_without_failing_the_upload(tmp_path):
    path = custom_table_template(tmp_path / "t.xlsx")
    book = load_workbook(path)
    book._table_styles.tableStyle = []
    book.save(path)
    db, manager = make_manager(path)
    try:
        style = manager.get().template_style
        assert style is not None and style.table is None and style.columns
    finally:
        db.close()


def test_definition_without_usable_formats_is_ignored(tmp_path):
    path = custom_table_template(tmp_path / "t.xlsx")
    book = load_workbook(path)
    for element in book._table_styles.tableStyle[0].tableStyleElement:
        element.dxfId = 99  # points outside the differential styles
    book.save(path)
    assert read(path).table is None


@pytest.mark.parametrize(
    "name", ["", "x" * 256, "bad\x00name", "TableStyleMedium29", "PivotStyleLight1", "tablestyleX"]
)
def test_invalid_or_reserved_names_are_rejected(name):
    data = {"name": name, "elements": [{"type": "headerRow", "format": {"bold": True}}]}
    assert table_style_from_data(data) is None


def test_unknown_types_oversized_lists_and_bad_sizes_are_bounded():
    good = {"type": "headerRow", "size": 99, "format": {"fill_color": "00FF00"}}
    junk = [{"type": "bogus", "format": {"bold": True}}, {"type": "wholeTable"}]
    table = table_style_from_data({"name": "Mine", "elements": junk + [good] * 100})
    assert len(table.elements) == MAX_TABLE_ELEMENTS - 2 and all(e.type == "headerRow" for e in table.elements)
    assert table.elements[0].size is None  # outside 1-9
    assert table_style_from_data({"name": "Mine", "elements": junk[:1]}) is None


def test_builtin_name_drops_any_stored_elements():
    table = table_style_from_data(
        {"name": "TableStyleLight1", "elements": [{"type": "headerRow", "format": {"bold": True}}]}
    )
    assert table == TableStyle("TableStyleLight1", False)


def test_legacy_stored_table_without_elements_still_reads():
    assert table_style_from_data({"name": "TableStyleMedium2", "row_stripes": True}).row_stripes is True
