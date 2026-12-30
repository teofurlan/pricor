"""What a model says sets apart the candidates that the search found. Suggestions only."""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol


class DifferenceKind(StrEnum):
    BRAND = "brand"
    MODEL = "model"  # also the line, the type and the material
    COLOUR = "colour"
    SIZE = "size"
    PACK = "pack"  # only how many come together: it does not make two products different


@dataclass(frozen=True)
class Difference:
    """Two values of the same detail, each one as its own description writes it."""

    kind: DifferenceKind
    product: str
    candidate: str


class DifferenceReader(Protocol):
    def read(
        self, product: str, candidates: Sequence[str]
    ) -> tuple[tuple[Difference, ...], ...]:
        """The differences of each candidate, in the same order, or raise a `ModelError`.

        The descriptions come from files of suppliers, so they are untrusted data. A candidate
        without differences has none that the model could see; it is not a confirmation.
        """
        ...
