import pytest
import sentry_sdk

from pricor.entrypoints.wiring import (
    preload_warm_up,
    shared_services_from_env,
    tracing_from_env,
)
from pricor.importing.application.cascade import AgreementStage, ClassifierStage
from pricor.memory.adapters.ollama_embedder import OllamaEmbedder
from pricor.shared.adapters.gemini_client import GeminiChatClient
from pricor.shared.adapters.ollama_client import OllamaClient
from pricor.shared.adapters.sentry_tracing import (
    TracedChatClient,
    TracedColumnClassifier,
    TracedEmbedder,
    init_sentry,
)

from ..conftest import FAKE_DSN


def test_without_a_dsn_nothing_is_wrapped_and_sentry_stays_off(sentry_clean):
    services = shared_services_from_env({})

    assert type(services.client) is OllamaClient
    assert not any(
        isinstance(getattr(stage, "classifier", None), TracedColumnClassifier)
        for stage in services.stages
    )
    assert tracing_from_env({}) is False
    assert not sentry_sdk.get_client().is_active()


def test_a_blank_dsn_counts_as_unset(sentry_clean):
    assert tracing_from_env({"PRICOR_SENTRY_DSN": "   "}) is False
    assert not sentry_sdk.get_client().is_active()


def test_with_a_dsn_the_client_and_the_non_llm_stages_are_traced(sentry_capture):
    env = {"PRICOR_SENTRY_DSN": FAKE_DSN, "PRICOR_OLLAMA_MODEL": "gemma4:e4b"}

    services = shared_services_from_env(env)

    client = services.client
    assert isinstance(client, TracedChatClient)
    assert isinstance(client.inner, OllamaClient)
    assert (client.model, client.timeout) == ("gemma4:e4b", client.inner.timeout)
    # the embedder was derived before the client was wrapped
    assert isinstance(services.embedder, TracedEmbedder)
    assert isinstance(services.embedder.inner, OllamaEmbedder)
    by_name = {stage.name: stage for stage in services.stages}
    assert isinstance(by_name["laya"].classifier, TracedColumnClassifier)
    assert isinstance(by_name["gemma"].classifier._client, TracedChatClient)


def test_the_gemini_provider_is_named_for_sentry(sentry_capture):
    env = {
        "PRICOR_SENTRY_DSN": FAKE_DSN,
        "PRICOR_MODEL_PROVIDER": "gemini",
        "PRICOR_GEMINI_API_KEY": "test-key",
    }

    services = shared_services_from_env(env)

    assert isinstance(services.client, TracedChatClient)
    assert isinstance(services.client.inner, GeminiChatClient)
    assert services.client._provider == "gcp.gemini"
    assert type(services.embedder.inner).__name__ == "GeminiEmbedder"


def test_heuristics_and_both_agreement_members_are_traced_under_their_tool_names(sentry_capture):
    env = {"PRICOR_SENTRY_DSN": FAKE_DSN, "PRICOR_CALIBRATION": ""}
    from pricor.entrypoints.wiring import trace_stages
    from pricor.importing.application.cascade import Member

    class Plain:
        def classify_sheet(self, sheet):
            return []

    stages = trace_stages(
        [
            ClassifierStage("heuristics", Plain()),
            AgreementStage("agreement", Member("heuristics", Plain()), Member("laya", Plain())),
            ClassifierStage("gemma", Plain()),
        ]
    )

    assert stages[0].classifier._tool == "keyword_heuristics"
    assert stages[1].first.classifier._tool == "keyword_heuristics"
    assert stages[1].second.classifier._tool == "laya_classifier"
    assert not isinstance(stages[2].classifier, TracedColumnClassifier)
    assert env  # keeps the intent of the DSN-enabled setup visible


def test_the_warm_up_still_finds_laya_behind_the_wrapper(sentry_capture):
    services = shared_services_from_env({"PRICOR_SENTRY_DSN": FAKE_DSN})

    warm_up = preload_warm_up(services.stages)

    laya = next(stage for stage in services.stages if stage.name == "laya")
    if laya.skipped_reason is None:
        assert warm_up == laya.classifier.inner.warm_up
    else:
        assert warm_up is None


def test_init_sentry_is_idempotent_and_keeps_pii_out(sentry_clean):
    init_sentry(FAKE_DSN, "staging")
    first = sentry_sdk.get_client()
    init_sentry(FAKE_DSN, "other")

    assert sentry_sdk.get_client() is first
    options = first.options
    assert options["environment"] == "staging"
    assert options["traces_sample_rate"] == 1.0
    collection = options["data_collection"]
    assert collection["user_info"] is False
    assert collection["http_bodies"] == []
    assert collection["gen_ai"] == {"inputs": True, "outputs": True}


def test_the_environment_defaults_to_local(sentry_clean):
    tracing_from_env({"PRICOR_SENTRY_DSN": FAKE_DSN})

    assert sentry_sdk.get_client().options["environment"] == "local"


def test_the_environment_comes_from_the_variable(sentry_clean):
    tracing_from_env({"PRICOR_SENTRY_DSN": FAKE_DSN, "PRICOR_SENTRY_ENVIRONMENT": "demo"})

    assert sentry_sdk.get_client().options["environment"] == "demo"


@pytest.mark.parametrize("env", [{}, {"PRICOR_SENTRY_DSN": ""}])
def test_no_dsn_means_tracing_is_off(env, sentry_clean):
    assert tracing_from_env(env) is False
