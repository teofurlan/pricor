"""Sentry Agent Tracing for Pricor's model work, as manual `gen_ai.*` spans.

Both chat clients post raw HTTP, so Sentry's auto-instrumentation cannot see them. This module
adds the spans by hand (Sentry Python SDK 3.x, span streaming):

- `gen_ai.invoke_agent`: one agent run (an import, an assistant question), via `agent_run`;
- `gen_ai.chat`: one model call, via `TracedChatClient`;
- `gen_ai.embeddings`: one embedding call, via `TracedEmbedder`;
- `gen_ai.execute_tool`: a non-LLM step of the cascade (`TracedColumnClassifier`), a fact lookup
  (`tool_call`) and the person who settles the columns no model could (`record_person_review`).

Everything is a no-op while Sentry is not initialised (no `PRICOR_SENTRY_DSN`): the wrappers call
straight through and the helpers open nothing. Application code never imports this module; the
composition root and the HTTP entrypoints do.
"""

import functools
import json
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import sentry_sdk
from sentry_sdk.ai import set_conversation_id

from pricor.shared.ports.chat_client import ChatReply

MAX_TEXT_CHARS = 20_000

PERSON_TOOL = "ask_person"
PERSON_TOOL_DESCRIPTION = (
    "The cascade escalates columns it could not settle to the store owner"
)

_current_agent: ContextVar[str | None] = ContextVar("pricor_sentry_agent", default=None)


# -- helpers --------------------------------------------------------------------------------------


def _active() -> bool:
    return sentry_sdk.get_client().is_active()


def _collects(kind: str) -> bool:
    """Whether Sentry's `data_collection.gen_ai` allows recording `inputs` or `outputs`."""
    try:
        return bool(sentry_sdk.get_client().options["data_collection"]["gen_ai"][kind])
    except (KeyError, TypeError):
        return True


def _truncate(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return f"{text[:limit]}... [truncated {len(text) - limit} chars]"


def _json(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= MAX_TEXT_CHARS:
        return text
    return json.dumps({"truncated": text[:MAX_TEXT_CHARS]}, ensure_ascii=False)


def _messages(role: str, *texts: str) -> str:
    parts = [{"type": "text", "content": _truncate(text)} for text in texts]
    return json.dumps([{"role": role, "parts": parts}], ensure_ascii=False)


def _mark_error(span: Any, error: BaseException) -> None:
    span.status = "error"
    span.set_attribute("error.type", type(error).__name__)


@contextmanager
def _span(op: str, name: str, attributes: dict[str, Any]) -> Iterator[Any]:
    """An active span that is marked as failed when the block raises."""
    with sentry_sdk.start_span(name=name, attributes={"sentry.op": op, **attributes}) as span:
        try:
            yield span
        except BaseException as error:
            _mark_error(span, error)
            raise


# -- conversations and agent runs -----------------------------------------------------------------


@contextmanager
def conversation(conversation_id: str | None) -> Iterator[None]:
    """Group the AI spans opened inside under one conversation, on a scope of their own."""
    if not conversation_id or not _active():
        yield
        return
    with sentry_sdk.new_scope():
        set_conversation_id(conversation_id)
        yield


class AgentRun:
    """Handle yielded by `agent_run`; records what the agent finally answered."""

    def __init__(self, span: Any):
        self._span = span

    def set_output(self, text: str) -> None:
        if self._span is not None and _collects("outputs"):
            self._span.set_attribute("gen_ai.output.messages", _messages("assistant", text))


@contextmanager
def agent_run(
    name: str, conversation_id: str | None = None, input_text: str | None = None
) -> Iterator[AgentRun]:
    """One `invoke_agent` span; model calls and tools opened inside nest under it."""
    if not _active():
        yield AgentRun(None)
        return
    attributes: dict[str, Any] = {
        "gen_ai.operation.name": "invoke_agent",
        "gen_ai.agent.name": name,
    }
    if input_text is not None and _collects("inputs"):
        attributes["gen_ai.input.messages"] = _messages("user", input_text)
    token = _current_agent.set(name)
    try:
        with conversation(conversation_id):
            with _span("gen_ai.invoke_agent", f"invoke_agent {name}", attributes) as span:
                yield AgentRun(span)
    finally:
        _current_agent.reset(token)


# -- tools ----------------------------------------------------------------------------------------


class ToolCall:
    """Handle yielded by `tool_call`; records the tool's result."""

    def __init__(self, span: Any):
        self._span = span

    def set_result(self, result: Any) -> None:
        if self._span is not None and _collects("outputs"):
            self._span.set_attribute("gen_ai.tool.call.result", _json(result))


@contextmanager
def tool_call(
    name: str,
    description: str | None = None,
    arguments: Any = None,
    start: datetime | float | None = None,
    end: datetime | float | None = None,
    attributes: Mapping[str, Any] | None = None,
) -> Iterator[ToolCall]:
    """One `execute_tool` span. `start` and `end` backdate it (a person's think time, for example)."""
    if not _active():
        yield ToolCall(None)
        return
    attrs: dict[str, Any] = {
        "sentry.op": "gen_ai.execute_tool",
        "gen_ai.operation.name": "execute_tool",
        "gen_ai.tool.name": name,
        **(attributes or {}),
    }
    if description:
        attrs["gen_ai.tool.description"] = description
    if arguments is not None and _collects("inputs"):
        attrs["gen_ai.tool.call.arguments"] = _json(arguments)
    kwargs: dict[str, Any] = {} if start is None else {"start_timestamp": start}
    with sentry_sdk.start_span(name=f"execute_tool {name}", attributes=attrs, **kwargs) as span:
        try:
            yield ToolCall(span)
        except BaseException as error:
            _mark_error(span, error)
            raise
        if end is not None:
            span.end(end)


# -- model calls ----------------------------------------------------------------------------------


class TracedChatClient:
    """Wraps a chat client so every call is one `gen_ai.chat` span.

    Implements both `ChatClient` and `VisionChatClient`, and forwards every other attribute
    (`timeout`, `base_url`, `model`, ...) to the wrapped client.
    """

    def __init__(self, inner: Any, provider: str, model: str):
        self.inner = inner
        self._provider = provider
        self._model = model

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)

    def chat_json(self, system: str, user: str, schema: dict[str, Any]) -> ChatReply:
        return self._traced(system, [user], lambda: self.inner.chat_json(system, user, schema))

    def chat_json_with_images(
        self,
        system: str,
        user: str,
        images: Sequence[bytes],
        schema: dict[str, Any],
    ) -> ChatReply:
        texts = [user, f"[{len(images)} PNG page images omitted]"]
        return self._traced(
            system,
            texts,
            lambda: self.inner.chat_json_with_images(system, user, images, schema),
        )

    def _traced(
        self, system: str, user_texts: list[str], call: Callable[[], ChatReply]
    ) -> ChatReply:
        if not _active():
            return call()
        attributes: dict[str, Any] = {
            "gen_ai.operation.name": "chat",
            "gen_ai.provider.name": self._provider,
            "gen_ai.request.model": self._model,
            "gen_ai.request.temperature": 0,
        }
        agent = _current_agent.get()
        if agent:
            attributes["gen_ai.agent.name"] = agent
        if _collects("inputs"):
            attributes["gen_ai.system_instructions"] = _truncate(system)
            attributes["gen_ai.input.messages"] = _messages("user", *user_texts)
        with _span("gen_ai.chat", f"chat {self._model}", attributes) as span:
            reply = call()
            self._record_reply(span, reply)
            return reply

    def _record_reply(self, span: Any, reply: ChatReply) -> None:
        span.set_attribute("gen_ai.response.model", reply.model or self._model)
        if reply.usage is not None:
            usage = reply.usage
            span.set_attribute("gen_ai.usage.input_tokens", usage.input_tokens)
            span.set_attribute("gen_ai.usage.output_tokens", usage.output_tokens)
            span.set_attribute("gen_ai.usage.total_tokens", usage.input_tokens + usage.output_tokens)
            if usage.reasoning_output_tokens is not None:
                span.set_attribute(
                    "gen_ai.usage.reasoning.output_tokens", usage.reasoning_output_tokens
                )
        if _collects("outputs"):
            span.set_attribute(
                "gen_ai.output.messages",
                _messages("assistant", json.dumps(reply.content, ensure_ascii=False)),
            )


class TracedEmbedder:
    """Wraps an embedder so every call is one `gen_ai.embeddings` span.

    On a small GPU the embedding model competes with the chat model for memory, so an untraced
    call shows up as an unexplained gap followed by a slow model call.
    """

    def __init__(self, inner: Any, provider: str):
        self.inner = inner
        self._provider = provider

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        if not _active():
            return self.inner.embed(texts)
        model = self.inner.model
        attributes: dict[str, Any] = {
            "gen_ai.operation.name": "embeddings",
            "gen_ai.provider.name": self._provider,
            "gen_ai.request.model": model,
            "gen_ai.response.model": model,
        }
        agent = _current_agent.get()
        if agent:
            attributes["gen_ai.agent.name"] = agent
        with _span("gen_ai.embeddings", f"embeddings {model}", attributes):
            return self.inner.embed(texts)


# -- non-LLM cascade stages -------------------------------------------------------------------------


class TracedColumnClassifier:
    """Wraps a non-LLM column classifier so each `classify_sheet` is one `execute_tool` span.

    `classify_sheet` is a copy of the wrapped method's signature (via `functools.wraps`), so the
    cascade's `inspect.signature(...)` check for a `language` parameter sees exactly what it
    would see on the wrapped classifier. Other attributes (`classify_column`, `warm_up`, ...) are
    forwarded; use `unwrap_classifier` for `isinstance` checks.
    """

    def __init__(self, inner: Any, tool: str, description: str):
        self.inner = inner
        self._tool = tool
        self._description = description
        inner_method = inner.classify_sheet

        @functools.wraps(inner_method)
        def classify_sheet(*args: Any, **kwargs: Any) -> Any:
            if not _active():
                return inner_method(*args, **kwargs)
            sheet = args[0] if args else kwargs.get("sheet")
            headers = [column.raw_header for column in sheet.columns]
            with tool_call(self._tool, self._description, {"headers": headers}) as call:
                results = inner_method(*args, **kwargs)
                call.set_result(
                    [
                        {
                            "index": r.index,
                            "header": r.header,
                            "role": str(r.role),
                            "score": round(r.score, 4),
                        }
                        for r in results
                    ]
                )
                return results

        self.classify_sheet = classify_sheet

    def __getattr__(self, name: str) -> Any:
        if name.startswith("__") or name == "inner":
            raise AttributeError(name)
        return getattr(self.inner, name)


def unwrap_classifier(classifier: Any) -> Any:
    """The classifier behind a `TracedColumnClassifier`, or the classifier itself."""
    return classifier.inner if isinstance(classifier, TracedColumnClassifier) else classifier


# -- the person -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class ProposalView:
    """What one stage proposed for a column."""

    stage: str
    role: str
    score: float


@dataclass(frozen=True)
class PendingColumn:
    """A column the person set, with every model proposal it had.

    `settled_role` is the role a cascade stage had already settled with confidence, or None when
    the cascade escalated the column to the person.
    """

    index: int
    header: str
    proposals: tuple[ProposalView, ...]
    settled_role: str | None = None

    @property
    def best(self) -> ProposalView | None:
        return max(self.proposals, key=lambda p: p.score, default=None)


def record_person_review(
    *,
    conversation_id: str | None,
    pending: Sequence[PendingColumn],
    chosen: Mapping[int, str],
    ready_at: datetime | float | None,
    accepted_silently: int = 0,
    answered_at: float | None = None,
) -> None:
    """Record the person settling the escalated columns as one `ask_person` tool span.

    The span runs from `ready_at` (when the session became ready for review) to `answered_at`
    (when the answer arrived, before any model work it triggers; now by default), so its
    duration is the person's think time; `pricor.person.wait_seconds` carries the same number.
    `accepted_silently` counts the columns the cascade settled that the person left as they were.
    """
    if not _active():
        return
    answered = _now() if answered_at is None else answered_at
    agreed = sum(
        1 for column in pending if column.best is not None and chosen.get(column.index) == column.best.role
    )
    attributes: dict[str, Any] = {
        "pricor.person.columns_reviewed": len(pending),
        "pricor.person.agreed_with_models": agreed,
        "pricor.person.overrode_models": len(pending) - agreed,
        "pricor.person.escalated_columns": sum(1 for column in pending if column.settled_role is None),
        # a stage settled the column with confidence and the person still changed it
        "pricor.person.corrected_settled": sum(
            1
            for column in pending
            if column.settled_role is not None and chosen.get(column.index) != column.settled_role
        ),
        "pricor.person.accepted_settled_silently": accepted_silently,
    }
    if ready_at is not None:
        started = ready_at.timestamp() if isinstance(ready_at, datetime) else float(ready_at)
        attributes["pricor.person.wait_seconds"] = round(max(0.0, answered - started), 3)
    arguments = [
        {
            "index": column.index,
            "header": column.header,
            "settled": column.settled_role,
            "proposals": [
                {"stage": p.stage, "role": p.role, "score": p.score} for p in column.proposals
            ],
        }
        for column in pending
    ]
    with conversation(conversation_id):
        with tool_call(
            PERSON_TOOL,
            PERSON_TOOL_DESCRIPTION,
            arguments,
            # with no known start the span is a point in time at the answer, not after it
            start=answered if ready_at is None else ready_at,
            end=answered,
            attributes=attributes,
        ) as call:
            call.set_result({str(index): role for index, role in chosen.items()})


def _now() -> float:
    return datetime.now().timestamp()


# -- the tracer port ------------------------------------------------------------------------------


class SentryToolTracer:
    """The `ToolTracer` port over Sentry: every traced tool call is an `execute_tool` span."""

    def trace_tool(self, name: str, description: str, arguments: Any):
        return tool_call(name, description, arguments)


# -- start-up -------------------------------------------------------------------------------------


def init_sentry(dsn: str, environment: str = "local", transport: Any = None) -> None:
    """Start Sentry once; later calls keep the running client.

    Model inputs and outputs are what Agent Tracing exists to show, so `data_collection.gen_ai`
    stays on. Everything else that could carry a visitor's data stays off: no user info,
    cookies or HTTP bodies (uploads are spreadsheets), no stack-frame variables.
    """
    if _active():
        return
    options: dict[str, Any] = {
        "dsn": dsn,
        "environment": environment,
        "traces_sample_rate": 1.0,
        "data_collection": {
            "user_info": False,
            "cookies": {"mode": "off"},
            "http_bodies": [],
            "stack_frame_variables": False,
            "gen_ai": {"inputs": True, "outputs": True},
        },
    }
    if transport is not None:
        options["transport"] = transport
    sentry_sdk.init(**options)
