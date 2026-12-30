"""The tools a turn is offered are decided by the orchestrator, not by the model.

Six reports of one shape -- a short answer coming back with a formulation review and a
finished handoff document -- and five per-tool gates that did not hold. PolicyGuide says
why they cannot: checking each action independently cannot capture what emerges from a
sequence.

So the constraint moved off the action and onto the menu, which is what the frameworks
actually do. The OpenAI Agents SDK is the closer reference than LangGraph here, because
this is one agent doing staged work rather than several handing off: its tools take
is_enabled, and "disabled tools are completely hidden from the LLM at runtime, making this
useful for request-scoped capability visibility". LangGraph arrives at the same place from
the other side, binding a different tool set per node.

What scopes it is the design brief the researcher answered -- the one place the scope is
recorded because they saw it and clicked it, rather than because the model wrote it down.
"""
import pytest

from studio.pipeline import (outputs_the_researcher_approved, tools_for_this_turn,
                             why_those_tools_are_not_here)
from studio.tools import TOOL_SPECS

EVERY_TOOL = [spec["name"] for spec in TOOL_SPECS]
APPROVED_WITHOUT_A_REPORT = {"generation", "evaluation", "formulation"}


def answered(deliverables):
    return {"questions": [{"status": "answered",
                           "payload": {"design_brief": {"deliverables": deliverables}}}]}


def test_the_report_tools_are_not_offered_when_no_report_was_approved():
    """The incident: they approved candidates, evaluation and formulation."""
    offered, withheld = tools_for_this_turn(EVERY_TOOL, APPROVED_WITHOUT_A_REPORT)
    assert "assemble_research_report" not in offered
    assert "create_document" not in offered and "save_document" not in offered
    assert set(withheld) >= {"assemble_research_report", "create_document", "save_document"}


def test_what_they_did_approve_is_offered():
    offered, _ = tools_for_this_turn(EVERY_TOOL, APPROVED_WITHOUT_A_REPORT)
    assert {"prepare_candidates", "evaluate_candidates", "review_formulation"} <= offered


def test_asking_them_is_never_withheld():
    """The escalation path. A turn that cannot ask is a turn that runs on, and refusing
    that once already cost a researcher an entire unrequested handoff.

    Asserted on the constant as well as the behaviour: ask_researcher produces no declared
    output, so it survives today by accident rather than by rule, and the rule is what has
    to hold when someone adds the next entry to OUTPUT_OF_TOOL."""
    from studio.pipeline import NEVER_WITHHELD, OUTPUT_OF_TOOL
    assert "ask_researcher" in NEVER_WITHHELD
    for approved in ({"generation"}, {"illustrated_report"}, set()):
        offered, withheld = tools_for_this_turn(EVERY_TOOL, approved)
        assert "ask_researcher" in offered
        assert "ask_researcher" not in withheld
    # Even if it were given one, the rule still holds.
    OUTPUT_OF_TOOL["ask_researcher"] = "illustrated_report"
    try:
        offered, withheld = tools_for_this_turn(EVERY_TOOL, {"generation"})
        assert "ask_researcher" in offered and "ask_researcher" not in withheld
    finally:
        del OUTPUT_OF_TOOL["ask_researcher"]


def test_nothing_that_only_reads_is_ever_withheld():
    """Reading, searching and planning do not advance anything, so scoping them would only
    make the turn worse at the work it is allowed to do."""
    offered, _ = tools_for_this_turn(EVERY_TOOL, {"generation"})
    assert {"read_research_item", "read_source", "search_evidence", "search_papers_online",
            "update_research_plan", "inspect_models", "show_candidate_sequences"} <= offered


def test_with_no_brief_on_record_nothing_is_scoped():
    """A thread that never put a brief to the researcher has no approved scope to read.
    Inventing one they never saw would be worse than the gap."""
    offered, withheld = tools_for_this_turn(EVERY_TOOL, None)
    assert withheld == [] and offered == set(EVERY_TOOL)


def test_a_report_they_approved_puts_its_tools_back():
    offered, withheld = tools_for_this_turn(EVERY_TOOL, {"generation", "illustrated_report"})
    assert "assemble_research_report" in offered and "assemble_research_report" not in withheld


def test_the_note_says_why_and_the_one_way_back():
    """A tool vanishing unexplained is how a model starts inventing workarounds."""
    _, withheld = tools_for_this_turn(EVERY_TOOL, APPROVED_WITHOUT_A_REPORT)
    zh = why_those_tools_are_not_here(withheld, APPROVED_WITHOUT_A_REPORT, True)
    en = why_those_tools_are_not_here(withheld, APPROVED_WITHOUT_A_REPORT, False)
    for note in (zh, en):
        assert "assemble_research_report" in note
        assert "ask_researcher" in note
        assert "design_brief" in note
    assert "不是拒绝" in zh and "scope, not refusal" in en


def test_the_scope_comes_from_the_brief_they_answered_not_one_they_were_shown():
    """A brief still waiting on them is a proposal, not approval."""
    assert outputs_the_researcher_approved(answered(["candidates"])) == {"generation"}
    unanswered = {"questions": [{"status": "pending",
                                 "payload": {"design_brief": {"deliverables": ["candidates"]}}}]}
    assert outputs_the_researcher_approved(unanswered) == set()


def test_the_newest_answered_brief_wins():
    """Scope can be widened, and the way to widen it is to put a new brief up."""
    two = {"questions": [answered(["candidates"])["questions"][0],
                         answered(["candidates", "illustrated_report"])["questions"][0]]}
    assert outputs_the_researcher_approved(two) == {"generation", "illustrated_report"}



# --- The wiring, not just the decision ------------------------------------------------
#
# Testing the function and not the call site is how a mutation that dropped the note
# entirely passed everything. The engine is where a scoped menu is either real or not: it
# receives the specs.

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner


def a_thread_that_approved(tmp_path, deliverables):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    from studio.tools import StudioTools
    question = StudioTools(store, thread, task["id"]).ask_researcher(
        "这个首轮 brief 可以直接开始吗？", "它决定这一轮生成什么、之后交付什么。",
        [{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
         {"label": "把批量改小", "description": "先跑 8 条。"}],
        recommendation="按这个 brief 开始。",
        question_kind="decision", design_brief={"batch_size": 16, "length_range": [16, 24],
                      "generator_constraints": "偏阳离子、无 Cys",
                      "post_generation_checks": "低溶血只能生成后筛",
                      "deliverables": deliverables})
    follow, _ = store.submit(thread, "按这个 brief 开始", "answer", [], question["id"])
    return store, thread, follow["id"]


def specs_the_engine_was_given(tmp_path, deliverables):
    store, thread, task = a_thread_that_approved(tmp_path, deliverables)
    seen = {}

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            seen.setdefault("names", {spec["name"] for spec in specs})
            seen.setdefault("system", " ".join(m.get("content") or "" for m in messages
                                               if m.get("role") == "system"))
            answer("已按批准的范围完成这一轮。", True)

    StudioRunner(store, engine_factory=Engine).run(thread, task)
    return seen


def test_the_engine_never_sees_the_tool_it_may_not_use(tmp_path):
    seen = specs_the_engine_was_given(tmp_path, ["candidates", "evaluation", "formulation"])
    assert "assemble_research_report" not in seen["names"], \
        'the model was offered the tool that produced six complaints'
    # The full project stays approved, but Confirm now releases one step.
    assert "review_formulation" not in seen["names"] and "ask_researcher" in seen["names"]
    assert "prepare_candidates" in seen["names"]


def test_the_engine_is_told_why_it_is_not_there(tmp_path):
    """On the note's own words. The tool names, ask_researcher and design_brief all appear
    in other system prompts, so asserting on those passed even with the note removed."""
    seen = specs_the_engine_was_given(tmp_path, ["candidates", "evaluation", "formulation"])
    assert "这一轮的工具菜单按研究者批准过的交付范围裁过" in seen["system"] \
        or "This turn's menu is scoped to what the researcher approved" in seen["system"]
    assert "不是拒绝" in seen["system"] or "scope, not refusal" in seen["system"]
    assert "assemble_research_report" in seen["system"]


def test_an_approved_report_waits_for_its_own_step(tmp_path):
    seen = specs_the_engine_was_given(tmp_path, ["candidates", "illustrated_report"])
    assert "assemble_research_report" not in seen["names"]
    assert "illustrated_report" in seen["system"]
    assert "STEP BOUNDARY" in seen["system"]
