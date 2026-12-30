"""Whether the comments of a model help to tell the labeled products apart.

A pair is flagged when something says it is another product: a size that only one of the two
states (the rules), or a comment about anything but the pack count (the model).
"""

import json
import time
from collections.abc import Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from pricor.comparison.ports.difference_reader import (
    DifferenceComment,
    DifferenceKind,
    DifferenceReader,
)
from pricor.domain.description_sizes import PIECE, size_differences
from pricor.shared.adapters.openrouter_http import Transport
from pricor.shared.ports.model_errors import ModelError

from .evaluate import Result
from .labels import NONE, UNKNOWN, Labels
from .products import Product

WORKERS = 6


@dataclass(frozen=True)
class Pair:
    product: str
    candidate: str
    right: bool | None  # `None` when nobody judged it: it is sent, as in the app, but not counted
    rules: bool


@dataclass(frozen=True)
class Verdict:
    comments: tuple[DifferenceComment, ...]
    flagged: tuple[bool, ...]  # one per pair of the group
    seconds: float
    error: str | None


@dataclass(frozen=True)
class Tally:
    wrong: int
    right: int
    rules_wrong: int
    rules_right: int
    model_wrong: int
    model_right: int
    both_wrong: int
    both_right: int
    failed: int  # groups without comments because the call failed


def _pair(product: Product, candidate: Product, right: bool | None) -> Pair:
    differences = size_differences(product.text, candidate.text)
    sizes = [
        size
        for size in (*differences.product, *differences.candidate)
        if not size.endswith(f" {PIECE}")
    ]
    return Pair(product.text, candidate.text, right, bool(sizes))


def _right_ones(labels: Labels) -> list[set[str] | None]:
    return [
        None if answer in (None, UNKNOWN) else set() if answer == NONE else set(answer)
        for answer in labels.answers
    ]


def pairs_of(labels: Labels) -> list[list[Pair]]:
    """Every option that the person judged, by product."""
    return [
        [_pair(case.query, option, option.id in right) for option in case.options]
        for case, right in zip(labels.cases, _right_ones(labels), strict=True)
        if right is not None
    ]


def found_pairs(
    labels: Labels,
    results: Sequence[Result],
    lists: Mapping[str, Sequence[Product]],
    minimum: float,
) -> list[list[Pair]]:
    """What the search shows for each product, as the model would receive it in the app."""
    by_id = {product.id: product for products in lists.values() for product in products}
    groups = []
    for case, right, result in zip(labels.cases, _right_ones(labels), results, strict=True):
        shown = [id for id, score in result.ranked if score >= minimum]
        if right is not None and shown:
            groups.append([
                _pair(case.query, by_id[id], id in right if id in result.options else None)
                for id in shown
            ])
    return groups


def _judge(reader: DifferenceReader, group: Sequence[Pair]) -> Verdict:
    started = time.perf_counter()
    comments: tuple[DifferenceComment, ...] = ()
    error = None
    try:
        comments = reader.read(group[0].product, [pair.candidate for pair in group], "es")
    except ModelError as failure:
        error = f"{type(failure).__name__}: {failure}"
    seconds = time.perf_counter() - started
    another = {
        comment.candidate for comment in comments if set(comment.kinds) != {DifferenceKind.PACK}
    }
    return Verdict(comments, tuple(at in another for at in range(len(group))), seconds, error)


def judge(reader: DifferenceReader, groups: Sequence[Sequence[Pair]]) -> list[Verdict]:
    with ThreadPoolExecutor(WORKERS) as pool:
        return list(pool.map(lambda group: _judge(reader, group), groups))


def tally(groups: Sequence[Sequence[Pair]], verdicts: Sequence[Verdict]) -> Tally:
    judged = [
        (pair, flagged)
        for group, verdict in zip(groups, verdicts, strict=True)
        for pair, flagged in zip(group, verdict.flagged, strict=True)
        if pair.right is not None
    ]

    def count(right: bool, rules: bool, model: bool) -> int:
        return sum(
            pair.right is right and ((rules and pair.rules) or (model and flagged))
            for pair, flagged in judged
        )

    return Tally(
        wrong=sum(pair.right is False for pair, _ in judged),
        right=sum(pair.right is True for pair, _ in judged),
        rules_wrong=count(False, True, False),
        rules_right=count(True, True, False),
        model_wrong=count(False, False, True),
        model_right=count(True, False, True),
        both_wrong=count(False, True, True),
        both_right=count(True, True, True),
        failed=sum(verdict.error is not None for verdict in verdicts),
    )


class UsageMeter:
    """An OpenRouter transport that adds up what the calls cost."""

    def __init__(self, transport: Transport):
        self._transport = transport
        self.calls = 0
        self.cost = 0.0

    def __call__(self, url: str, headers: Mapping[str, str], body: bytes, timeout: float) -> bytes:
        raw = self._transport(url, headers, body, timeout)
        self.calls += 1
        try:
            self.cost += json.loads(raw)["usage"]["cost"]
        except (ValueError, KeyError, TypeError):
            pass  # the client reports a reply that it cannot read
        return raw
