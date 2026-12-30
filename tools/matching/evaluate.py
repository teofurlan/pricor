"""How well the candidate search does on the labeled products, in aggregate numbers only."""

import random
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal

from pricor.domain.candidate_search import SupplierList, find_candidates
from pricor.domain.contract import ContractRecord
from pricor.domain.supplier_comparison import ApprovedList, ListRow

from .labels import NONE, UNKNOWN, Answer, Labels
from .pool import Case, repeats
from .products import Product

LOWEST = 0.1  # low enough to try every threshold on the same ranking


@dataclass(frozen=True)
class Result:
    answer: Answer
    options: tuple[str, ...]  # the rows the person judged
    ranked: tuple[tuple[str, float], ...]  # what the search returned, best first


@dataclass(frozen=True)
class Summary:
    with_match: int  # products with the same one in the other list; the next three count these
    first: int
    in_three: int
    found: int  # at any position
    without_match: int
    empty: int  # of those, how many got no candidate, which is right
    wrong_first: int  # of all of them, the first candidate is one that the person rejected
    unseen_first: int  # the first candidate was not among the options, so nobody judged it


def record_of(product: Product) -> ContractRecord:
    return ContractRecord(product.code, product.text, Decimal(1), "ARS")


def as_list(products: Sequence[Product]) -> SupplierList:
    rows = [ListRow(product.row, record_of(product)) for product in products]
    source = products[0].source
    return SupplierList(source, ApprovedList(source, None, datetime.now(UTC), rows))


def rank(labels: Labels, lists: Mapping[str, Sequence[Product]]) -> list[Result]:
    suppliers = {source: as_list(products) for source, products in lists.items()}
    results = []
    for case, answer in zip(labels.cases, labels.answers, strict=True):
        others = [item for source, item in suppliers.items() if source != case.query.source]
        found = find_candidates(record_of(case.query), others, minimum=LOWEST)
        ranked = tuple((f"{item.supplier}#{item.row.row_number}", item.score) for item in found)
        results.append(Result(answer, tuple(option.id for option in case.options), ranked))
    return results


def best_scores(
    lists: Mapping[str, Sequence[Product]], per_list: int, minimum: float, seed: int
) -> dict[str, list[float]]:
    """Per list, the score of the first candidate of some products chosen at random, or 0."""
    suppliers = {source: as_list(products) for source, products in lists.items()}
    chosen = random.Random(seed)
    scores: dict[str, list[float]] = {}
    for source, products in lists.items():
        others = [item for other, item in suppliers.items() if other != source]
        scores[source] = [
            max((c.score for c in find_candidates(record_of(p), others, minimum=minimum)), default=0.0)
            for p in chosen.sample(list(products), min(per_list, len(products)))
        ]
    return scores


def shown_cases(
    lists: Mapping[str, Sequence[Product]], per_list: int, seed: int, labeled: Sequence[Case]
) -> list[Case]:
    """Products unlike the labeled ones, with every candidate that the app shows for each.

    They measure what is said about the candidates. They cannot measure the search, because what
    it misses is not here.
    """
    rng = random.Random(seed)
    suppliers = {source: as_list(products) for source, products in lists.items()}
    by_id = {product.id: product for products in lists.values() for product in products}
    used = [product for case in labeled for product in (case.query, *case.options)]
    cases = []
    for source, products in lists.items():
        others = [item for other, item in suppliers.items() if other != source]
        quota = per_list
        for product in rng.sample(list(products), len(products)):
            if not quota:
                break
            if repeats(product, used):
                continue
            found = find_candidates(record_of(product), others)
            if found:
                options = [by_id[f"{item.supplier}#{item.row.row_number}"] for item in found]
                rng.shuffle(options)
                cases.append(Case(product, tuple(options)))
                used += (product, *options)
                quota -= 1
    rng.shuffle(cases)
    return cases


def summarize(results: Sequence[Result], minimum: float) -> Summary:
    count = dict.fromkeys(Summary.__dataclass_fields__, 0)
    for result in results:
        if result.answer in (None, UNKNOWN):
            continue
        ranked = [id for id, score in result.ranked if score >= minimum]
        right = set() if result.answer == NONE else set(result.answer)
        if right:
            count["with_match"] += 1
            count["first"] += bool(right & set(ranked[:1]))
            count["in_three"] += bool(right & set(ranked[:3]))
            count["found"] += bool(right & set(ranked))
        else:
            count["without_match"] += 1
            count["empty"] += not ranked
        if ranked and ranked[0] not in right:
            count["wrong_first" if ranked[0] in result.options else "unseen_first"] += 1
    return Summary(**count)
