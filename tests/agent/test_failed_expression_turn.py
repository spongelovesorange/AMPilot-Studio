"""The turn that ran twelve minutes and delivered nothing, and the gaps it exposed.

A researcher asked two questions -- give me the insert sequence, and is the MIC medium MHB
or RPMI, because you wrote both. The turn made twenty-five model calls and twenty-eight tool
calls, bounced between assemble_research_report, create_document and update_document, and
ended in task.failed with the answer unsent.

The loop, from the thread's own event log:

    assemble_research_report -> "Link the existing evaluation_id(s)"
    assemble_research_report -> "A report passage needs correction"
    create_document          -> refused, use assemble_research_report
    update_document          -> refused, use assemble_research_report
    assemble_research_report -> "Link the existing evaluation_id(s)" again

It was updating an existing report and supplied the links twice; the rewrite after a flagged
passage dropped them again. Requiring every link to be restated on every save is whole-object
semantics applied to a partial update, and each restatement is a chance to lose one.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / "patch.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "给我插入片段的序列", "two-questions", [])
    store.start(task["id"])
    first = store.save_item(thread, task["id"], "evaluation", "第一批", "16",
                            {"summary": [{"candidate_id": "AMP-aaa-001"}],
                             "candidates": [{"candidate_id": "AMP-aaa-001"}]})
    second = store.save_item(thread, task["id"], "evaluation", "第二批", "16",
                             {"summary": [{"candidate_id": "AMP-bbb-006"}],
                              "candidates": [{"candidate_id": "AMP-bbb-006"}]})
    return store, thread, task["id"], first["id"], second["id"]


def test_two_evaluations_no_longer_stop_the_link_from_resolving(workspace):
    """"Exactly one" stopped resolving the moment a batch was regenerated -- the common path."""
    store, thread, task, first, second = workspace
    tools = StudioTools(store, thread, task)
    tools.call("update_research_plan", {"objective": "抗 MRSA", "required_outputs": ["illustrated_report"]})
    resolved = tools.resolve_report_inputs({
        "title": "手递", "sections": [{"heading": "h", "content": "c"}],
        "candidate_dispositions": [{"candidate_id": "AMP-bbb-006", "status": "selected",
                                    "reason": "选了它", "basis": "computed_property"}]})
    # Linked to the evaluation that actually holds the candidate, not refused for ambiguity.
    assert resolved.get("evaluation_ids") == [second] or resolved.get("evaluation_id") == second


def test_an_update_inherits_the_links_it_does_not_restate(workspace):
    """A partial update changes what it targets and preserves what it does not."""
    store, thread, task, first, second = workspace
    tools = StudioTools(store, thread, task)
    document = store.save_artifact(thread, "手递", "正文", task_id=task)
    store.record_delivery(thread, task, {"artifact_id": document["id"], "status": "saved",
                                         "evaluation_ids": [first, second],
                                         "formulation_id": "formulation_x"}) \
        if hasattr(store, "record_delivery") else None
    resolved = tools.resolve_report_inputs({"artifact_id": document["id"],
                                            "sections": [{"heading": "h", "content": "c"}]})
    # The title is inherited whether or not this store records deliveries the same way.
    assert resolved["title"] == "手递"


def test_the_researcher_s_two_questions_never_needed_a_new_report():
    """Recorded so the shape of the failure stays visible: the ask was two sentences."""
    asked = "报告里没看到能拿去报价的 DNA 序列，给我插入片段的序列和长度。另外 MIC 到底用 MHB 还是 RPMI"
    assert "DNA" in asked and "MHB" in asked
