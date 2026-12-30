"""`CommentCandidates`: what a model says sets apart the candidates that the search found."""

from pricor.comparison.application.suggest_candidates import SuggestCandidates
from pricor.comparison.ports.difference_reader import Difference, DifferenceReader
from pricor.domain.candidate_search import Candidate, same_words
from pricor.domain.description_sizes import compare_sizes, read_description
from pricor.shared.ports.model_errors import ModelUnavailableError

Comment = tuple[Candidate, tuple[Difference, ...]]


class CommentCandidates:
    """Apart from `SuggestCandidates`, so that nobody waits for a model to see the candidates."""

    def __init__(self, suggest: SuggestCandidates, reader: DifferenceReader | None):
        self._suggest = suggest
        self._reader = reader

    def comment(self, supplier: str, supplier_code: str) -> tuple[Comment, ...]:
        """The candidates with something new to say. Raises a `ModelError` if the model fails.

        They are searched again: what the model reads never comes from the request.
        """
        if self._reader is None:
            raise ModelUnavailableError("comments on candidates are not configured")
        found = self._suggest.suggest(supplier, supplier_code)
        if not found.candidates:
            return ()
        read = self._reader.read(
            found.row.record.description,
            [candidate.row.record.description for candidate in found.candidates],
        )
        comments = (
            (candidate, tuple(item for item in differences if not _already_shown(item, candidate)))
            for candidate, differences in zip(found.candidates, read, strict=True)
        )
        return tuple((candidate, differences) for candidate, differences in comments if differences)


def _already_shown(difference: Difference, candidate: Candidate) -> bool:
    """Whether it is only about numbers that the rules point out too."""
    product, other = read_description(difference.product), read_description(difference.candidate)
    sizes = compare_sizes(product, other)
    return (
        same_words(product.words, other.words)
        and _numbers(sizes.product) <= _numbers(candidate.differences.product)
        and _numbers(sizes.candidate) <= _numbers(candidate.differences.candidate)
    )


def _numbers(sizes: tuple[str, ...]) -> set[str]:
    """Without the unit: `x50` alone does not say that it counts pieces, and `caja x50` does."""
    return {size.partition(" ")[0] for size in sizes}
