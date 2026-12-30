"""A mock document editor exercises the conversation runner without a provider."""
import pytest

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.input_needs import pending_input_needs


def document_turn(tmp_path):
    store = StudioStore(tmp_path / "editor.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Review the document layout.", "start", [])
    for i, (text, first, second) in enumerate((
        ("Who will read this?", "Editors", "Readers"),
        ("Which section needs a review?", "Introduction", "Appendix"),
    )):
        store.start(task["id"])
        card = store.ask_question(thread, task["id"], text, "This narrows the review.",
                                  [{"label": first, "description": "Review the draft."},
                                   {"label": second, "description": "See the final copy."}])
        store.finish(thread, task["id"], "waiting")
        task, _ = store.submit(thread, first, f"answer{i}", [], card["id"])
    return store, thread, task["id"]


def layout_needs():
    return [
        {"id": key, "question": question, "why_it_matters": why,
         "question_kind": "clarification", "status": "open",
         "options": [{"label": a, "description": "Keep the existing style."},
                     {"label": b, "description": "Use the alternate style."}],
         "recommendation": "Keep the existing style for readability."}
        for key, question, why, a, b in (
            ("font", "Which font should the title use?", "This affects title width.", "Serif", "Sans serif"),
            ("spacing", "How much space belongs between paragraphs?", "This affects page count.", "Single", "Double"),
        )
    ]


@pytest.mark.parametrize("ask_in_model", [True, False])
def test_capped_document_questions_stop_once_and_remain_open(tmp_path, ask_in_model):
    store, thread, task = document_turn(tmp_path)
    needs = layout_needs()
    runs = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(1)
            if len(runs) == 1:
                invoke("update_research_plan", {"objective": "Review the layout.", "work_items": [],
                                                "input_needs": needs})
            if ask_in_model:
                invoke("ask_researcher", {"input_id": "font"})
            answer("The introduction fits on one page.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    events = store.events(thread, limit=200)
    asks = [e for e in events if e["kind"] == "tool.failed" and e["data"]["name"] == "ask_researcher"]
    assert snap["tasks"][-1]["status"] == "completed", (snap["tasks"][-1]["error"], len(runs), len(asks))
    assert len(runs) == len(asks) == 1
    assert len(snap["questions"]) == 2 and not snap["decisions"]
    assert [n["id"] for n in pending_input_needs(snap, task)] == ["font", "spacing"]
    reply = snap["messages"][-1]
    assert reply["role"] == "assistant" and "one page" in reply["text"]
    assert all(reply["text"].count(n["question"]) == 1 for n in needs)
    assert [e["data"]["input_id"] for e in events if e["kind"] == "delivery.question_not_presented"] == ["font", "spacing"]


def test_a_saved_document_reopens_clarification_cards(tmp_path):
    store, thread, task = document_turn(tmp_path)
    refused = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke("update_research_plan", {"objective": "Outline a layout.", "work_items": [],
                                            "input_needs": layout_needs()})
            refused.append(invoke("ask_researcher", {"input_id": "font"}))
            invoke("create_document", {"title": "Layout", "content": "# Introduction\n\nThe draft layout."})
            answer("The outline is ready for review.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    assert len(refused) == 1 and refused[0]["reason"] == "clarification_limit" and refused[0]["stop_retrying"]
    assert len(snap["artifacts"]) == 1 and snap["tasks"][-1]["status"] == "waiting"
    card, = [q for q in snap["questions"] if q["status"] == "pending"]
    assert card["payload"]["input_id"] == "font" and not snap["decisions"]


def test_capped_clarification_does_not_suppress_a_decision(tmp_path):
    store, thread, task = document_turn(tmp_path)
    needs = layout_needs()
    needs[1]["question_kind"] = "decision"

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke("update_research_plan", {"objective": "Compare page layouts.", "work_items": [],
                                            "input_needs": needs})
            answer("The margin stays the same in both layouts.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    assert snap["tasks"][-1]["status"] == "waiting" and not snap["decisions"]
    card, = [q for q in snap["questions"] if q["status"] == "pending"]
    assert card["payload"]["input_id"] == "spacing" and card["payload"]["question_kind"] == "decision"
    assert [n["id"] for n in pending_input_needs(snap, task)] == ["font"]


def test_plan_clarification_cannot_block_a_separate_stage_decision(tmp_path, monkeypatch):
    """The failed card and the question named by the final error can be different."""
    store, thread, task = document_turn(tmp_path)
    font, spacing = layout_needs()
    stage = dict(spacing, key="layout", asks_about="introduction", needs_the_researcher=True)
    monkeypatch.setattr("studio.next_step.stage_questions", lambda *args, **kwargs: [stage])
    runs = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(1)
            if len(runs) == 1:
                invoke("update_research_plan", {"objective": "Review the introduction.", "work_items": [],
                                                "input_needs": [font]})
            invoke("ask_researcher", {"input_id": "font"})
            answer("Both layouts fit the introduction on a single page.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    failures = [e for e in store.events(thread, limit=200) if e["kind"] == "tool.failed"]
    assert snap["tasks"][-1]["status"] == "waiting", (snap["tasks"][-1]["error"], len(runs), len(failures))
    assert len(runs) == len(failures) == 1
    card, = [q for q in snap["questions"] if q["status"] == "pending"]
    assert card["payload"]["input_id"] == "stage:layout:introduction"
    assert card["payload"]["question_kind"] == "decision" and card["title"] == spacing["question"]
    assert not snap["decisions"] and [n["id"] for n in pending_input_needs(snap, task)] == ["font"]
    reopened = StudioStore(tmp_path / "editor.sqlite").snapshot(thread)
    assert [q["id"] for q in reopened["questions"] if q["status"] == "pending"] == [card["id"]]


def test_unverified_document_save_still_fails_with_capped_clarifications(tmp_path):
    store, thread, task = document_turn(tmp_path)
    runs = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(1)
            if len(runs) == 1:
                invoke("update_research_plan", {"objective": "Review the layout.", "work_items": [],
                                                "input_needs": layout_needs()})
            answer("I saved the document.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    assert snap["tasks"][-1]["status"] == "failed" and len(runs) == 3
    assert "document update was not saved" in snap["tasks"][-1]["error"]
    assert len(pending_input_needs(snap, task)) == 2 and not snap["artifacts"]
    assert not any(m["role"] == "assistant" for m in snap["messages"])
    assert sum(e["kind"] == "tool.failed" for e in store.events(thread, limit=200)) == 1


def test_a_server_authored_card_too_long_is_trimmed_and_still_shown(tmp_path, monkeypatch):
    """A card this server wrote itself is presented even when it does not fit.

    This used to be the reproduction of a live dead end rather than a fix for it. A stage
    card with an option description of 407 characters against a 360-character limit was
    refused, reported, and never shown, and the researcher saw an error box where a question
    belonged: in the live thread it was the production-route card, and the run stopped at 7
    of 12 steps with formulation 0/3 and the bench handoff 0/2 behind it.

    A refused card is not a smaller card, it is a stage nobody can reach, and nobody can
    rewrite a string the model did not write -- "retry" was advice that could not work. So
    the card is trimmed to what it can show and asked. Compare the clarification beside it,
    which is capped for an unrelated reason and still cannot be presented: that one is
    reported, and this one is a question the researcher can answer.
    """
    store, thread, task = document_turn(tmp_path)
    font, spacing = layout_needs()
    spacing["options"][1]["description"] = ("Double spacing is easier to annotate. " * 11)[:407]
    stage = dict(spacing, key="layout", asks_about="introduction", needs_the_researcher=True)
    monkeypatch.setattr("studio.next_step.stage_questions", lambda *args, **kwargs: [stage])
    runs = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(1)
            if len(runs) == 1:
                invoke("update_research_plan", {"objective": "Review page layout.", "work_items": [],
                                                "input_needs": [font]})
            invoke("ask_researcher", {"input_id": "font"})
            answer("Both layouts fit on one page.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    snap = store.snapshot(thread)
    events = store.events(thread, limit=200)
    failures = [e for e in events if e["kind"] == "tool.failed"]
    assert len(runs) == 1
    assert not any("maxLength=360" in e["data"]["error"] for e in failures), \
        "the length of a card this server wrote is not the researcher's problem to solve"
    assert snap["tasks"][-1]["status"] == "waiting", snap["tasks"][-1]["error"]
    card, = [q for q in snap["questions"] if q["status"] == "pending"]
    assert card["payload"]["input_id"] == "stage:layout:introduction"
    assert card["title"] == spacing["question"]
    shown = card["payload"]["options"][1]["description"]
    assert 0 < len(shown) <= 360 and shown.startswith("Double spacing is easier to annotate.")
    # Nothing is reported as unpresentable, because nothing was: the turn ends on the card
    # it could ask, and the clarification the cap held back stays open for the next one.
    assert not [e for e in events if e["kind"] == "delivery.question_not_presented"]
    assert [n["id"] for n in pending_input_needs(snap, task)] == ["font"]


def test_a_card_that_cannot_be_presented_is_reported_once_and_survives_a_restart(tmp_path):
    """The questions that genuinely cannot be asked are still not lost.

    Two clarifications against a cap of two: neither can be presented, and the pair is what
    the researcher sees reported. The reply prompt carries the reason and never the rejected
    option text, a reopened database reconstructs it from the events alone, and a reply
    aimed at the superseded message is refused rather than silently landing on nothing.
    """
    from runtime.studio_store import Conflict

    store, thread, task = document_turn(tmp_path)
    font, spacing = layout_needs()
    runs = []

    class Editor:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(1)
            if len(runs) == 1:
                invoke("update_research_plan", {"objective": "Review page layout.", "work_items": [],
                                                "input_needs": [font, spacing]})
            invoke("ask_researcher", {"input_id": "font"})
            answer("Both layouts fit on one page.", True)

    StudioRunner(store, engine_factory=Editor).run(thread, task)
    events = store.events(thread, limit=200)
    assert len(runs) == 1
    assert len([e for e in events if e["kind"] == "delivery.question_not_presented"]) == 2
    assert not any(e["kind"] == "answer.next_step_named" for e in events)
    reopened = StudioStore(store.path)
    snap = reopened.snapshot(thread, compact=True)
    hint = snap["reply_prompt"]
    assert hint["delivery_issues"] == [
        {"question": font["question"], "code": "clarification_limit"},
        {"question": spacing["question"], "code": "clarification_limit"},
    ]
    assert "options" not in hint and "alternate style" not in str(hint)
    assert not snap["decisions"] and not any(q["status"] == "pending" for q in snap["questions"])
    assert len(pending_input_needs(snap, task)) == 2
    with pytest.raises(Conflict):
        reopened.submit(thread, "Both", "obsolete-reply", [], reply_to=hint["message_id"])
    assert reopened.snapshot(thread, compact=True)["reply_prompt"] == hint
