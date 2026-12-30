"""A condition the batch was generated under is checked against what came back.

The run: a researcher who had watched linear peptides disappear from human serum in thirty
minutes asked for 40-48 aa peptides with two disulfide pairs, for recombinant expression at
gram scale. cys_bin "high" reached the generator both times it ran. What came back:

    001  47 aa  Cys x0        005  33 aa  Cys x2 at 20, 21
    002  35 aa  Cys x0        006  35 aa  Cys x0
    003  36 aa  Cys x1 at 28  007  36 aa  Cys x0
    004  32 aa  Cys x0

Four with no cysteine at all, and not one that could form a stabilising pair. The pipeline
took 003 forward, designed its expression construct, wrote the gene and handed it over -- so
the delivered peptide reproduces exactly the failure the requirement existed to prevent.

The check that should have caught it read {"none": 0, "low": 1}.get(cys_bin), which is None
for "high", so the one case where cysteine was the hard requirement was the one case verified
against nothing. The comment above it already said what was wrong: a condition nothing
verifies means nothing. It had been written for the two ceilings and not for the floor.
"""
from __future__ import annotations

import pytest

from studio.pipeline import (requirements_a_candidate_misses,
                             the_batch_missed_what_it_was_asked_for)
from studio.research import cysteine_constraint_check

# The batch as it came back, with only the cysteine positions that matter preserved.
BATCH = {
    "AMP-b2bb57-001": "K" * 47,
    "AMP-b2bb57-002": "K" * 35,
    "AMP-b2bb57-003": "K" * 27 + "C" + "K" * 8,
    "AMP-b2bb57-004": "K" * 32,
    "AMP-b2bb57-005": "K" * 19 + "CC" + "K" * 12,
    "AMP-b2bb57-006": "K" * 35,
    "AMP-b2bb57-007": "K" * 36,
}


def cysteine_check(sequence: str, cys_bin: str = "high") -> dict:
    """The shipped check, not a copy of it. A test that reimplements the rule it is testing
    passes when the rule is deleted, which is what the first version of this file did."""
    return cysteine_constraint_check(cys_bin, sequence)


def evaluated(*candidate_ids):
    return {"research_items": [{"kind": "evaluation", "payload": {"summary": [
        {"candidate_id": cid, "constraint_checks": [cysteine_check(BATCH[cid])]}
        for cid in candidate_ids]}}]}


def test_the_candidate_that_shipped_misses_the_requirement():
    missed = requirements_a_candidate_misses(evaluated(*BATCH), "AMP-b2bb57-003")
    assert missed, "003 carries one cysteine and was asked for disulfide pairs"
    assert missed[0]["constraint"] == "cysteine pairs"
    assert missed[0]["observed"] == 1 and missed[0]["requested_at_least"] == 2


def test_a_candidate_with_no_cysteine_at_all_misses_it_too():
    for cid in ("AMP-b2bb57-001", "AMP-b2bb57-002", "AMP-b2bb57-004",
                "AMP-b2bb57-006", "AMP-b2bb57-007"):
        assert requirements_a_candidate_misses(evaluated(*BATCH), cid), cid


def test_adjacent_cysteines_are_reported_rather_than_counted_as_a_pair():
    """005 has its only two cysteines side by side. A vicinal disulfide is an eight-membered
    ring -- strained, rare, and not what stabilises a scaffold -- so it is marked and its
    positions given, not rejected and not silently counted as the requirement met."""
    check = cysteine_check(BATCH["AMP-b2bb57-005"])
    assert check["status"] == "marginal"
    assert check["positions"] == [20, 21]


def test_a_real_pair_passes():
    """The first batch's single candidate had cysteines at 19 and 32 and was discarded when
    the length window was widened -- the one that came closest to the requirement."""
    check = cysteine_check("K" * 18 + "C" + "K" * 12 + "C" + "K" * 13)
    assert check["status"] == "pass" and check["possible_pairs"] == 1


def test_a_batch_where_no_candidate_meets_it_is_its_own_finding():
    """One candidate failing is a candidate to drop. Every candidate failing is the generator
    not serving the request, and the researcher is owed that sentence instead of a shortlist
    drawn from a batch that cannot meet their requirement."""
    only_the_empty = evaluated("AMP-b2bb57-001", "AMP-b2bb57-002", "AMP-b2bb57-004")
    missed = the_batch_missed_what_it_was_asked_for(only_the_empty)
    assert missed and missed[0]["constraint"] == "cysteine pairs"
    assert missed[0]["candidates"] == 3


def test_a_batch_with_one_good_candidate_is_not_a_batch_level_finding():
    mixed = evaluated("AMP-b2bb57-003", "AMP-b2bb57-005")
    assert the_batch_missed_what_it_was_asked_for(mixed) == []


# --- And the work that commits to a candidate stops on it ------------------------------

def a_run_that_asked_for_disulfides(tmp_path):
    """The batch on file, with 003 chosen, as the run had it before building the construct."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "40-48 aa，带两对二硫键，走大肠杆菌重组表达", "request", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "generation", "Candidate generation", "7 candidates",
                    {"candidates": [{"candidate_id": c, "sequence": s} for c, s in BATCH.items()]})
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "7 candidates",
                    {"summary": [{"candidate_id": c, "constraint_checks": [cysteine_check(s)]}
                                 for c, s in BATCH.items()]})
    store.record_decision(thread, "先用哪条", "就用 AMP-b2bb57-003 继续", "chose-003",
                          store.snapshot(thread)["thread"]["revision"])
    later, _ = store.submit(thread, "继续", "after", [])
    store.start(later["id"])
    return StudioTools(store, thread, later["id"])


def test_the_construct_is_held_until_the_researcher_sees_the_mismatch(tmp_path):
    """Through preview_construct itself, not the helper it calls: removing the call site is
    the regression this has to catch."""
    tools = a_run_that_asked_for_disulfides(tmp_path)
    with pytest.raises(ValueError) as raised:
        tools.preview_construct(route="recombinant_expression",
                                candidate_ids=["AMP-b2bb57-003"], backbone_id="macrolab:1S")
    said = str(raised.value)
    assert "cysteine pairs" in said
    assert "ask_researcher" in said, "it has to say how the researcher decides this"


def test_the_insert_design_is_held_too(tmp_path):
    tools = a_run_that_asked_for_disulfides(tmp_path)
    with pytest.raises(ValueError) as raised:
        tools.design_expression_insert(attachment_id="file_x", candidate_id="AMP-b2bb57-003",
                                       backbone_attachment_id="file_b")
    assert "cysteine pairs" in str(raised.value)


def test_a_candidate_that_meets_its_conditions_is_not_held(tmp_path):
    tools = a_run_that_asked_for_disulfides(tmp_path)
    tools._a_requirement_this_candidate_misses([], "A construct review")


def exception_card(tools, *, candidate="AMP-b2bb57-003", constraint="cysteine pairs"):
    from studio.requirement_exceptions import prepare_options
    options = prepare_options(tools.store.snapshot(tools.thread_id), [
        {"label": "Keep as an explicit exception", "description": "An exploratory comparison only.",
         "requirement_exceptions": [{"candidate_id": candidate, "constraint": constraint}]},
        {"label": "Regenerate instead", "description": "Keep the original requirement."}],
        "decision", lambda ident: tools.store.item(tools.thread_id, ident)["payload"])
    return tools.store.ask_question(tools.thread_id, tools.task_id, "Accept the mismatch?",
        "The candidate does not meet the cysteine requirement.", options, question_kind="decision")


def test_explicit_exception_allows_planning_without_rewriting_the_requirement(tmp_path):
    tools = a_run_that_asked_for_disulfides(tmp_path)
    card = exception_card(tools)
    assert "AMP-b2bb57-003: cysteine pairs" in card["options"][0]["description"]
    tools.store.submit(tools.thread_id, card["options"][0]["label"], "accept-exception", [], card["id"])
    tools._a_requirement_this_candidate_misses(["AMP-b2bb57-003"], "Order")
    snapshot = tools.store.snapshot(tools.thread_id)
    load = lambda ident: tools.store.item(tools.thread_id, ident)["payload"]
    assert requirements_a_candidate_misses(snapshot, "AMP-b2bb57-003", load=load)
    # The approval is for this candidate only.
    with pytest.raises(ValueError, match="cysteine pairs"):
        tools._a_requirement_this_candidate_misses(["AMP-b2bb57-001"], "Order")


@pytest.mark.parametrize("answer", [None, "Regenerate instead", "Keep as an explicit exception, but not yet"])
def test_proposed_declined_or_edited_exception_is_not_approval(tmp_path, answer):
    tools = a_run_that_asked_for_disulfides(tmp_path)
    card = exception_card(tools)
    if answer:
        tools.store.submit(tools.thread_id, answer, "not-approved", [], card["id"])
    with pytest.raises(ValueError, match="cysteine pairs"):
        tools._a_requirement_this_candidate_misses(["AMP-b2bb57-003"], "Order")


def test_revoked_exception_and_changed_evaluation_do_not_grant_permission(tmp_path):
    from studio.requirement_exceptions import approved
    tools = a_run_that_asked_for_disulfides(tmp_path)
    card = exception_card(tools)
    tools.store.submit(tools.thread_id, card["options"][0]["label"], "accept-exception", [], card["id"])
    snapshot = tools.store.snapshot(tools.thread_id)
    check = cysteine_check(BATCH["AMP-b2bb57-003"])
    assert approved(snapshot, "AMP-b2bb57-003", check)
    assert not approved(snapshot, "AMP-b2bb57-003", {**check, "requested_at_least": 3})
    for decision in snapshot["decisions"]:
        if decision["payload"].get("question_id") == card["id"]:
            decision["revoked"] = True
    assert not approved(snapshot, "AMP-b2bb57-003", check)


def test_exception_cannot_name_a_different_or_uncomputed_requirement(tmp_path):
    tools = a_run_that_asked_for_disulfides(tmp_path)
    with pytest.raises(ValueError, match="No saved mismatch"):
        exception_card(tools, constraint="measured safety")
