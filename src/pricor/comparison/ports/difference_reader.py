"""Comments of a model on candidates that the search already found. They are suggestions only."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class DifferenceKind(StrEnum):
    BRAND = "brand"
    MODEL = "model"  # also the line, the type and the colour
    SIZE = "size"
    PACK = "pack"  # only how many come together: it does not make two products different


@dataclass(frozen=True)
class DifferenceComment:
    candidate: int  # position in the candidates that were sent
    kinds: tuple[DifferenceKind, ...]
    text: str  # one short sentence, in the language that was asked


class DifferenceReader(Protocol):
    def read(
        self, product: str, candidates: Sequence[str], language: str
    ) -> tuple[DifferenceComment, ...]:
        """What sets each candidate apart from the product, or raise a `ModelError`.

        The descriptions come from files of suppliers, so they are untrusted data. A candidate
        without a comment has no difference that the model could see; it is not a confirmation.
        """
        ...
