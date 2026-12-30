import re

from studio.handoff import handoff_review, handoff_markdown
from studio.milestones import document


def test_literature_report_has_no_missing_generated_candidate_warning():
    review = handoff_review({}, [], {}, {"purpose": "Compare nisin film concepts"}, chinese=False)
    assert review["candidate_scope_applicable"] is False
    assert not document({"handoff_review": review})["open_checks"]
    assert all(not re.search(r"[\u3400-\u9fff]", row["finding"]) for row in review["checks"])
    assert not review["execution_ready"]  # Scope is not a safety/completeness approval.


def test_every_open_check_and_recorded_check_has_both_languages():
    linked = [{"kind": "evaluation", "payload": {"summary": [{"candidate_id": "A"}]}}]
    proposal = {"candidate_ids": ["A"], "production_route": "recombinant_expression"}
    review = handoff_review({}, linked, {}, proposal, chinese=False)
    for row in review["checks"]:
        assert row["finding"] == row["finding_en"]
        assert not re.search(r"[\u3400-\u9fff]", row["finding"])
        assert re.search(r"[\u3400-\u9fff]", row["finding_zh"])
    card = document({"handoff_review": review})
    assert all(row["finding_en"] and row["finding_zh"] for row in card["open_checks"])
    assert "缺少候选与原始序列的一致性记录" in handoff_markdown(review, chinese=True)
    assert "缺少候选" not in handoff_markdown(review, chinese=False)


def test_unselected_evaluated_candidates_still_have_a_scope_check():
    linked = [{"kind": "evaluation", "payload": {"summary": [{"candidate_id": "A"}]}}]
    review = handoff_review({}, linked, {}, {}, chinese=False)
    assert review["candidate_scope_applicable"] is True
    assert [row["code"] for row in review["checks"] if row["status"] == "open"] == ["candidate_scope"]


def test_english_report_receipt_and_milestone_use_english(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "isolated.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "Save my literature report in English", "start", [])
    store.start(task["id"])
    result = StudioTools(store, tid, task["id"]).call("assemble_research_report", {
        "title": "Food packaging concept",
        "sections": [{"heading": "Scope", "content": "A literature comparison; no new candidates were generated."}],
    })
    review = result["handoff_review"]
    assert all(not re.search(r"[\u3400-\u9fff]", row["finding"]) for row in review["checks"])
    assert document(result)["open_checks"] == []
