"""A reply affordance does not create decisions, block the task or run a model."""
import pytest

from runtime.reply_prompt import direct_question, reply_context, reply_prompt
from runtime.studio_store import StudioStore

QUESTION = "Do you already have a printed copy, or is it still a digital draft?"
FOOTER = "\n\n**Next** is Footnotes -- review the layout. Say so if you would rather change direction first."
DISCUSS = "Let’s discuss “Font”. What is still undecided? Explain the options and trade-offs, and wait for my reply before making changes."


@pytest.mark.parametrize("answer,question", [
    (QUESTION + " Printed margins may differ." + FOOTER, QUESTION),
    ("The document is ready. " + QUESTION + " Printed margins may differ.", QUESTION),
    ("**Which font do you prefer?**", "Which font do you prefer?"),
    ("排版已保存。你有打印稿，还是只有电子版？这会影响预览。\n\n**接下来**是「目录」。", "你有打印稿，还是只有电子版？"),
    ("You can decide later.\n\nDo you need more time?\n\nThe draft will be saved.", "Do you need more time?"),
    ("Here is an example.\n\n> " + QUESTION, ""),
    ("~~~text\n" + QUESTION + "\n~~~", ""),
    ("| Which font do you prefer? | Size |\n|---|---|", ""),
    ("## Do you need a new title?", ""),
    ("Can you read https://example.org/?", ""),
    ("How does the editor work? Here is a guide.", ""),
    ("The preview is ready." + FOOTER, ""),
])
def test_find_direct_question(answer, question):
    assert direct_question(answer) == question


@pytest.mark.parametrize("text,topic", [
    (DISCUSS, "Font"),
    ("My note.\n\n" + DISCUSS, "Font"),
    ("我想先讨论“页边距”。还有什么需要我确认？请解释各个选项和取舍，等我回复后再做更改。", "页边距"),
    ("Summarize what is saved and what still needs my input. Ask one question at a time, explain the options and trade-offs, and wait for my reply before making changes.", ""),
])
def test_guide_discussion_leads_to_a_reply_even_without_a_question_mark(text, topic):
    messages = [{"role": "user", "text": text}]
    table = "| Option | Notes |\n|---|---|\n| Serif | Print |\n| Sans | Screen |"
    assert reply_context(table + FOOTER, messages) == {"topic": topic, "question": ""}
    messages.append({"role": "user", "text": "Thanks."})
    assert reply_context(table, messages) is None
    assert reply_context("I'll leave it open while I wait for your reply." + FOOTER, messages)
    assert not reply_context("", messages)


def test_existing_thread_needs_no_backfill_and_reply_has_no_side_effect(tmp_path):
    store = StudioStore(tmp_path / "layout.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DISCUSS, "original", [])
    assert store.start(task["id"])
    store.answer(thread, task["id"], QUESTION + " A copy is optional." + FOOTER)
    assert store.snapshot(thread, compact=True)["reply_prompt"] is None
    store.finish(thread, task["id"])
    prior = store.snapshot(thread)
    store = StudioStore(store.path)
    snap = store.snapshot(thread, compact=True)
    assert snap["reply_prompt"] == {"question": QUESTION, "topic": "Font", "task_id": task["id"],
                                     "message_id": snap["messages"][-1]["id"]}
    assert not snap["questions"] and not snap["decisions"]
    assert store.snapshot(thread) == prior
    for table in ("questions", "proposals"):
        assert reply_prompt({**snap, table: [{"status": "pending"}]}) is None
    task, _ = store.submit(thread, "Answer in my own words.", "followup", [])
    assert store.start(task["id"])
    store.answer(thread, task["id"], "Saved the changes.")
    store.finish(thread, task["id"])
    assert store.snapshot(thread, compact=True)["reply_prompt"] is None


def test_failed_answer_stays_failed_and_retry_owns_its_reply(tmp_path):
    store = StudioStore(tmp_path / "review.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DISCUSS, "request", [])
    assert store.start(task["id"])
    store.answer(thread, task["id"], QUESTION)
    store.finish(thread, task["id"], "failed")
    assert store.snapshot(thread, compact=True)["reply_prompt"] is None
    retry, _ = store.retry(thread, task["id"], "retry")
    assert store.start(retry["id"])
    store.answer(thread, retry["id"], "Two typefaces are available.")
    store.finish(thread, retry["id"])
    hint = store.snapshot(thread, compact=True)["reply_prompt"]
    assert hint["task_id"] == retry["id"] and hint["topic"] == "Font"


def test_only_an_event_proves_the_old_footer_was_automatic(tmp_path):
    store = StudioStore(tmp_path / "old.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DISCUSS, "request", [])
    assert store.start(task["id"])
    text = "There are two styles." + FOOTER
    store.answer(thread, task["id"], text)
    store.finish(thread, task["id"])
    assert "automatic_footer" not in store.snapshot(thread, compact=True)["reply_prompt"]
    store.record_after_the_turn(thread, task["id"], "answer.next_step_named", {"key": "footnotes"})
    snap = store.snapshot(thread, compact=True)
    assert snap["reply_prompt"]["automatic_footer"] == FOOTER
    assert snap["messages"][-1]["text"] == text
    assert store.snapshot(thread)["messages"][-1]["text"] == text


@pytest.mark.parametrize("request_text,reply,keep_footer", [
    ("Review the layout.", QUESTION + " A copy is optional.", False),
    (DISCUSS, "Both typefaces fit.", False),
    ("Review the layout.", "The current layout fits.", True),
])
def test_published_reply_has_only_one_navigation_target(tmp_path, monkeypatch, request_text, reply, keep_footer):
    from studio.agent import StudioRunner

    store = StudioStore(tmp_path / "navigation.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, request_text, "request", [])
    original = store.snapshot

    def snapshot(*args, **kwargs):
        data = original(*args, **kwargs)
        # Simulate a conversation far enough along to get an automatic footer.
        data["pipeline"] = [{"key": key, "done": True} for key in ("generation", "characterization")]
        data["next_step"] = {"key": "footnotes", "name_en": "Footnotes", "gives_en": "review the layout"}
        return data

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer(reply, True)

    monkeypatch.setattr(store, "snapshot", snapshot)
    StudioRunner(store, engine_factory=Editor).run(thread, task["id"])
    state = original(thread, compact=True)
    assert state["tasks"][-1]["status"] == "completed"
    assert state["messages"][-1]["text"] == reply + (FOOTER if keep_footer else "")
    assert bool(state["reply_prompt"]) is not keep_footer
    assert any(e["kind"] == "answer.next_step_named" for e in store.events(thread, 0)) is keep_footer


def test_published_diagnostics_preserve_original_and_exclude_hidden_or_stale_questions(tmp_path):
    store = StudioStore(tmp_path / "visible.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Review page layout.", "first-request", [])
    assert store.start(task["id"])
    question = "你用的是哪一页？"
    for title in [question, "Unpublished draft"]:
        store.emit(thread, task["id"], "delivery.question_not_presented", {
            "question": title, "error": "unrelated private diagnostic"})
    text = "以下问题仍未决定。你可以直接回复，也可以暂时留空。\n- " + question + "（页边距）" + FOOTER
    store.emit(thread, task["id"], "answer.next_step_named", {"key": "margin"})
    store.answer(thread, task["id"], text)
    store.finish(thread, task["id"])
    snap = store.snapshot(thread, compact=True)
    prompt = snap["reply_prompt"]
    assert prompt["delivery_issues"] == [{"question": question, "code": "card_unavailable"}]
    assert prompt["automatic_footer"] == FOOTER
    assert snap["messages"][-1]["text"] == text
    newer, _ = store.submit(thread, "New topic.", "second-request", [])
    assert store.start(newer["id"])
    store.answer(thread, newer["id"], "The page is saved.")
    store.finish(thread, newer["id"])
    assert store.snapshot(thread, compact=True)["reply_prompt"] is None


def test_emphasis_does_not_hide_a_question_before_explanatory_text():
    assert direct_question("**" + QUESTION + "** A printed copy is optional.") == QUESTION
