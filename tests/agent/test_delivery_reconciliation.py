"""A completion review has to name the gap, not point at a field.

A live turn declared illustrated_report, read the report it had saved on an earlier
turn, updated the plan three times and never re-saved. The review told it to
"inspect missing_declared_outputs and document_delivery_receipts first" -- a pointer,
not a fact -- and said nothing about the document already sitting in the thread. The
turn failed with "promised outputs not saved: illustrated_report" for a deliverable
the researcher could already open.

The gate itself is right: a promise made for this turn must be met on this turn, or
withdrawn. What was missing was telling the agent which of the two to do.
"""
import json

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner, missing_declared_outputs


def test_the_review_names_the_unsaved_output_and_the_existing_document(tmp_path):
    store = StudioStore(tmp_path / "delivery.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Take the gate to a real assay.", "client-delivery", [])
    reviews = []

    class Engine:
        def __init__(self):
            self.runs = 0

        def run(self, messages, specs, invoke, answer, progress, active, config):
            self.runs += 1
            if self.runs == 1:
                invoke("update_research_plan", {"objective": "Handoff",
                                                "work_items": [{"id": "w1", "title": "Update the draft",
                                                                "status": "in_progress"}],
                                                "required_outputs": ["illustrated_report"]})
            else:
                reviews.append([m["content"] for m in messages if m["role"] == "system"][-2:])
            answer("The existing draft still stands.", True)

    StudioRunner(store, engine_factory=Engine).run(thread, task["id"])
    assert reviews, "the completion review should have run"
    text = "\n".join(reviews[0])
    # The missing output is stated, not referred to.
    assert "outputs_you_declared_but_have_not_saved_this_turn" in text
    assert "illustrated_report" in text
    # And both legitimate resolutions are spelled out.
    assert "update_document" in text and "drop that entry from required_outputs" in text
    assert "EARLIER turn does not satisfy" in text
    # Withdrawing the promise is not a licence to claim the work anyway. A live turn
    # dropped the entry and then told the researcher the change had been written into
    # the document; the document was untouched.
    assert "UNCHANGED" in text
    assert "Claim an update only when you actually called update_document" in text


def test_an_earlier_document_still_does_not_satisfy_this_turns_promise(tmp_path):
    """Asked for the write-up and pointed at last time's document.

    The bar is unchanged for the case this guards: when the researcher's own latest message
    asks for a document, a report delivered in an earlier turn does not discharge it. What
    did change is the turn that asks nothing of the kind -- see
    test_a_narrow_question_does_not_fail_the_turn -- where re-declaring a report the plan
    carried forward used to fail a turn that had answered correctly.
    """
    snapshot = {"plan": {"delivery_task_id": "task_now", "required_outputs": ["illustrated_report"]},
                "research_items": [], "attachments": [], "map_views": [],
                "messages": [{"role": "user", "text": "帮我把这些写成一份交接文档"}],
                "deliveries": [{"task_id": "task_earlier", "status": "saved",
                                "delivery_kind": "illustrated_report", "artifact_id": "doc_1"}]}
    assert missing_declared_outputs(snapshot) == ["illustrated_report"]
    snapshot["deliveries"].append({"task_id": "task_now", "status": "saved",
                                   "delivery_kind": "illustrated_report", "artifact_id": "doc_1"})
    assert missing_declared_outputs(snapshot) == []
