"""Past free-text choices must not add research retries to a later acknowledgement."""
import pytest

from runtime.studio_store import StudioStore
from studio.input_needs import choices_left_unresolved, took_a_direction_without_doing_anything


def answer_card(store, tid, task_id, title, labels, reply, client_id):
    store.ask_question(
        tid, task_id, title, "This determines the next work.",
        [{"label": label, "description": label} for label in labels],
        "", "decision", recommendation="Keep the alternatives open if unsure.")
    question = store.snapshot(tid)["questions"][-1]
    task, _ = store.submit(tid, reply, client_id, [], question["id"])
    store.start(task["id"])
    return task["id"]


def past_unresolved_choice(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "Compare the existing options.", "initial", [])
    store.start(task["id"])
    task_id = answer_card(
        store, tid, task["id"], "Which route should the comparison explore?",
        ["Surface retained", "Gradual release"], "Not sure yet.", "uncertain")
    return store, tid, task_id


def test_keep_the_finished_packet_does_not_reopen_a_historical_choice(tmp_path):
    store, tid, task_id = past_unresolved_choice(tmp_path)
    answer_card(
        store, tid, task_id, "What would you like to do with the saved packet?",
        ["Keep the packet for review", "Plan further research"],
        "Keep the packet for review", "keep-packet")
    snapshot = store.snapshot(tid)
    answer = "The saved research packet remains unchanged for review. No further work will start."

    # The old uncertainty remains available to the provenance/assumption ledger.
    assert choices_left_unresolved(snapshot, answer)
    assert took_a_direction_without_doing_anything(snapshot, answer, set()) is None


def test_unrelated_followup_is_not_a_new_declined_choice(tmp_path):
    store, tid, _ = past_unresolved_choice(tmp_path)
    store.submit(tid, "Where is the saved comparison?", "find-comparison", [])
    answer = "The comparison is in the saved research materials."
    assert took_a_direction_without_doing_anything(store.snapshot(tid), answer, set()) is None


@pytest.mark.parametrize("resume", [False, True])
def test_current_not_sure_reply_still_requires_work_even_when_retried(tmp_path, resume):
    store, tid, task_id = past_unresolved_choice(tmp_path)
    if resume:
        store.finish(tid, task_id, "failed", "Interrupted synthetic test.")
        retried, _ = store.retry(tid, task_id, "retry-current-reply")
        store.start(retried["id"])
    snapshot = store.snapshot(tid)
    answer = "I would start by comparing surface retention."

    assert took_a_direction_without_doing_anything(snapshot, answer, set())
    assert took_a_direction_without_doing_anything(
        snapshot, answer, {"update_research_plan", "ask_researcher"})
    assert took_a_direction_without_doing_anything(snapshot, answer, {"search_evidence"}) is None


def test_only_the_current_linked_question_is_considered(tmp_path):
    store, tid, task_id = past_unresolved_choice(tmp_path)
    answer_card(
        store, tid, task_id, "Which format should the comparison use?",
        ["Short table", "Narrative review"], "Not sure yet.", "current-uncertain")
    snapshot = store.snapshot(tid)
    current = snapshot["messages"][-1]
    assert snapshot["questions"][0]["payload"]["source_message_id"] != current["id"]
    assert snapshot["questions"][-1]["payload"]["source_message_id"] == current["id"]
    assert took_a_direction_without_doing_anything(
        snapshot, "I recommend a short table as the starting format.", set())
