import json

from fastapi.testclient import TestClient

from backend import server
from runtime.project_paths import esm2_model_root
from amp.tools import tc_srf_attr_generator as generator


def test_workspace_assets_and_old_bookmark_redirect_are_served(built_interface):
    client = TestClient(server.app)
    assert client.get("/public/brand/pilot/original-user-logo.png").status_code == 200
    response = client.get("/legacy", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/"
    assert client.get("/src/main.js").status_code == 404
    assert client.get("/assets/vendor/vue.global.prod.js").status_code == 404
    assert client.get("/studio/App.vue").status_code == 404
    assert client.get("/.env").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"


def test_health_says_which_runtime_it_is_serving_without_leaking_the_path(tmp_path, monkeypatch):
    """Which revision is serving was answerable in one call; which DATABASE was not.

    AEGIS_RUNTIME_ROOT is set in the worktree's gitignored .env, which server.py loads into
    os.environ at startup -- so it is never inherited from the shell, `ps eww` shows nothing,
    and a throwaway script that does not load .env resolves a different root. In the dev
    worktree that other root is a 245 KB leftover with no threads beside the live one, so
    reading it makes the research look like it never happened.

    The NAME answers the question. The path would put a home directory in a response that is
    reachable without signing in, so it is deliberately not reported.
    """
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path / ".amp_runtime_somewhere"))
    body = TestClient(server.app).get("/api/health").json()
    assert body["runtime"] == ".amp_runtime_somewhere"
    assert str(tmp_path) not in json.dumps(body), "the path must not appear anywhere in the body"


def test_missing_frontend_build_explains_the_required_step(tmp_path, monkeypatch):
    monkeypatch.setattr(server, "PROJECT_ROOT", tmp_path)
    response = TestClient(server.app).get("/")
    assert response.status_code == 503
    assert "npm run build" in response.json()["detail"]


def test_previous_research_import_survives_workbench_retirement(tmp_path, monkeypatch):
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "local")
    from api import studio
    from runtime.event_store import EventStore
    from runtime.run_store import RunStore
    from runtime.studio_store import StudioStore
    from runtime.event_schema import AmpEvent

    runs = RunStore(tmp_path / "runs.json")
    runs.upsert_run("previous-run", user_goal="Compare the evidence before choosing a route.")
    events = EventStore(tmp_path / "events.jsonl")
    events.append(AmpEvent.create(type="knowledge_answer_completed", run_id="previous-run", title="Prior notes", payload={"answer": "The existing evidence has a coverage gap."}))
    originals = {name: (tmp_path / name).read_bytes() for name in ("runs.json", "events.jsonl")}
    store = StudioStore(tmp_path / "studio.sqlite")
    monkeypatch.setattr(studio, "runtime_root", lambda: tmp_path)
    monkeypatch.setattr(studio, "get_store", lambda: store)
    client = TestClient(server.app, client=("127.0.0.1", 50000))
    assert client.get("/api/studio/legacy").json()[0]["run_id"] == "previous-run"
    response = client.post("/api/studio/legacy/previous-run/import", headers={"X-AMPilot-Client": "studio"})
    assert response.status_code == 200
    snapshot = store.snapshot(response.json()["id"])
    assert not snapshot["decisions"]
    assert "coverage gap" in snapshot["artifacts"][0]["content"]
    for name, blob in originals.items():
        assert (tmp_path / name).read_bytes() == blob


def test_optional_model_path_accepts_an_explicit_external_directory(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_ESM2_MODEL_PATH", str(tmp_path / "weights"))
    assert esm2_model_root() == tmp_path / "weights"


def test_generator_discovery_survives_a_relocated_checkout(tmp_path, monkeypatch):
    checkout = tmp_path / "AMPilot"
    sibling_generator = tmp_path / "tc_srf_amp" / "prot_flow"
    sibling_generator.mkdir(parents=True)
    monkeypatch.setattr(generator, "repo_root", lambda: checkout)
    monkeypatch.delenv("AEGIS_TC_SRF_WORKDIR", raising=False)
    assert generator._default_workdir() == sibling_generator
    custom = tmp_path / "custom-generator"
    monkeypatch.setenv("AEGIS_TC_SRF_WORKDIR", str(custom))
    assert generator._default_workdir() == custom


def test_private_api_responses_disallow_cache_and_proxy_transforms(tmp_path, monkeypatch):
    from runtime import access
    from fastapi import FastAPI
    from fastapi.responses import HTMLResponse

    monkeypatch.setenv("AMPILOT_AUTH_MODE", "local")
    monkeypatch.setattr(access, "runtime_root", lambda: tmp_path)
    app = FastAPI()
    app.add_middleware(access.WorkspaceAccess)

    @app.get("/api/export")
    def export():
        return HTMLResponse("<p>Portable report</p>", headers={"Cache-Control": "public"})

    response = TestClient(app, client=("127.0.0.1", 50000)).get("/api/export")
    assert response.status_code == 200
    assert set(response.headers["cache-control"].split(", ")) == {"no-store", "no-transform"}


def test_the_reported_revision_is_the_one_the_process_loaded_not_the_one_on_disk(monkeypatch):
    """The endpoint exists to catch "committed but not restarted", and used to miss it.

    `_revision` was an @lru_cache(maxsize=1), which fills on the first CALL -- the first
    /api/health request. So a process that started at one revision, had the worktree merged
    forward underneath it, and only then served its first health request reported the NEW
    revision while running the OLD code: wrong in precisely the situation the report was
    added for. Measured on the live server, uptime unbroken across a merge from a77555d to
    a521efe, rather than reasoned about.

    Two things are asserted, and the second is the one that stops the regression:

      * the value is a revision, and the one `git rev-parse` gives for this worktree;
      * asking again runs NO subprocess at all. subprocess.run is replaced with something
        that raises, so an implementation that reads git per request -- or one that caches
        lazily and has not been called yet -- fails here instead of in six months on a
        server whose uptime nobody checked.
    """
    import subprocess as subprocess_module

    expected = subprocess_module.run(["git", "rev-parse", "--short", "HEAD"],
                                     cwd=server.PROJECT_ROOT, capture_output=True,
                                     text=True, timeout=5).stdout.strip()
    assert server.REVISION == expected
    assert server.REVISION and server.REVISION != "unknown"

    def refuse(*args, **kwargs):
        raise AssertionError("the revision was re-read; it must be resolved once, at import")

    monkeypatch.setattr(subprocess_module, "run", refuse)
    body = TestClient(server.app).get("/api/health").json()
    assert body["revision"] == expected


def test_registry_accepts_selection_policy_but_rejects_corrupt_policy(tmp_path, monkeypatch):
    from amp.tools import model_cards
    monkeypatch.setattr(model_cards, "MODEL_CARD_DIR", tmp_path)
    (tmp_path / "model.json").write_text(json.dumps({"model_name": "synthetic"}))
    policy = tmp_path / "organism_model_decisions.json"
    policy.write_text(json.dumps({"schema": "organism_model_decisions_v1", "decisions": []}))
    assert model_cards.model_card_diagnostics()["status"] == "loaded"
    policy.write_text('{broken')
    assert model_cards.model_card_diagnostics()["invalid_files"] == [policy.name]
    policy.write_text(json.dumps({"schema": "wrong", "decisions": []}))
    assert model_cards.model_card_diagnostics()["invalid_files"] == [policy.name]
