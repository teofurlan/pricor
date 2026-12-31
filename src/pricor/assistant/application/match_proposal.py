"""Rows for the user to start a comparison from, when they ask about a product they do not compare."""

from pricor.assistant.ports.assistant import MatchProposal
from pricor.comparison.application.search_products import SearchProducts
from pricor.domain.description_text import tokens

MAX_ROWS = 5

# Words that say nothing about the product. "con" and "sin" do: a cable with or without earth.
FILLERS = frozenset("de del la el las los un una unos unas y o en para por the of a an and or for in".split())
_SHORTEST_STEM = 4  # letters: the start of a shorter word is in too many others


def _stem(word: str) -> str:
    stem = word.removesuffix("es") if word.endswith("es") else word.removesuffix("s")
    return stem if len(stem) >= _SHORTEST_STEM else word


def propose_match(search: SearchProducts | None, query: str) -> MatchProposal | None:
    """The rows of the latest lists with every word of `query`, or `None` without any.

    They are only for the screen. The model never reads them, and nothing here is saved.
    """
    words = [word for word in tokens(query) if word not in FILLERS]
    if search is None or not words:
        return None
    found = search.search(" ".join(words), None, MAX_ROWS)
    if not found.matches:  # a list says "tornillo" where the user asks for "tornillos"
        found = search.search(" ".join(map(_stem, words)), None, MAX_ROWS)
    return MatchProposal(query, found) if found.matches else None
