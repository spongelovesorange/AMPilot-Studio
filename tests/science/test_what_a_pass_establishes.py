"""Ranked above your line is not the same claim as meets your requirement.

A researcher's first requirement was "溶血性必须低，因为后面要进小鼠". The screen reported
13 of 16 clearing a low-hemolysis gate, on a card that also printed "HC50 基线模型的留出 R²
为 -0.0253，不能用来给安全性排序". Both statements were on the same screen. The gate passed
because the HC50 model's held-out rank correlation clears the ordering floor -- which is a
real thing, and not the thing the researcher asked about.
"""
from __future__ import annotations

import pytest

from studio.screening import what_a_pass_establishes

QUALITY = {"hc50": {"model_name": "hemopi2_hc50_external", "held_out_r2": -0.0253,
                    "held_out_rank_correlation": 0.4226},
           "mic": {"model_name": "mic_random_forest_baseline", "held_out_r2": -0.0528,
                   "held_out_rank_correlation": 0.3522}}


def by_criterion(gate, chinese=True):
    return {row["criterion"]: row for row in what_a_pass_establishes(gate, QUALITY, chinese)}


def test_a_hemolysis_gate_is_marked_a_safety_requirement():
    row = by_criterion({"min_selectivity_index": 2})["min_selectivity_index"]
    assert row["is_a_safety_requirement"] is True
    assert row["rests_on"] == ["hc50", "mic"]


def test_it_says_what_clearing_the_line_does_not_show():
    row = by_criterion({"min_selectivity_index": 2})["min_selectivity_index"]
    assert "排序" in row["means"]
    assert "这不等于它们低溶血" in row["means"]
    assert "证明不了" in row["means"]
    assert row["what_would_establish_it"] == ["实测溶血（RBC）实验"]


def test_it_names_the_model_and_the_statistic_the_decision_rested_on():
    row = by_criterion({"min_selectivity_index": 2})["min_selectivity_index"]
    assert "hemopi2_hc50_external" in row["means"]
    assert "0.4226" in row["means"]


def test_an_activity_gate_is_not_a_safety_claim_and_says_its_own_caveat():
    row = by_criterion({"max_predicted_mic_um": 32})["max_predicted_mic_um"]
    assert row["is_a_safety_requirement"] is False
    assert row["what_would_establish_it"] == []
    assert "换实验室就不可比" in row["means"]


def test_the_english_text_draws_the_same_line():
    row = by_criterion({"min_selectivity_index": 2}, chinese=False)["min_selectivity_index"]
    assert "does not mean they are low-hemolysis" in row["means"]
    assert "cannot establish that any of them is safe in a mouse" in row["means"]
    assert row["what_would_establish_it"] == ["a measured red-cell hemolysis assay"]


def test_criteria_that_rest_on_no_model_are_left_alone():
    """Length is counted from the sequence; it needs no caveat."""
    assert by_criterion({"max_length": 30}) == {}


def test_no_markup_leaks_into_text_a_card_renders_plainly():
    for chinese in (True, False):
        for row in what_a_pass_establishes({"min_selectivity_index": 2}, QUALITY, chinese):
            assert "**" not in row["means"]
