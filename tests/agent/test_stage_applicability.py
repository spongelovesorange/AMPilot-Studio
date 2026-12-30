"""A stage this request does not call for is not a stage this request has failed.

Two states -- done and not done -- made every irrelevant stage read as an outstanding gap.
A researcher who asked "先给我一个可行性判断就行，不用生成候选" saw a progress line divided
by eleven for a question that had been fully answered, and a screening dot stayed grey in 23
of 25 real threads. Across those 25, 91 of 275 dots were signalling incompleteness about work
nobody had asked for.

The internal pipeline stays: it exists because a model handed a multi-step procedure heads
for the terminal state and drops the intermediate work, and this codebase has its own example.
What changes is that scope is now distinguished from progress.
"""
from __future__ import annotations

import pytest

from studio.pipeline import stage_status

# The researcher approved a brief that promises a feasibility read and no candidates. That
# approval is the only thing that puts the design arm out of scope: an empty required_outputs
# cannot, because it is routinely empty in runs that go on to generate.
FEASIBILITY_ONLY = {"plan": {"objective": "先给我一个可行性判断就行，不用生成候选"},
                    "questions": [{"status": "answered", "payload": {"design_brief": {
                        "deliverables": ["illustrated_report"]}}}],
                    "research_items": [], "sources": [{"id": "s_1"}], "artifacts": [], "deliveries": []}

# The failure this rule caused: three turns, no candidates, and the design arm erased because
# nobody had written "generation" into a field the model maintains itself.
ASKED_FOR_PEPTIDES_GOT_NONE = {"plan": {"objective": "抗 MRSA 抗菌肽，大肠杆菌重组表达",
                                        "required_outputs": ["interactive_map"]},
                               "questions": [{"status": "answered", "payload": {}}],
                               "research_items": [], "sources": [{"id": "s_1"}],
                               "artifacts": [], "deliveries": []}

FULL_DESIGN = {"plan": {"objective": "耐药鲍曼不动杆菌首轮设计",
                        "required_outputs": ["generation", "evaluation", "illustrated_report"]},
               "research_items": [{"kind": "generation"}, {"kind": "evaluation"}],
               "sources": [{"id": "s_1"}], "artifacts": [{"id": "a_1"}], "deliveries": []}


def by_key(snapshot, events=()):
    return {row["key"]: row for row in stage_status(snapshot, events)}


def test_a_brief_the_researcher_approved_can_put_the_design_arm_out_of_scope():
    rows = by_key(FEASIBILITY_ONLY)
    for key in ("constraints", "generation", "characterization", "screening", "shortlist",
                "formulation", "production"):
        assert rows[key]["applicable"] is False, key
        assert rows[key]["not_applicable_because"]
    # The stages that did happen still read as done.
    assert rows["scenario"]["done"] and rows["precedent"]["done"]


def test_a_gap_in_the_plan_is_never_read_as_the_researcher_not_wanting_it():
    """Three turns in, with no candidates generated, this told them generation did not apply.

    The plan is the model's own state. Reading a gap in it as the researcher's intent
    launders exactly the failure the stage list exists to catch, and it did: a thread opening
    with "我们组要做抗MRSA的抗菌肽" was reported as having nothing left to do.
    """
    rows = by_key(ASKED_FOR_PEPTIDES_GOT_NONE)
    for key in ("constraints", "generation", "characterization", "shortlist"):
        assert rows[key]["applicable"] is True, key
        assert rows[key]["done"] is False, key


def test_screening_needs_a_bar_with_a_number_in_it():
    """Every gate the screen accepts is numeric. "低血溶" is an experiment, not a threshold."""
    vague = {**FULL_DESIGN, "questions": [{"status": "answered", "payload": {"design_brief": {
        "post_generation_checks": "低血溶、盐与血清稳定性先作为后续实验，不在生成时硬编码。"}}}]}
    assert by_key(vague)["screening"]["applicable"] is False
    numeric = {**FULL_DESIGN, "questions": [{"status": "answered", "payload": {"design_brief": {
        "post_generation_checks": "预测 MIC 需低于 32 µM，选择性指数至少 10 倍。"}}}]}
    assert by_key(numeric)["screening"]["applicable"] is True


def test_evidence_outranks_scope():
    """A stage that happened is reported as having happened, whatever the plan asked for."""
    events = [{"kind": "screening.checked", "data": "{}"}]
    rows = by_key(FEASIBILITY_ONLY, events)
    assert rows["screening"]["done"] is True
    assert rows["screening"]["applicable"] is True


def test_a_full_design_still_counts_the_stages_it_asked_for():
    rows = by_key(FULL_DESIGN)
    for key in ("generation", "characterization", "shortlist", "production", "handoff",
                "formulation"):
        assert rows[key]["applicable"] is True, key


def test_an_approved_brief_without_formulation_puts_exposure_out_of_scope():
    """The approval decides it, not an empty field -- and the plan can still add."""
    scoped = {**FULL_DESIGN, "questions": [{"status": "answered", "payload": {"design_brief": {
        "deliverables": ["candidates", "evaluation"]}}}]}
    rows = by_key(scoped)
    assert rows["generation"]["applicable"] is True
    # Neither the brief nor the plan asks for formulation.
    assert rows["formulation"]["applicable"] is False
    # The brief does not promise a report, but this plan's required_outputs does: a plan that
    # adds an output is believed, a plan that omits one is not read as the researcher's intent.
    assert rows["handoff"]["applicable"] is True


def test_every_stage_reports_all_three_states():
    for row in stage_status(FULL_DESIGN, []):
        assert set(("done", "applicable", "not_applicable_because")) <= set(row)
        if row["applicable"] is False:
            assert row["not_applicable_because"] and not row["done"]


def test_a_chosen_candidate_and_a_route_put_the_formulation_back_in_scope(tmp_path):
    """Out of scope only while there is nothing to formulate.

    A run reached a plasmid preview and was told the formulation step did not apply to its
    project. It had chosen a candidate and settled a production route, which is exactly when
    "what form does this take" becomes the question that follows.
    """
    from studio.pipeline import _not_applicable
    plan = {"required_outputs": []}
    before = _not_applicable({"messages": []}, plan, set(), {"generation", "characterization"})
    after = _not_applicable({"messages": []}, plan, set(),
                            {"generation", "characterization", "shortlist", "production"})
    assert "formulation" not in after, after
    # And a handoff is out of scope only while there is nothing worth handing over.
    assert "handoff" not in after, after


def test_scope_explanations_have_both_display_languages():
    import re
    for state in (FEASIBILITY_ONLY, FULL_DESIGN, ASKED_FOR_PEPTIDES_GOT_NONE):
        for row in stage_status(state, []):
            if row['applicable'] is False:
                assert row['not_applicable_because_zh'] == row['not_applicable_because']
                assert row['not_applicable_because_en']
                assert not re.search(r'[\u4e00-\u9fff]', row['not_applicable_because_en'])
