from pricor.importing.application.cascade import ClassifierStage, run_cascade
from pricor.domain.profile import profile_sheet
from pricor.domain.roles import ColumnRole

from .fakes import FakeClassifier

# Three columns could be the code; they get more complete from left to right.
ROWS = [
    ["Ref", "Codigo", "SKU", "Descripcion"],
    ["", "", "S-1", "Tornillo"],
    ["", "C-2", "S-2", "Tuerca"],
    ["R-3", "C-3", "S-3", "Arandela"],
]


def code_suggestions(decisions):
    return [i for i, d in decisions.items() if any(p.role is ColumnRole.CODE for p in d.proposals)]


def test_only_the_final_contest_winner_keeps_its_code_suggestion_across_stages():
    stages = [
        ClassifierStage(
            "first",
            FakeClassifier({"Ref": (ColumnRole.CODE, 0.5), "Codigo": (ColumnRole.CODE, 0.5)}),
            0.75,
        ),
        ClassifierStage("second", FakeClassifier({"SKU": (ColumnRole.CODE, 0.5)}), 0.75),
    ]

    decisions, _, _ = run_cascade(stages, profile_sheet(ROWS))

    assert code_suggestions(decisions) == [2]
    assert all(d.role is None for i, d in decisions.items() if i < 3)


def test_a_contest_opened_by_a_later_stage_clears_an_earlier_single_code_suggestion():
    # "Ref" is the only code candidate in the first stage, so no contest opens and its suggestion
    # is kept. The second stage opens a contest that "SKU" wins: "Ref" must lose its suggestion too.
    stages = [
        ClassifierStage("first", FakeClassifier({"Ref": (ColumnRole.CODE, 0.5)}), 0.75),
        ClassifierStage(
            "second",
            FakeClassifier({"Codigo": (ColumnRole.CODE, 0.5), "SKU": (ColumnRole.CODE, 0.5)}),
            0.75,
        ),
    ]

    decisions, _, _ = run_cascade(stages, profile_sheet(ROWS))

    assert code_suggestions(decisions) == [2]
