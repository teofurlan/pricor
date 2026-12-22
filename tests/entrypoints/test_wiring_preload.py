import logging
import threading

import pytest

from pricor.importing.adapters.laya_classifier import LayaColumnClassifier
from pricor.importing.application.cascade import AgreementStage, ClassifierStage, Member
from pricor.entrypoints.wiring import (
    configure_logging,
    build_stages,
    dependencies_from_env,
    preload_from_env,
    preload_warm_up,
)

from ..application.fakes import FakeClassifier


@pytest.mark.parametrize("value", ["1", "true", "TRUE", " yes "])
def test_the_flag_accepts_one_true_and_yes(value):
    assert preload_from_env({"PRICOR_PRELOAD_MODELS": value}) is True


@pytest.mark.parametrize("env", [{}, {"PRICOR_PRELOAD_MODELS": ""}, {"PRICOR_PRELOAD_MODELS": "0"},
                                 {"PRICOR_PRELOAD_MODELS": "no"}])
def test_the_flag_defaults_off(env):
    assert preload_from_env(env) is False


def test_the_warm_up_loads_the_laya_agent_through_the_existing_classifier():
    loads = []
    laya = LayaColumnClassifier(loader=lambda: loads.append(1) or object())
    warm_up = preload_warm_up([ClassifierStage("gemma", FakeClassifier({})), ClassifierStage("laya", laya)])

    assert loads == []
    warm_up()
    warm_up()
    assert loads == [1]


def test_the_warm_up_is_found_inside_an_agreement_stage():
    laya = LayaColumnClassifier(loader=lambda: object())
    stage = AgreementStage("agreement", Member("heuristics", FakeClassifier({})), Member("laya", laya))

    assert preload_warm_up([stage]) == laya.warm_up


def test_there_is_nothing_to_warm_up_when_laya_is_skipped_or_absent():
    laya = LayaColumnClassifier(loader=lambda: object())

    assert preload_warm_up([ClassifierStage("laya", laya, skipped_reason="no model")]) is None
    assert preload_warm_up([ClassifierStage("gemma", FakeClassifier({}))]) is None


def test_the_environment_flag_enables_the_warm_up_only_when_laya_can_run(tmp_path):
    base = {"PRICOR_DB": str(tmp_path / "p.db"), "PRICOR_LAYA_MODEL": str(tmp_path / "absent")}

    assert dependencies_from_env(base).warm_up is None
    assert dependencies_from_env({**base, "PRICOR_PRELOAD_MODELS": "1"}).warm_up is None  # model missing


def test_the_flag_with_an_available_laya_model_yields_a_warm_up_that_loads_it(tmp_path, monkeypatch):
    loaded = threading.Event()
    loads = []

    def fake_load(model_path, device="auto"):
        loads.append(model_path)
        loaded.set()
        return object()

    monkeypatch.setattr("pricor.importing.adapters.laya_classifier.load_laya_agent", fake_load)
    env = {"PRICOR_DB": str(tmp_path / "p.db"), "PRICOR_LAYA_MODEL": str(tmp_path / "model")}
    stages = build_stages(env, client=object(), laya_unavailable_reason=lambda path: None)

    assert preload_from_env({**env, "PRICOR_PRELOAD_MODELS": "1"}) is True
    warm_up = preload_warm_up(stages)
    assert warm_up is not None
    assert loads == []

    background = threading.Thread(target=warm_up)
    background.start()
    background.join(5)

    assert loaded.is_set()
    assert loads == [tmp_path / "model"]


def test_pricor_info_logs_reach_the_console_once_configured():
    logger = logging.getLogger("pricor")
    saved = (logger.level, list(logger.handlers))
    try:
        logger.handlers.clear()
        logger.setLevel(logging.NOTSET)

        configure_logging()
        configure_logging()

        assert logging.getLogger("pricor.importing.application.cascade").isEnabledFor(logging.INFO)
        assert len(logger.handlers) == 1
    finally:
        logger.handlers[:] = saved[1]
        logger.setLevel(saved[0])


def test_parallel_cascade_is_enabled_for_gemini_and_off_for_ollama(tmp_path):
    base = {"PRICOR_DB": str(tmp_path / "p.db"), "PRICOR_LAYA_MODEL": str(tmp_path / "absent")}

    ollama_deps = dependencies_from_env(base)
    gemini_deps = dependencies_from_env(
        {**base, "PRICOR_MODEL_PROVIDER": "gemini", "PRICOR_GEMINI_API_KEY": "test-key"}
    )

    assert ollama_deps.use_case._parallel_cascade is False
    assert gemini_deps.use_case._parallel_cascade is True
