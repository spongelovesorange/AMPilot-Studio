"""The order the agent actually works in, checked against the order it declares.

A first-time user asked for sequences to evaluate and choose from, and the turn handed them
an eight-row manual on running a susceptibility test. They said it made them doubt the order
the agent works in. Auditing the thread's event log, they were right: the pipeline declares
testing conditions as the tenth stage of eleven, immediately before the handoff, and the card
was emitted at the fifth, the moment candidates were characterised.

The same audit found two refusals that produced the same result one round-trip later.
"""
from __future__ import annotations

import pytest

from studio.pipeline import STAGES
from studio.tools import StudioTools


def test_the_declared_order_puts_testing_conditions_after_the_work_it_tests():
    keys = [stage.key for stage in STAGES]
    assert keys.index("assay_conditions") > keys.index("characterization")
    assert keys.index("assay_conditions") > keys.index("shortlist")
    assert keys.index("assay_conditions") > keys.index("production")
    assert keys.index("handoff") == len(keys) - 1


def test_the_researcher_chooses_before_the_work_that_depends_on_the_choice():
    """Their own words: generate, evaluate, I look and choose, then formulation, then production."""
    keys = [stage.key for stage in STAGES]
    assert keys.index("generation") < keys.index("characterization") < keys.index("shortlist")
    assert keys.index("shortlist") < keys.index("formulation") < keys.index("production")


@pytest.mark.parametrize("field", ["post_generation_checks", "generator_constraints",
                                   "deliverables", "batch_size", "length_range"])
def test_a_design_brief_field_sent_to_the_generator_is_dropped_not_refused(field):
    """The first generation was refused on post_generation_checks and retried a minute later
    with the identical request minus that field. The refusal produced the same batch, later."""
    args = {"count": 3, "min_length": 12, "max_length": 20, "research_context": "耐药鲍曼不动杆菌",
            field: "低血溶、盐与血清稳定性"}
    clean = StudioTools.normalize_arguments("prepare_candidates", args)
    assert field not in clean
    assert clean["count"] == 3 and clean["research_context"] == "耐药鲍曼不动杆菌"
    StudioTools.validate_arguments("prepare_candidates", clean)


def test_the_generator_still_refuses_something_it_cannot_silently_fix():
    with pytest.raises(ValueError):
        StudioTools.validate_arguments("prepare_candidates", {"count": "three"})


def test_the_order_form_is_described_as_deterministic():
    """One turn called it three times with identical arguments."""
    from studio.tools import TOOL_SPECS
    spec = next(s for s in TOOL_SPECS if s["name"] == "synthesis_order_form")
    assert "deterministic" in spec["description"]
    assert "call it once" in spec["description"]
