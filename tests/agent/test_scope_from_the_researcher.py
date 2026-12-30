"""Scope is the researcher's. A deliverables list the model wrote is not their approval.

A researcher opened with anti-MRSA peptides, recombinant expression, and "溶血性必须低，因为
后面要进小鼠". The first card asked which of three routes to take; its design_brief listed
deliverables as candidates, evaluation, interactive_map and illustrated_report. They picked a
route. Formulation was never in that list, was never discussed, and the stage list reported
it as out of scope -- in a request that says a mouse is next.
"""
from __future__ import annotations

import pytest

from studio.pipeline import stage_status

BRIEF_WITHOUT_FORMULATION = [{"status": "answered", "payload": {"design_brief": {
    "deliverables": ["candidates", "evaluation", "interactive_map", "illustrated_report"]}}}]

BASE = {"plan": {"objective": "抗 MRSA 抗菌肽重组表达"},
        "research_items": [{"kind": "generation"}, {"kind": "evaluation"}],
        "sources": [{"id": "s"}], "artifacts": [], "deliveries": [],
        "questions": BRIEF_WITHOUT_FORMULATION}


def formulation_stage(messages):
    rows = {row["key"]: row for row in stage_status({**BASE, "messages": messages}, [])}
    return rows["formulation"]


@pytest.mark.parametrize("said", [
    "溶血性必须低，因为后面要进小鼠",
    "后面要做动物实验",
    "我们想做一个外用的凝胶",
    "准备做体内验证",
    "this is going in vivo next",
])
def test_their_own_words_keep_a_stage_open_that_the_brief_dropped(said):
    row = formulation_stage([{"role": "user", "text": said}])
    assert row["applicable"] is True, said
    assert row["done"] is False


def test_without_such_a_signal_the_round_s_plan_still_scopes_it_out():
    row = formulation_stage([{"role": "user", "text": "先给我看看序列，我只想知道能不能做出来"}])
    assert row["applicable"] is False
    # And it reads as this round's plan, not as something they approved.
    assert "这一轮" in row["not_applicable_because"]
    assert "你批准" not in row["not_applicable_because"]


def test_the_model_s_own_prose_is_not_read_for_this():
    """Only the researcher's messages count; an assistant turn saying 小鼠 changes nothing."""
    row = formulation_stage([{"role": "user", "text": "先给我看看序列"},
                    {"role": "assistant", "text": "后面如果要进小鼠，我们还需要做制剂评估。"}])
    assert row["applicable"] is False
