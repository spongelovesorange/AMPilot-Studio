"""Asking the researcher must not be refused for work the loop can tidy itself.

A live turn on 2026-09-30 was given a direction -- 更保守的低溶血下一批 -- and came back
with a generated batch, a screen, a whole-batch formulation review and a saved handoff
document. The researcher had approved none of it. The transcript makes it look like the
agent decided to run the whole pipeline; the event log says the opposite. It called
ask_researcher at 03:15:21, right after the batch, and was refused:

    Before presenting the question, update the visible plan with the already saved
    results and their current statuses. Missing result links: [...]

It tried again at 03:20:21, after the report, and was refused again -- now for the
results it had produced in the meantime. It wanted to stop twice and could not.

This is a shape the established human-in-the-loop designs avoid structurally rather than
by care. LangChain's HITL middleware runs its interrupt in an after_model hook, after the
model has decided and before any tool executes, so the pause is control flow and never
competes with the tools' own preconditions; which calls need a human is a declared policy
(interrupt_on, with a `when` predicate on the arguments) rather than something each tool
re-derives. AMPilot's ask_researcher is an ordinary tool and shares the precondition chain
with prepare_candidates and assemble_research_report, so a precondition written for the
work path can -- and did -- close the escalation path.

Moving it out of that chain is the deeper fix and a larger change. This is the guard in
the meantime: a precondition may not refuse the question over a gap the loop itself knows
how to close. link_orphan_outputs exists and the delivery loop already uses it for exactly
this, with the reasoning that a saved result nobody linked is a bookkeeping gap and not a
reason to fail work already on file. Refusing the question is worse than failing a turn:
it does not tidy the plan, it removes the researcher from it.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.input_needs import unlinked_outputs


QUESTION = {"question": "下一批要往哪个方向收缩？",
            "why_it_matters": "这决定下一轮生成的电荷与疏水窗口，以及后面筛什么。",
            "options": [{"label": "更保守的低溶血", "description": "更低净正电、无 Cys。"},
                        {"label": "保持当前强度", "description": "保留这一批的探索宽度。"}],
            "recommendation": "更保守的低溶血：小鼠伦理是这项研究的硬约束。",
            # A precondition about the question's own quality is the right kind: it is what
            # makes the card answerable, and it reads only this call's own arguments -- the
            # same shape as LangChain's `when` predicate. The kind this file is about reads
            # the state of other work.
            "decision_context": "这一轮已生成并评估了 16 条候选，11 条过了探索性 HC50/MIC ≥ 2 线。"
                                "模型 held-out R² 都很低，只能给批内排序。下一批往哪收缩会决定生成窗口。"}


def a_turn_that_saved_work_and_wants_to_ask(tmp_path):
    """A batch generated and evaluated, none of it linked into the plan yet -- the state
    the live turn was in when it tried to come back."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "更保守的低溶血下一批", "request-id", [])
    asked = []          # the runner starts the task; pre-starting it makes it a no-op

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke("update_research_plan", {"objective": "为烧伤创面设计一批更保守的候选",
                                            "work_items": [{"id": "w1", "title": "第二批生成与评估",
                                                            "status": "in_progress"}]})
            store.save_item(thread, task["id"], "generation", "Candidate generation · b4bf2f",
                            "16 candidates", {"batch_id": "b4bf2f", "returned_count": 16})
            store.save_item(thread, task["id"], "evaluation", "Candidate evaluation · pH 7.4",
                            "16 evaluated", {"summary": []})
            try:
                asked.append(invoke("ask_researcher", QUESTION))
            except BaseException as raised:          # a put question ends the turn
                asked.append(raised)
                raise
            answer("已生成并评估，等你定方向。", True)

    StudioRunner(store, engine_factory=Engine).run(thread, task["id"])
    return store, thread, task["id"], asked


def test_the_question_is_put_even_though_the_results_are_not_linked_yet(tmp_path):
    """The incident. The agent had saved two results and not yet listed them in the plan."""
    store, thread, task, asked = a_turn_that_saved_work_and_wants_to_ask(tmp_path)
    assert asked, "the turn never reached its own question"
    outcome = asked[0]
    refusal = outcome.get("error") if isinstance(outcome, dict) else (
        str(outcome) if isinstance(outcome, ValueError) else "")
    assert not refusal, f"the question was refused: {refusal}"
    assert any(q["status"] == "pending" for q in store.snapshot(thread)["questions"]), \
        "the researcher has to actually be holding a question"


def test_the_gap_is_closed_rather_than_left(tmp_path):
    """Letting the question through must not mean the plan stays wrong: the researcher is
    about to choose, and a plan that does not show the work is a bad thing to choose from."""
    store, thread, task, _ = a_turn_that_saved_work_and_wants_to_ask(tmp_path)
    assert unlinked_outputs(store.snapshot(thread), task) == []


def test_the_turn_stops_at_the_question_instead_of_carrying_on(tmp_path):
    """What the refusal actually cost. The live turn, unable to ask, went on to a
    formulation review and a handoff document nobody had approved."""
    store, thread, task, _ = a_turn_that_saved_work_and_wants_to_ask(tmp_path)
    snapshot = store.snapshot(thread)
    assert snapshot["tasks"][-1]["status"] == "waiting"
    kinds = {item["kind"] for item in snapshot["research_items"]}
    assert "formulation" not in kinds and not snapshot.get("artifacts")
