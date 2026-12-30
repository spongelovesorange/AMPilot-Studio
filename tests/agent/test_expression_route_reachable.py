"""The recombinant route ran its whole chain and delivered nothing.

A thread asked for a 60-residue peptide expressed in E. coli, with a downloadable GenBank. It
searched the vector catalog, imported 1S offline, designed the insert, tried to show the map and
tried to assemble the report -- and saved no document at all. Three separate refusals, each
correct on its own terms, between the work and the deliverable.
"""
import pathlib, sys
import pytest

from studio.tools import StudioTools

PICK = [{"label": "AMP-3785f0-005", "description": "净电荷最高，疏水面最完整。"},
        {"label": "AMP-3785f0-002", "description": "更短，合成更省。"}]
EARLIER = [{"label": "8 条，55–60 aa", "description": "探索型小批量。"},
           {"label": "16 条，55–60 aa", "description": "覆盖更广。"}]


def tools(tmp_path, answered_options=EARLIER):
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "60 aa 长链抗菌肽，抗铜绿假单胞菌，走大肠杆菌重组表达。", "req-aaaaaaa", [])
    store.start(task["id"])
    first = StudioTools(store, thread, task["id"])
    first.update_research_plan(version=1, objective="为 55–60 aa 重组表达候选建立首批设计",
                              current_deliverable="确认首批 brief", done_when="研究者确认后生成",
                              next_action="问批量",
                              input_needs=[{"id": "need_batch", "question": "首批多少条？",
                                            "why_it_matters": "决定采样空间",
                                            "options": answered_options,
                                            "recommendation": "我建议 8 条。"}])
    question = first.ask_researcher("首批多少条？", "决定采样空间。", answered_options,
                                    decision_context="长度窗已定。", question_kind="clarification",
                                    input_id="need_batch", recommendation="我建议 8 条。")
    reply, _ = store.submit(thread, "挑一条，然后设计表达载体插入片段。", "rep-aaaaaaa", [], question["id"])
    store.start(reply["id"])
    return store, thread, StudioTools(store, thread, reply["id"])


def test_a_candidate_choice_is_not_a_repeat_of_an_answered_batch_question(tmp_path):
    """design_expression_insert says to ask with the candidate IDs in the options; this rule
    refused three times because the tracked need still held their earlier reply."""
    store, thread, agent = tools(tmp_path)
    asked = agent.ask_researcher("这两条里你要哪一条去做构建？", "决定拿哪条去表达。", PICK,
                                 decision_context="两条的数字都在上面。", question_kind="decision",
                                 input_id="need_batch", recommendation="我会先拿 005。")
    assert asked["awaiting_user"]
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]
    assert saved["input_id"] is None
    assert [o["label"] for o in saved["options"]] == [o["label"] for o in PICK]


def test_the_same_choice_reworded_is_still_refused(tmp_path):
    """Identical options are a re-ask, which is what the rule exists for."""
    store, thread, agent = tools(tmp_path)
    with pytest.raises(ValueError, match="already has an answer"):
        agent.ask_researcher("首批到底多少条？", "决定采样空间。", EARLIER,
                            decision_context="还是这个问题。", question_kind="clarification",
                            input_id="need_batch", recommendation="我建议 8 条。")


def test_handoff_fields_sent_to_the_report_are_moved_not_refused():
    """purpose, molecular_form and production_route belong inside handoff; the schema rejected
    the whole call and the run that had already designed an insert delivered nothing."""
    for field in ("purpose", "molecular_form", "production_route", "formulation", "experiments"):
        assert field in StudioTools.FOREIGN_FIELDS["assemble_research_report"]


def test_a_missing_sequence_map_lists_what_the_thread_holds(tmp_path):
    """The model spliced one real attachment id's prefix onto another's suffix and got a bare
    "Record not found" twice."""
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "走重组表达。", "req-aaaaaaa", [])
    store.start(task["id"])
    with pytest.raises(ValueError) as refused:
        StudioTools(store, thread, task["id"]).open_sequence_map("file_doesnotexist0000")
    message = str(refused.value)
    assert "import_sequence_reference" in message
    assert "not a research item, figure or candidate id" in message
    assert "no attachments yet" in message
