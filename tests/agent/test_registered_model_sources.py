"""An enabled source is a complete route, including for private document reviews."""
import asyncio
import json

import httpx
import pytest

from api import studio
from runtime.provider_registry import write_registry
from runtime.studio_store import StudioStore
from studio import agent
from test_runtime import Stream, event


PRIMARY = "https://primary.invalid/v1"
SOURCE = "http://192.0.2.1:3000/v1"
SPEC = "fixture-chat@source_a"


@pytest.fixture
def registered(monkeypatch, tmp_path):
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path))
    monkeypatch.setenv("AMPILOT_RESEARCH_MODEL", "existing")
    monkeypatch.setenv("AMPILOT_ALLOWED_MODELS", "existing,fixture-chat")
    monkeypatch.setenv("AEGIS_LLM_BASE_URL", PRIMARY)
    monkeypatch.setenv("AEGIS_LLM_API_KEY", "original-test-key")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("AMPILOT_AGENT_ENGINE", "compatible")
    monkeypatch.setattr(agent, "endpoints_from_environment", lambda *args: {})

    write_registry(tmp_path, {"version": 1, "sources": {
        "source_a": {"base_url": SOURCE, "approved_url": SOURCE, "enabled": ["fixture-chat"],
                     "slots": [{"key": "unverified-test-key", "verified": ["other-model"]},
                               {"key": "eligible-test-key", "verified": ["fixture-chat"]}]},
        "source_b": {"base_url": "https://second.invalid/v1", "enabled": ["fixture-chat"],
                     "slots": [{"key": "other-test-key", "verified": ["fixture-chat"]}]},
    }})
    monkeypatch.setattr("amp.literature.semantic_corpus.corpus_status", lambda: {})


def test_status_advertises_only_enabled_aliases_and_keeps_default(registered, monkeypatch):
    def should_not_bind(*args):
        pytest.fail("Reading status must not consume a key selection")
    monkeypatch.setattr(agent, "bind_source", should_not_bind)
    status = studio.status()
    assert status["model"] == "existing"
    assert status["provider_host"] == "primary.invalid"
    assert status["models"] == ["existing", "fixture-chat", SPEC, "fixture-chat@source_b"]
    assert status["unencrypted_sources"] == ["source_a"]
    assert status["connected"]
    public = json.dumps(status)
    assert "test-key" not in public and "192.0.2.1" not in public and "second.invalid" not in public
    monkeypatch.delenv("AEGIS_LLM_API_KEY")
    assert studio.status()["connected"], "A configured named source can work without the default key"


def test_registry_only_never_routes_to_old_primary(registered, tmp_path, monkeypatch):
    monkeypatch.setenv("AMPILOT_REGISTERED_SOURCES_ONLY", "1")
    monkeypatch.setenv("AMPILOT_RESEARCH_MODEL", "fixture-chat@source_b")
    monkeypatch.setenv("AMPILOT_AGENT_ENGINE", "codex")
    monkeypatch.setenv("AMPILOT_ALLOWED_MODELS", "existing," + SPEC)
    config = agent.model_config()
    assert config["allowed_models"] == [SPEC, "fixture-chat@source_b"]
    assert config["engine"] == "compatible"
    assert not config["api_key"] and not config["base_url"] and not config["endpoints"]
    assert agent.permitted_model() == "fixture-chat@source_b"
    assert not studio.status()["provider_host"]
    assert studio.status()["unencrypted_sources"] == ["source_a"]
    with pytest.raises(ValueError):
        agent.permitted_model("existing")
    agent.bind_source(config)
    assert config["endpoints"]["source_b"]["api_key"] == "other-test-key"
    monkeypatch.setenv("AMPILOT_RESEARCH_MODEL", "retired")
    assert agent.permitted_model() == SPEC
    write_registry(tmp_path, {"version": 1, "sources": {}})
    assert not studio.status()["connected"]
    assert studio.status()["models"] == []
    with pytest.raises(ValueError):
        agent.permitted_model()
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path / "missing"))
    assert not agent.model_config()["allowed_models"]


def test_a_removed_source_cannot_be_reused_by_a_queued_task(registered, tmp_path, monkeypatch):
    store = StudioStore(tmp_path / "qa.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "Hello", "queued", [], model=agent.permitted_model(SPEC))
    write_registry(tmp_path, {"version": 1, "sources": {}})
    status = studio.status()
    assert status["models"] == ["existing", "fixture-chat"]
    assert status["unencrypted_sources"] == []
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: pytest.fail("opened a provider connection"))
    agent.StudioRunner(store).run(tid, task["id"], "compatible")
    assert store.snapshot(tid)["tasks"][-1]["status"] == "failed"
    assert not any(e["kind"] == "engine.request" for e in store.events(tid, 0, 500))


@pytest.mark.parametrize("spec, endpoint", [
    ("fixture-chat@missing", None),
    ("fixture-chat@missing", {"base_url": SOURCE}),
    ("fixture-chat@missing", {"api_key": "orphan-test-key"}),
    ("fixture-chat@", None),
    ("@missing", None),
])
def test_an_incomplete_named_route_does_not_send_or_charge_the_primary(spec, endpoint):
    config = {"allowed_models": [spec], "model": spec, "base_url": PRIMARY,
              "api_key": "original-test-key", "limited": True,
              "endpoints": {"missing": endpoint} if endpoint else {}}
    with pytest.raises(ValueError):
        agent.permitted_model(spec, config)

    class NeverSend:
        def stream(self, *args, **kwargs):
            pytest.fail("An unbound route must fail before making a request")

    with pytest.raises(RuntimeError, match="source is not configured"):
        asyncio.run(agent.CompatibleEngine()._completion(
            NeverSend(), {"model": spec}, None, None, lambda: True, config))
    assert "model_requests" not in config


@pytest.mark.parametrize("named", [True, False])
def test_task_review_and_attribution_stay_on_the_selected_source(registered, tmp_path, monkeypatch, named):
    spec = SPEC if named else "fixture-chat"
    expected_base = SOURCE if named else PRIMARY
    expected_key = "eligible-test-key" if named else "original-test-key"
    if named:
        monkeypatch.delenv("AEGIS_LLM_API_KEY")
    # A local browser can remember the Codex preference. That bridge uses the
    # original Responses endpoint and must never see a named Chat Completions route.
    monkeypatch.setattr("studio.codex.CodexEngine.run", lambda *args: pytest.fail("wrong runtime"))
    store = StudioStore(tmp_path / "qa.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "Save a brief project note.", "test-note", [], model=spec)
    content = "Exploratory calculations are not experiments. " * 18
    call = {"tool_calls": [{"index": 0, "id": "save", "function": {
        "name": "create_document", "arguments": json.dumps({"title": "Note", "content": content})}}]}
    frames = [call, {"content": '{"findings":[]}'}, {"content": "The reviewed note is saved."}]
    requests = []
    real_client = httpx.AsyncClient

    def relay(request):
        requests.append((str(request.url), request.headers["authorization"], json.loads(request.content)))
        return httpx.Response(200, stream=Stream([(0, event(frames[len(requests) - 1]))]))

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: real_client(
        transport=httpx.MockTransport(relay), **kwargs))
    agent.StudioRunner(store).run(tid, task["id"], "codex" if named else "compatible")
    row = store.snapshot(tid)["tasks"][-1]
    assert row["status"] == "completed"
    assert row["model"] == row["answered_by"] == spec
    assert len(requests) == 3
    assert requests[1][2]["response_format"] == {"type": "json_object"}
    for url, auth, body in requests:
        assert url == expected_base + "/chat/completions"
        assert auth == "Bearer " + expected_key
        assert body["model"] == "fixture-chat"
    events = store.events(tid, 0, 500)
    assert any(e["kind"] == "quality.review" and e["data"]["status"] == "pass" for e in events)
    assert "test-key" not in json.dumps(events)
