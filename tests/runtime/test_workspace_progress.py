"""Offline workspace progress regressions. Only synthetic document metadata is used."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from runtime.studio_store import Conflict, StudioStore
from runtime.workspace_progress import workspace_progress


def layout_snapshot():
    rows = [{"key": key, "phase": "editing", "applicable": True, "done": True}
            for key in ("font", "margins", "captions")]
    rows.extend({"key": key, "phase": "handoff", "applicable": True, "done": True}
                for key in ("preview", "handoff"))
    return {"pipeline": rows, "artifacts": [{"id": "draft", "version": 2, "stale": False}],
            "deliveries": [{"artifact_id": "draft", "version": 2, "delivery_kind": "illustrated_report",
                            "status": "saved"}]}


@pytest.mark.parametrize("change", [
    {"status": "pending"}, {"status": "review_required"}, {"status": "failed"},
    {"delivery_kind": "document"}, {"version": 1}, {"version": None}, {"artifact_id": "other"},
])
def test_saved_document_alone_cannot_certify_delivery(change):
    snap = layout_snapshot()
    snap["deliveries"][0].update(change)
    row = workspace_progress(snap)[-1]
    assert row["recorded"] and not row["done"]
    assert row["blocked_reason"] == "no_current_report"


def test_current_version_and_current_receipt_are_required():
    snap = layout_snapshot()
    snap["artifacts"][0]["stale"] = True
    assert not workspace_progress(snap)[-1]["done"]
    snap["artifacts"][0]["stale"] = False
    snap["deliveries"].append(dict(snap["deliveries"][0], status="review_required"))
    assert not workspace_progress(snap)[-1]["done"]
    snap["deliveries"].clear()
    assert not workspace_progress(snap)[-1]["done"]


def test_parallel_work_is_retained_and_out_of_scope_steps_do_not_block():
    snap = layout_snapshot()
    snap["pipeline"][0]["done"] = False
    original = deepcopy(snap)
    rows = workspace_progress(snap)
    assert snap == original
    assert [r["done"] for r in rows] == [False, True, True, False, False]
    assert all(r["recorded"] and r["blocked_reason"] == "earlier_steps" for r in rows[-2:])
    snap["pipeline"][0]["applicable"] = False
    assert all(row["done"] for row in workspace_progress(snap)[1:])
    snap["pipeline"][-2]["done"] = False
    assert workspace_progress(snap)[-1]["blocked_reason"] == "open_group"


@pytest.mark.parametrize("table", ["questions", "proposals"])
def test_navigation_does_not_supersede_an_outstanding_choice(tmp_path, table):
    store = StudioStore(tmp_path / "review.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Review page margins.", "original", [])
    assert store.start(task["id"])
    if table == "questions":
        store.ask_question(thread, task["id"], "Choose a margin", "Page size", [{"label": "Wide"}])
    else:
        store.propose(thread, task["id"], "Wider margin", "layout", {})
    store.finish(thread, task["id"], "waiting")
    before = store.snapshot(thread, compact=True)
    assert before[table][0]["status"] == "pending"
    for text in ("continue", " go on! ", "下一步", "继续。", "NEXT"):
        with pytest.raises(Conflict):
            store.submit(thread, text, "navigation", [])
        assert store.snapshot(thread, compact=True) == before
    snap = layout_snapshot()
    snap[table] = before[table]
    assert all(not r["done"] for r in workspace_progress(snap)[-2:])
    store.submit(thread, "Continue with a different document.", "redirect", [])
    assert store.snapshot(thread)[table][0]["status"] == "superseded"


@pytest.mark.parametrize("model", ["claude-sonnet-5-5", "gpt-6.1-sol"])
def test_document_choices_across_restart_retry_and_continue(tmp_path, monkeypatch, model):
    """Real writes, retries, snapshot projection and export. Only layout inputs are simulated."""
    from api import studio
    from studio import pipeline

    store = StudioStore(tmp_path / "layout.sqlite")
    thread = store.create_thread()["id"]
    monkeypatch.setattr(studio, "get_store", lambda: store)
    fields = ["audience", "purpose", "outline", "sections", "spelling", "font",
              "headers", "footnotes", "captions", "margins"]
    original = pipeline.stage_status

    def layout_evidence(snapshot, events):
        # Replace the ten domain evidence sources with explicit document answers.
        # Keep both terminal evidence checks and the completion calculation real.
        stages = original(snapshot, events)
        answers = {q["payload"]["input_id"] for q in snapshot["questions"] if q["status"] == "answered"}
        for field, row in zip(fields, stages):
            row.update(done=field in answers, applicable=True)
        for row in stages[-2:]:
            row["applicable"] = True
        return stages

    monkeypatch.setattr(pipeline, "stage_status", layout_evidence)
    chosen = {}

    def verify(*extra):
        snap = studio.thread(thread)
        assert snap["pipeline"] == store.snapshot(thread)["pipeline"]
        assert len(snap["pipeline"]) == 12
        expected = [field in chosen for field in fields] + list(extra or (False, False))
        assert [step["done"] for step in snap["pipeline"]] == expected
        assert {q["payload"]["input_id"]: q["response"] for q in snap["questions"]
                if q["status"] == "answered"} == chosen
        assert len(snap["decisions"]) == len(chosen)
        assert all(task["model"] == model for task in snap["tasks"])
        return snap

    def begin(task):
        assert store.start(task["id"])
        return task["id"]

    def choose(task, field):
        q = store.ask_question(thread, task, f"Select {field}", "Review the layout",
                               [{"label": "Keep"}, {"label": "Revise"}], input_id=field, question_kind="decision")
        store.finish(thread, task, "waiting")
        verify()
        selected = "Keep" if fields.index(field) % 2 else "Revise"
        answer, created = store.submit(thread, selected, field, [], question_id=q["id"], model=model)
        assert created
        chosen[field] = selected
        assert store.submit(thread, selected, field, [], question_id=q["id"], model=model)[1] is False
        return begin(answer)

    verify()
    task = begin(store.submit(thread, "Review layout.", "start", [], model=model)[0])
    for i in (0, 1, 2, 3, 4, 6, 7):
        task = choose(task, fields[i])
        verify()
    store.finish(thread, task, "failed")
    failed = verify()
    retry, _ = store.retry(thread, task, "retry")
    assert store.start(retry["id"])
    store = StudioStore(store.path)
    store.recover()
    retry2, _ = store.retry(thread, retry["id"], "retry-after-interruption")
    store.finish(thread, begin(retry2))
    assert verify()["messages"] == failed["messages"]
    assert store.retry_ancestors(thread, retry2["id"]) == [retry["id"], task]
    task = begin(store.submit(thread, "continue", "navigate", [], model=model)[0])
    doc = store.save_artifact(thread, "Layout notes", "Unfinished draft.", author="agent", task_id=task)
    store.emit(thread, task, "document.delivery", {"key": "note", "status": "saved", "delivery_kind": "document",
                                                   "artifact_id": doc["id"], "version": 1})
    store.emit(thread, task, "research.milestone", {"kind": pipeline.STAGES[-2].key})
    store.finish(thread, task)
    snap = verify()
    assert all(r["recorded"] and not r["done"] for r in snap["pipeline"][-2:])
    assert len(snap["artifacts"]) == 1
    task = begin(store.submit(thread, "Review open layout choices.", "review", [], model=model)[0])
    for i in (5, 8, 9):
        task = choose(task, fields[i])
    verify(True, False)
    content = "\n".join(f"{field} = {chosen[field]}" for field in fields)
    report = store.save_artifact(thread, "Layout review", content, author="agent", task_id=task)
    verify(True, False)
    store.emit(thread, task, "document.delivery", {"key": "report", "status": "saved",
               "delivery_kind": "illustrated_report", "artifact_id": report["id"], "version": 1})
    store.finish(thread, task)
    store = StudioStore(store.path)
    final = verify(True, True)
    assert len(final["artifacts"]) == 2
    response = studio.export_document(thread, report["id"], SimpleNamespace(base_url="http://localhost/"), "md")
    assert response.status_code == 200 and content in response.body.decode()
    assert len(store.versions(thread, report["id"])) == 1


def test_explicit_card_answer_is_not_a_bare_navigation_command(tmp_path):
    store = StudioStore(tmp_path / "input.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Read the next section.", "intro", [])
    assert store.start(task["id"])
    q = store.ask_question(thread, task["id"], "Read further?", "Page break",
                           [{"label": "Continue"}, {"label": "Stop"}], question_kind="decision")
    store.finish(thread, task["id"], "waiting")
    reply, created = store.submit(thread, "Continue", "answer", [], question_id=q["id"])
    assert created
    assert store.submit(thread, "Continue", "answer", [], question_id=q["id"]) == (reply, False)
    snap = store.snapshot(thread)
    assert snap["questions"][0]["status"] == "answered"
    assert [decision["title"] for decision in snap["decisions"]] == ["Continue"]


def test_one_missing_step_at_a_time_and_clean_completion():
    snap = layout_snapshot()
    for index in range(len(snap["pipeline"])):
        sample = deepcopy(snap)
        sample["pipeline"][index]["done"] = False
        checked = workspace_progress(sample)
        assert not checked[index]["done"] and not checked[-1]["done"]
    for row in snap["pipeline"]:
        row["done"] = False
    for i in range(len(snap["pipeline"]) + 1):
        if i:
            snap["pipeline"][i - 1]["done"] = True
        assert [r["done"] for r in workspace_progress(snap)] == [j < i for j in range(5)]
