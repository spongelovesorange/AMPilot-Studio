"""The desktop console never shares the public server or returns API keys."""
import json
import threading

import httpx
import pytest

from runtime import provider_probe
from runtime.provider_registry import attach_sources, bind_source, registry_path
from tools.model_sources import Console, InputError, Manager, initial_setup


A, B = "http://a.invalid/v1", "http://b.invalid/v1"
PRIMARY = "https://primary.invalid/v1"


@pytest.fixture
def console(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_LLM_BASE_URL", PRIMARY)
    monkeypatch.setenv("AEGIS_LLM_API_KEY", "existing-private")
    monkeypatch.setenv("AMPILOT_ALLOWED_MODELS", "original-chat")
    initial_setup(tmp_path, [A, B])
    return Manager(tmp_path)


def request(console, op, **kwargs):
    state = console.run({"op": "state"})
    return console.run(dict(op=op, revision=state["revision"], **kwargs))


def test_registry_only_console_hides_even_a_previously_saved_primary(console, monkeypatch):
    request(console, "save", groups={"source_a": "private-A"})
    assert "original" in console.load()["sources"]
    monkeypatch.setenv("AMPILOT_REGISTERED_SOURCES_ONLY", "1")
    updated = Manager(console.root)
    assert not updated.primary_key and not updated.primary_url
    assert set(updated.run({"op": "state"})["sources"]) == {"source_a", "source_b"}
    with pytest.raises(InputError):
        request(updated, "catalog", name="original")


def test_save_is_local_atomic_and_never_echoes_keys(console, monkeypatch):
    monkeypatch.setattr(provider_probe, "catalog", lambda *a: pytest.fail("unexpected network"))
    file = registry_path(console.root)
    before = file.read_bytes()
    for groups in ({"source_a": "private-A", "source_b": "private-A"},
                   {"source_a": "private-A", "source_b": "private-B\nprivate-C\nprivate-D"},
                   {"source_b": "existing-private"}, {"original": "replacement"}):
        with pytest.raises(InputError):
            request(console, "save", groups=groups)
        assert file.read_bytes() == before
    keys = ["private-A" + str(i) for i in range(7)]
    state = request(console, "save", groups={"source_a": "\r\n".join(keys), "source_b": "private-B1\nprivate-B2"})
    assert len(state["sources"]["source_a"]["slots"]) == 7
    assert len(state["sources"]["source_b"]["slots"]) == 2
    assert "private-" not in json.dumps(state)
    assert file.stat().st_mode & 0o777 == 0o600
    assert "existing-private" not in file.read_text()
    with pytest.raises(InputError):
        request(console, "catalog", name="source_a")
    with pytest.raises(InputError):
        console.run({"op": "remove", "name": "source_b", "slot": 0, "revision": 0})


def test_matching_access_rotation_survives_partial_failures_and_removal(console, monkeypatch):
    sent = []

    def catalog(url, key):
        sent.append((url, key))
        return ["paper-chat"] if key != "private-4" else ["second-chat"]

    def check(url, key, model):
        assert model == "paper-chat"
        assert key != "private-4"
        if key == "private-3":
            raise provider_probe.ProbeError("HTTP 403")

    monkeypatch.setattr(provider_probe, "catalog", catalog)
    monkeypatch.setattr(provider_probe, "check_model", check)
    request(console, "save", groups={"source_a": "\n".join("private-" + str(n) for n in range(1, 5)),
                                    "source_b": "private-b"})

    def current():
        config = {"base_url": PRIMARY, "api_key": "existing-private", "allowed_models": ["original-chat"]}
        attach_sources(config, console.root)
        return config

    for name in ("source_a", "source_b", "original"):
        request(console, "catalog", name=name, approve_http=True)
    assert (PRIMARY, "existing-private") in sent
    assert (B, "private-b") in sent
    assert all(url == A for url, key in sent if key in ("private-1", "private-2", "private-3", "private-4"))
    assert current()["allowed_models"] == ["original-chat"]
    for name in ("source_a", "source_b", "original"):
        request(console, "enable", name=name, model="paper-chat", approve_http=True)
    assert set(current()["allowed_models"]) == {"original-chat", "paper-chat", "paper-chat@source_a", "paper-chat@source_b"}
    chosen = []
    for _ in range(4):
        config = current()
        config["model"] = "paper-chat@source_a"
        bind_source(config)
        chosen.append(config["endpoints"]["source_a"]["api_key"])
    assert set(chosen) == {"private-1", "private-2"} and chosen[:2] == chosen[2:]
    request(console, "remove", name="source_b", slot=0)
    assert "paper-chat@source_b" not in current()["allowed_models"]
    request(console, "disable", name="source_a", model="paper-chat")
    assert current()["allowed_models"] == ["original-chat", "paper-chat"]
    registry_path(console.root).chmod(0o644)
    assert current()["allowed_models"] == ["original-chat"]


def test_loopback_console_requires_capability_host_and_origin(console):
    with Console(console) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = "http://" + server.host
            with httpx.Client(base_url=origin, trust_env=False) as client:
                page = client.get("/")
                assert page.status_code == 200
                assert server.token not in page.text
                assert page.headers["cache-control"] == "no-store"
                headers = {"Origin": origin, "X-Console": server.token}
                for change in ({"Origin": "https://example.com"}, {"Host": "example.com"}, {"X-Console": "invalid"}):
                    assert client.post("/manage", headers={**headers, **change}, json={"op": "state"}).status_code == 403
                assert client.post("/manage", headers=headers, json={"op": "state"}).status_code == 200
        finally:
            server.shutdown()
            thread.join()
