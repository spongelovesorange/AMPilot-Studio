"""A question has to say where this stands, and a progress line does not say it.

A researcher opened with: anti-MRSA peptides, BL21(DE3), pET-28a and pET-32a in hand, low
hemolysis because mice are next, no more than 30 residues, a plasmid map to order gene
synthesis from, and a direct question -- antimicrobial peptides kill the E. coli making them,
how is that handled? The entire visible answer to that was:

    已完成 3/11 个阶段，还差：设计约束、序列生成、计算表征 等 4 项

and that line was what went into decision_context. Thirty-six characters, non-empty, and it
told them nothing the progress bar above it had not already shown. The guard written for
exactly this failure tested presence, so a generated line satisfied it.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools, _WITHOUT_A_PROGRESS_LINE

DETAILED = ("我们组要做抗MRSA的抗菌肽。这次不外包合成了，太贵，我想在大肠杆菌里重组表达，BL21(DE3)，"
            "手上有pET-28a和pET-32a两个载体。溶血性必须低因为后面要进小鼠，长度别超过30个氨基酸，"
            "最后要能给我一张质粒图。我没做过抗菌肽的重组表达，听说抗菌肽会把大肠杆菌自己杀死。")

OPTIONS = [{"label": "pET-32a 优先", "description": "先用 Trx/His 压住宿主毒性。"},
           {"label": "pET-28a 加融合模块", "description": "保留 pET-28a，另配融合模块。"}]


@pytest.fixture
def workspace(tmp_path):
    store = StudioStore(tmp_path / "ctx.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, DETAILED, "detailed-opening", [])
    store.start(task["id"])
    return StudioTools(store, thread, task["id"])


def ask(tools, context):
    return tools.call("ask_researcher", {
        "question_kind": "decision", "question": "你希望我先按哪条路线做第一版构建？",
        "why_it_matters": "它决定第一版构建怎么画。", "options": OPTIONS,
        "recommendation": "我会从 pET-32a 起步。", "decision_context": context})


@pytest.mark.parametrize("line", [
    "已完成 3/11 个阶段，还差：设计约束、序列生成、计算表征 等 4 项",
    "3 of 11 stages have a result. Still missing: design constraints and 4 more",
    "已完成 11/11 个阶段；交接需要的都齐了。",
])
def test_the_progress_line_is_recognised_and_subtracted(line):
    assert _WITHOUT_A_PROGRESS_LINE.sub("", line).strip() == ""


def test_a_progress_line_no_longer_passes_for_saying_where_this_stands(workspace):
    with pytest.raises(ValueError) as caught:
        ask(workspace, "已完成 3/11 个阶段，还差：设计约束、序列生成、计算表征 等 4 项")
    assert "progress line" in str(caught.value)
    assert "decision_context" in str(caught.value)


def test_an_empty_context_is_still_refused(workspace):
    with pytest.raises(ValueError, match="decision_context"):
        ask(workspace, "")


def test_a_line_of_padding_around_the_progress_line_does_not_rescue_it(workspace):
    with pytest.raises(ValueError, match="decision_context"):
        ask(workspace, "已完成 3/11 个阶段，还差：设计约束 等 4 项。好的。")


def test_a_real_premise_is_accepted(workspace):
    """What they are owed on a first turn is the premise: which constraints were heard."""
    context = ("从你的描述里我取到的约束是：目标 MRSA、大肠杆菌 BL21(DE3) 重组表达、长度不超过 30 个"
               "残基、溶血性要低因为下一步进小鼠、最后需要一张可用于基因合成下单的质粒图。抗菌肽对宿主的"
               "毒性通常靠融合标签把它在胞内保持为无活性形式来压制，这正是下面这个选择要定的事。")
    workspace.call("ask_researcher", {
        "question_kind": "decision", "question": "你希望我先按哪条路线做第一版构建？",
        "why_it_matters": "它决定第一版构建怎么画。", "options": OPTIONS,
        "recommendation": "我会从 pET-32a 起步。", "decision_context": context})
