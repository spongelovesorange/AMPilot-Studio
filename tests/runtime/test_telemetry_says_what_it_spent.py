"""Model and tool calls emit OpenTelemetry spans in the gen_ai semantic conventions.

The numbers were already here. Every model call emits an engine.usage event with prompt,
completion, reasoning and cached tokens, the returned model, elapsed seconds and the finish
reason; every tool call emits tool.started and tool.completed. They were legible only to
AMPilot's own event reader, so nothing could put a latency histogram beside a token
histogram, or show one turn as a trace of its tool calls, without writing that reader first.

The convention is OpenTelemetry's gen_ai.* namespace, whose chat attributes and two client
metrics are settled; its agent and tool attributes are still Development and move, so the
tool spans here carry AMPilot's own names rather than claiming a convention they do not
follow.

Most of this file is about the three things it must not do: require the dependency, export
anything by default, or carry the researcher's unpublished sequences off the machine.
"""
import pytest

from runtime import telemetry


@pytest.fixture
def recorded(monkeypatch):
    """A real SDK with an in-memory exporter, torn down after each test."""
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(exporter))
    monkeypatch.setattr(telemetry, "_READY", None)
    monkeypatch.setattr(telemetry, "_TRACER", None)
    monkeypatch.setattr(trace, "get_tracer", lambda *a, **k: provider.get_tracer("test"))
    return exporter


USAGE = {"prompt_tokens": 31130, "completion_tokens": 164,
         "cached_tokens": 29824, "reasoning_tokens": 0}


def a_call(exporter, **over):
    with telemetry.model_call(over.pop("provider", "openai"), over.pop("model", "gpt-5.4-mini")) as call:
        call.reported(over.pop("usage", USAGE), returned_model="gpt-5.4-mini-2026-03-17",
                      finish_reason="stop", **over)
    return next(span for span in exporter.get_finished_spans() if span.name.startswith("chat"))


def test_a_model_call_carries_the_conventional_attributes(recorded):
    span = a_call(recorded)
    assert span.attributes["gen_ai.provider.name"] == "openai"
    assert span.attributes["gen_ai.operation.name"] == "chat"
    assert span.attributes["gen_ai.request.model"] == "gpt-5.4-mini"
    assert span.attributes["gen_ai.response.model"] == "gpt-5.4-mini-2026-03-17"
    assert span.attributes["gen_ai.usage.input_tokens"] == 31130
    assert span.attributes["gen_ai.usage.output_tokens"] == 164
    assert span.attributes["gen_ai.response.finish_reasons"] == ("stop",)


def test_the_span_is_named_the_way_the_convention_names_it(recorded):
    """operation then model, so a trace view groups by what was asked of what."""
    assert a_call(recorded).name == "chat gpt-5.4-mini"


def test_what_the_convention_has_no_name_for_keeps_ours(recorded):
    """A cached prompt costs differently from one that is not, and a reasoning token is not
    a completion token. Both are worth having and neither is a gen_ai attribute, so they go
    under ampilot.* rather than inventing a gen_ai key that means something else elsewhere."""
    span = a_call(recorded)
    assert span.attributes["ampilot.usage.cached_tokens"] == 29824
    assert not any(key.startswith("gen_ai.") and "cached" in key for key in span.attributes)


def test_a_tool_call_does_not_claim_a_convention_it_does_not_follow(recorded):
    with telemetry.tool_call("prepare_candidates", thread_id="thread_1", task_id="task_1"):
        pass
    span = next(s for s in recorded.get_finished_spans() if s.name.startswith("tool"))
    assert span.attributes["ampilot.tool.name"] == "prepare_candidates"
    assert span.attributes["ampilot.thread.id"] == "thread_1"
    assert not any(key.startswith("gen_ai.tool") for key in span.attributes)


def test_a_failed_call_is_recorded_as_failed(recorded):
    from opentelemetry.trace import StatusCode
    with pytest.raises(RuntimeError):
        with telemetry.tool_call("prepare_candidates"):
            raise RuntimeError("the generator returned nothing")
    span = next(s for s in recorded.get_finished_spans() if s.name.startswith("tool"))
    assert span.status.status_code is StatusCode.ERROR
    assert span.attributes["error.type"] == "RuntimeError"


def test_tool_calls_hang_from_the_turn(recorded):
    """One turn should read as one trace, not as a pile of unrelated spans."""
    with telemetry.turn("thread_1", "task_1"):
        with telemetry.tool_call("prepare_candidates"):
            pass
    spans = {span.name: span for span in recorded.get_finished_spans()}
    assert spans["tool prepare_candidates"].parent.span_id == spans["research turn"].context.span_id


# --- The three things it must not do -------------------------------------------------

def test_the_researchers_sequences_do_not_leave_the_machine_by_default(recorded, monkeypatch):
    """Prompts here are unpublished peptide designs and the reasoning behind them. The
    convention makes message content opt-in; this defaults it off and reads that variable."""
    monkeypatch.delenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", raising=False)
    assert telemetry.capture_message_content() is False
    with telemetry.model_call("openai", "gpt-5.4-mini",
                              messages=[{"role": "user", "content": "GIGKFLHSAKKFGKAFVGEIMNS"}]) as call:
        call.reported(USAGE, content="AMP-cc8c85-004 GKLAVGLKKLLKMIGL")
    span = next(s for s in recorded.get_finished_spans() if s.name.startswith("chat"))
    body = " ".join(str(value) for value in span.attributes.values())
    assert "GIGKFLHSAKKFGKAFVGEIMNS" not in body and "GKLAVGLKKLLKMIGL" not in body


@pytest.mark.parametrize("asked", ["1", "true", "TRUE", "yes", "on"])
def test_content_travels_only_when_it_is_asked_for(recorded, monkeypatch, asked):
    monkeypatch.setenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", asked)
    assert telemetry.capture_message_content() is True
    with telemetry.model_call("openai", "gpt-5.4-mini", messages=[{"role": "user", "content": "x"}]) as call:
        call.reported(USAGE, content="an answer")
    span = next(s for s in recorded.get_finished_spans() if s.name.startswith("chat"))
    assert "an answer" in span.attributes["gen_ai.output.messages"]


def test_it_is_a_no_op_without_the_library(monkeypatch):
    """AMPilot deploys as a checkout and a venv. A missing optional dependency must not be
    a server that does not start."""
    monkeypatch.setattr(telemetry, "_READY", False)
    monkeypatch.setattr(telemetry, "_TRACER", None)
    with telemetry.turn("t", "k"):
        with telemetry.model_call("openai", "m") as call:
            call.reported(USAGE, returned_model="m", finish_reason="stop")
        with telemetry.tool_call("prepare_candidates"):
            pass


def test_a_failure_inside_telemetry_never_reaches_the_turn(monkeypatch):
    """Instrumentation that can fail a research turn is worse than no instrumentation."""
    def broken(*args, **kwargs):
        raise RuntimeError("no exporter")
    monkeypatch.setattr(telemetry, "_READY", None)
    monkeypatch.setattr(telemetry, "_TRACER", None)
    from opentelemetry import trace
    monkeypatch.setattr(trace, "get_tracer", broken)
    with telemetry.model_call("openai", "m") as call:
        call.reported(USAGE)
    assert call.input_tokens == 31130, 'the caller still gets its own numbers back'
