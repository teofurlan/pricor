import base64
import io
import json
import logging
import urllib.error

import pytest

from pricor.importing.adapters.gemma_advisor import ADVISOR_SCHEMA
from pricor.shared.adapters.openrouter_client import (
    OpenRouterChatClient,
    drop_optional_nulls,
    strict_schema,
)
from pricor.shared.ports.model_errors import (
    ModelInvalidJsonError,
    ModelTimeoutError,
    ModelUnavailableError,
)

KEY = "sk-or-secret-123"
SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "row": {"type": ["integer", "null"], "minimum": 1},
        "note": {"type": "string"},
    },
    "required": ["answer", "row"],
}


class FakeTransport:
    """Plays back one outcome per call: bytes are returned, exceptions are raised."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, url, headers, body, timeout):
        self.calls.append((url, headers, json.loads(body), timeout))
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def reply(content, finish_reason="stop", **choice) -> bytes:
    text = content if isinstance(content, str) or content is None else json.dumps(content)
    return json.dumps(
        {"choices": [{"message": {"content": text}, "finish_reason": finish_reason, **choice}]}
    ).encode()


def http_error(code: int, message: str = "") -> urllib.error.HTTPError:
    body = json.dumps({"error": {"code": code, "message": message}}).encode()
    return urllib.error.HTTPError("https://openrouter.ai", code, "reason", {}, io.BytesIO(body))


def client(*outcomes, **options) -> tuple[OpenRouterChatClient, FakeTransport]:
    transport = FakeTransport(*outcomes)
    options.setdefault("retry_backoff_seconds", 0)
    return OpenRouterChatClient(KEY, transport=transport, **options), transport


def test_sends_a_private_strict_request_with_the_key_only_in_the_header():
    chat, transport = client(reply({"answer": "ok", "row": 2, "note": "n"}), timeout=15)

    result = chat.chat_json("system prompt", "user query", SCHEMA)

    ((url, headers, body, timeout),) = transport.calls
    assert url == "https://openrouter.ai/api/v1/chat/completions"
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in json.dumps(body)
    assert timeout == 15
    assert body["model"] == "openai/gpt-6-luna"
    assert body["messages"] == [
        {"role": "system", "content": "system prompt"},
        {"role": "user", "content": "user query"},
    ]
    assert body["provider"] == {
        "zdr": True, "data_collection": "deny", "require_parameters": True,
    }  # fmt: skip
    assert body["response_format"]["json_schema"]["strict"] is True
    assert body["reasoning"] == {"enabled": False}
    # GPT-6 Luna has no temperature: requiring it would leave no endpoint to route to.
    assert "temperature" not in body
    assert result.content == {"answer": "ok", "row": 2, "note": "n"}
    assert result.latency_seconds >= 0


def test_sends_page_images_as_png_data_urls_after_the_text():
    chat, transport = client(reply({"answer": "ok", "row": None}))

    chat.chat_json_with_images("s", "read this", [b"page-1", b"page-2"], SCHEMA)

    text, *images = transport.calls[0][2]["messages"][1]["content"]
    assert text == {"type": "text", "text": "read this"}
    assert [image["image_url"]["url"] for image in images] == [
        "data:image/png;base64," + base64.b64encode(page).decode() for page in (b"page-1", b"page-2")
    ]


def test_a_null_means_missing_only_for_optional_fields():
    chat, _ = client(reply({"answer": "ok", "row": None, "note": None}))

    assert chat.chat_json("s", "u", SCHEMA).content == {"answer": "ok", "row": None}


def test_strict_schema_requires_every_property_without_touching_the_original():
    before = json.dumps(ADVISOR_SCHEMA)

    strict = strict_schema(ADVISOR_SCHEMA)

    hypothesis = strict["properties"]["hypotheses"]["items"]
    assert hypothesis["required"] == list(hypothesis["properties"])
    assert hypothesis["additionalProperties"] is False
    assert hypothesis["properties"]["file_value"] == {"anyOf": [{"type": "string"}, {"type": "null"}]}
    assert hypothesis["properties"]["value"] == {"type": "string"}
    assert "minimum" not in json.dumps(strict)
    assert json.dumps(ADVISOR_SCHEMA) == before


def test_optional_nulls_are_dropped_inside_lists_and_unknown_fields_are_left_alone():
    value = {"hypotheses": [{"value": "yes", "file_value": None, "surprise": None}], "questions": []}

    assert drop_optional_nulls(value, ADVISOR_SCHEMA) == {
        "hypotheses": [{"value": "yes", "surprise": None}], "questions": [],
    }  # fmt: skip


@pytest.mark.parametrize(
    ("raw", "message"),
    [
        (b"<html>", "not JSON"),
        (b"[]", "not an object"),
        (b'{"choices": []}', "no choices"),
        (reply('{"answer": "o', finish_reason="length"), "cut off"),
        (reply(None, finish_reason="content_filter"), "no text content"),
        (reply("not json"), "not valid JSON"),
        (reply("[1]"), "not an object"),
    ],
)
def test_an_unusable_reply_is_a_typed_error(raw, message):
    chat, _ = client(raw)

    with pytest.raises(ModelInvalidJsonError, match=message):
        chat.chat_json("s", "u", SCHEMA)


@pytest.mark.parametrize(
    ("code", "message"), [(402, "credit exhausted"), (429, "rate limit"), (401, "HTTP 401")]
)
def test_client_errors_are_explained_and_not_retried(code, message):
    chat, transport = client(http_error(code, "details"))

    with pytest.raises(ModelUnavailableError, match=message):
        chat.chat_json("s", "u", SCHEMA)
    assert len(transport.calls) == 1


@pytest.mark.parametrize(
    "failure",
    [
        http_error(503, "busy"),
        json.dumps({"error": {"code": 502, "message": "busy"}}).encode(),
        reply(None, finish_reason="error", error={"code": 502, "message": "busy"}),
    ],
)
def test_server_errors_are_retried_even_when_they_come_inside_a_200(failure):
    chat, transport = client(failure, reply({"answer": "ok", "row": 1}))

    assert chat.chat_json("s", "u", SCHEMA).content["answer"] == "ok"
    assert len(transport.calls) == 2


def test_server_errors_stop_after_the_allowed_retries():
    chat, transport = client(*(http_error(500, "down") for _ in range(3)))

    with pytest.raises(ModelUnavailableError, match="HTTP 500"):
        chat.chat_json("s", "u", SCHEMA)
    assert len(transport.calls) == 3


@pytest.mark.parametrize("error", [TimeoutError(), urllib.error.URLError(TimeoutError())])
def test_a_slow_answer_is_a_timeout(error):
    chat, _ = client(error, timeout=7)

    with pytest.raises(ModelTimeoutError, match="7s"):
        chat.chat_json("s", "u", SCHEMA)


def test_the_key_never_reaches_messages_logs_or_repr(caplog):
    leaks = [http_error(500, f"bad {KEY}"), urllib.error.URLError(f"proxy {KEY}")]
    chat, _ = client(*leaks)

    with caplog.at_level(logging.WARNING), pytest.raises(ModelUnavailableError) as raised:
        chat.chat_json("s", "u", SCHEMA)

    assert "[REDACTED]" in str(raised.value) and "[REDACTED]" in caplog.text
    assert KEY not in str(raised.value) + caplog.text + repr(chat) + repr(chat._http)
