"""A turn the service interrupted has a way forward.

recover() marks every unfinished task 'interrupted' and writes "The service restarted. Your
work is saved; you can retry." into it. retry() accepted only 'failed' and 'cancelled', and
the interface offered its button on the same two, so the researcher read a promise with no
button behind it and the API would have refused it anyway. Four tasks sat in that state on the
production server, from real restarts.
"""
import pytest

from runtime.studio_store import RESUMABLE, Conflict, StudioStore


def a_thread_mid_turn(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽候选", "first-request", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_a_restart_leaves_the_turn_resumable(tmp_path):
    store, thread, task = a_thread_mid_turn(tmp_path)
    store.recover()
    with store.connect() as db:
        status = db.execute("SELECT status FROM tasks WHERE id=?", (task,)).fetchone()[0]
    assert status == "interrupted"
    assert status in RESUMABLE, "recover writes a state retry has to accept"

    resumed, created = store.retry(thread, task, "after-the-restart")
    assert created and resumed["status"] == "queued"


def test_the_promise_and_the_rule_name_the_same_states(tmp_path):
    """recover() tells the researcher they can retry. Whatever it writes must be resumable."""
    store, thread, task = a_thread_mid_turn(tmp_path)
    store.recover()
    with store.connect() as db:
        row = db.execute("SELECT status,error FROM tasks WHERE id=?", (task,)).fetchone()
    assert "retry" in (row["error"] or "").lower()
    assert row["status"] in RESUMABLE


def test_a_running_turn_is_still_not_resumable(tmp_path):
    """The guard is about finished turns. A live one must not be duplicated."""
    store, thread, task = a_thread_mid_turn(tmp_path)
    with pytest.raises(Conflict):
        store.retry(thread, task, "while-it-runs")


def test_completed_work_is_not_resumable(tmp_path):
    store, thread, task = a_thread_mid_turn(tmp_path)
    with store.connect(True) as db:
        db.execute("UPDATE tasks SET status='completed' WHERE id=?", (task,))
    with pytest.raises(Conflict):
        store.retry(thread, task, "after-it-finished")
