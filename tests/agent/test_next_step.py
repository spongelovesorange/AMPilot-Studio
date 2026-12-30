"""What this research needs next, and what to ask for so it can happen.

The stage list said what was missing and never what to do about it, so the screening step sat
unstarted in 23 of 25 real threads: it needs a number from the researcher, and nothing ever
asked for one. Three rules from the clarification literature shape this, and each is asserted
below -- detection decoupled from execution, a question only when the answer changes what
happens next, and a question that is answerable by someone who has not done this before.
"""
from __future__ import annotations

import pytest

from studio.next_step import BATCH_WORTH_SCREENING, next_step, screening_question


class Store:
    """Just enough store to hand back one saved evaluation payload."""

    def __init__(self, payload):
        self.payload = payload

    def item(self, thread_id, item_id):
        return {"payload": self.payload}


def batch(count, best_selectivity=12.0):
    candidates, summary = [], []
    for index in range(count):
        cid = f"AMP-{index:03d}"
        mic = 5.0 + index * 4.0
        candidates.append({"candidate_id": cid, "predictions": [
            {"model_name": "mic_rf", "task": "MIC regression", "value": mic,
             "metrics": {"spearman": 0.4}},
            {"model_name": "hc50_rf", "task": "hemolysis HC50 regression",
             "value": {"hc50_uM": mic * best_selectivity}, "metrics": {"spearman": 0.42}}]})
        summary.append({"candidate_id": cid, "length": 14, "charge": 4.5})
    return {"summary": summary, "candidates": candidates,
            "model_readiness": {"models": [
                {"model_name": "mic_rf", "task": "MIC regression", "metrics": {"spearman": 0.4}},
                {"model_name": "hc50_rf", "task": "hemolysis HC50 regression",
                 "metrics": {"spearman": 0.42}}]}}


def snapshot(count):
    return {"plan": {"objective": "耐药菌抗菌肽设计",
                     "required_outputs": ["generation", "evaluation"]},
            "research_items": [{"kind": "generation", "id": "g"},
                               {"kind": "evaluation", "id": "e",
                                "candidate_ids": [f"AMP-{i:03d}" for i in range(count)]}],
            "sources": [{"id": "s"}], "artifacts": [], "deliveries": [], "questions": []}


def test_a_batch_small_enough_to_read_is_not_worth_a_question():
    """With three candidates a filter changes nothing -- all three get looked at anyway."""
    assert screening_question(snapshot(3), store=Store(batch(3)), thread_id="t") is None


def test_a_batch_large_enough_to_filter_gets_one():
    question = screening_question(snapshot(16), store=Store(batch(16)), thread_id="t")
    assert question is not None
    assert question["question"] and question["why_it_matters"]
    # Two or three, never more: this asked for at least three and a batch with candidates
    # above every ratio built five, which no card can show. See
    # tests/agent/test_a_card_this_run_authors_can_be_shown.py.
    assert 2 <= len(question["options"]) <= 3


def test_every_option_says_how_many_would_remain():
    """A threshold in the abstract has to be invented; one next to "8 of 16 clear this" is a choice."""
    question = screening_question(snapshot(16), store=Store(batch(16)), thread_id="t")
    for option in question["options"]:
        assert option["label"] and option["description"]
        assert "16" in option["description"]


def test_not_filtering_is_always_offered_as_an_answer():
    question = screening_question(snapshot(16), store=Store(batch(16)), thread_id="t")
    assert any("先不筛" in option["label"] for option in question["options"])


def test_no_option_presents_a_predicted_number_as_a_guarantee():
    question = screening_question(snapshot(16), store=Store(batch(16)), thread_id="t")
    joined = " ".join(option["description"] for option in question["options"])
    assert "不能当成安全性保证" in joined
    assert "不是绝对门槛" in joined


def test_a_threshold_is_rounded_to_something_a_person_would_type():
    question = screening_question(snapshot(16), store=Store(batch(16)), thread_id="t")
    mic_option = next(o for o in question["options"] if "MIC" in o["label"])
    number = mic_option["label"].split("≤")[1].replace("µM", "").strip()
    assert len(number.split(".")[-1]) <= 1 if "." in number else True


def test_the_next_step_is_the_first_open_stage_that_can_be_acted_on():
    step = next_step(snapshot(16), store=Store(batch(16)), thread_id="t")
    assert step["key"] == "screening"
    assert step["needs_the_researcher"] is True
    assert step["gives"]


def test_research_with_nothing_open_has_no_next_step():
    done = {**snapshot(3), "artifacts": [{"id": "a"}],
            "candidate_dispositions": {"AMP-000": {"status": "selected"}}}
    step = next_step(done, store=Store(batch(3)), thread_id="t")
    assert step is None or step["key"] != "screening"


def test_the_batch_threshold_is_one_number_shared_with_the_stage_rule():
    from studio.pipeline import BATCH_WORTH_SCREENING as from_pipeline
    assert BATCH_WORTH_SCREENING == from_pipeline
