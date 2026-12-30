"""Six findings from the CRKP run, each asserted on the numbers that produced it."""
from __future__ import annotations

import pytest

from amp.bench.assay_conditions import condition_set, prescribed_against_the_table
from studio.descriptors import AXES
from studio.milestones import _off_constraint
from studio.screening import gap_against_the_model_error, what_a_pass_establishes

QUALITY = {"mic": {"model_name": "mic_klebsiella_pneumoniae_random_forest_baseline",
                   "held_out_r2": 0.2336, "held_out_rank_correlation": 0.5149, "mae": 40.2483},
           "hc50": {"model_name": "hemopi2_hc50_external",
                    "held_out_r2": -0.0253, "held_out_rank_correlation": 0.4226, "mae": 17.05}}


def test_a_threshold_inside_the_model_error_is_named_before_another_round():
    """16 uM asked, 18.2 reached, and the model's own mean absolute error is 40.2."""
    rows = [{"predicted_mic_um": value} for value in (18.22, 20.76, 21.52, 76.5)]
    found = gap_against_the_model_error({"max_predicted_mic_um": 16}, QUALITY, rows)
    assert len(found) == 1
    assert found[0]["gap"] == pytest.approx(2.22, abs=0.01)
    assert found[0]["model_mean_absolute_error"] == pytest.approx(40.2483)
    assert "追的是模型的噪声" in found[0]["reading"]
    assert "把它测出来" in found[0]["reading"]


def test_a_gap_larger_than_the_error_is_left_alone():
    """Chasing a real difference is not chasing noise."""
    rows = [{"predicted_mic_um": 120.0}]
    assert gap_against_the_model_error({"max_predicted_mic_um": 16}, QUALITY, rows) == []


def test_a_threshold_already_met_says_nothing():
    rows = [{"predicted_mic_um": 12.0}]
    assert gap_against_the_model_error({"max_predicted_mic_um": 16}, QUALITY, rows) == []


def test_a_card_where_nothing_passed_does_not_say_clearing_the_line():
    """"16 条里没有一条通过" followed by "清过这条线，说明…" is not a sentence about anything."""
    none_pass = what_a_pass_establishes({"min_selectivity_index": 2}, QUALITY, True, verdict="none_pass")[0]
    assert "清过这条线" not in none_pass["means"]
    assert "没有候选清过它" in none_pass["means"]
    # The point it was making still has to land.
    assert "证明不了任何一条在小鼠身上安全" in none_pass["means"]
    some_pass = what_a_pass_establishes({"min_selectivity_index": 2}, QUALITY, True, verdict="some_pass")[0]
    assert "清过这条线" in some_pass["means"]


def test_candidates_that_missed_the_constraint_reach_the_card():
    """The check ran, wrote its verdict into the evaluation, and the verdict stayed there."""
    summary = [{"candidate_id": "AMP-ecbdc9-004",
                "constraint_checks": [{"constraint": "charge direction", "status": "mismatch"}]},
               {"candidate_id": "AMP-ecbdc9-002",
                "constraint_checks": [{"constraint": "charge direction", "status": "marginal"}]},
               {"candidate_id": "AMP-ecbdc9-010",
                "constraint_checks": [{"constraint": "charge direction", "status": "pass"}]}]
    off = _off_constraint({"summary": summary})
    assert off["charge direction"]["mismatch"] == ["AMP-ecbdc9-004"]
    assert off["charge direction"]["marginal"] == ["AMP-ecbdc9-002"]
    assert "pass" not in off["charge direction"]


def test_a_batch_that_met_its_constraints_adds_nothing_to_the_card():
    assert _off_constraint({"summary": [{"candidate_id": "X", "constraint_checks": [
        {"constraint": "charge direction", "status": "pass"}]}]}) is None


def test_prescribing_the_routine_practice_is_caught_against_the_table():
    """One deliverable said MHB in its experiment block and "not MHB" in its table."""
    conditions = condition_set().conditions
    caught = prescribed_against_the_table("读数：MHB 肉汤微量稀释，37°C，18 h，96 孔板。", conditions)
    assert [c.key for c in caught] == ["medium"]


@pytest.mark.parametrize("text", [
    "MIC 建议先按 peptide practice 做：RPMI-1640，或用阴离子交换柱处理过的 MHB，37°C，18 h。",
    "| 培养基 | Mueller-Hinton 肉汤（MHB） | RPMI-1640，或经阴离子交换柱处理过的 MHB | 标准 MHB 测出的 MIC 偏高 3 到 >20 倍。|",
])
def test_naming_the_routine_practice_while_correcting_it_is_not_prescribing_it(text):
    assert prescribed_against_the_table(text, condition_set().conditions) == []


def neighbours(*pairs):
    return {"candidate_id": "C", "neighbors": [
        {"name": f"N{i}", "identity_percent": identity,
         "measured": {"wet_lab_measured": True, "lowest_reported_mic_um": mic, "organisms_tested": 3}}
        for i, (mic, identity) in enumerate(pairs)]}


def spread_row(candidate):
    builder = dict((key, fn) for key, _title, fn in AXES)["neighbour_evidence"]
    return next((row for row in builder(candidate, {}, {})
                 if row["name"] == "neighbour_measured_mic_spread"), None)


def test_neighbours_agreeing_at_real_identity_are_reported_not_ignored():
    """Three at 53-60% identity all measuring about 165 uM, and the rule used to say nothing."""
    row = spread_row(neighbours((167.9, 60.0), (169.5, 53.3), (161.9, 53.3)))
    assert row is not None
    assert "independent neighbours agreeing" in row["note"]
    assert "structural family" in row["note"]


def test_agreement_below_real_identity_is_still_not_a_signal():
    assert spread_row(neighbours((167.9, 40.0), (169.5, 41.0), (161.9, 42.0))) is None


def test_two_neighbours_agreeing_are_not_enough_to_call_it_convergent():
    assert spread_row(neighbours((12.0, 60.0), (12.5, 58.0))) is None
