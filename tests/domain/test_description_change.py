import pytest

from pricor.domain.description_change import is_clearly_different


@pytest.mark.parametrize(
    ("confirmed", "current"),
    [
        ("Cinta aisladora 20 m", "CINTA  AISLADORA 20 M"),  # case and spacing
        ("Cinta aisladora 20 m", "Cinta aisladora, 20 m."),  # punctuation
        ("Cinta aisladora 20 m", "20 m cinta aisladora"),  # word order
        ("Cinta aisladora 20m", "Cinta aisladora 20 m"),
        ("Cinta aisladora 20 m", "Cinta aisladora 20 mts"),  # same unit, other spelling
        ("Caño 1,50 m", "Caño 1.5 m"),
        ("Bulón 1/2 x 3", "Bulon 1 / 2x3"),
        ("Bulón ½ x 3", "Bulón 1/2 x 3"),
        ("Bulón 1½", "Bulón 1 1/2"),
        ("Chapa 2 m²", "Chapa 2 m2"),
        ("Placa 20x30", "Placa 20 × 30"),
        ("Cinta aisladora 20", "Cinta aisladora 20 m"),  # the unit was only added
        ("Cinta aisladora 20 m", "Cinta aisl 20 m"),  # exactly half of the words
        ("12345", "12345"),
    ],
)
def test_the_same_product_written_in_another_way_is_not_a_change(confirmed, current):
    assert not is_clearly_different(confirmed, current)
    assert not is_clearly_different(current, confirmed)


@pytest.mark.parametrize(
    ("confirmed", "current"),
    [
        ("Cinta aisladora 20 m", "Cinta aisladora 10 m"),
        ("Cinta aisladora 20 m", "Cinta aisladora 20 cm"),  # same number, other measure
        ("Cinta 20 m 5 mm", "Cinta 5 m 20 mm"),  # the measures were swapped
        ("Cinta aisladora", "Cinta aisladora 10 m"),
        ("Tornillo M8", "Tornillo M10"),
        ("Arandela 10", "Arandela 10 x 10"),  # a repeated number counts
        ("Caja x 1.000", "Caja x 1"),  # 1.000 may be a thousand, so it is never read as 1
        ("Bulón 1/2", "Bulón 1/4"),
        ("Cinta aisladora 20 m", "Cable unipolar 20 m"),
        ("Martillo", "Mango para martillo"),  # one word of three
        ("Martillo", "123"),
    ],
)
def test_another_size_or_another_product_is_a_change(confirmed, current):
    assert is_clearly_different(confirmed, current)
    assert is_clearly_different(current, confirmed)
