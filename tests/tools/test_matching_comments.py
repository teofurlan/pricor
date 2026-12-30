import json

from pricor.comparison.ports.difference_reader import DifferenceComment, DifferenceKind
from pricor.shared.ports.model_errors import ModelTimeoutError
from tools.matching.comments import Pair, Tally, UsageMeter, judge, pairs_of, tally
from tools.matching.labels import NONE, UNKNOWN, Labels
from tools.matching.pool import Case
from tools.matching.products import Product


def product(row, description, source="b"):
    return Product(source=source, row=row, code=str(row), description=description, brand=None, price="1")


QUERY = product(1, "YERBA ACME 500 G", "a")
RIGHT, SIZE, BRAND = (
    product(1, "YERBA ACME 500 G X 6 UNIDADES"), product(2, "YERBA ACME 100 G"), product(3, "YERBA OTRA 500 G")
)


class Reader:
    def __init__(self, *comments, error=None):
        self.comments, self.error, self.calls = comments, error, []

    def read(self, product, candidates, language):
        self.calls.append((product, tuple(candidates), language))
        if self.error:
            raise self.error
        return self.comments


def labels(tmp_path, *answers):
    return Labels(tmp_path / "x", [Case(QUERY, (RIGHT, SIZE, BRAND))] * len(answers), list(answers))


def test_the_products_the_person_did_not_know_are_not_asked(tmp_path):
    groups = pairs_of(labels(tmp_path, ["b#1"], NONE, UNKNOWN, None))

    assert [[pair.right for pair in group] for group in groups] == [[True, False, False], [False] * 3]


def test_the_rules_flag_a_size_and_never_a_pack_count(tmp_path):
    (group,) = pairs_of(labels(tmp_path, ["b#1"]))

    assert [pair.rules for pair in group] == [False, True, False]


def test_a_pack_difference_does_not_say_that_the_product_is_another(tmp_path):
    (group,) = pairs_of(labels(tmp_path, ["b#1"]))
    reader = Reader(
        DifferenceComment(0, (DifferenceKind.PACK,), "6 unidades"),
        DifferenceComment(2, (DifferenceKind.PACK, DifferenceKind.BRAND), "Otra"),
    )

    (verdict,) = judge(reader, [group])

    assert reader.calls == [("YERBA ACME 500 G", (RIGHT.text, SIZE.text, BRAND.text), "es")]
    assert verdict.flagged == (False, False, True)
    assert tally([group], [verdict]) == Tally(
        wrong=2, right=1, rules_wrong=1, rules_right=0, model_wrong=1, model_right=0,
        both_wrong=2, both_right=0, failed=0,
    )


def test_a_failed_call_counts_as_no_comment(tmp_path):
    (group,) = pairs_of(labels(tmp_path, NONE))

    (verdict,) = judge(Reader(error=ModelTimeoutError("slow")), [group])
    result = tally([group], [verdict])

    assert (result.failed, result.model_wrong, result.both_wrong) == (1, 0, 1)


def test_only_the_judged_candidates_of_a_group_count():
    group = [Pair("A", "B", None, True), Pair("A", "C", False, False)]
    comments = (
        DifferenceComment(0, (DifferenceKind.BRAND,), "x"), DifferenceComment(1, (DifferenceKind.BRAND,), "x")
    )

    result = tally([group], judge(Reader(*comments), [group]))

    assert (result.wrong, result.right, result.rules_wrong, result.model_wrong) == (1, 0, 0, 1)


def test_the_cost_is_read_from_the_replies_without_changing_them():
    raw = json.dumps({"usage": {"cost": 0.25}}).encode()
    meter = UsageMeter(lambda *_: raw)

    assert [meter("u", {}, b"", 1.0), meter("u", {}, b"", 1.0)] == [raw, raw]
    assert (meter.calls, meter.cost) == (2, 0.5)
    assert UsageMeter(lambda *_: b"not json")("u", {}, b"", 1.0) == b"not json"
