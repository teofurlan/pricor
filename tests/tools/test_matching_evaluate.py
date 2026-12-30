from tools.matching.evaluate import Result, Summary, best_scores, rank, shown_cases, summarize
from tools.matching.labels import NONE, UNKNOWN, Labels
from tools.matching.pool import Case
from tools.matching.products import Product


def product(row, description, source="b"):
    return Product(source=source, row=row, code=str(row), description=description, brand=None, price="1")


def result(answer, *ranked, options=("b#1", "b#2", "b#3")):
    return Result(answer, options, tuple(ranked))


def test_counts_the_right_product_only_among_the_products_that_have_one():
    summary = summarize(
        [
            result(["b#1"], ("b#1", 0.9), ("b#2", 0.6)),  # right first
            result(["b#1", "b#3"], ("b#2", 0.9), ("b#3", 0.6)),  # right second
            result(["b#1"], ("b#2", 0.9)),  # not found
            result(NONE),
            result(NONE, ("b#2", 0.8)),
            result(UNKNOWN, ("b#2", 0.9)),  # says nothing either way
        ],
        minimum=0.5,
    )

    assert summary == Summary(
        with_match=3, first=1, in_three=2, found=2, without_match=2, empty=1, wrong_first=3, unseen_first=0
    )


def test_a_first_candidate_that_nobody_judged_is_not_called_wrong():
    summary = summarize([result(NONE, ("b#9", 0.8)), result(["b#1"], ("b#9", 0.9), ("b#1", 0.8))], 0.5)

    assert (summary.wrong_first, summary.unseen_first, summary.in_three) == (0, 2, 1)


def test_candidates_under_the_minimum_do_not_count():
    results = [result(["b#1"], ("b#1", 0.55)), result(NONE, ("b#2", 0.55))]

    assert (summarize(results, 0.5).first, summarize(results, 0.5).empty) == (1, 0)
    assert (summarize(results, 0.6).first, summarize(results, 0.6).empty) == (0, 1)


def test_ranks_the_rows_of_the_other_suppliers_with_the_real_search(tmp_path):
    query = product(1, "CINTA AISLADORA ACME 20 M", "a")
    lists = {
        "a": [query],
        "b": [product(1, "MARTILLO"), product(2, "CINTA AISLADORA ACME 20 MTS"), product(3, "PINTURA 4 L")],
    }
    labels = Labels(tmp_path / "x", [Case(query, tuple(lists["b"]))], [["b#2"]])

    (found,) = rank(labels, lists)

    assert (found.answer, found.options, found.ranked[0][0]) == (["b#2"], ("b#1", "b#2", "b#3"), "b#2")


def test_the_best_score_of_any_product_is_zero_when_it_has_no_candidate():
    lists = {
        "a": [product(1, "CINTA AISLADORA ACME 20 M", "a"), product(2, "PERCHA DE PARED", "a")],
        "b": [product(1, "MARTILLO"), product(2, "CINTA AISLADORA ACME 20 MTS"), product(3, "PINTURA 4 L")],
    }

    scores = best_scores(lists, per_list=2, minimum=0.4, seed=1)

    assert sorted(scores["a"]) == [0.0, 1.0]
    assert len(scores["b"]) == 2  # no more than were asked for
    assert scores == best_scores(lists, per_list=2, minimum=0.4, seed=1)


def test_new_cases_offer_what_the_app_shows_and_repeat_no_labeled_product():
    lists = {
        "a": [
            product(1, "CINTA AISLADORA ACME 20 M", "a"),
            product(2, "CINTA AISLADORA ACME 10 M", "a"),
            product(3, "PERCHA DE PARED", "a"),
            product(4, "PINTURA LATEX BLANCA 4 L", "a"),
        ],
        "b": [product(1, "CINTA AISLADORA ACME 20 MTS"), product(2, "PINTURA LATEX BLANCA 4 LTS"), product(3, "MARTILLO")],
    }
    labeled = [Case(lists["a"][0], (lists["b"][0],))]

    cases = shown_cases(lists, 5, seed=1, labeled=labeled)

    # The percha has no candidate, and the other tape is a repetition of the labeled one.
    assert [(case.query.id, [o.id for o in case.options]) for case in cases if case.query.source == "a"] == [
        ("a#4", ["b#2"])
    ]
    assert cases == shown_cases(lists, 5, seed=1, labeled=labeled)
