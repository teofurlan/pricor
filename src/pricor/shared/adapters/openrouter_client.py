"""OpenRouter chat client: structured JSON replies from any hosted model, with or without images.

Strict structured output wants every property listed as required. Pricor's schemas have optional
fields, so those are sent as nullable and a `null` that comes back for one of them is dropped:
the callers see the reply their own schema describes.
"""

import base64
import json
import time
from collections.abc import Sequence
from typing import Any

from pricor.shared.adapters.openrouter_http import (
    DEFAULT_BASE_URL,
    DEFAULT_MAX_5XX_RETRIES,
    DEFAULT_RETRY_BACKOFF_SECONDS,
    DEFAULT_TIMEOUT_SECONDS,
    OpenRouterHttp,
    Transport,
    urllib_transport,
)
from pricor.shared.ports.chat_client import ChatClient, ChatReply
from pricor.shared.ports.model_errors import ModelInvalidJsonError

DEFAULT_MODEL = "openai/gpt-6-luna"
# Room for two dense scanned pages; without a limit OpenRouter reserves credit for the longest
# answer the model can give.
MAX_OUTPUT_TOKENS = 16_000
# Not every vendor accepts these in strict mode. The callers check ranges themselves.
_UNSUPPORTED_KEYWORDS = ("minimum", "maximum")


class OpenRouterChatClient(ChatClient):
    def __init__(
        self,
        api_key: str,
        model: str = DEFAULT_MODEL,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        base_url: str = DEFAULT_BASE_URL,
        transport: Transport = urllib_transport,
        max_5xx_retries: int = DEFAULT_MAX_5XX_RETRIES,
        retry_backoff_seconds: float = DEFAULT_RETRY_BACKOFF_SECONDS,
    ):
        self.model = model
        self._http = OpenRouterHttp(
            api_key, timeout, base_url, transport, max_5xx_retries, retry_backoff_seconds
        )
        self.timeout = self._http.timeout
        self.base_url = self._http.base_url

    def __repr__(self) -> str:
        return (
            f"OpenRouterChatClient(model={self.model!r}, timeout={self.timeout!r}, "
            f"base_url={self.base_url!r})"
        )

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> ChatReply:
        return self._complete(system, user, schema)

    def chat_json_with_images(
        self,
        system: str,
        user: str,
        images: Sequence[bytes],
        schema: dict[str, Any],
    ) -> ChatReply:
        content: list[dict[str, Any]] = [{"type": "text", "text": user}]
        for image in images:
            data = base64.b64encode(image).decode("ascii")
            content.append(
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{data}"}}
            )
        return self._complete(system, content, schema)

    def _complete(
        self, system: str, content: str | list[dict[str, Any]], schema: dict[str, Any]
    ) -> ChatReply:
        # No temperature: GPT-6 Luna does not take one, and `require_parameters` would then
        # leave the request without any endpoint.
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": content},
            ],
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "reply", "strict": True, "schema": strict_schema(schema)},
            },
            "reasoning": {"enabled": False},
            "max_tokens": MAX_OUTPUT_TOKENS,
        }
        started = time.perf_counter()
        envelope = self._http.post("/chat/completions", payload, require_parameters=True)
        latency = time.perf_counter() - started
        return ChatReply(drop_optional_nulls(_answer(envelope), schema), latency)


def strict_schema(schema: Any) -> Any:
    """The same schema with every property required, the optional ones as nullable."""
    if isinstance(schema, list):
        return [strict_schema(item) for item in schema]
    if not isinstance(schema, dict):
        return schema
    if "properties" not in schema:
        return {
            key: strict_schema(value)
            for key, value in schema.items()
            if key not in _UNSUPPORTED_KEYWORDS
        }
    required = schema.get("required", ())
    properties = {
        name: strict_schema(value)
        if name in required
        else {"anyOf": [strict_schema(value), {"type": "null"}]}
        for name, value in schema["properties"].items()
    }
    return {
        **schema,
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def drop_optional_nulls(value: Any, schema: Any) -> Any:
    """Remove the nulls that stand for "not given"; a required field keeps its null."""
    if not isinstance(schema, dict):
        return value
    if isinstance(value, list):
        return [drop_optional_nulls(item, schema.get("items")) for item in value]
    if not isinstance(value, dict):
        return value
    properties = schema.get("properties", {})
    required = schema.get("required", ())
    return {
        name: drop_optional_nulls(item, properties.get(name))
        for name, item in value.items()
        if item is not None or name in required or name not in properties
    }


def _answer(envelope: dict[str, Any]) -> dict[str, Any]:
    choices = envelope.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise ModelInvalidJsonError("the model server reply has no choices")
    if choices[0].get("finish_reason") == "length":
        raise ModelInvalidJsonError("the model answer was cut off before it ended")
    message = choices[0].get("message")
    text = message.get("content") if isinstance(message, dict) else None
    if not isinstance(text, str) or not text.strip():
        raise ModelInvalidJsonError("the model answer has no text content")
    try:
        parsed = json.loads(text)
    except ValueError as error:
        raise ModelInvalidJsonError("the model answer is not valid JSON") from error
    if not isinstance(parsed, dict):
        raise ModelInvalidJsonError("the model answer is JSON but not an object")
    return parsed
