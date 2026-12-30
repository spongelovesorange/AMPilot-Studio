"""Conversational reply cards bind a user's answer to its source, without approvals."""
import pytest

from runtime.reply_prompt import discussion_memory
from runtime.studio_store import Conflict, StudioStore

START = "Let’s discuss “Font”. What is still undecided? Explain the options and trade-offs, and wait for my reply before making changes."
TABLE = "| Option | Notes |\n|---|---|\n| Serif | Print |\n| Sans | Screen |"
REVERSED = "| Option | Notes |\n|---|---|\n| Sans | Screen |\n| Serif | Print |"


def finish(store, thread, task, text):
    assert store.start(task["id"])
    store.answer(thread, task["id"], text)
    store.finish(thread, task["id"])
    return store.snapshot(thread, compact=True)["reply_prompt"]


def begin(tmp_path, text=TABLE):
    store = StudioStore(tmp_path / "document.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, START, "original", [])
    prompt = finish(store, thread, task, text)
    return store, thread, prompt["message_id"]


def test_choice_and_qualification_survive_reload_retry_and_revision(tmp_path):
    store, thread, message = begin(tmp_path)
    answer = "Sans\n\nOnly for the headings."
    task, created = store.submit(thread, answer, "choose-1", [], reply_to=message,
                                 reply_choice="Sans", model="example-editor")
    assert created
    again, created = store.submit(thread, answer, "choose-1", [], reply_to=message, reply_choice="Sans")
    assert not created and again["id"] == task["id"]
    assert store.start(task["id"])
    store.finish(thread, task["id"], "failed", "offline")
    store = StudioStore(store.path)
    retry, _ = store.retry(thread, task["id"], "recover-1")
    assert retry["model"] == "example-editor"
    hint = finish(store, thread, retry, REVERSED)
    previous = hint["previous"]
    assert previous["response"] == answer and previous["choice"] == "Sans"
    assert previous["message_id"] == message and hint["topic"] == "Font"
    saved = store.snapshot(thread)
    assert saved["discussion_replies"] == [previous]
    assert [m["text"] for m in saved["messages"] if m["role"] == "user"] == [START, answer]
    assert not saved["decisions"] and not saved["questions"]
    assert saved["messages"][2]["language_text"] == "Only for the headings."
    edited, _ = store.submit(thread, "Use my template.", "choose-2", [], reply_to=hint["message_id"])
    hint = finish(store, thread, edited, TABLE)
    assert hint["previous"]["choice"] == "" and hint["previous"]["response"] == "Use my template."
    assert hint["topic"] == "Font"
    memory = discussion_memory(store.snapshot(thread)["discussion_replies"])
    assert [item["response"] for item in memory] == ["Use my template."]


def test_only_explicit_card_answers_are_saved(tmp_path):
    store, thread, source = begin(tmp_path)
    task, _ = store.submit(thread, "Sans", "unrelated", [])
    assert "previous" not in finish(store, thread, task, TABLE)
    assert not store.snapshot(thread).get("discussion_replies")
    with pytest.raises(Conflict):
        store.submit(thread, "Sans", "outdated", [], reply_to=source)


@pytest.mark.parametrize("kwargs,text", [
    ({"reply_choice": "Other"}, "Other"),
    ({"reply_choice": "Serif"}, "Sans"),
    ({"reply_choice": "Sans"}, "Sans except the title"),
    ({"approved_deliverables": []}, "Keep it."),
    ({"question_id": "some-card"}, "Keep it."),
    ({}, "continue"), ({}, "  "),
])
def test_invalid_replies_never_queue_work(tmp_path, kwargs, text):
    store, thread, message = begin(tmp_path)
    before = store.snapshot(thread)
    with pytest.raises(Conflict):
        store.submit(thread, text, "invalid-text", [], reply_to=message, **kwargs)
    assert store.snapshot(thread) == before


def test_newer_task_and_other_thread_cannot_be_overwritten_by_stale_card(tmp_path):
    store, thread, message = begin(tmp_path)
    other = store.create_thread()["id"]
    task, _ = store.submit(other, START, "other-tab", [])
    finish(store, other, task, TABLE)
    with pytest.raises(Conflict):
        store.submit(other, "Sans", "other-reply", [], reply_to=message)
    fresh, _ = store.submit(thread, "Review page two.", "new-tab-1", [])
    assert store.start(fresh["id"])
    with pytest.raises(Conflict):
        store.submit(thread, "Sans", "old-tab-1", [], reply_to=message, reply_choice="Sans")
    assert store.snapshot(thread)["tasks"][-1]["status"] == "running"


@pytest.mark.parametrize("changed", [
    TABLE.replace("Screen", "Screen only"), TABLE.replace("Sans", "Mono"),
    "Which version do you prefer?\n\n" + TABLE,
])
def test_changed_wording_or_choices_remain_open(tmp_path, changed):
    store, thread, message = begin(tmp_path)
    task, _ = store.submit(thread, "Sans", "choose-1", [], reply_to=message, reply_choice="Sans")
    assert "previous" not in finish(store, thread, task, changed)


def test_question_before_table_and_free_answer_are_remembered(tmp_path):
    text = "你想预览哪个版本？\n\n" + TABLE
    store, thread, message = begin(tmp_path, text)
    assert store.snapshot(thread, True)["reply_prompt"]["question"] == "你想预览哪个版本？"
    task, _ = store.submit(thread, "我有另一份草稿。", "own-text", [], reply_to=message)
    hint = finish(store, thread, task, text)
    assert hint["previous"]["response"] == "我有另一份草稿。"
    assert hint["previous"]["choice"] == ""


def test_history_does_not_cut_off_late_qualifications(tmp_path):
    store, thread, message = begin(tmp_path)
    text = "Sans\n\n" + "Details. " * 90 + "Only when printed."
    store.submit(thread, text, "long-note", [], reply_to=message, reply_choice="Sans")
    saved = store.snapshot(thread)["discussion_replies"]
    assert saved[0]["response"] == text
    entry = discussion_memory(saved)[0]
    assert entry["read_full_reply_before_using"] and "choice" not in entry and "response" not in entry


def test_choice_provided_to_chat_context_with_note(tmp_path):
    from studio.agent import context_messages
    store, thread, message = begin(tmp_path)
    store.submit(thread, "Serif\n\nOnly on page three.", "choose-1", [], reply_to=message, reply_choice="Serif")
    context = context_messages(store.snapshot(thread))[0]["content"]
    assert "earlier_chat_replies" in context and "Only on page three." in context
    assert "confer no approvals" in context


def test_prior_native_card_collapses_an_identical_prose_repeat(tmp_path):
    store = StudioStore(tmp_path / "old.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Layout review.", "first-turn", [])
    assert store.start(task["id"])
    question = "Which typeface do you prefer?"
    options = [{"label": "Serif", "description": "Print"}, {"label": "Sans", "description": "Screen"}]
    card = store.ask_question(thread, task["id"], question, "Review.", options)
    store.finish(thread, task["id"], "waiting")
    task, _ = store.submit(thread, "Sans\n\nTitles only.", "use-sans", [], card["id"])
    prompt = finish(store, thread, task, question + "\n\n" + REVERSED)
    assert prompt["previous"]["response"] == "Sans\n\nTitles only."
    assert not store.snapshot(thread).get("discussion_replies")


def test_unrelated_typed_direction_does_not_bind_or_reuse_an_unanchored_table(tmp_path):
    store, thread, message = begin(tmp_path)
    task, _ = store.submit(thread, "Sans", "choose-1", [], reply_to=message, reply_choice="Sans")
    assert not finish(store, thread, task, "Thank you.")
    other, _ = store.submit(thread, "Review another page.", "other-text", [])
    assert "previous" not in finish(store, thread, other, TABLE)


def test_prompt_before_a_numbered_list_is_the_card_title(tmp_path):
    title = "Which page style do you prefer?"
    store, thread, _ = begin(tmp_path, title + "\n\nOptions:\n1. **Columns** — Easier to scan.\n2. **Single page** — Wider lines.")
    hint = store.snapshot(thread, True)["reply_prompt"]
    assert hint["question"] == title
    assert [item["label"] for item in hint["options"]] == ["Columns", "Single page"]
