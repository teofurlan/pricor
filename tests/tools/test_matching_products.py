from decimal import Decimal
from pathlib import Path

from pricor.shared.ports.spreadsheet import Sheet
from tools.matching.products import ListSource, read_products


class FakeReader:
    def __init__(self, rows):
        self.rows = rows

    def read_sheet(self, path, sheet=None):
        return Sheet("Hoja1", tuple(self.rows))


SOURCE = ListSource("acme", code=0, description=1, price=3, brand=2)


def read(rows):
    return read_products(SOURCE, Path("unused"), FakeReader(rows))


def test_reads_the_rows_that_have_a_code_a_description_and_a_price():
    products = read(
        [
            ("CODIGO", "DESCRIPCION", "MARCA", "PRECIO"),
            (None, "TORNILLOS", None, None),
            ("A1 ", " TORNILLO  3X20 ", "ACME", Decimal("12.5")),
            ("A2", "TORNILLO 3X40", None, "$1.250,00"),
        ]
    )

    assert [(p.row, p.code, p.description, p.brand, p.price) for p in products] == [
        (3, "A1", "TORNILLO 3X20", "ACME", "12.5"),
        (4, "A2", "TORNILLO 3X40", None, "$1.250,00"),
    ]


def test_a_zero_price_is_a_heading_not_a_product():
    assert read([("A1", "*** CABLES ***", None, 0)]) == []


def test_a_code_stored_as_a_number_has_no_decimals():
    assert read([(Decimal("1267.0"), "PINZA", None, 5)])[0].code == "1267"


def test_the_brand_is_part_of_the_text_only_when_the_description_lacks_it():
    with_brand, without = read([("1", "COLA ACME 1 KG", "ACME", 5), ("2", "COLA 1 KG", "ACME", 5)])

    assert with_brand.text == "COLA ACME 1 KG"
    assert without.text == "COLA 1 KG ACME"
