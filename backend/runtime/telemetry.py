"""OpenTelemetry spans and metrics for the model calls and tool calls, in the GenAI
semantic conventions, so this research is legible to something other than this codebase.

The data was already here -- every model call emits an engine.usage event carrying prompt,
completion, reasoning and cached tokens, the returned model, elapsed seconds and the finish
reason, and every tool call emits tool.started and tool.completed. It was legible only to
AMPilot's own event reader. Nothing could put a latency histogram next to a token histogram,
or show one turn as a trace of its tool calls, without someone writing the reader first.

The convention is OpenTelemetry's gen_ai.* namespace. As of 2026 its chat attributes and the
two client metrics are settled enough to build on -- gen_ai.provider.name,
gen_ai.operation.name, gen_ai.request.model, gen_ai.response.model,
gen_ai.usage.input_tokens, gen_ai.usage.output_tokens, gen_ai.response.finish_reasons, and
the histograms gen_ai.client.token.usage and gen_ai.client.operation.duration -- while the
agent and tool-orchestration attributes are still marked Development and move, so the tool
spans here carry a plain name and their own attributes rather than pretending to a
convention that has not settled.

Three things this must not do, in order:

It must not require the dependency. AMPilot deploys as a checkout and a venv on one Mac
mini; if opentelemetry is not installed, every function here is a no-op and the server runs
exactly as before. That is why this is a module of context managers rather than a
decorator applied at import.

It must not send anything by default. Without OTEL_EXPORTER_OTLP_ENDPOINT there is no
exporter, so spans are created and dropped. A research server should not acquire an
outbound connection because a library was installed.

It must not carry the researcher's work off the machine. Prompts and completions here are
unpublished peptide designs and their reasoning. The convention already anticipates this:
message content is opt-in behind OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT, and
this reads that variable and defaults it to off. Token counts and durations are numbers
about the call; the messages are the science.
"""
from __future__ import annotations

import os
import time
from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Optional

_TRACER = None
_TOKENS = None
_DURATION = None
_READY: Optional[bool] = None


def capture_message_content() -> bool:
    """Whether prompt and completion text may go into a span. Off unless asked for."""
    return os.getenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", "").strip().lower() \
        in {"1", "true", "yes", "on"}


def _start() -> bool:
    """Wire up once, and never fail the server for it."""
    global _TRACER, _TOKENS, _DURATION, _READY
    if _READY is not None:
        return _READY
    try:
        from opentelemetry import metrics, trace
        _TRACER = trace.get_tracer("ampilot.agent")
        meter = metrics.get_meter("ampilot.agent")
        # The two client metrics the convention names, with its own units.
        _TOKENS = meter.create_histogram(
            "gen_ai.client.token.usage", unit="{token}",
            description="Tokens used per model call, by token type.")
        _DURATION = meter.create_histogram(
            "gen_ai.client.operation.duration", unit="s",
            description="Duration of a model call.")
        _READY = True
    except Exception:
        _READY = False
    return _READY


@contextmanager
def model_call(provider: str, model: str, *, operation: str = "chat",
               messages: Any = None) -> Iterator["_Call"]:
    """One span per model call, closed with what the call reported.

    The span is opened before the request and finished with the response, so its duration
    is the call, not the bookkeeping around it.
    """
    call = _Call()
    if not _start():
        yield call
        return
    from opentelemetry.trace import SpanKind, Status, StatusCode
    started = time.monotonic()
    # The convention's span name: the operation, then the model it was asked of.
    with _TRACER.start_as_current_span(f"{operation} {model}", kind=SpanKind.CLIENT) as span:
        span.set_attribute("gen_ai.provider.name", provider)
        span.set_attribute("gen_ai.operation.name", operation)
        span.set_attribute("gen_ai.request.model", model)
        if messages is not None and capture_message_content():
            span.set_attribute("gen_ai.input.messages", str(messages)[:8000])
        call._span = span
        try:
            yield call
        except BaseException as error:
            span.set_status(Status(StatusCode.ERROR, str(error)[:200]))
            span.set_attribute("error.type", type(error).__name__)
            raise
        finally:
            seconds = time.monotonic() - started
            span.set_attribute("gen_ai.client.operation.duration", round(seconds, 4))
            shared = {"gen_ai.provider.name": provider, "gen_ai.operation.name": operation,
                      "gen_ai.request.model": model}
            if _DURATION is not None:
                _DURATION.record(seconds, shared)
            if _TOKENS is not None:
                for kind, value in (("input", call.input_tokens), ("output", call.output_tokens)):
                    if value:
                        _TOKENS.record(value, {**shared, "gen_ai.token.type": kind})


class _Call:
    """What the caller fills in once the response is known."""

    def __init__(self) -> None:
        self._span = None
        self.input_tokens = 0
        self.output_tokens = 0

    def reported(self, usage: Mapping[str, Any], *, returned_model: str = "",
                 finish_reason: str = "", content: Any = None) -> None:
        self.input_tokens = int(usage.get("prompt_tokens") or 0)
        self.output_tokens = int(usage.get("completion_tokens") or 0)
        if self._span is None:
            return
        if self.input_tokens:
            self._span.set_attribute("gen_ai.usage.input_tokens", self.input_tokens)
        if self.output_tokens:
            self._span.set_attribute("gen_ai.usage.output_tokens", self.output_tokens)
        # Not in the convention, and worth having anyway: a cached prompt costs differently
        # from one that is not, and a reasoning token is not a completion token.
        for key, attribute in (("cached_tokens", "ampilot.usage.cached_tokens"),
                               ("reasoning_tokens", "ampilot.usage.reasoning_tokens")):
            if usage.get(key):
                self._span.set_attribute(attribute, int(usage[key]))
        if returned_model:
            self._span.set_attribute("gen_ai.response.model", returned_model)
        if finish_reason:
            self._span.set_attribute("gen_ai.response.finish_reasons", [finish_reason])
        if content is not None and capture_message_content():
            self._span.set_attribute("gen_ai.output.messages", str(content)[:8000])


@contextmanager
def tool_call(name: str, *, thread_id: str = "", task_id: str = "") -> Iterator[None]:
    """One span per tool call, as a child of the turn it belongs to.

    Deliberately not gen_ai.tool.* : those attributes are still Development and have moved
    more than once, and a span claiming a convention it does not follow is worse than one
    that does not claim it. The names here are AMPilot's own and say so.
    """
    if not _start():
        yield
        return
    from opentelemetry.trace import SpanKind, Status, StatusCode
    with _TRACER.start_as_current_span(f"tool {name}", kind=SpanKind.INTERNAL) as span:
        span.set_attribute("ampilot.tool.name", name)
        if thread_id:
            span.set_attribute("ampilot.thread.id", thread_id)
        if task_id:
            span.set_attribute("ampilot.task.id", task_id)
        try:
            yield
        except BaseException as error:
            span.set_status(Status(StatusCode.ERROR, str(error)[:200]))
            span.set_attribute("error.type", type(error).__name__)
            raise


@contextmanager
def turn(thread_id: str, task_id: str) -> Iterator[None]:
    """The span every model call and tool call of one turn hangs from."""
    if not _start():
        yield
        return
    with _TRACER.start_as_current_span("research turn") as span:
        span.set_attribute("ampilot.thread.id", thread_id)
        span.set_attribute("ampilot.task.id", task_id)
        yield
