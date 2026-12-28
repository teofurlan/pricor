"""OpenRouter embedding adapter."""

import math
from collections.abc import Sequence
from typing import Any

from pricor.memory.ports.embedder import Embedder
from pricor.shared.adapters.openrouter_http import (
    DEFAULT_BASE_URL,
    DEFAULT_TIMEOUT_SECONDS,
    OpenRouterHttp,
    Transport,
    urllib_transport,
)
from pricor.shared.ports.model_errors import ModelSchemaError

DEFAULT_MODEL = "google/gemini-embedding-001"
DEFAULT_DIMENSIONALITY = 768


class OpenRouterEmbedder(Embedder):
    """Embeds notes through OpenRouter.

    `model` names the stored vectors, and notes saved under another name are not found. Google's
    models keep the name `GeminiEmbedder` gives them, so notes saved with it stay visible.
    """

    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        output_dimensionality: int = DEFAULT_DIMENSIONALITY,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport = urllib_transport,
    ):
        self._raw_model = model
        self.output_dimensionality = output_dimensionality
        self.model = f"{model.removeprefix('google/')}@{output_dimensionality}"
        self._http = OpenRouterHttp(api_key, timeout, base_url, transport)
        self.timeout = self._http.timeout
        self.base_url = self._http.base_url

    def __repr__(self) -> str:
        return (
            f"OpenRouterEmbedder(model={self.model!r}, timeout={self.timeout!r}, "
            f"base_url={self.base_url!r})"
        )

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        inputs = list(texts)
        if not inputs:
            return []
        # Embedding endpoints do not list `dimensions` as a supported parameter, so requiring it
        # could leave no endpoint. The size of every vector is checked instead.
        envelope = self._http.post(
            "/embeddings",
            {
                "model": self._raw_model,
                "input": inputs,
                "dimensions": self.output_dimensionality,
                "encoding_format": "float",
            },
        )
        items = envelope.get("data")
        if not isinstance(items, list) or len(items) != len(inputs):
            raise ModelSchemaError("the embedding model returned the wrong number of vectors")
        vectors: dict[int, list[float]] = {}
        for position, item in enumerate(items):
            if not isinstance(item, dict):
                raise ModelSchemaError("an embedding item is not an object")
            index = item.get("index", position)
            if not isinstance(index, int):
                raise ModelSchemaError("an embedding index is not a whole number")
            vectors[index] = self._vector(item.get("embedding"))
        if set(vectors) != set(range(len(inputs))):
            raise ModelSchemaError("the embedding model returned vectors for other texts")
        return [vectors[position] for position in range(len(inputs))]

    def _vector(self, raw: Any) -> list[float]:
        if not isinstance(raw, list) or len(raw) != self.output_dimensionality:
            raise ModelSchemaError(
                f"the embedding model did not return {self.output_dimensionality} dimensions"
            )
        for value in raw:
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ModelSchemaError("an embedding contains a non-numeric value")
            if not math.isfinite(value):
                raise ModelSchemaError("an embedding contains an infinite or NaN value")
        return [float(value) for value in raw]
