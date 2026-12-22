import threading
import time

from pricor.domain.profile import profile_sheet
from pricor.domain.roles import ColumnRole
from pricor.importing.application.cascade import ClassifierStage, run_cascade
from pricor.shared.ports.column_classifier import ColumnClassification
from pricor.shared.ports.model_errors import ModelNotInstalledError, ModelUnavailableError

from .fakes import FakeClassifier

ROWS = [
    ["Codigo", "Descripcion", "Precio"],
    ["A-1", "Tornillo 10mm", "100"],
    ["A-2", "Tuerca 10mm", "200"],
]


class BarrierClassifier:
    """Blocks until both parallel stages enter `classify_sheet`, proving concurrent execution."""

    def __init__(self, barrier: threading.Barrier, mapping: dict[str, tuple[ColumnRole, float]]):
        self._barrier = barrier
        self._mapping = mapping

    def classify_sheet(self, sheet, language: str = "en"):
        self._barrier.wait(timeout=2.0)
        return [
            ColumnClassification(
                index=col.index,
                header=col.raw_header,
                role=self._mapping[col.raw_header][0],
                score=self._mapping[col.raw_header][1],
                rationale=f"matched {col.raw_header}",
                scores={self._mapping[col.raw_header][0]: self._mapping[col.raw_header][1]},
            )
            for col in sheet.columns
            if col.raw_header in self._mapping
        ]


def test_parallel_cascade_runs_stages_concurrently_and_preserves_stage_priority():
    barrier = threading.Barrier(2)
    laya = BarrierClassifier(
        barrier,
        {
            "Codigo": (ColumnRole.CODE, 0.995),  # settled by laya
            "Descripcion": (ColumnRole.DESCRIPTION, 0.50),  # below threshold
            "Precio": (ColumnRole.COST_PRICE, 0.50),
        },
    )
    gemma = BarrierClassifier(
        barrier,
        {
            "Codigo": (ColumnRole.IGNORE, 0.99),  # must not override laya's settled decision
            "Descripcion": (ColumnRole.DESCRIPTION, 0.98),
            "Precio": (ColumnRole.COST_PRICE, 0.98),
        },
    )
    stages = [
        ClassifierStage("laya", laya, threshold=0.99, threshold_calibrated=True),
        ClassifierStage("gemma", gemma, threshold=0.95, threshold_calibrated=True),
    ]

    decisions, notices, unreachable = run_cascade(stages, profile_sheet(ROWS), parallel=True)

    assert notices == []
    assert unreachable is False
    assert decisions[0].role is ColumnRole.CODE
    assert decisions[0].decided_by == "laya"
    assert [p.stage for p in decisions[0].proposals] == ["laya"]
    assert decisions[1].role is ColumnRole.DESCRIPTION
    assert decisions[1].decided_by == "gemma"
    assert decisions[2].role is ColumnRole.COST_PRICE
    assert decisions[2].decided_by == "gemma"


def test_parallel_cascade_skips_not_installed_first_stage_and_uses_second():
    missing = FakeClassifier(error=ModelNotInstalledError("no weights"))
    gemma = FakeClassifier(
        {
            "Codigo": (ColumnRole.CODE, 0.99),
            "Descripcion": (ColumnRole.DESCRIPTION, 0.99),
            "Precio": (ColumnRole.COST_PRICE, 0.99),
        }
    )
    stages = [
        ClassifierStage("laya", missing, threshold=0.99, threshold_calibrated=True),
        ClassifierStage("gemma", gemma, threshold=0.95, threshold_calibrated=True),
    ]

    decisions, notices, unreachable = run_cascade(stages, profile_sheet(ROWS), parallel=True)

    assert {d.decided_by for d in decisions.values()} == {"gemma"}
    assert [(n.code, n.stage) for n in notices] == [("model_unavailable", "laya")]
    assert unreachable is False


def test_parallel_cascade_ignores_second_stage_failure_when_first_settles_everything():
    all_confident = FakeClassifier(
        {
            "Codigo": (ColumnRole.CODE, 0.995),
            "Descripcion": (ColumnRole.DESCRIPTION, 0.995),
            "Precio": (ColumnRole.COST_PRICE, 0.995),
        }
    )
    broken_second = FakeClassifier(error=ModelUnavailableError("503"))
    stages = [
        ClassifierStage("laya", all_confident, threshold=0.99, threshold_calibrated=True),
        ClassifierStage("gemma", broken_second, threshold=0.95, threshold_calibrated=True),
    ]

    decisions, notices, unreachable = run_cascade(stages, profile_sheet(ROWS), parallel=True)

    assert {d.decided_by for d in decisions.values()} == {"laya"}
    assert notices == []
    assert unreachable is False


def test_parallel_cascade_stops_and_marks_unreachable_when_first_stage_fails():
    down = FakeClassifier(error=ModelUnavailableError("server down"))
    later = FakeClassifier({"Codigo": (ColumnRole.CODE, 0.99)})
    stages = [
        ClassifierStage("gemma", down),
        ClassifierStage("later", later),
    ]

    decisions, notices, unreachable = run_cascade(stages, profile_sheet(ROWS), parallel=True)

    assert unreachable is True
    assert [(n.code, n.stage) for n in notices] == [("model_unavailable", "gemma")]
    assert all(d.role is None for d in decisions.values())


def test_parallel_cascade_does_not_block_when_first_stage_settles_all_and_second_is_slow():
    release = threading.Event()

    class SlowClassifier:
        def classify_sheet(self, sheet, language: str = "en"):
            release.wait(timeout=5.0)
            return []

    all_confident = FakeClassifier(
        {
            "Codigo": (ColumnRole.CODE, 0.995),
            "Descripcion": (ColumnRole.DESCRIPTION, 0.995),
            "Precio": (ColumnRole.COST_PRICE, 0.995),
        }
    )
    stages = [
        ClassifierStage("laya", all_confident, threshold=0.99, threshold_calibrated=True),
        ClassifierStage("gemma", SlowClassifier(), threshold=0.95, threshold_calibrated=True),
    ]

    started = time.perf_counter()
    try:
        decisions, notices, _ = run_cascade(stages, profile_sheet(ROWS), parallel=True)
        elapsed = time.perf_counter() - started
    finally:
        release.set()

    assert elapsed < 1.0
    assert {d.decided_by for d in decisions.values()} == {"laya"}
    assert notices == []


def test_parallel_cascade_runs_sequentially_when_heuristics_leads_or_classifier_is_shared():
    heuristics = FakeClassifier(
        {
            "Codigo": (ColumnRole.CODE, 0.99),
            "Descripcion": (ColumnRole.DESCRIPTION, 0.99),
            "Precio": (ColumnRole.COST_PRICE, 0.99),
        }
    )
    gemma = FakeClassifier({})
    stages = [
        ClassifierStage("heuristics", heuristics, threshold=0.95),
        ClassifierStage("gemma", gemma, threshold=0.95),
    ]

    decisions, _, _ = run_cascade(stages, profile_sheet(ROWS), parallel=True)

    assert {d.decided_by for d in decisions.values()} == {"heuristics"}
    assert gemma.seen_indexes == []

    shared = FakeClassifier({"Codigo": (ColumnRole.CODE, 0.99)})
    shared_stages = [
        ClassifierStage("laya", shared, threshold=0.95),
        ClassifierStage("gemma", shared, threshold=0.95),
    ]
    decisions2, _, _ = run_cascade(shared_stages, profile_sheet(ROWS), parallel=True)
    assert decisions2[0].decided_by == "laya"
