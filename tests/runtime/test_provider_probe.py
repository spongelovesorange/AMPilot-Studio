"""Local source checks use synthetic traffic only and never relay provider errors."""
import json

import httpx
import pytest

from runtime.provider_probe import ProbeError, catalog, check_model


BASE = "https://provider.invalid/v1/"
KEY = "fixture-only-credential"


def mock_provider(monkeypatch, reply):
    requests = []
    original_client = httpx.AsyncClient

    def handle(request):
        requests.append(request)
        assert request.headers["Authorization"] == "Bearer " + KEY
        assert KEY not in str(request.url) and KEY.encode() not in request.content
        if isinstance(reply, Exception):
            raise reply
        return reply

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["follow_redirects"] is False
        return original_client(transport=httpx.MockTransport(handle), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    return requests


def test_catalog_is_deduplicated_and_cannot_smuggle_keys_or_route_suffixes(monkeypatch):
    ids = ["org/chat-v1", "new-text-model", "org/chat-v1", "x@backup", "x,x", None, 17,
           "org/sk-private", "prefix-" + KEY, "whisper-1", "text-embedding-3", "gpt-image-1",
           "org/reranker-v3", "chat\nthird-party"]
    sent = mock_provider(monkeypatch, httpx.Response(200, json={"data": [None] + [{"id": i} for i in ids]}))
    assert catalog(BASE, KEY) == ["new-text-model", "org/chat-v1"]
    assert len(sent) == 1 and sent[0].method == "GET" and str(sent[0].url) == BASE + "models"


@pytest.mark.parametrize("status", [302, 401, 403, 404, 429, 502])
def test_one_attempt_no_credential_echo_or_cross_host_redirect(monkeypatch, status):
    sent = mock_provider(monkeypatch, httpx.Response(
        status, headers={"location": "https://other.invalid/" + KEY}, text=KEY))
    with pytest.raises(ProbeError) as error:
        catalog(BASE, KEY)
    assert len(sent) == 1 and KEY not in str(error.value)
    assert ("重定向" if status == 302 else str(status)) in str(error.value)


@pytest.mark.parametrize("reply", [
    httpx.ReadTimeout(KEY), httpx.ConnectError(KEY),
    httpx.Response(200, content=KEY.encode()), httpx.Response(200, json={"data": []}),
    httpx.Response(200, content=b" " * (1024 * 1024) + b'{"data":[{"id":"otherwise-valid"}]}'),
])
def test_unavailable_or_invalid_catalog_is_never_treated_as_success(monkeypatch, reply):
    sent = mock_provider(monkeypatch, reply)
    with pytest.raises(ProbeError) as error:
        catalog(BASE, KEY)
    assert len(sent) == 1 and KEY not in str(error.value)


def stream(finish="tool_calls", color="blue"):
    def event(delta, reason=None):
        return "data: " + json.dumps({"choices": [{"delta": delta, "finish_reason": reason}]}) + "\n\n"
    return (
        event({"tool_calls": [{"id": "call_1", "index": 0, "type": "function",
                               "function": {"name": "check_color", "arguments": '{"color":'}}]})
        + event({"tool_calls": [{"index": 0, "function": {"arguments": json.dumps(color) + "}"}}]})
        + event({}, finish) + "data: [DONE]\n\n"
    )


def test_tool_smoke_uses_one_fixed_prompt_and_reassembles_arguments(monkeypatch):
    sent = mock_provider(monkeypatch, httpx.Response(200, text=stream()))
    assert check_model(BASE, KEY, "org/chat") is None
    assert len(sent) == 1 and sent[0].method == "POST"
    assert str(sent[0].url) == BASE + "chat/completions"
    request = json.loads(sent[0].content)
    assert request["stream"] and request["tool_choice"] == "auto" and request["model"] == "org/chat"
    assert request["tools"][0]["function"]["name"] == "check_color"
    assert len(request["messages"]) == 1 and "blue" in request["messages"][0]["content"]


@pytest.mark.parametrize("response", [
    stream("length"), stream(None), stream(color="green"), stream().replace("check_color", "other"),
    'data: {"error":{"message":"' + KEY + '"}}\n\n',
    'data: {"choices":[{"delta":{"content":"blue"},"finish_reason":"stop"}]}\n\n',
    " " * (128 * 1024) + "\n" + stream(),
])
def test_only_a_complete_correct_streamed_tool_call_qualifies(monkeypatch, response):
    sent = mock_provider(monkeypatch, httpx.Response(200, text=response))
    with pytest.raises(ProbeError) as error:
        check_model(BASE, KEY, "org/chat")
    assert len(sent) == 1 and KEY not in str(error.value)


def test_invalid_input_does_not_send_a_request(monkeypatch):
    sent = mock_provider(monkeypatch, httpx.Response(200, text=stream()))
    with pytest.raises(ProbeError):
        check_model(BASE, KEY, "org/chat@other")
    with pytest.raises(ProbeError):
        catalog(BASE, KEY + "\nInjected: value")
    assert not sent
