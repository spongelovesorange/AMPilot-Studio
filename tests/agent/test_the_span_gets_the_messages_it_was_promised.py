"""The telemetry span is handed the messages that actually went to the model.

`telemetry.model_call` is covered thoroughly in tests/runtime/test_telemetry_says_what_it_spent.py,
including the rule that prompt text travels only when OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT
asks for it. Every one of those tests calls telemetry directly. None of them goes through the engine,
and the engine's only call site passed `request_chat` -- a name bound in _run, a different function.

A conditional expression evaluates its condition first, so with the capture off, which is the default
and what the deployment runs, the name was never looked up and nothing happened. Turning on the
documented capture flag made every model call raise NameError before the request left the machine.

No linter runs over this repository, so an undefined name is caught nowhere else. This drives
_completion over a mock transport with the capture both on and off, and checks that the span is given
the same list the request body carried.
"""
import asyncio

import httpx

from runtime import telemetry
from studio.agent import CompatibleEngine

STREAM = (b'data: {"choices":[{"delta":{"content":"ok"}}]}\n\n'
          b'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}\n\n'
          b'data: [DONE]\n\n')

MESSAGES = [{"role": "user", "content": "one question"}]


class _Call:
    def __init__(self):
        self.reports = []

    def reported(self, receipt, **rest):
        self.reports.append((receipt, rest))


class _Span:
    """Stands in for the real span, and records what model_call was handed."""

    def __init__(self, opened, kwargs):
        opened.append(kwargs)
        self.call = _Call()

    def __enter__(self):
        return self.call

    def __exit__(self, *exc):
        return False


def _drive(monkeypatch, capture):
    monkeypatch.setenv("OTEL_INSTRUMENTATION_GENAI_CAPTURE_MESSAGE_CONTENT", capture)
    opened = []
    monkeypatch.setattr(telemetry, "model_call", lambda provider, model, **kw: _Span(opened, kw))
    engine = CompatibleEngine()
    body = {"model": "test-model", "messages": MESSAGES, "stream": True}
    config = {"model": "test-model", "base_url": "https://provider.invalid/v1", "api_key": "k"}

    async def run():
        transport = httpx.MockTransport(lambda request: httpx.Response(200, content=STREAM))
        async with httpx.AsyncClient(transport=transport) as client:
            return await engine._completion(client, body, lambda *a, **k: None,
                                            lambda *a, **k: None, lambda: True, config)

    content, calls = asyncio.run(run())
    return opened, content, calls


def test_the_span_is_given_the_messages_the_request_carried(monkeypatch):
    opened, content, _ = _drive(monkeypatch, "1")
    assert telemetry.capture_message_content() is True
    assert content == "ok"
    assert opened, "model_call was never opened"
    assert opened[0]["messages"] is MESSAGES


def test_nothing_is_handed_over_while_the_capture_is_off(monkeypatch):
    opened, content, _ = _drive(monkeypatch, "")
    assert telemetry.capture_message_content() is False
    assert content == "ok"
    assert opened and opened[0]["messages"] is None
