"""Where the work has got to is measured in stages someone can act on.

Testing conditions is marked actionable=False -- it is never offered as a next step -- and
the agent emits it opportunistically while evaluating, even though it sits second-to-last in
the pipeline order. A live run on the site had it done at index 10 with formulation and the
production route still open at 8 and 9, so both were classed as gaps behind the work and the
only thing "ahead" was the handoff document. The researcher was offered the write-up with
two stages of real work skipped.
"""
from studio.next_step import next_step

ORDER = ["scenario", "precedent", "constraints", "generation", "characterization",
         "screening", "shortlist", "environment", "formulation", "production",
         "assay_conditions", "handoff"]


def pipeline(done):
    return [{"key": k, "done": k in done, "applicable": True,
             "name_zh": k, "name_en": k, "gives_zh": "", "gives_en": ""} for k in ORDER]


LIVE_RUN = {"scenario", "precedent", "constraints", "generation", "characterization",
            "shortlist", "environment", "assay_conditions"}


def test_a_stage_nobody_can_act_on_does_not_move_the_frontier():
    step = next_step({}, pipeline(LIVE_RUN), chinese=True)
    assert step["key"] == "formulation", step["key"]
    assert not step.get("is_a_gap_behind_the_work")


def test_the_screen_left_behind_is_still_behind():
    """It is a real gap, and it is not what comes next."""
    step = next_step({}, pipeline(LIVE_RUN | {"formulation", "production"}), chinese=True)
    assert step["key"] == "handoff"


def test_a_genuine_early_gap_is_still_named_as_one():
    """With everything ahead finished, the gap behind is offered and said to be a gap."""
    step = next_step({}, pipeline(set(ORDER) - {"precedent"}), chinese=True)
    assert step["key"] == "precedent"
    assert step["is_a_gap_behind_the_work"] is True


def test_a_stage_offered_as_the_next_step_names_something_to_do():
    """The rule behind the flag, checked over every stage rather than the two that had it.

    A step is only a step if a turn can act on it. `closed_by` is omitted when a stage has no
    produced_by (next_step.py), so an actionable stage with neither a tool nor a question of
    its own is handed to the turn as a name and nothing else -- and what a turn does with that
    is ask another clarification, then another, while the stages behind it wait.

    That is what Use environment was. It has no produced_by: it is recorded when the
    formulation review reads the matrix, or when the testing-conditions card states it. A live
    English run reached it with the shortlist closed and stopped at 7 of 12, answering two more
    questions without closing a stage, while the production route, the formulation and the
    handoff sat behind it. Design constraints and Testing conditions were already marked
    actionable=False for exactly this reason; this stage was missed.

    Two kinds of stage legitimately have no tool. The shortlist carries a card: the act is
    asking, and the researcher's own choice closes it. Scope and Precedent are framing, where
    the act is the conversation itself -- reading the request, searching the literature -- and
    a turn needs no call named to do that. Every other actionable stage has to name a tool,
    because past framing "what do I do about this" stops having an obvious answer.
    """
    from studio.next_step import THE_STAGES_THAT_ASK
    from studio.pipeline import STAGES

    nothing_to_do = [s.key for s in STAGES
                     if s.actionable and not s.produced_by
                     and s.key not in THE_STAGES_THAT_ASK and s.phase != "framing"]
    assert not nothing_to_do, (
        "offered as a next step past framing with no tool to call and no question to ask: "
        + ", ".join(nothing_to_do))


def test_the_use_environment_is_not_offered_as_work_to_do():
    """Pinned to the live stall: with the shortlist closed, the step is the formulation."""
    from studio.pipeline import STAGE_BY_KEY
    reached_the_shortlist = {"scenario", "precedent", "constraints", "generation",
                             "characterization", "screening", "shortlist"}
    rows = [{**row, "produced_by": STAGE_BY_KEY[row["key"]].produced_by}
            for row in pipeline(reached_the_shortlist)]
    step = next_step({}, rows, chinese=False)
    assert step["key"] == "formulation", step["key"]
    assert step["closed_by"] == ["review_formulation"], "and it names the call that finishes it"
