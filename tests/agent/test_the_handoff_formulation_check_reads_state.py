"""The handoff's formulation check reads a saved review, not the proposal's prose.

Every other check on that list is grounded in state: the candidate scope comes from the
saved dispositions, the predictive evidence from the linked evaluations, the DNA from the
linked construct. This one read handoff["formulation"], which is model-authored, so writing
"制剂：冻干粉" into the field was enough to mark the formulation recorded while nothing had
been assessed.

The stage list already refuses a formulation review that assessed zero candidates. The
handoff was still taking the model's word for it.
"""
from studio.handoff import handoff_review

EVAL = {"kind": "evaluation", "payload": {"summary": [
    {"candidate_id": "AMP-001", "sequence_sha256": "a" * 64,
     "predictions": {"mic": {"value": 40}}}]}}
DISPOSITIONS = {"AMP-001": {"status": "selected"}}
HANDOFF = {"candidate_ids": ["AMP-001"], "molecular_form": "linear peptide",
           "production_route": "chemical_synthesis"}


def formulation_check(linked, handoff):
    review = handoff_review({}, linked, DISPOSITIONS, handoff)
    return next(c for c in review["checks"] if c["code"] == "formulation")


def test_prose_in_the_proposal_no_longer_passes_it():
    check = formulation_check([EVAL], {**HANDOFF, "formulation": "冻干粉，trehalose 保护。"})
    assert check["status"] == "open"
    assert "保存过" in check["finding"]


def test_a_saved_review_that_assessed_a_candidate_passes_it():
    saved = {"kind": "formulation", "payload": {"assessments": [{"candidate_id": "AMP-001"}]}}
    assert formulation_check([EVAL, saved], HANDOFF)["status"] == "recorded"


def test_a_review_that_assessed_nothing_does_not_count():
    """The case the stage list already learned to withhold."""
    empty = {"kind": "formulation", "payload": {"assessments": []}}
    assert formulation_check([EVAL, empty], HANDOFF)["status"] == "open"


def test_with_nothing_handed_off_it_is_out_of_scope_rather_than_outstanding():
    review = handoff_review({}, [EVAL], {"AMP-001": {"status": "not_selected"}},
                            {"candidate_ids": []})
    check = next(c for c in review["checks"] if c["code"] == "formulation")
    assert check["status"] == "not_applicable"
