from decimal import Decimal

import pytest

from pricor.domain.description_sizes import pieces_in, size_differences
from pricor.domain.description_text import tokens, tokens_of


@pytest.mark.parametrize(
    ("description", "pieces"),
    [
        ("TORNILLO 3X20 CAJA X50", 50),
        ("Lapicera azul caja x 50 unid.", 50),
        ("GOMA DE BORRAR x20u", 20),
        ("REGLA 20cm x20u", 20),
        ("BROCHE 24/6 CAJA X 1.000 UNIDADES", 1000),
        ("SOBRE OFICIO PAQ X12 UNID", 12),
        ("GOMA EVA 40 X60 CM PAQ X10 HJ", 10),
        ("CLAVOS BOLSA DE 100", 100),
        ("TARUGO 8 MM BOLSA C/100", 100),
        ("LAPIZ ESTUCHE X12 UNID", 12),
    ],
)
def test_reads_how_many_pieces_a_pack_has(description, pieces):
    assert pieces_in(description) == Decimal(pieces)


@pytest.mark.parametrize(
    "description",
    [
        "CINTA AISLADORA 20 M",
        "TORNILLO 3X20",
        "LAPICES ESTUCHE X12 COLORES",  # a set, not a pack
        "MARCADORES CAJA X12 COLORES",
        "CLAVOS BOLSA X 500 G",
        "CAJA 30 X 20 CM",
        "BROCHE 10 CAJA X1000 UNID PAQ X10 CAJITAS",  # which of the two is the price for?
        "PINCEL X6",  # it may be a size
        "CAJA X 0",
        "CAJA X 1/2",
        "",
    ],
)
def test_a_doubtful_count_is_not_proposed(description):
    assert pieces_in(description) is None


def differences(one, other):
    found = size_differences(one, other)
    return found.product, found.candidate


def test_shows_the_sizes_that_differ():
    assert differences("CLAVO 2 PULG BOLSA 100 G", "CLAVO 2 PULG BOLSA 500 G") == (("100 g",), ("500 g",))
    assert differences("BULON 1/2 X 3", "BULON 1/4 X 3") == (("1/2",), ("1/4",))
    assert differences("LIBRETA 4020", "LIBRETA 4060 40 HJ") == (("4020",), ("4060", "40"))


def test_shows_another_pack_count():
    assert differences("GOMA x12u", "GOMA CAJA X24") == (("12 u",), ("24 u",))
    assert differences("GOMA", "GOMA CAJA X24") == ((), ("24 u",))


@pytest.mark.parametrize(
    ("one", "other"),
    [
        ("COLA 1 KG", "COLA 1000 GR"),
        ("CAÑO 1,50 M", "CAÑO 150 CM"),
        ("GOMA EVA 40x60cm", "GOMA EVA 40 CM X 60 CM"),
        ("CINTA 20", "CINTA 20 M"),  # one of them leaves the unit out
        ("BULON 2.1/2", "BULON 2 1/2"),
        ("GOMA CAJA X24", "GOMA x24 UNID"),
        ("PLACA 60X40", "PLACA 40X60"),
    ],
)
def test_the_same_size_written_in_another_way_is_not_a_difference(one, other):
    assert not size_differences(one, other)
    assert not size_differences(other, one)


def test_a_conflict_needs_a_size_on_both_sides():
    assert size_differences("CLAVO 100 G", "CLAVO 500 G").conflict
    assert size_differences("LIBRETA 4020", "LIBRETA 4060").conflict
    assert not size_differences("CLAVO", "CLAVO 500 G").conflict
    assert not size_differences("GOMA x12u", "GOMA x24u").conflict  # the same thing in another pack


def test_many_texts_are_split_as_one_by_one():
    texts = ["Bulón 1½ x 3", "CAÑO 20 /", " 30 M", "", "a\x00b 1,50", "PLACA 20×30\n2.1/2"]

    assert tokens_of(texts) == [tokens(text) for text in texts]
