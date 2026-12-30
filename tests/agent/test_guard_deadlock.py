"""Two guards, each correct alone, that formed a cycle a live turn could not leave.

A thread opened with lab constraints, the researcher was asked for a batch size, and they
replied "先生成一批候选看看". From there prepare_candidates refused three times -- the first
generation must be approved, so call ask_researcher with a design_brief -- while ask_researcher
refused because that input need already held their answer. Told to ask and forbidden from
asking, the turn burned ninety seconds and three tool calls before the model service happened to
cut it short for an unrelated reason.
"""
import pathlib, sys, tempfile
import pytest

BRIEF = {"batch_size": 16, "length_range": [12, 24],
         "generator_constraints": "线性、偏阳离子、无 Cys，12–24 aa",
         "post_generation_checks": "创面外用与铜绿假单胞菌相关性只能事后筛，生成时无法施加。",
         "deliverables": ["candidates", "evaluation"]}
OPTIONS = [{"label": "16 条，12–24 aa", "description": "探索型小批量。"},
           {"label": "16 条，12–20 aa", "description": "更偏短一点。"}]


def answered_need(tmp_path):
    """A thread whose tracked input need already holds the researcher's reply."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "没有制备 HPLC，只能粗品；必须避开半胱氨酸。抗铜绿假单胞菌，创面外用。",
                           "req-aaaaaaa", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    tools.update_research_plan(version=1, objective="为创面外用抗铜绿假单胞菌设计首轮候选",
                              current_deliverable="确认首轮 brief", done_when="研究者确认后生成",
                              next_action="问批量与长度窗口",
                              input_needs=[{"id": "input_batch_1", "question": "首轮多少条、长度范围？",
                                            "why_it_matters": "决定生成器采样空间",
                                            "options": OPTIONS,
                                            "recommendation": "我建议 16 条，12–24 aa。"}])
    question = tools.ask_researcher("首轮想先出多少条、长度大致放在哪个范围？", "决定采样空间。", OPTIONS,
                                    decision_context="硬条件已定：无 Cys、创面外用、抗铜绿假单胞菌。",
                                    question_kind="clarification", input_id="input_batch_1",
                                    recommendation="我建议 16 条，12–24 aa。")
    follow, _ = store.submit(thread, "先生成一批候选看看。", "rep-aaaaaaa", [], question["id"])
    store.start(follow["id"])
    return store, thread, StudioTools(store, thread, follow["id"])


# Approving a specific run is a different choice from picking a window, so the options differ.
# Repeating the answered question's own labels trips a separate rule, correctly.
RELEASE_OPTIONS = [{"label": "就按这个 brief 跑", "description": "按上面写明的批量、长度和后筛条件直接开跑。"},
                   {"label": "先改一项再跑", "description": "有要调整的条件，说一句我改完再跑。"}]


def test_a_brief_releases_the_run_instead_of_being_refused(tmp_path):
    """The call the first-batch rule demands is no longer the call this rule forbids."""
    store, thread, tools = answered_need(tmp_path)
    asked = tools.ask_researcher("按这个 brief 开跑首批可以吗？", "决定首轮实际传给生成器的条件。",
                                 RELEASE_OPTIONS,
                                 decision_context="硬条件已定，下面是会真正传给生成器的内容。",
                                 question_kind="clarification",
                                 input_id="input_batch_1", recommendation="我建议直接按这个 brief 跑。",
                                 design_brief=BRIEF)
    assert asked["awaiting_user"]
    saved = (store.snapshot(thread).get("questions") or [])[-1]["payload"]
    # Asked as a new question: the answered need's id is not carried over.
    assert saved["input_id"] is None
    assert saved["design_brief"]["batch_size"] == 16


def test_a_bare_re_ask_is_still_refused_and_now_says_the_way_out(tmp_path):
    """Without a brief this is a repeat of something answered, which is what the rule is for."""
    store, thread, tools = answered_need(tmp_path)
    with pytest.raises(ValueError) as refused:
        tools.ask_researcher("首轮想先出多少条？", "决定采样空间。", OPTIONS,
                             decision_context="硬条件已定。", question_kind="clarification",
                             input_id="input_batch_1", recommendation="我建议 16 条。")
    message = str(refused.value)
    assert "already has an answer" in message
    # The old message said "reuse its stable ID", which was the thing being refused.
    assert "design_brief" in message and "reusing an answered input_id" in message
