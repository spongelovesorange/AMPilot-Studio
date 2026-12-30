"""A refusal from a plan update that reads as though a question tool had been called.

One live turn called update_research_plan and was told "This question stores no options, so it
reaches the researcher as an empty text box." It rewrote its plan four times without touching the
input_needs entry at fault, then hit "Each input need requires a unique, stable nonempty id" and
invented new ids instead of reusing the one it had. Both rules were right; neither said where the
problem was.
"""
import pathlib, sys
import pytest


def plan(**over):
    base = {"version": 1, "objective": "为创面外用抗铜绿假单胞菌设计首轮候选",
            "current_deliverable": "确认首轮 brief", "done_when": "研究者确认后生成",
            "next_action": "问批量与长度窗口"}
    base.update(over)
    return base


def tools(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "抗铜绿假单胞菌，创面外用。", "req-aaaaaaa", [])
    store.start(task["id"])
    return StudioTools(store, thread, task["id"])


def test_an_optionless_need_says_it_is_an_input_needs_entry_and_which_one(tmp_path):
    with pytest.raises(ValueError) as refused:
        tools(tmp_path).update_research_plan(**plan(
            input_needs=[{"id": "input_batch_1", "question": "首轮多少条？",
                          "why_it_matters": "决定采样空间"}]))
    message = str(refused.value)
    assert "update_research_plan" in message
    assert "input_needs[input_batch_1]" in message
    # And it no longer opens as though a question tool had been called.
    assert not message.startswith("This question")


def test_the_id_rule_says_to_reuse_rather_than_invent(tmp_path):
    with pytest.raises(ValueError) as refused:
        tools(tmp_path).update_research_plan(**plan(
            input_needs=[{"id": "", "question": "首轮多少条？", "why_it_matters": "决定采样空间",
                          "options": [{"label": "16 条", "description": "小批量。"},
                                      {"label": "8 条", "description": "更快。"}],
                          "recommendation": "我建议 16 条。"}]))
    message = str(refused.value)
    assert "update_research_plan" in message
    # The live turn kept inventing ids; the rule now says the opposite explicitly.
    assert "Reuse the id" in message


def test_a_well_formed_need_is_accepted(tmp_path):
    """The reframing must not make the rules stricter than they were."""
    saved = tools(tmp_path).update_research_plan(**plan(
        input_needs=[{"id": "input_batch_1", "question": "首轮多少条、长度范围？",
                      "why_it_matters": "决定生成器采样空间",
                      "options": [{"label": "16 条，12–24 aa", "description": "探索型小批量。"},
                                  {"label": "16 条，12–20 aa", "description": "更偏短。"}],
                      "recommendation": "我建议 16 条，12–24 aa。"}]))
    assert saved
