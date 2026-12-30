"""A stage finishes when its output exists, not when a decision about it was recorded.

The researcher chose 重组表达（E. coli）, picked 006+007, and the run read 10/12 with no
construct, no plasmid map and no document. They reported it as 最后还是没有质粒图，最后步骤全部
都很乱.

Two readings of "done" were tried and both are the same mistake, which the agent-evaluation
practice calls synthetic completion: marking a step verified when nothing was built.
`inspect_production_options` closed 生产路线 -- comparing routes is not choosing one -- and
then the researcher's own choice did. A decision is what OPENS the step. What closes it is
the artifact the route commits to.

The same practice says a plan step names what tool to use and how to verify success, so a
stage carries the calls that close it and the step hands them to the model. The stage was
right in that run and the act was left to be guessed.
"""
import json

import pytest

from studio.next_step import next_step
from studio.pipeline import STAGES, stage_status


def chemistry():
    return {"residue_alphabet": "standard_amino_acids", "chirality": "L_amino_acids",
            "cyclization": "linear", "disulfide_bonds": [], "modifications": []}


def run(said="", items=(), events=(), shortlisted=False):
    """`shortlisted` records the researcher's pick, which the production stage waits for.

    Without it the run has candidates nobody has chosen, and the step that comes next is the
    choice -- not the route. Tests that are about the route have to put the run in the state
    where the route is actually what follows, or they assert an order the pipeline does not
    have.
    """
    snapshot = {"messages": [{"role": "user", "text": said}] if said else [],
                # A recorded disposition rather than a decision, because this file's candidate
                # ids are placeholders that the real AMP-xxxxxx-NNN matcher does not accept.
                "candidate_dispositions": [{"candidate_id": "AMP-x-001", "status": "selected"}]
                                          if shortlisted else [],
                "research_items": [{"id": "research_e1", "kind": "evaluation", "payload": {
                    "summary": [{"candidate_id": "AMP-x-001", "length": 21, "net_charge_at_ph_7_4": 6.0}],
                    "candidates": [{"candidate_id": "AMP-x-001", "dossier": {"candidate_dossier": {
                        "candidate_chemistry": chemistry()}}}]}}, *items]}
    return snapshot, stage_status(snapshot, list(events))


def production(rows):
    return next(row for row in rows if row["key"] == "production")


def test_choosing_the_route_opens_the_step_rather_than_closing_it():
    snapshot, rows = run("重组表达（E. coli）")
    row = production(rows)
    assert not row["done"]
    assert "重组表达" in row["open_because_zh"] and "还差" in row["open_because_zh"]


def test_the_construct_closes_it():
    snapshot, rows = run("重组表达（E. coli）", items=[{"id": "research_c", "kind": "construct"}])
    assert production(rows)["done"]


def test_the_order_specification_closes_the_other_route():
    events = [{"kind": "tool.completed", "data": json.dumps({"name": "synthesis_order_form"})}]
    snapshot, rows = run("先走化学合成", events=events)
    assert production(rows)["done"]


def test_comparing_the_routes_closes_nothing():
    """A live run called it, the stage went green, and the handoff carried a route the
    researcher was never asked about."""
    events = [{"kind": "tool.completed", "data": json.dumps({"name": "inspect_production_options"})}]
    snapshot, rows = run("重组表达（E. coli）", events=events)
    assert not production(rows)["done"]


def test_every_actionable_stage_that_a_tool_produces_says_which_tool():
    """The rule the references state: a plan step says what tool to use and how to verify
    success. A stage with no producing call is one no turn is told to go and do."""
    named = {stage.key for stage in STAGES if stage.produced_by}
    assert {"generation", "characterization", "screening", "formulation",
            "production", "handoff"} <= named


def test_the_step_names_the_call_that_closes_it():
    snapshot, rows = run("重组表达（E. coli）", shortlisted=True)
    step = next_step(snapshot, rows, chinese=True)
    assert step["key"] == "production"
    assert "design_expression_insert" in step["closed_by"]
    assert step["gives"] == production(rows)["open_because_zh"], "it says what is missing, not what the stage is about"


def test_the_calls_are_narrowed_by_the_route_they_chose():
    """Offering synthesis_order_form to a run whose researcher chose expression is asking it
    to guess again, which is the habit this field of the step exists to break."""
    expression = next_step(*run("重组表达（E. coli）", shortlisted=True), chinese=True)["closed_by"]
    assert "synthesis_order_form" not in expression

    synthesis = next_step(*run("先走化学合成", shortlisted=True), chinese=True)["closed_by"]
    assert synthesis == ["synthesis_order_form"]


def test_a_released_step_comes_before_one_that_has_not_started():
    """They chose 重组表达 and two candidates, and 下一步 read 制剂方案 -- the step their decision
    had released was the one nobody had done."""
    snapshot, rows = run("重组表达（E. coli）")
    for row in rows:                       # everything before translation is finished
        if row["key"] in {"scenario", "precedent", "constraints", "generation",
                          "characterization", "screening", "shortlist", "environment"}:
            row["done"] = True
    assert next_step(snapshot, rows, chinese=True)["key"] == "production"


def test_with_nothing_released_the_order_is_the_stage_order():
    snapshot, rows = run()
    for row in rows:
        if row["key"] in {"scenario", "precedent", "constraints", "generation",
                          "characterization", "screening", "shortlist", "environment"}:
            row["done"] = True
    assert next_step(snapshot, rows, chinese=True)["key"] == "formulation"


def test_a_settled_route_raises_no_card_although_the_stage_is_open():
    """The stage waits for its artifact, and the question that releases it has an answer.
    A step that went on carrying one would put the card up a third time -- they got it twice
    and said 什么鬼."""
    from studio.input_needs import the_needs_the_stages_imply
    from studio.next_step import production_question, stage_questions

    snapshot, rows = run("重组表达（E. coli）")
    assert production_question(snapshot) is None
    assert stage_questions(snapshot, rows) == []
    snapshot["stage_questions"] = stage_questions(snapshot, rows)
    assert the_needs_the_stages_imply(snapshot) == []
    assert not next_step(snapshot, rows, chinese=True)["needs_the_researcher"]


def test_an_unsettled_route_still_asks():
    from studio.next_step import production_question

    snapshot, rows = run()
    assert production_question(snapshot) is not None
    assert [q["key"] for q in __import__("studio.next_step", fromlist=["x"]).stage_questions(snapshot, rows)] == ["production"]


def test_choosing_an_expression_route_authorises_the_construct():
    """The brief they approved promised 候选 + 评估, and the tool menu is scoped by it -- which
    withheld design_expression_insert, preview_construct, review_formulation and
    assemble_research_report for every turn after. The researcher then chose 重组表达（E. coli）
    and their candidates, and the run could not have built the construct if it had wanted to.
    It asked instead: 最后步骤全部都很乱, 质粒图也没跑出来.

    A brief scopes the round it releases. Choosing an expression route IS the authorisation
    for the construct -- it is what the route means and there is nothing else it could mean.
    """
    from studio.pipeline import outputs_the_researcher_approved, tools_for_this_turn

    brief = {"questions": [{"id": "q1", "status": "answered", "response": "按这个 brief 开跑",
                            "payload": {"design_brief": {"deliverables": ["candidates", "evaluation"]}}}]}
    every = {"prepare_candidates", "design_expression_insert", "preview_construct",
             "review_formulation", "assemble_research_report", "ask_researcher"}

    before = outputs_the_researcher_approved(brief)
    assert "interactive_map" not in before
    assert "design_expression_insert" in tools_for_this_turn(every, before)[1]

    chose = {**brief, "messages": [{"role": "user", "text": "重组表达（E. coli）"}]}
    after = outputs_the_researcher_approved(chose)
    assert "interactive_map" in after
    allowed, withheld = tools_for_this_turn(every, after)
    assert {"design_expression_insert", "preview_construct"} <= allowed
    # Only what the route means. A formulation is still a separate thing to ask for.
    assert "review_formulation" in withheld


def test_choosing_synthesis_does_not_authorise_a_construct():
    """It is the route that means a construct, not any route."""
    from studio.pipeline import outputs_the_researcher_approved

    chose = {"questions": [{"id": "q1", "status": "answered", "response": "按这个 brief 开跑",
                            "payload": {"design_brief": {"deliverables": ["candidates", "evaluation"]}}}],
             "messages": [{"role": "user", "text": "先走化学合成"}]}
    assert "interactive_map" not in outputs_the_researcher_approved(chose)


def test_with_no_brief_nothing_is_withheld_and_that_is_unchanged():
    from studio.pipeline import outputs_the_researcher_approved, tools_for_this_turn

    every = {"prepare_candidates", "design_expression_insert", "review_formulation"}
    assert outputs_the_researcher_approved({}) == set()
    assert tools_for_this_turn(every, None) == (every, [])


def designed_insert(candidate="AMP-x-001"):
    return {"id": "file_1", "payload": {"expression_design_provenance": {"candidate_id": candidate}}}


def test_a_designed_insert_closes_the_stage_when_it_is_the_route_they_chose():
    """design_expression_insert saves a .gb attachment, not a construct research item. A run
    produced two of them with their plasmid maps open and 生产路线 still read as outstanding,
    because only the research item was being looked for."""
    snapshot, _ = run("重组表达（E. coli）")
    snapshot["attachments"] = [designed_insert()]
    assert production(stage_status(snapshot))["done"]


def test_a_designed_insert_beside_a_synthesis_handoff_closes_nothing():
    """The other incident: the handoff proposed synthesis, the researcher said 我现在不要化学
    合成我要重组, and in-frame inserts were designed -- and the stage went on naming synthesis
    at them. That is a stale document, not a finished step."""
    snapshot, _ = run()
    snapshot["attachments"] = [designed_insert()]
    snapshot["deliveries"] = [{"handoff_proposal": {"production_route": "chemical_synthesis"}}]
    row = production(stage_status(snapshot))
    assert not row["done"]
    assert "化学合成" not in (row["evidence_zh"] or "")
