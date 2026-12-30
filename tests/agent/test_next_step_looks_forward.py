"""The next step after a construct preview is not the literature search nobody did.

A run generated, evaluated, screened, shortlisted, chose a production route, opened a vector map
and got the testing-conditions card -- and was told its next step was 先例调研, the second stage,
because that was the first gap in the list. Meanwhile the formulation and the handoff, the two
things that genuinely came next, were both struck through as out of scope, and the offer to write
any of it up could not fire because it only ran when nothing at all was pending.
"""
import pathlib, sys

from studio.next_step import next_step
from studio.pipeline import STAGES


def stages(done, not_applicable=()):
    return [{"key": s.key, "name_zh": s.name_zh, "name_en": s.name_en,
             "gives_zh": s.gives_zh, "gives_en": s.gives_en,
             "done": s.key in done, "applicable": s.key not in not_applicable,
             "not_applicable_because": "", "evidence": "", "needed_for_handoff": s.needed_for_handoff}
            for s in STAGES]


# Exactly what that run held: everything but the literature search, the formulation and the handoff.
REACHED_A_CONSTRUCT = {"scenario", "constraints", "generation", "characterization",
                       "screening", "shortlist", "environment", "production", "assay_conditions"}


def test_a_gap_behind_the_work_is_not_offered_as_the_next_step():
    step = next_step({}, stages(REACHED_A_CONSTRUCT), chinese=True)
    assert step["key"] != "precedent"
    assert step["key"] in {"handoff", "formulation"}


def test_a_gap_is_named_as_a_gap_when_it_is_all_that_is_left():
    """Only the literature search outstanding, and everything after it done."""
    step = next_step({}, stages(set(s.key for s in STAGES) - {"precedent"}), chinese=True)
    assert step["key"] == "precedent"
    assert step["is_a_gap_behind_the_work"]
    assert "不是接下来要做的事" in step["gap_note_zh"]


def test_a_real_next_step_is_not_labelled_a_gap():
    step = next_step({}, stages({"scenario", "precedent", "constraints"}), chinese=True)
    assert step["key"] == "generation"
    assert not step.get("is_a_gap_behind_the_work")


def test_a_handoff_that_exists_needs_no_offer():
    """Every stage done means a document was saved, and there is nothing left to propose."""
    done = stages(set(s.key for s in STAGES))
    assert next_step({"artifacts": [{"id": "doc"}]}, done, chinese=True) is None


def test_everything_done_but_nothing_written_still_offers():
    """The fixture the first version of this test got wrong: all stages done and no document is
    not a finished research, it is one whose work never left the conversation."""
    step = next_step({}, stages(set(s.key for s in STAGES)), chinese=True)
    assert step["kind"] == "offer"
    assert step["not_a_completion_claim"]
