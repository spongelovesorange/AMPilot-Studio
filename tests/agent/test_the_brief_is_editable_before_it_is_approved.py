"""A design brief can be edited before it is approved, not only taken or argued with.

The established approval contract has three decisions and not two -- approve, edit,
reject -- and only approve and reject existed here. So a brief could be taken whole or
disputed in prose, and the deliverables list was something to read rather than something
to change. A live run: the researcher asked for 候选和评估, the brief also promised a
formulation, and they approved it without noticing, because approving was one click and
objecting was a paragraph.

That mattered more than a stray line on a card, because the approved brief is the anchor
the whole scope now hangs from: it decides what required_outputs may contain and which
tools the turn is even offered. An anchor the model writes and the researcher rubber-stamps
is the same defect one level up.

What was proposed stays on the record. approved_deliverables is what they said yes to, and
it is what the scope reads; omitting it means they took the brief as proposed, which is
what every answer before this existed meant.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.pipeline import outputs_the_researcher_approved, tools_for_this_turn
from studio.tools import StudioTools, TOOL_SPECS


def a_brief(tmp_path, deliverables=("candidates", "evaluation", "formulation")):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "先给我一批候选和评估", "request-id", [])
    store.start(task["id"])
    question = StudioTools(store, thread, task["id"]).ask_researcher(
        "这个首轮 brief 可以直接开始吗？", "它决定这一轮生成什么、之后交付什么。",
        [{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
         {"label": "把批量改小", "description": "先跑 8 条。"}],
        recommendation="按这个 brief 开始。",
        question_kind="decision", design_brief={"batch_size": 16, "length_range": [16, 24],
                      "generator_constraints": "偏阳离子、无 Cys",
                      "post_generation_checks": "低溶血只能生成后筛",
                      "deliverables": list(deliverables)})
    return store, thread, question["id"]


def test_approving_unchanged_records_the_brief_as_proposed(tmp_path):
    """One click still approves the whole thing, and reads exactly as it did before."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "按这个 brief 开始", "answer", [], question)
    assert outputs_the_researcher_approved(store.snapshot(thread)) == {
        "generation", "evaluation", "formulation"}


def test_dropping_one_drops_it_from_the_approved_scope(tmp_path):
    """The incident: they never asked for the formulation."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "按这个 brief 开始", "answer", [], question,
                 approved_deliverables=["candidates", "evaluation"])
    assert outputs_the_researcher_approved(store.snapshot(thread)) == {"generation", "evaluation"}


def test_what_was_proposed_stays_on_the_record(tmp_path):
    """Both halves are kept: what it offered and what they accepted. Overwriting the
    proposal would lose the thing that makes the edit meaningful."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "按这个 brief 开始", "answer", [], question,
                 approved_deliverables=["candidates"])
    payload = store.snapshot(thread)["questions"][-1]["payload"]
    assert payload["design_brief"]["deliverables"] == ["candidates", "evaluation", "formulation"]
    assert payload["approved_deliverables"] == ["candidates"]


def test_an_edit_cannot_add_something_the_brief_never_offered(tmp_path):
    """The card can only uncheck. A client that sent more would be approving a scope the
    researcher was never shown."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "按这个 brief 开始", "answer", [], question,
                 approved_deliverables=["candidates", "illustrated_report"])
    assert outputs_the_researcher_approved(store.snapshot(thread)) == {"generation"}


def test_keeping_nothing_is_a_real_answer_and_not_a_missing_one(tmp_path):
    """Unchecking everything is a decision. Reading it as "no brief" would hand the turn
    every tool, which is the opposite of what they just said."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "这一轮什么都先别做", "answer", [], question, approved_deliverables=[])
    approved = outputs_the_researcher_approved(store.snapshot(thread))
    assert approved == set()
    # Explicit empty approval closes generation outputs, including the real dispatch path.
    _, withheld = tools_for_this_turn([spec["name"] for spec in TOOL_SPECS], approved)
    assert "prepare_candidates" in withheld


def test_the_edit_reaches_the_tool_menu(tmp_path):
    """End to end: unchecking the formulation takes review_formulation off the menu."""
    store, thread, question = a_brief(tmp_path)
    store.submit(thread, "按这个 brief 开始", "answer", [], question,
                 approved_deliverables=["candidates", "evaluation"])
    approved = outputs_the_researcher_approved(store.snapshot(thread))
    offered, withheld = tools_for_this_turn([spec["name"] for spec in TOOL_SPECS], approved)
    assert "review_formulation" not in offered and "review_formulation" in withheld
    assert "prepare_candidates" in offered and "ask_researcher" in offered
