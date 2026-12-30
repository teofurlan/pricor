import pytest

from pricor.entrypoints.wiring import build_stages, dependencies_from_env
from pricor.importing.application.cascade import UNCALIBRATED_THRESHOLD
from pricor.memory.adapters.openrouter_embedder import OpenRouterEmbedder
from pricor.shared.adapters.openrouter_client import OpenRouterChatClient

ENV = {
    "PRICOR_DB": ":memory:",
    "PRICOR_MODEL_PROVIDER": "openrouter",
    "PRICOR_OPENROUTER_API_KEY": " test-key ",
}


def test_openrouter_wires_chat_vision_and_embeddings_with_its_defaults():
    deps = dependencies_from_env(ENV)

    client = deps.question_helper._client
    assert deps.model_provider == "openrouter"
    assert isinstance(client, OpenRouterChatClient)
    assert (client.model, client.timeout) == ("openai/gpt-6-luna", 60.0)
    assert client._http._api_key == "test-key"
    assert deps.use_case._parallel_cascade is True
    assert isinstance(deps.memory._embedder, OpenRouterEmbedder)
    assert deps.memory._embedder.model == "gemini-embedding-001@768"


def test_models_and_timeout_can_be_changed():
    deps = dependencies_from_env({
        **ENV,
        "PRICOR_OPENROUTER_MODEL": "anthropic/claude-haiku-5.5",
        "PRICOR_OPENROUTER_EMBED_MODEL": "vendor/embed",
        "PRICOR_OPENROUTER_TIMEOUT": "45",
    })

    client = deps.question_helper._client
    assert (client.model, client.timeout) == ("anthropic/claude-haiku-5.5", 45.0)
    assert (deps.memory._embedder.model, deps.memory._embedder.timeout) == ("vendor/embed@768", 45.0)


@pytest.mark.parametrize("key", [None, "", "   "])
def test_a_missing_key_stops_the_startup(key):
    env = {name: value for name, value in ENV.items() if name != "PRICOR_OPENROUTER_API_KEY"}
    if key is not None:
        env["PRICOR_OPENROUTER_API_KEY"] = key

    with pytest.raises(ValueError, match="PRICOR_OPENROUTER_API_KEY is required"):
        dependencies_from_env(env)


def test_a_bad_timeout_stops_the_startup():
    with pytest.raises(ValueError, match="PRICOR_OPENROUTER_TIMEOUT"):
        dependencies_from_env({**ENV, "PRICOR_OPENROUTER_TIMEOUT": "soon"})


def test_the_local_model_threshold_is_not_applied_to_a_hosted_model():
    client = OpenRouterChatClient(api_key="k")

    stages = build_stages(ENV, client, laya_unavailable_reason=lambda _: "disabled")

    stage = next(stage for stage in stages if stage.name == "gemma")
    assert (stage.threshold, stage.threshold_calibrated) == (UNCALIBRATED_THRESHOLD, False)


def test_the_candidates_are_commented_by_the_same_model():
    deps = dependencies_from_env(ENV)

    assert deps.candidate_comments._reader._client is deps.question_helper._client
