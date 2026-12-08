import zipfile

import pytest
from openpyxl.styles.colors import Color
from openpyxl import Workbook

from pricor.export.adapters.openpyxl_template_style import OpenpyxlTemplateStyleReader, _resolve, _theme_palette, _tinted
from pricor.shared.ports.template_style import (
    BorderSide,
    cell_style_from_data,
    template_style_from_data,
)

from .template_styles import styled_template


def read(path, header_row=1, columns=4, sheet="Lista"):
    return OpenpyxlTemplateStyleReader().read(path, sheet, header_row, columns)


def test_header_and_first_data_styles_and_widths_are_captured(tmp_path):
    style = read(styled_template(tmp_path / "t.xlsx"))
    code = style.column(0)
    assert code.header.font_name == "Arial" and code.header.font_size == 14
    assert code.header.bold and code.header.italic and code.header.underline == "single"
    assert code.header.font_color == "112233" and code.header.fill_color == "FFCC00"
    assert code.header.bottom == BorderSide("medium", "000000")
    assert code.header.left == BorderSide("thin", "FF0000")
    assert (code.header.horizontal, code.header.vertical, code.header.wrap_text) == ("center", "top", True)
    assert code.data.font_name == "Courier New" and code.data.font_size == 9
    assert code.data.number_format == "000000"
    assert code.width == 30
    price = style.column(1)
    assert price.header.fill_color == "0000FF" and price.data.fill_color == "EEEEEE"
    assert price.data.number_format == '#,##0.00 "ARS"' and price.data.horizontal == "right"
    assert price.width == 18.5
    assert style.header_height == 33


def test_indexed_and_theme_colours_resolve_with_their_tint(tmp_path):
    style = read(styled_template(tmp_path / "t.xlsx"))
    assert style.column(0).data.font_color == "FF0000"  # indexed 10
    note = style.column(2)
    assert note.header.font_color == "000000" and note.header.bold  # theme 1 is dk1 (not lt1)
    assert note.data.fill_color == "4F81BD"  # theme 4 is accent1 of the default Office theme
    tinted = style.column(3)
    assert tinted.header.fill_color == "95B3D7"  # accent1, tint 0.3999755851924192 (Lighter 40%)
    assert tinted.data.fill_color == "376092"  # accent1, tint -0.249977111117893 (Darker 25%)
    assert tinted.header.font_color == "FFFFFF"  # theme 0 is lt1
    assert tinted.data.font_color == "808080"  # dk1 with tint 0.5


def test_theme_slot_order_swaps_dark_and_light_like_excel():
    theme = (
        b'<a:theme xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><a:themeElements><a:clrScheme>'
        b'<a:dk1><a:sysClr val="windowText" lastClr="000001"/></a:dk1><a:lt1><a:sysClr val="window" lastClr="FFFFFE"/></a:lt1>'
        b'<a:dk2><a:srgbClr val="000002"/></a:dk2><a:lt2><a:srgbClr val="FFFFFD"/></a:lt2>'
        b'<a:accent1><a:srgbClr val="010101"/></a:accent1><a:accent2><a:srgbClr val="020202"/></a:accent2>'
        b'<a:accent3><a:srgbClr val="030303"/></a:accent3><a:accent4><a:srgbClr val="040404"/></a:accent4>'
        b'<a:accent5><a:srgbClr val="050505"/></a:accent5><a:accent6><a:srgbClr val="060606"/></a:accent6>'
        b'<a:hlink><a:srgbClr val="0000AA"/></a:hlink><a:folHlink><a:srgbClr val="AA00AA"/></a:folHlink>'
        b'</a:clrScheme></a:themeElements></a:theme>'
    )
    assert _theme_palette(theme) == {
        0: "FFFFFE", 1: "000001", 2: "FFFFFD", 3: "000002", 4: "010101", 5: "020202", 6: "030303",
        7: "040404", 8: "050505", 9: "060606", 10: "0000AA", 11: "AA00AA",
    }


@pytest.mark.parametrize("theme", [None, b"", b"not xml", b"<a:theme xmlns:a='x'/>", b"<!DOCTYPE x [<!ENTITY a 'b'>]><x/>"])
def test_unusable_theme_leaves_no_palette(theme):
    assert _theme_palette(theme) == {}


def test_bad_tints_and_indexes_leave_the_colour_unset():
    palette = {4: "4F81BD"}
    for bad in (2.0, -1.5, float("nan"), float("inf"), "0.5", True, None):
        assert _tinted("4F81BD", bad) is None  # openpyxl itself refuses these, a stored file may not
    assert _resolve(Color(theme=99), palette) is None
    assert _resolve(Color(theme=4), {}) is None
    assert _resolve(Color(rgb="FF336699", tint=0.0), palette) == "336699"
    assert _resolve(Color(rgb="FF000000", tint=0.5), palette) == "808080"


def test_garbage_theme_still_captures_everything_but_theme_colours(tmp_path):
    source = styled_template(tmp_path / "t.xlsx")
    broken = tmp_path / "broken.xlsx"
    with zipfile.ZipFile(source) as zin, zipfile.ZipFile(broken, "w") as zout:
        for item in zin.infolist():
            payload = b"<<garbage" if item.filename == "xl/theme/theme1.xml" else zin.read(item.filename)
            zout.writestr(item, payload)
    style = read(broken)
    assert style.column(0).header.font_name == "Arial" and style.column(0).data.font_color == "FF0000"
    assert style.column(2).header.font_color is None and style.column(3).header.fill_color is None


def test_header_row_not_at_the_top(tmp_path):
    style = read(styled_template(tmp_path / "t.xlsx", leading_blank_rows=3), header_row=4)
    assert style.column(0).header.font_name == "Arial" and style.column(0).data.font_name == "Courier New"
    assert style.header_height == 33


def test_unstyled_template_is_still_a_plain_style_without_widths(tmp_path):
    book = Workbook()
    book.active.append(["A", "B"])
    book.active.append(["1", "2"])
    book.save(tmp_path / "p.xlsx")
    style = OpenpyxlTemplateStyleReader().read(tmp_path / "p.xlsx", book.active.title, 1, 2)
    assert style.column(0).width is None and style.header_height is None


def test_unknown_sheet_has_no_style(tmp_path):
    assert read(styled_template(tmp_path / "t.xlsx"), sheet="Otra") is None


def test_validators_bound_every_value():
    style = cell_style_from_data({
        "font_name": "x" * 65, "font_size": 500, "bold": "yes", "font_color": "not-a-colour",
        "fill_color": "ff00ff00", "underline": "wavy", "horizontal": "weird", "vertical": "top",
        "number_format": "0" * 101, "left": {"style": "zigzag", "color": "FF0000"},
        "right": {"style": "thin", "color": "zz"}, "wrap_text": 1,
    })
    assert style.font_name is None and style.font_size is None and style.bold is False
    assert style.font_color is None and style.fill_color == "00FF00" and style.underline is None
    assert style.horizontal is None and style.vertical == "top" and style.number_format is None
    assert style.left is None and style.right == BorderSide("thin", None) and style.wrap_text is False


@pytest.mark.parametrize("data", [
    None, "x", {}, {"columns": "abc"}, {"columns": [None, 3, {"index": -1}, {"index": True}, {"index": 999}]},
])
def test_garbage_stored_style_reads_as_none(data):
    assert template_style_from_data(data) is None


def test_widths_and_heights_are_bounded():
    style = template_style_from_data({
        "columns": [{"index": 0, "width": 300}, {"index": 1, "width": 20, "data": {"font_size": 10}}],
        "header_height": 1000,
    })
    assert style.column(0).width is None and style.column(1).width == 20
    assert style.header_height is None
