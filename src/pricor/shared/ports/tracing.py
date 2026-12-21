"""Port for recording a non-model step (a tool call) in a trace.

Application code that wants a step to show up in the trace of an agent run, such as the
assistant's fact lookup, asks this port instead of importing a tracing library. The default
records nothing.
"""

from contextlib import AbstractContextManager, contextmanager
from collections.abc import Iterator
from typing import Any, Protocol


class ToolRecorder(Protocol):
    def set_result(self, result: Any) -> None:
        """Record what the tool returned."""
        ...


class ToolTracer(Protocol):
    def trace_tool(
        self, name: str, description: str, arguments: Any
    ) -> AbstractContextManager[ToolRecorder]:
        """Open a traced tool call; the block's duration and failure are recorded with it."""
        ...


class _NoRecorder:
    def set_result(self, result: Any) -> None:
        return None


class NoToolTracing:
    """The default tracer: runs the block and records nothing."""

    @contextmanager
    def trace_tool(self, name: str, description: str, arguments: Any) -> Iterator[ToolRecorder]:
        yield _NoRecorder()


NO_TOOL_TRACING = NoToolTracing()
