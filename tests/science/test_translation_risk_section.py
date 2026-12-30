"""The rendered dose/liability section, on the reading that caused it to be written.

The pig-surface thread had a measured MIC of ">128 ug/mL" while the models predicted 16 uM.
Three separate drafts of this section got that row wrong: one carried the *neighbour's*
measured MIC into the arithmetic, one dropped the measurement because it was a bound rather
than an "=", and one reported the stored HC50/MIC window that had been computed against the
prediction the bench replaced. Each of those is asserted against here.
"""
from __future__ import annotations

import pytest

from studio.reports import _translation_risk_section

MASS = 2823.5


def payload(*, measured=(("MIC", 128.0, "ug/mL", ">"),), neighbour_mic=None):
    candidate = {"candidate_id": "C1", "predictions": [
        {"model_name": "mic_rf", "task": "MIC regression", "value": 16.0, "metrics": {"spearman": 0.4}},
        {"model_name": "hc50_m", "task": "hemolysis HC50", "value": {"hc50_uM": 118.0},
         "metrics": {"spearman": 0.4}}]}
    if neighbour_mic is not None:
        candidate["neighbors"] = [{"identity_percent": 71.0, "measured_mic_um": neighbour_mic}]
    summary = {"candidate_id": "C1", "average_mass_da": MASS, "mass_da": MASS,
               "measured": [{"endpoint": endpoint, "value": value, "unit": unit, "qualifier": qualifier}
                            for endpoint, value, unit, qualifier in measured]}
    return {"summary": [summary], "candidates": [candidate]}


def test_the_researchers_own_bound_in_mass_per_volume_is_the_number_used():
    section = _translation_risk_section(payload(), ["C1"])
    assert "| 128.00 | measured bound | ≥ 0.1280 % |" in section
    # 16 uM x 2823.5 Da = 45.2 ug/mL: the prediction must not be what the row reports.
    assert "45.2" not in section


def test_a_neighbours_measurement_never_enters_the_arithmetic():
    """A measurement on a different molecule is the transfer this software forbids."""
    with_neighbour = _translation_risk_section(payload(neighbour_mic=0.63), ["C1"])
    assert "| 128.00 | measured bound |" in with_neighbour
    assert "1.23" not in with_neighbour


def test_a_measurement_in_micromolar_is_converted_not_dropped():
    section = _translation_risk_section(payload(measured=(("MIC", 32.0, "uM", "="),)), ["C1"])
    assert "| 90.35 | measured |" in section
    assert "≥" not in section.split("Anchor:")[0]


def test_without_a_measurement_the_prediction_is_used_and_labelled():
    section = _translation_risk_section(payload(measured=()), ["C1"])
    assert "| 45.18 | predicted |" in section


def test_the_selectivity_window_is_recomputed_against_the_measurement():
    """118 uM HC50 = 333.2 ug/mL over a measured 128 ug/mL is 2.6x, not the stored ratio."""
    section = _translation_risk_section(payload(), ["C1"])
    assert "narrow selectivity window (2.6 ×)" in section


def test_an_inverted_window_is_called_out_above_the_table():
    section = _translation_risk_section(payload(), ["C1"])
    assert "**Read this first** · C1" in section
    assert "Formulation does not fix an inverted window" in section


def test_a_predicted_mic_does_not_repeat_the_window_as_a_paragraph():
    """On a predicted MIC the paragraph would only restate the liabilities column."""
    section = _translation_risk_section(payload(measured=()), ["C1"])
    assert "Read this first" not in section


def test_the_anchor_and_the_caveat_are_always_carried():
    section = _translation_risk_section(payload(), ["C1"])
    assert "pexiganan" in section and "necessary and nowhere near sufficient" in section
    assert "not a verdict" in section
    assert "Pharmacokinetics, half-life, tolerated dose" in section


def test_the_chinese_section_leaves_no_english_placeholder():
    section = _translation_risk_section(payload(), ["C1"], chinese=True)
    assert "剂量可行性与体内负债" in section
    assert "实测下界" in section and "这一条要先看" in section
    for leak in ("Not available", "measured bound", "predicted", "Anchor:"):
        assert leak not in section


def test_no_candidates_renders_nothing():
    assert _translation_risk_section({"summary": [], "candidates": []}, []) == ""
