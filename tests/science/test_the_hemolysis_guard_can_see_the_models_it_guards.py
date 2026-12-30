"""The safety guard that compares hemolysis models could only see one of them.

Driven through the web interface on 2026-10-16: a researcher asked for MRSA-active
peptides for a topical wound formulation, the run generated and evaluated 16 candidates,
and `model_disagreement` came back "Not enough independent models" on all 16. It was not.
Every candidate carried a Macrel hemolysis call beside the baseline's own, and nine of
them -- including AMP-5ca4ef-012, the candidate the run went on to recommend, build a
construct for and schedule wet-lab work around -- had a spread above the HIGH threshold.

The guard was correct. It was reading `hemolysis_probability`; Macrel emits
`hemolytic_probability`. One word, and the second opinion was dropped on every candidate
of every run since the model was added.

It survived because its test fed it `{"risk": 0.1}` -- a shape no real producer emits.
These tests use the shapes recorded in the live run instead, quoted verbatim.
"""
from __future__ import annotations

import pytest

from amp.analysis.candidate_evidence_dossier import build_model_disagreement


def record(model_id, value, task="hemolysis", status="computed"):
    return {"model_id": model_id, "task": task, "status": status,
            "display_label": task, "output_value": value}


# The four records AMP-5ca4ef-012 actually carried, verbatim from the saved evaluation.
LEAD_RECORDS = [
    record("hc50_random_forest_baseline", {"risk": 0.5308, "hc50_uM": 93.8398},
           task="hemolysis HC50 regression baseline"),
    record("hemolysis_percent_random_forest_baseline",
           {"at_25_uM": 20.32, "at_50_uM": 20.32, "at_100_uM": 20.32},
           task="hemolysis percent at a stated concentration"),
    record("hemopi2_hc50_external", {"hc50_uM": 87.943},
           task="hemolysis HC50 regression (external program HemoPI2 2.0)"),
    record("macrel_amp_classifier_external",
           {"amp_probability": 0.782, "is_amp": True, "amp_family": "CDP",
            "hemolytic_probability": 0.941},
           task="AMP probability (antimicrobial / not) and hemolysis classification"),
]


def test_macrels_hemolysis_call_is_counted_as_a_second_opinion():
    result = build_model_disagreement(LEAD_RECORDS)
    assert result["model_count"] >= 2, (
        "Macrel spells it hemolytic_probability; reading only hemolysis_probability left "
        "the baseline talking to itself on every candidate of every run")
    seen = {m["model_id"] for m in result["models"]}
    assert "macrel_amp_classifier_external" in seen
    assert "hc50_random_forest_baseline" in seen


def test_the_lead_candidate_that_shipped_unflagged_now_raises_the_high_warning():
    result = build_model_disagreement(LEAD_RECORDS)
    assert result["status"] == "MODEL_DISAGREEMENT", (
        "0.5308 against 0.941 is a 0.41 spread, past the 0.35 the function itself calls "
        "HIGH; this candidate was recommended to the researcher instead")
    assert result["spread"] == pytest.approx(0.4102, abs=1e-3)
    assert "do not confirm or reject" in result["interpretation"]


def test_an_hc50_and_a_percent_series_that_cannot_both_be_true_are_called_out():
    """HC50 is the half-lysis concentration, so under 50% above it is not a near miss."""
    result = build_model_disagreement(LEAD_RECORDS)
    assert result.get("contradictions"), "HC50 93.84 uM beside 20.32% at 100 uM is impossible"
    said = " ".join(result["contradictions"])
    assert "93.8" in said and "100" in said and "20.3" in said


def test_one_model_contradicting_itself_is_reported_without_a_second_model():
    """AMP-5ca4ef-009's shape: an HC50 and a series, and no Macrel call at all."""
    result = build_model_disagreement([
        record("hc50_random_forest_baseline", {"hc50_uM": 47.9},
               task="hemolysis HC50 regression baseline"),
        record("hemolysis_percent_random_forest_baseline",
               {"at_50_uM": 22.72, "at_100_uM": 22.72},
               task="hemolysis percent at a stated concentration"),
    ])
    assert result["status"] == "MODEL_DISAGREEMENT"
    assert result.get("contradictions")
    assert "Measure hemolysis" in result["wetlab_priority"]


def test_a_consistent_pair_is_left_alone():
    """AMP-5ca4ef-002's numbers: HC50 264 uM, 9.55% at 100 uM. Nothing wrong with that."""
    result = build_model_disagreement([
        record("hc50_random_forest_baseline", {"risk": 0.0, "hc50_uM": 264.2536},
               task="hemolysis HC50 regression baseline"),
        record("hemolysis_percent_random_forest_baseline",
               {"at_25_uM": 9.33, "at_50_uM": 9.33, "at_100_uM": 9.55},
               task="hemolysis percent at a stated concentration"),
    ])
    assert not result.get("contradictions"), (
        "9.55% at 100 uM is exactly what an HC50 of 264 uM predicts; flagging it would "
        "make the warning worthless")


def test_a_single_model_with_nothing_to_compare_still_says_so():
    result = build_model_disagreement([
        record("hc50_random_forest_baseline", {"risk": 0.2}, task="hemolysis risk"),
    ])
    assert result["status"] == "not_enough_models"
    assert result["model_count"] == 1


def test_agreeing_models_are_not_escalated():
    result = build_model_disagreement([
        record("hc50_random_forest_baseline", {"risk": 0.20}, task="hemolysis risk"),
        record("macrel_amp_classifier_external", {"hemolytic_probability": 0.26},
               task="hemolysis classification"),
    ])
    assert result["status"] == "model_comparison_available"
    assert result["spread"] == pytest.approx(0.06, abs=1e-6)
