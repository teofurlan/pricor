"""The stored name is sanitized for the disk; the shown name stays what the user uploaded."""

import pytest

from pricor.entrypoints.http.uploads import _display_name, _safe_name


@pytest.mark.parametrize("filename, stored, shown", [
    ("Lista (1) & más.xlsx", "Lista _1_ _ más.xlsx", "Lista (1) & más.xlsx"),
    ("../../evil (1).csv", "evil _1_.csv", "evil (1).csv"),
    (r"C:\precios\lista, final.csv", "lista_ final.csv", "lista, final.csv"),
    ("lista\r\n\x00\x7f.csv", "lista_.csv", "lista.csv"),
])
def test_the_stored_name_is_sanitized_and_the_shown_name_is_not(filename, stored, shown):
    assert _safe_name(filename) == stored
    assert _display_name(filename) == shown


@pytest.mark.parametrize("filename", [None, "", "  ", "folder/", "\x00"])
def test_a_missing_name_falls_back_to_a_generic_one(filename):
    assert _display_name(filename) == "upload"


def test_a_very_long_shown_name_is_capped():
    assert len(_display_name("a" * 5000 + ".csv")) == 255
