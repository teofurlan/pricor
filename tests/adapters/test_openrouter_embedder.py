import json

import pytest

from pricor.memory.adapters.gemini_embedder import GeminiEmbedder
from pricor.memory.adapters.openrouter_embedder import OpenRouterEmbedder
from pricor.shared.ports.model_errors import ModelSchemaError


def embedder(data=None, dimensions=2):
    calls = []

    def transport(url, headers, body, timeout):
        calls.append((url, headers, json.loads(body), timeout))
        return json.dumps({"data": data}).encode()

    return OpenRouterEmbedder("key", output_dimensionality=dimensions, transport=transport), calls


def test_sends_a_private_batch_and_returns_the_vectors_in_input_order():
    adapter, calls = embedder(
        [{"index": 1, "embedding": [3, 4]}, {"index": 0, "embedding": [1, 2.5]}]
    )

    assert adapter.embed(["a", "b"]) == [[1.0, 2.5], [3.0, 4.0]]

    ((url, headers, body, _),) = calls
    assert url == "https://openrouter.ai/api/v1/embeddings"
    assert headers["Authorization"] == "Bearer key"
    assert body == {
        "model": "google/gemini-embedding-001",
        "input": ["a", "b"],
        "dimensions": 2,
        "encoding_format": "float",
        "provider": {"zdr": True, "data_collection": "deny"},
    }


def test_notes_saved_with_the_gemini_provider_keep_their_model_name():
    assert OpenRouterEmbedder("key").model == GeminiEmbedder("key").model
    assert OpenRouterEmbedder("key", model="openai/embed").model == "openai/embed@768"


def test_no_texts_means_no_request():
    adapter, calls = embedder()

    assert adapter.embed([]) == []
    assert calls == []


@pytest.mark.parametrize(
    "data",
    [
        None,
        [],
        ["vector"],
        [{"embedding": [1, 2, 3]}],
        [{"embedding": [1, "2"]}],
        [{"embedding": [1, True]}],
        [{"embedding": [1, float("nan")]}],
        [{"index": 5, "embedding": [1, 2]}],
        [{"index": "0", "embedding": [1, 2]}],
    ],
)
def test_an_unusable_reply_is_a_schema_error(data):
    adapter, _ = embedder(data)

    with pytest.raises(ModelSchemaError):
        adapter.embed(["a"])
