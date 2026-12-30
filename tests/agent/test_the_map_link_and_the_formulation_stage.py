"""Three things a live round told the researcher that were not true.

The turn designed inserts for 013 and 010, opened both maps, and published
"- **013 构建预览**： 打开 013 的序列地图" -- as plain text, no link anywhere in the answer.
They said 根本都打不开. Both GenBank files existed the whole time.

In the same round the formulation review ran in the generation turn, before anything was
chosen, and saved candidate_reviews: 0 -- its own card printed 「0 条候选兼容性」 -- while the
navigator marked 制剂方案 done. They said 制剂方案也不知道放在哪儿了 就放在生成的那一步了.
"""
import json

from studio.pipeline import stage_status
from studio.reports import flatten_dead_links, repair_sequence_links

THREAD = "thread_64e49240a13a4f5e9c1b"
FILE = "file_1fa842f9e34847ab8a21"


def test_a_map_link_in_the_wrong_form_is_rewritten_rather_than_flattened():
    """The id is live and the destination is unambiguous, so it is repaired, not dropped.

    Refusing would cost a round-trip to be told to write the same id again, and flattening is
    what produced a sentence offering to open a file with nothing to click.
    """
    live = {FILE}
    for wrong in ("sequence:" + FILE, "/sequence/" + FILE, "#sequence/" + FILE, "/#sequence/" + FILE):
        text = "- [打开 013 的序列地图](" + wrong + ")"
        out = flatten_dead_links(repair_sequence_links(text, THREAD, live), live)
        assert "](/#sequence/" + THREAD + "/" + FILE + ")" in out, wrong
    # Already correct, and left alone.
    good = "[013](/#sequence/" + THREAD + "/" + FILE + ")"
    assert repair_sequence_links(good, THREAD, live) == good
    # An id this research does not hold is still flattened: inventing a link to a missing file
    # is worse than saying it in words.
    dead = "[打开 013 的序列地图](sequence:file_000000000000deadbeef)"
    assert "](" not in flatten_dead_links(repair_sequence_links(dead, THREAD, live), live)
    # Nothing that is not a sequence link is touched.
    assert repair_sequence_links("[报告](document:artifact_1)", THREAD, live) == "[报告](document:artifact_1)"


def _events(*milestones):
    return [{"kind": "research.milestone", "data": json.dumps(m)} for m in milestones]


def _snapshot(chosen=True):
    # A shortlist is part of the fixture now: the formulation stage waits for one, because a
    # formulation is designed for the peptide that was chosen. These tests are about what a
    # review with no candidate assessments records, which is a separate question.
    return {"research_items": [{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
            "plan": {"objective": "烧伤创面外用"}, "sources": [{"id": "s_1"}],
            "artifacts": ([{"id": "a_1", "content": "| AMP-1-001 | 纳入比较 | 理由 |"}] if chosen else []),
            "decisions": []}


def by_key(status):
    return {row["key"]: row for row in status}


def test_a_review_that_assessed_no_candidate_records_the_environment_not_the_plan():
    """The use environment is readable without a candidate; the formulation plan is not.

    The matrix, the exudate protease load and what a dressing polymer does to a cationic
    peptide are properties of where it goes. Which dosage form suits this peptide is not.
    """
    rows = by_key(stage_status(_snapshot(), _events({"kind": "formulation", "candidate_reviews": 0,
                                                     "assessments": []})))
    assert rows["environment"]["done"]
    assert not rows["formulation"]["done"]
    # And once it has actually reviewed one, the stage closes.
    rows = by_key(stage_status(_snapshot(), _events({"kind": "formulation", "candidate_reviews": 1,
                                                     "assessments": [{"candidate_id": "AMP-1-001"}]})))
    assert rows["formulation"]["done"] and rows["environment"]["done"]


def test_the_stage_waits_for_the_candidate_the_formulation_is_for():
    """A batch reviewed before anyone chose is information, not the plan.

    One live run reviewed all 16 candidates by attachment -- useful, costs nothing, and
    deliberately not gated, because it informs the choice -- and turned this stage green while
    the shortlist behind it was still open. That is the out-of-order navigator a researcher
    reported twice. The design brief already lists 制剂方案 as waiting on a chosen candidate;
    the stage now agrees with the card.
    """
    reviewed = {"kind": "formulation", "candidate_reviews": 16,
                "assessments": [{"candidate_id": "AMP-1-%03d" % n} for n in range(16)]}
    rows = by_key(stage_status(_snapshot(chosen=False), _events(reviewed)))
    assert rows["environment"]["done"] and not rows["formulation"]["done"]
    rows = by_key(stage_status(_snapshot(chosen=True), _events(reviewed)))
    assert rows["formulation"]["done"]


def test_a_review_that_never_says_how_many_is_left_alone():
    """Asked positively on purpose: the stage comes from research_items and the count from the
    milestone, so a review that emits no count must not be held open forever. A stage that
    silently never completes is worse than one that completes early.
    """
    rows = by_key(stage_status(_snapshot(), _events({"kind": "formulation"})))
    assert rows["formulation"]["done"]
    rows = by_key(stage_status(_snapshot(), []))
    assert rows["formulation"]["done"]


def test_an_imported_backbone_in_part_ids_is_dropped_not_fatal(tmp_path, monkeypatch):
    """The refusal that cost the researcher their plasmid map.

    A live turn imported the 1S backbone, named it correctly in backbone_id as macrolab:1S,
    and also put the attachment id it had just been handed into part_ids. That is not a
    library part, so the call was refused -- and the whole construct review went with it,
    including the construct card that is the reliable way to open a map. The turn then wrote
    the links in prose instead, in a form the renderer does not take, and they said 根本都打不开.

    The call is fully specified without part_ids, so the redundant entry is dropped.
    """
    from studio import reports
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "走 E. coli 重组表达", "req-aaaaaaa", [])
    store.start(task["id"])
    store.add_attachment(thread, "1S.MacroLab.reference.gb", "1S.gb",
                         {"bytes": 1, "format": "genbank"}, "file_9c7b03de2c37", task["id"])
    with store.connect(True) as db:
        from runtime.studio_store import encode, now, uid
        db.execute("INSERT INTO decisions(id,thread_id,title,payload,created) VALUES(?,?,?,?,?)",
                   (uid("decision"), thread, "选定候选",
                    encode({"action": "user_choice", "answer": "先推 AMP-80a35a-013"}), now()))
    seen = {}

    def fake(store_, thread_, task_, **kwargs):
        seen.update(kwargs)
        return {"construct": "ok"}

    monkeypatch.setattr(reports, "preview_construct", fake)
    result = StudioTools(store, thread, task["id"]).preview_construct(
        route="recombinant_expression", backbone_id="macrolab:1S",
        candidate_ids=["AMP-80a35a-013"], part_ids=["file_9c7b03de2c37", "bba:B0034"])
    # The library part survives; the attachment does not, and the backbone is untouched.
    assert seen["part_ids"] == ["bba:B0034"]
    assert seen["backbone_id"] == "macrolab:1S"
    assert any("attachments in this research" in r for r in result["auto_repaired"])
    # Nothing to repair, nothing added.
    plain = StudioTools(store, thread, task["id"]).preview_construct(
        route="recombinant_expression", backbone_id="macrolab:1S",
        candidate_ids=["AMP-80a35a-013"], part_ids=["bba:B0034"])
    assert "auto_repaired" not in plain


def test_an_answered_need_does_not_lend_its_question_to_a_different_one(tmp_path):
    """The card that asked a settled question with someone else's options under it.

    A live turn cited input_wound_form -- 你们想要的外用成品更接近哪一种 -- which the researcher
    had answered one turn earlier with 凝胶/水凝胶, passed no question of its own, and passed
    three options about cysteine policy. The recorded text came back and the card asked the
    settled dosage question with the cysteine options beneath it. A researcher had reported
    exactly this shape before as 问答和 agent 的回复不对齐; here the field-carrying rule produced it.
    """
    import pytest
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "烧伤创面外用，走 E. coli 重组表达", "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    # An answered need must be backed by a real user message, which is what answered it.
    said = [m for m in store.snapshot(thread)["messages"] if m.get("role") == "user"][0]["id"]
    need = {"id": "input_wound_form", "status": "answered", "source_message_id": said,
            "question": "你们想要的外用成品更接近哪一种：凝胶、敷料，还是喷涂？",
            "why_it_matters": "它决定释放方式。", "recommendation": "我建议先做凝胶。",
            "options": [{"label": "凝胶", "description": "水凝胶。"},
                        {"label": "敷料", "description": "浸润膜。"}]}
    tools.update_research_plan(version=1, objective="设计抗菌肽", work_items=[], input_needs=[need])
    others = [{"label": "严格低Cys/线性优先", "description": "只要线性肽。"},
              {"label": "允许少量含Cys", "description": "接受二硫键。"}]
    # Nothing is carried, so the missing question is reported rather than borrowed.
    with pytest.raises(ValueError, match="question"):
        tools.ask_researcher("", "", others, input_id="input_wound_form",
                             question_kind="decision", recommendation="我建议先走线性。")
    # With its own question it goes through, and the settled one is nowhere on the card.
    result = tools.ask_researcher("这批要不要允许含半胱氨酸的候选？", "它决定表达和折叠的复杂度。", others,
                                  input_id="input_wound_form", question_kind="decision",
                                  recommendation="我建议先走线性。")
    saved = (store.snapshot(thread).get("questions") or [])[-1]
    assert "半胱氨酸" in saved["title"] and "外用成品" not in saved["title"]
    assert [o["label"] for o in saved["payload"]["options"]] == [o["label"] for o in others]
    # And the model is told why nothing came back from the id it cited.
    assert any("already answered" in r for r in (result.get("auto_repaired") or [])), result


def test_an_open_need_still_lends_its_fields(tmp_path):
    """The round-trip this rule saves is real and still saved while the need is open."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w2.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "烧伤创面外用", "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    tools.update_research_plan(version=1, objective="设计抗菌肽", work_items=[], input_needs=[
        {"id": "input_wound_form", "status": "open",
         "question": "你们想要的外用成品更接近哪一种：凝胶、敷料，还是喷涂？",
         "why_it_matters": "它决定释放方式。", "recommendation": "我建议先做凝胶。",
         "options": [{"label": "凝胶", "description": "水凝胶。"},
                     {"label": "敷料", "description": "浸润膜。"}]}])
    tools.ask_researcher("", "", None, input_id="input_wound_form", question_kind="clarification")
    saved = (store.snapshot(thread).get("questions") or [])[-1]
    assert "外用成品" in saved["title"]
    assert [o["label"] for o in saved["payload"]["options"]] == ["凝胶", "敷料"]


def test_a_choice_made_by_the_option_label_counts_as_a_shortlist():
    """The card writes its options as bare tails, so that is what the answer records.

    A live researcher was offered 006 + 010 / 006 + 010 + 009 / 006 + 009, picked the first,
    and the choice was saved as a scientific decision titled "006 + 010". The shortlist stage
    stayed open, because this looked only for the full AMP-xxxxxx-NNN form: the software would
    not recognise the labels it had just written, and went on telling them 下一步：候选收窄 after
    they had narrowed it.
    """
    from studio.pipeline import _recorded_dispositions
    held = {"research_items": [{"kind": "evaluation",
                                "candidate_ids": ["AMP-6d9699-006", "AMP-6d9699-009",
                                                  "AMP-6d9699-010"]}],
            "artifacts": []}
    chose = dict(held, decisions=[{"title": "006 + 010",
                                   "payload": {"action": "user_choice", "answer": "006 + 010"}}])
    assert _recorded_dispositions(chose)
    # The full form still counts, and a revoked choice still does not.
    assert _recorded_dispositions(dict(held, decisions=[{"title": "x", "payload": {"answer": "AMP-6d9699-006"}}]))
    assert not _recorded_dispositions(dict(chose, decisions=[dict(chose["decisions"][0], revoked=1)]))
    # A question that lists every candidate is not a decision about any of them, so only what
    # they chose is read.
    asked = dict(held, decisions=[{"title": "", "payload": {
        "question": "这四条里，首轮要把哪一个带去做表达？006 / 009 / 010", "answer": "都先不选"}}])
    assert not _recorded_dispositions(asked)
    # A number that is not one of this research's candidates proves nothing.
    assert not _recorded_dispositions(dict(held, decisions=[{"title": "先做 3 个重复", "payload": {"answer": "先做 3 个重复"}}]))
