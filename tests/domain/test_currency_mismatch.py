"""One currency for the whole list is checked against what the file says row by row."""

from pricor.domain.currency_mismatch import CurrencyMismatch, currency_mismatch


def test_rows_in_another_currency_are_counted():
    assert currency_mismatch("ARS", ["$", "u$s", "$", "USD"]) == CurrencyMismatch("ARS", 2, 4, ("USD",))


def test_the_same_currency_written_in_several_ways_is_not_a_contradiction():
    assert currency_mismatch("ARS", ["$", "pesos", "ARS"]) is None


def test_empty_and_unknown_cells_say_nothing_but_count_as_rows():
    assert currency_mismatch("USD", ["", "guaranies"]) is None
    assert currency_mismatch("USD", ["", "guaranies", "$"]) == CurrencyMismatch("USD", 1, 3, ("ARS",))


def test_the_other_currencies_come_most_frequent_first():
    found = currency_mismatch("ARS", ["€", "u$s", "u$s", "$"])
    assert found == CurrencyMismatch("ARS", 3, 4, ("USD", "EUR"))
