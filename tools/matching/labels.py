"""The products to label and the answers of the person who labels them, in one JSON file.

The file holds the contents of real lists, so it is kept out of git.
"""

import json
import os
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from pathlib import Path

from .pool import Case
from .products import Product

NONE, UNKNOWN = "none", "unknown"
Answer = str | list[str] | None  # `NONE`, `UNKNOWN`, the ids of the same product, or not yet


class LabelError(ValueError):
    """The answer is not one of those offered."""


def _save(path: Path, cases: Sequence[Case], answers: Sequence[Answer]) -> None:
    data = [asdict(case) | {"answer": answer} for case, answer in zip(cases, answers, strict=True)]
    draft = path.with_suffix(".tmp")
    draft.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(draft, path)  # a crash never leaves half a file


@dataclass
class Labels:
    path: Path
    cases: list[Case]
    answers: list[Answer]

    @classmethod
    def create(cls, path: Path, cases: Sequence[Case]) -> None:
        if path.exists():
            raise FileExistsError(f"{path} already exists and may hold answers")
        path.parent.mkdir(parents=True, exist_ok=True)
        _save(path, cases, [None] * len(cases))

    @classmethod
    def load(cls, path: Path) -> "Labels":
        data = json.loads(path.read_text(encoding="utf-8"))
        cases = [
            Case(Product(**item["query"]), tuple(Product(**option) for option in item["options"]))
            for item in data
        ]
        return cls(path, cases, [item["answer"] for item in data])

    def answer(self, position: int, answer: Answer) -> None:
        if not isinstance(position, int) or not 0 <= position < len(self.cases):
            raise LabelError("there is no such product")
        offered = {option.id for option in self.cases[position].options}
        if isinstance(answer, list):
            if not answer or len(set(answer)) != len(answer) or not set(answer) <= offered:
                raise LabelError("the answer has an option that was not offered")
        elif answer not in (NONE, UNKNOWN):
            raise LabelError("the answer is not one of those offered")
        answers = [*self.answers]
        answers[position] = answer
        _save(self.path, self.cases, answers)
        self.answers = answers
