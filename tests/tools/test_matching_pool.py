import random

from tools.matching.pool import SimilarityIndex, build_cases, names, numbers_first, pool_options, trigrams, words
from tools.matching.products import Product


def product(row, description, source="b", brand=None):
    return Product(source=source, row=row, code=str(row), description=description, brand=brand, price="1")


SCREWS = [
    product(1, "TORNILLO PHILLIPS 3X20"),
    product(2, "TORNILLO PHILLIPS 3X40"),
    product(3, "CINTA AISLADORA 20 M NEGRA"),
    product(4, "PINTURA LATEX BLANCA"),
]


def test_an_index_ranks_the_closest_description_first():
    index = SimilarityIndex([p.text for p in SCREWS], words)

    ranked = index.search("cinta aisladora negra 20 m", 2)

    assert ranked[0][0] == 2
    assert ranked[0][1] > 0.9


def test_an_index_returns_nothing_when_no_term_is_shared():
    index = SimilarityIndex([p.text for p in SCREWS], words)

    assert index.search("martillo", 3) == []


def test_analyzers_ignore_case_and_accents():
    assert words("Pintura LÁTEX") == words("pintura latex")
    assert trigrams("LÁTEX") == trigrams("latex")


def test_names_drop_numbers_and_numbers_first_repeats_them():
    assert names("BOLSA 100 g HS-10") == ["bolsa", "g", "hs"]
    assert numbers_first("BOLSA 100").count("100") > numbers_first("BOLSA 100").count("bolsa")


def test_the_pool_keeps_a_row_of_another_size_as_a_hard_negative():
    options = pool_options(product(9, "TORNILLO PHILLIPS 3X20", "a"), SCREWS, limit=3, rng=random.Random(0))

    assert {1, 2} <= {option.row for option in options}


def test_the_pool_has_no_repeats_and_respects_the_limit():
    many = [product(n, f"TORNILLO PHILLIPS 3X{n}") for n in range(1, 40)]

    options = pool_options(product(99, "TORNILLO PHILLIPS 3X7", "a"), many, limit=8, rng=random.Random(0))

    assert len(options) == 8 == len({option.row for option in options})


def test_cases_only_offer_rows_of_other_suppliers():
    articles = ["TORNILLO PHILLIPS", "CINTA AISLADORA", "PINTURA LATEX", "CLAVO ESPIRALADO", "LLANA LISA"]
    own = [product(n, text, "a") for n, text in enumerate(articles, 1)]
    other = [product(n, text, "b") for n, text in enumerate(articles, 1)]

    cases = build_cases({"a": own, "b": other}, {"a": 4, "b": 2}, seed=1)

    assert [case.query.source for case in cases].count("a") == 4
    assert all(option.source != case.query.source for case in cases for option in case.options)


def test_cases_are_the_same_for_the_same_seed():
    lists = {"a": [product(n, f"CLAVO {n}", "a") for n in range(1, 30)], "b": SCREWS + [product(9, "CLAVO 5")]}

    assert build_cases(lists, {"a": 5}, seed=3) == build_cases(lists, {"a": 5}, seed=3)


def test_almost_identical_products_are_not_labeled_twice():
    colours = ["FUCSIA", "BLANCO", "AZUL", "ROJO", "VERDE"]
    own = [product(n, f"GOMA EVA ASB 40X60 GLITTER {c}", "a") for n, c in enumerate(colours, 1)]
    own.append(product(9, "PINTURA LATEX BLANCA", "a"))

    cases = build_cases({"a": own, "b": SCREWS}, {"a": 4}, seed=1)

    assert sum(case.query.description.startswith("GOMA") for case in cases) == 1
    assert len(cases) == 2


def test_likely_products_share_most_of_their_words_with_an_option():
    own = [product(n, text, "a") for n, text in enumerate(["CLAVO DE ORO", "CINTA AISLADORA 20 M NEGRA"], 1)]

    cases = build_cases({"a": own, "b": SCREWS}, {"a": 1}, seed=1, likely_share=1, options=2)

    assert [case.query.row for case in cases] == [2]
    assert len(cases[0].options) <= 2
