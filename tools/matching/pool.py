"""Which products to label, and which options to show for each one.

The options are pooled from several independent search methods. None of them is the search that the
labels will measure: if the options came from it, the labels could only agree with it. They are
shuffled and carry no score, so nothing hints at an answer.
"""

import math
import random
import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass

from .products import Product

Analyzer = Callable[[str], list[str]]

OPTIONS = 3  # more make the answers tiring, and the methods agree on the first ones
LIKELY_SCORE = 0.65  # from here a product probably has a counterpart; only used for sampling
LIKELY_SHARE = 0.85  # of each supplier's quota


@dataclass(frozen=True)
class Case:
    query: Product
    options: tuple[Product, ...]


def _plain(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text.casefold())
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def words(text: str) -> list[str]:
    return re.findall(r"[0-9]+|[a-z]+", _plain(text))


def names(text: str) -> list[str]:
    """Only the letters: finds the same article in other sizes, the hardest wrong answers."""
    return [word for word in words(text) if not word.isdigit()]


def numbers_first(text: str) -> list[str]:
    """Numbers count three times: finds the same model or size under another wording."""
    return [word for word in words(text) for _ in range(3 if word.isdigit() else 1)]


def trigrams(text: str) -> list[str]:
    """Pieces of words: finds abbreviations and typing errors."""
    return [f" {word} "[i : i + 3] for word in words(text) for i in range(len(word))]


ANALYZERS: tuple[Analyzer, ...] = (words, trigrams, numbers_first, names)


class SimilarityIndex:
    """Cosine similarity over TF-IDF weights, for one analyzer."""

    def __init__(self, texts: Sequence[str], analyzer: Analyzer):
        self._analyzer = analyzer
        counts = [Counter(analyzer(text)) for text in texts]
        frequency = Counter(term for count in counts for term in count)
        self._idf = {term: math.log(len(texts) / n) + 1 for term, n in frequency.items()}
        self._postings: dict[str, list[tuple[int, float]]] = defaultdict(list)
        for position, count in enumerate(counts):
            for term, weight in self._weights(count).items():
                self._postings[term].append((position, weight))

    def _weights(self, count: Counter[str]) -> dict[str, float]:
        unseen = max(self._idf.values(), default=1.0)
        weights = {term: n * self._idf.get(term, unseen) for term, n in count.items()}
        norm = math.sqrt(sum(weight * weight for weight in weights.values()))
        return {term: weight / norm for term, weight in weights.items()} if norm else {}

    def search(self, text: str, limit: int) -> list[tuple[int, float]]:
        scores: dict[int, float] = defaultdict(float)
        for term, weight in self._weights(Counter(self._analyzer(text))).items():
            for position, other in self._postings.get(term, ()):
                scores[position] += weight * other
        return sorted(scores.items(), key=lambda item: (-item[1], item[0]))[:limit]


def _pool(
    query: Product,
    products: Sequence[Product],
    indexes: Sequence[SimilarityIndex],
    limit: int,
    rng: random.Random,
) -> tuple[Product, ...]:
    """Take turns between the methods until there are `limit` different options."""
    rankings = [[position for position, _ in index.search(query.text, limit)] for index in indexes]
    chosen: dict[int, None] = {}
    for turn in range(limit):
        for ranking in rankings:
            if turn < len(ranking) and len(chosen) < limit:
                chosen.setdefault(ranking[turn])
    options = [products[position] for position in chosen]
    rng.shuffle(options)
    return tuple(options)


def pool_options(
    query: Product, products: Sequence[Product], limit: int, rng: random.Random
) -> tuple[Product, ...]:
    texts = [product.text for product in products]
    indexes = [SimilarityIndex(texts, analyzer) for analyzer in ANALYZERS]
    return _pool(query, products, indexes, limit, rng)


def _repeats(product: Product, chosen: Sequence[Product]) -> bool:
    """Whether a chosen product shares half of its words: another colour teaches nothing new."""
    own = set(words(product.text))
    return any(
        2 * len(own & other) >= len(own | other)
        for other in (set(words(item.text)) for item in chosen)
    )


def build_cases(
    lists: Mapping[str, Sequence[Product]],
    quotas: Mapping[str, int],
    seed: int,
    *,
    likely_share: float = LIKELY_SHARE,
    options: int = OPTIONS,
) -> list[Case]:
    """For each supplier, `quotas[supplier]` products with options from all the other suppliers.

    Most products are picked among those that probably have a counterpart, because random ones
    rarely do. The rest are picked at random, so that products without an answer are present too.
    """
    rng = random.Random(seed)
    cases = []
    for source, quota in quotas.items():
        others = [product for other, items in lists.items() if other != source for product in items]
        texts = [product.text for product in others]
        indexes = [SimilarityIndex(texts, analyzer) for analyzer in ANALYZERS]
        chosen: list[Product] = []
        shuffled = rng.sample(list(lists[source]), len(lists[source]))
        for product in shuffled:
            if len(chosen) == round(quota * likely_share):
                break
            best = indexes[0].search(product.text, 1)
            if best and best[0][1] >= LIKELY_SCORE and not _repeats(product, chosen):
                chosen.append(product)
        for product in rng.sample(shuffled, len(shuffled)):
            if len(chosen) == quota:
                break
            if not _repeats(product, chosen):
                chosen.append(product)
        cases += [Case(p, _pool(p, others, indexes, options, rng)) for p in chosen]
    rng.shuffle(cases)
    return cases
