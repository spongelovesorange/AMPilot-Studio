"""The plan the model rewrites every turn must not be what decides a report is out of date.

Driven through the interface on 2026-12-23, twice. The last turn of a complete run called

    assemble_research_report, update_research_plan

-- which is the order the engine requires: `the_previous_response_only_updated_the_plan`
refuses a bookkeeping-only round trip and tells the model to "send update_research_plan in
the SAME response as the tool that moves the work".

The plan went into the document's context fingerprint, so that second call changed it and
the report it had just produced came back as "Research changes to review". The handoff stage
stayed open -- "A document was saved. No current report has a confirmed delivery" -- and both
runs ended at 11 of 12 steps with no question pending, no next step, and nothing offered to
the researcher but a box asking what they would like to discuss.

Narrowing the fingerprint to the plan's scope fields was tried and was not enough. Read off
the ten plan versions of a live run, the model rewords that prose every turn: v10 changed
"Reuse existing batch and evaluation without regeneration" to "Reuse existing batch and
evaluation; no regeneration", and "Previously used 128 ug/mL ceiling" to "The earlier 128
ug/mL ceiling". Not one fact moved. No fingerprint over prose like that can hold still.

Nothing is lost by leaving the plan out, and these tests are the claim: what a report has to
reflect is the research, and the research is compared in its own right.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore

REPORT = "# Bench handoff\n\nThe three candidates and what to measure."
SCOPE = {"objective": "Design peptides for refrigerated whole milk.",
         "constraints": ["Length 12-48", "Low haemolysis"],
         "assumptions": [], "open_questions": []}


def thread_with_a_report(tmp_path):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design an AMP for milk spoilage", "request-id", [])
    store.start(task["id"])
    plan = store.save_item(thread, task["id"], "plan", "Milk spoilage AMPs", "objective", {
        **SCOPE, "work_items": [{"id": "report", "title": "Write the handoff", "status": "in_progress"}],
        "current_deliverable": "the illustrated report", "next_action": "assemble it",
    }, None, None)
    doc = store.save_artifact(thread, "Bench handoff", REPORT, "document", None, None, "agent", task["id"])
    return store, thread, task["id"], plan, doc


def review_of(store, thread, artifact_id):
    doc = next(a for a in store.snapshot(thread)["artifacts"] if a["id"] == artifact_id)
    return (doc.get("review") or {}).get("status"), bool(doc.get("stale"))


def test_closing_the_turns_own_ledger_leaves_the_report_current(tmp_path):
    """The live sequence: the report is written, then the plan records that it was."""
    store, thread, task, plan, doc = thread_with_a_report(tmp_path)
    assert review_of(store, thread, doc["id"]) == ("unreviewed", False), "the report starts current"

    store.save_item(thread, task, "plan", "Milk spoilage AMPs", "objective", {
        **SCOPE,
        "work_items": [{"id": "report", "title": "Write the handoff", "status": "completed"}],
        "current_deliverable": "delivered", "next_action": "await the researcher",
        "change_reason": "The illustrated report was assembled and saved.",
        "recent_changes": ["report delivered"], "delivery_task_id": task,
    }, plan["id"], plan["version"])

    assert review_of(store, thread, doc["id"]) == ("unreviewed", False), (
        "a plan update that records the turn finishing is not research changing under the report")


def test_the_same_facts_in_different_words_are_not_a_change(tmp_path):
    """What the narrower fingerprint could not survive, measured on a live run's v9 to v10."""
    store, thread, task, plan, doc = thread_with_a_report(tmp_path)
    store.save_item(thread, task, "plan", "Milk spoilage AMPs", "objective", {
        "objective": "Design peptides for whole milk held refrigerated.",
        "constraints": ["Length 12 to 48 residues", "Haemolysis kept low"],
        "assumptions": [], "open_questions": [], "work_items": [],
    }, plan["id"], plan["version"])

    assert review_of(store, thread, doc["id"]) == ("unreviewed", False)


def test_a_new_saved_analysis_still_flags_the_report(tmp_path):
    """What a report does have to reflect, and what the flag is for."""
    store, thread, task, plan, doc = thread_with_a_report(tmp_path)
    store.save_item(thread, task, "evaluation", "Candidate evaluation", "16 scored",
                    {"summary": [{"candidate_id": "AMP-abc123-001"}]}, None, None)

    status, stale = review_of(store, thread, doc["id"])
    assert status == "context_changed" and stale, "an evaluation saved after the report is real"


def test_a_recorded_decision_still_flags_the_report(tmp_path):
    store, thread, task, plan, doc = thread_with_a_report(tmp_path)
    revision = store.snapshot(thread)["thread"]["revision"]
    store.record_decision(thread, "Switch to a dry-food coating",
                          "We are changing application", "client-id", revision)

    status, stale = review_of(store, thread, doc["id"])
    assert status == "context_changed" and stale, "a decision the researcher recorded is real"


def test_the_researchers_own_next_message_still_flags_the_report(tmp_path):
    """Where a change of direction actually reaches the comparison: their words, not the
    model's restatement of them."""
    store, thread, task, plan, doc = thread_with_a_report(tmp_path)
    store.submit(thread, "Actually, make this for a dry-food coating instead.", "second-id", [])

    status, stale = review_of(store, thread, doc["id"])
    assert status == "context_changed" and stale


def test_a_baseline_written_before_this_compares_the_same_way(tmp_path):
    """`analysis_kind` was already on every record, so an older baseline filters identically
    and adding this does not reopen a document that was settled."""
    from runtime.studio_document_review import compare

    def basis(plan_print, evaluation_print):
        return {"records": [
            {"kind": "analysis", "id": "research_1", "title": "Plan",
             "fingerprint": plan_print, "analysis_kind": "plan"},
            {"kind": "analysis", "id": "research_2", "title": "Evaluation",
             "fingerprint": evaluation_print, "analysis_kind": "evaluation"}]}

    assert not compare(basis("aaa", "same"), basis("bbb", "same")), "the plan alone is not a change"
    assert compare(basis("aaa", "same"), basis("aaa", "moved")), "the evaluation is"


# NOT fixed here, and the second attempt found out why.
#
# What a live two-route run hit: the handoff stage stayed open at 11 of 12 because the
# report read "Research changes to review", listing the very constructs the researcher had
# just asked for and the report had just been rewritten to cover. The baseline is written
# only when a document is CREATED, so a reassembled report is still measured against the
# world as it stood at version 1.
#
# Two fixes were tried and both broke a guard that is right:
#   * Rebasing on every save broke test_typo_and_agent_edits_do_not_clear_changed_context:
#     a typo fix must not clear a research change the researcher has not seen.
#   * Rebasing only on assemble_research_report broke
#     test_illustrated_report_preserves_input_version_and_requires_review_after_edit, which
#     holds that an agent revision can incorporate a researcher's note but cannot record
#     human review on their behalf. That one is load-bearing: it is the difference between
#     a researcher having read a contradicting lab observation and an agent having written
#     around it.
#
# So the baseline is not the thing to change. The open question is narrower and is a
# product decision, not a bug to settle quietly: should a stage gate wait on a researcher
# review when every change listed is work the agent did in the same conversation at the
# researcher's own request, and the report already covers it? A researcher's own note is
# plainly different from the agent's own constructs. The data to tell them apart is there
# (researcher_notes against agent-written research items); whether the gate should use it
# is for the person who owns the product to say.
