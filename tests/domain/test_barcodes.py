import pytest

from pricor.domain.barcodes import trade_barcode


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("7790001000019", "07790001000019"),
        (" 779-0001 000019 ", "07790001000019"),
        ("07790001000019", "07790001000019"),
        ("036000291452", "00036000291452"),  # 12 digits
        ("96385074", "00000096385074"),  # 8 digits
    ],
)
def test_a_valid_barcode_is_read_the_same_however_it_is_written(text, expected):
    assert trade_barcode(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        None,
        "",
        "O80",
        "62708",
        "7790001000018",  # wrong check digit
        "0000000000000",
        "2000000000008",  # 200-299: numbers a store gives itself
        "0200000000004",  # 020-029
        "0400000000008",  # 040-049
        "20000004",  # the same for 8 digits: 200-299
        "00000017",  # and 000-099
    ],
)
def test_internal_or_invalid_codes_are_not_barcodes(text):
    assert trade_barcode(text) is None
