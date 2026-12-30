"""Synthetic text-only requests spanning task failures and service restarts."""
from unittest.mock import Mock

import pytest

from runtime.studio_store import Conflict, StudioStore
from studio import turn_steps
from studio.report_recovery import report_recovery


MODELS = ("claude-sonnet-5-5", "gpt-6.1-sol")


def start_memo(tmp_path, model=MODELS[0], effort="default"):
    store = StudioStore(tmp_path / "memo.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Write a travel memo.", "memo-original", [],
                           model=model, reasoning_effort=effort)
    assert store.start(task["id"])
    return store, thread, task["id"]


@pytest.mark.parametrize("model", MODELS)
def test_restart_during_retry_keeps_original_step_draft_and_message(tmp_path, model):
    store, thread, original = start_memo(tmp_path, model)
    scope = {"key": "review", "outputs": [], "project_outputs": [], "baseline": {"artifacts": {}}}
    store.emit(thread, original, "turn.step_scope", scope)
    for n in range(115):
        store.emit(thread, original, "research.progress", {"index": n})
    draft = {"title": "Travel memo", "sections": [{"heading": "Status", "content": "Tickets pending."}]}
    store.emit(thread, original, "report.draft", {"name": "assemble_research_report", "arguments": draft})
    store.emit(thread, original, "quality.review", {"status": "unavailable"})
    store = StudioStore(store.path)
    store.recover()
    queued, _ = store.retry(thread, original, "retry-before-restart")
    # The next shutdown occurs before the worker takes this task from the queue.
    store = StudioStore(store.path)
    store.recover()
    resumed, created = store.retry(thread, queued["id"], "retry-after-restart")
    assert created and resumed["model"] == model and resumed["reasoning_effort"] == "default"
    assert store.retry_ancestors(thread, resumed["id"]) == [queued["id"], original]
    assert store.start(resumed["id"])
    snap = store.snapshot(thread)
    assert [(m["text"], m["task_id"]) for m in snap["messages"]] == [("Write a travel memo.", original)]
    assert turn_steps.initialize(store, thread, resumed["id"], snap) == {**scope, "task_id": resumed["id"]}
    recovery = report_recovery(store, thread, resumed["id"], snap)
    assert recovery["task_id"] == original and recovery["explicit_retry"]
    assert recovery["arguments"] == draft and recovery["last_review"]["status"] == "unavailable"
    assert store.retry(thread, queued["id"], "retry-after-restart")[1] is False
    with pytest.raises(Conflict):
        store.retry(thread, original, "retry-stale-task")


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("receipt", ["pending", "saved", "review_required"])
def test_retry_reuses_committed_document_even_if_final_receipt_was_lost(tmp_path, model, receipt):
    store, thread, original = start_memo(tmp_path, model)
    result = {"key": "new:Memo", "title": "Memo", "status": "pending"}
    store.emit(thread, original, "document.delivery", result)
    doc = store.save_artifact(thread, "Memo", "Tickets pending.", author="agent", task_id=original)
    if receipt != "pending":
        store.emit(thread, original, "document.delivery",
                   {**result, "status": receipt, "artifact_id": doc["id"], "version": 1})
    store = StudioStore(store.path)
    store.recover()
    retry, _ = store.retry(thread, original, "retry-document")
    assert store.start(retry["id"])
    replay = store.save_artifact(thread, "Memo", "Tickets pending.", author="agent", task_id=retry["id"])
    assert replay["id"] == doc["id"] and replay["version"] == 1 and replay["replayed"]
    assert replay["review"]["status"] == "unreviewed"
    assert bool(replay.get("requires_review")) == (receipt == "review_required")
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM artifacts").fetchone()[0] == 1
        assert db.execute("SELECT COUNT(*) FROM artifact_versions").fetchone()[0] == 1
    assert len(store.events(thread, kind="artifact.updated")) == 1
    assert store.events(thread, kind="artifact.reused")[0]["data"]["original_task_id"] == original


def test_idempotence_is_scoped_to_one_request_and_never_skips_version_checks(tmp_path):
    store, thread, original = start_memo(tmp_path)
    doc = store.save_artifact(thread, "Memo", "First.", author="agent", task_id=original)
    edited = store.save_artifact(thread, "Memo", "Second.", artifact_id=doc["id"], version=1,
                                 author="agent", task_id=original)
    store.finish(thread, original, "failed")
    retry, _ = store.retry(thread, original, "retry-updated-memo")
    assert store.start(retry["id"])
    kwargs = {"artifact_id": doc["id"], "author": "agent", "task_id": retry["id"]}
    with pytest.raises(Conflict, match="newer version"):
        store.save_artifact(thread, "Memo", "Second.", version=1, **kwargs)
    replay = store.save_artifact(thread, "Memo", "Second.", version=2, **kwargs)
    assert replay["replayed"] and replay["version"] == edited["version"] == 2
    store.save_artifact(thread, "Memo", "User edit.", artifact_id=doc["id"], version=2)
    with pytest.raises(Conflict, match="newer version"):
        store.save_artifact(thread, "Memo", "Second.", version=2, **kwargs)
    assert store.snapshot(thread)["artifacts"][0]["content"] == "User edit."
    new = store.save_artifact(thread, "Memo", "Another document.", author="agent", task_id=retry["id"])
    store.finish(thread, retry["id"])
    fresh, _ = store.submit(thread, "Save a separate copy.", "new-direction", [])
    assert store.start(fresh["id"])
    assert not store.retry_ancestors(thread, fresh["id"])
    copy = store.save_artifact(thread, "Memo", "Another document.", author="agent", task_id=fresh["id"])
    assert copy["id"] != new["id"]


def test_reusing_a_document_preserves_changed_context_and_review_history(tmp_path):
    store, thread, original = start_memo(tmp_path)
    doc = store.save_artifact(thread, "Memo", "Booked.", author="agent", task_id=original)
    store.finish(thread, original, "failed")
    store.record_document_review(thread, doc["id"], 1, doc["review"]["context_token"],
                                 "Reviewed the earlier schedule.", "first-review")
    store.save_project("Travel", "local", "The dates changed.", version=1)
    retry, _ = store.retry(thread, original, "retry-after-change")
    assert store.start(retry["id"])
    replay = store.save_artifact(thread, "Memo", "Booked.", author="agent", task_id=retry["id"])
    assert replay["id"] == doc["id"] and replay["version"] == 1
    assert replay["stale"] and replay["requires_review"]
    assert replay["review"]["status"] == "context_changed"
    assert replay["review"]["last_review"]["note"] == "Reviewed the earlier schedule."


def test_retry_chain_is_thread_local_and_cycle_safe(tmp_path):
    store, thread, original = start_memo(tmp_path)
    store.finish(thread, original, "failed")
    other = store.create_thread()["id"]
    unrelated, _ = store.submit(other, "Other memo.", "other-memo", [])
    store.emit(other, unrelated["id"], "task.queued", {"resumes_task_id": original})
    assert store.retry_ancestors(other, unrelated["id"]) == []
    with pytest.raises(KeyError):
        store.retry_ancestors(thread, unrelated["id"])
    retry, _ = store.retry(thread, original, "retry-cycle")
    store.finish(thread, retry["id"], "failed")
    with store.connect(True) as db:
        store.event(db, thread, "task.queued", {"resumes_task_id": retry["id"]}, original)
    assert store.retry_ancestors(thread, retry["id"]) == [original]


@pytest.mark.parametrize("model", MODELS)
def test_retry_of_answered_question_preserves_original_choice_and_file(tmp_path, model):
    store, thread, original = start_memo(tmp_path, model)
    question = store.ask_question(thread, original, "Travel day?", "We need a date.",
                                  [{"label": "Monday"}, {"label": "Tuesday"}])
    store.finish(thread, original, "waiting")
    store.add_attachment(thread, "itinerary.txt", "unused", {"text": "Arrive at noon."}, "itinerary")
    choice, _ = store.submit(thread, "Monday", "memo-day", ["itinerary"], question_id=question["id"],
                             model=model, reasoning_effort="default")
    assert store.start(choice["id"])
    store.finish(thread, choice["id"], "failed")
    retry, _ = store.retry(thread, choice["id"], "retry-day")
    snap = store.snapshot(thread)
    assert retry["model"] == model and store.retry_ancestors(thread, retry["id"]) == [choice["id"]]
    assert len(snap["messages"]) == 2 and len(snap["attachments"]) == 1
    answer = snap["messages"][-1]
    assert answer["text"] == "Monday" and answer["attachment_ids"] == ["itinerary"]
    assert len(snap["questions"]) == 1 and snap["questions"][0]["status"] == "answered"
    assert snap["questions"][0]["payload"]["source_message_id"] == answer["id"]


def test_retry_api_keeps_omitted_settings_and_validates_explicit_changes(tmp_path, monkeypatch):
    from api import studio

    store, thread, original = start_memo(tmp_path, model="gpt-5.4-mini", effort="xhigh")
    store.finish(thread, original, "failed")
    runner = Mock()
    monkeypatch.setattr(studio, "get_store", lambda: store)
    monkeypatch.setattr(studio, "get_runner", lambda: runner)
    monkeypatch.setattr(studio, "permitted_engine", lambda engine: engine)
    monkeypatch.setattr(studio, "permitted_model", lambda model: model or MODELS[1])
    monkeypatch.setattr(studio, "model_config", lambda: {"model": MODELS[1], "reasoning_effort": "low"})
    request = studio.RetryInput(client_id="resume-original")
    retry = studio.retry_task(thread, original, request)["task"]
    assert retry["model"] == "gpt-5.4-mini" and retry["reasoning_effort"] == "xhigh"
    assert not studio.retry_task(thread, original, request)["created"]
    runner.submit.assert_called_once()
    store.finish(thread, retry["id"], "failed")
    with pytest.raises(ValueError):
        studio.retry_task(thread, retry["id"], studio.RetryInput(
            client_id="unsupported-change", model=MODELS[0], reasoning_effort="high"))
    changed = studio.retry_task(thread, retry["id"], studio.RetryInput(
        client_id="explicit-change", model=MODELS[0]))["task"]
    assert changed["model"] == MODELS[0] and changed["reasoning_effort"] == "default"


def test_browser_snapshot_links_only_explicit_retries_after_reload(tmp_path):
    store, thread, original = start_memo(tmp_path)
    for i in range(115):
        store.emit(thread, original, "research.progress", {"index": i})
    store.finish(thread, original, "failed")
    retry, _ = store.retry(thread, original, "manual-retry-first")
    store = StudioStore(store.path)
    store.recover()
    second, _ = store.retry(thread, retry["id"], "manual-retry-second")
    assert store.start(second["id"])
    store.answer(thread, second["id"], "Saved.", "completed")
    store.finish(thread, second["id"])
    store.submit(thread, "A separate question.", "other-question", [])
    snapshot = store.snapshot(thread, compact=True)
    assert [(task["status"], task.get("resumes_task_id")) for task in snapshot["tasks"]] == [
        ("failed", None), ("interrupted", original), ("completed", retry["id"]), ("queued", None)]
    assert snapshot["messages"][0]["task_id"] == original
    assert snapshot["messages"][1]["task_id"] == second["id"]
