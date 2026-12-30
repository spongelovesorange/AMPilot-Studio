"""The loop that left a researcher without the document they asked for.

Eight turns in, they said "整理成一份东西吧，我要发给导师，也要拿着去订肽和做实验".
The turn ran five minutes and ended with: "当前障碍只在把这份已写好的报告先写入工作区".
The report existed only in a chat bubble.

The thread's own event log shows the cycle, not the chain anyone guessed at:

  update_research_plan     -> "The plan says illustrated report is saved and nothing in
                               this research holds it"
  assemble_research_report -> "Refresh update_research_plan for THIS request before saving"
  update_research_plan     -> the same refusal, five times, then the turn ended.

Neither call could succeed until the other had. The model described the report as saved
because it had in fact written it; what it had not done was save it, which was the very
thing the refusal prevented.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / "deadlock.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "整理成一份东西吧，我要发给导师。", "client", [])
    store.start(task["id"])
    return store, thread, task["id"]


def test_the_plan_records_progress_even_while_correcting_an_overstated_claim(workspace):
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    saved = tools.call("update_research_plan", {
        "objective": "耐药鲍曼不动杆菌抗菌肽首轮设计",
        "current_deliverable": "图文报告已保存，可发给导师。",
        "work_items": [{"title": "整理图文报告", "status": "completed", "note": "报告已完成"}]})
    assert saved["id"]
    assert saved["auto_repaired"]
    # The work item is reopened, so the progress display stops showing a stage that never ran.
    reopened = store.item(thread, saved["id"])["payload"]["work_items"][0]
    assert reopened["status"] == "in_progress"
    assert "已完成" not in reopened["note"]


def test_the_cycle_terminates_the_second_time_round(workspace):
    """The model retries with the same claim; the second call must also go through."""
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    first = tools.call("update_research_plan", {
        "objective": "耐药鲍曼不动杆菌抗菌肽首轮设计",
        "current_deliverable": "图文报告已保存。"})
    second = tools.call("update_research_plan", {
        "objective": "耐药鲍曼不动杆菌抗菌肽首轮设计",
        "current_deliverable": "图文报告已保存。",
        "item_id": first["id"], "version": first["version"]})
    assert second.get("id") or second.get("unchanged")


def test_a_claim_backed_by_a_real_record_is_left_exactly_as_written(workspace):
    """The guard's original purpose is intact: only an unbacked claim is rewritten."""
    store, thread, task = workspace
    store.save_item(thread, task, "formulation", "Formulation review", "2 candidates", {"schema": "x"})
    tools = StudioTools(store, thread, task)
    saved = tools.call("update_research_plan", {
        "objective": "肉表面喷涂抗菌肽", "current_deliverable": "正式制剂评审已保存；等研究者选候选。"})
    assert "auto_repaired" not in saved
    assert store.item(thread, saved["id"])["payload"]["current_deliverable"] == "正式制剂评审已保存；等研究者选候选。"


def test_an_honest_plan_is_never_touched(workspace):
    store, thread, task = workspace
    tools = StudioTools(store, thread, task)
    saved = tools.call("update_research_plan", {
        "objective": "耐药鲍曼不动杆菌抗菌肽首轮设计",
        "current_deliverable": "报告还没写，等研究者确认订哪几条。"})
    assert "auto_repaired" not in saved
