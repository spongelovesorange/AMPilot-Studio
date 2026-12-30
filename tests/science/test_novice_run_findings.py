"""Three presentation failures from a first-time user's run, each now computed.

A researcher with one plate reader, an incubator, and the budget to synthesise exactly three
peptides was shown three candidates for drug-resistant A. baumannii. Everything below was
technically disclosed somewhere on the page and still pointed the decision the wrong way.
"""
from __future__ import annotations

import pytest

from amp.bench.assay_conditions import condition_set
from studio.descriptors import AXES

AXIS = {key: builder for key, _title, builder in AXES}


def candidate_with_hemolysis(at_50, at_100, hc50=320.37, r2=-0.0253):
    return {"candidate_id": "C1", "predictions": [
        {"model_name": "mic_rf", "task": "MIC regression", "value": 17.77, "metrics": {"r2": -0.02}},
        {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression",
         "value": {"hc50_uM": hc50}, "metrics": {"r2": r2}},
        {"model_name": "hemolysis_percent_random_forest_baseline", "task": "hemolysis percent",
         "value": {"at_50_uM": at_50, "at_100_uM": at_100}, "metrics": {"r2": 0.1}}]}


def endpoint(candidate, name):
    return next((row for row in AXIS["endpoints"](candidate, {}, {}) if row["name"] == name), None)


def test_the_held_out_r2_travels_on_the_hc50_figure_not_in_a_footnote():
    """The card headlined "HC50 320.4 uM" with the R2 in small print underneath."""
    note = endpoint(candidate_with_hemolysis(6.33, 6.41), "predicted_hc50")["note"]
    assert note.startswith("Held-out R2 -0.0253")
    assert "cannot rank safety" in note


def test_a_hemolysis_model_that_ignores_concentration_is_named_as_such():
    """6.33 % to 6.41 % for a doubled concentration is not a response."""
    candidate = candidate_with_hemolysis(6.33, 6.41)
    response = endpoint(candidate, "hemolysis_response_to_doubling")
    assert response["value"] == pytest.approx(0.08, abs=0.001)
    assert "not responding to concentration" in response["note"]
    assert "not even the ordering" in endpoint(candidate, "predicted_hc50")["note"]
    assert "not a safety margin" in endpoint(candidate, "selectivity_hc50_over_mic")["note"]


def test_a_model_that_does_respond_is_left_alone():
    candidate = candidate_with_hemolysis(6.0, 48.0, r2=0.42)
    assert endpoint(candidate, "hemolysis_response_to_doubling")["value"] == pytest.approx(42.0)
    note = endpoint(candidate, "predicted_hc50")["note"]
    assert "Held-out R2 0.42" in note
    assert "not even the ordering" not in note
    assert "not a safety margin" not in endpoint(candidate, "selectivity_hc50_over_mic")["note"]


def neighbours(*mics, identity=42.9):
    return {"candidate_id": "C1", "neighbors": [
        {"name": f"N{i}", "identity_percent": identity,
         "measured": {"wet_lab_measured": True, "lowest_reported_mic_um": mic,
                      "organisms_tested": 3, "lowest_mic_organism": "E. coli"}}
        for i, mic in enumerate(mics)]}


def spread_row(candidate):
    return next((row for row in AXIS["neighbour_evidence"](candidate, {}, {})
                 if row["name"] == "neighbour_measured_mic_spread"), None)


def test_neighbour_mics_that_disagree_by_orders_of_magnitude_are_read_as_one_range():
    """The real set: 107.8, 0.2 and 1.17 uM, every one at 42.9 % identity."""
    row = spread_row(neighbours(107.8, 0.2, 1.17))
    assert row["value"] == pytest.approx(539.0, abs=0.5)
    assert "43% identity" in row["note"]
    assert "carries no usable signal" in row["note"]
    assert "not as a list to pick the best number from" in row["note"]


def test_neighbours_that_roughly_agree_are_reported_as_a_bracket():
    row = spread_row(neighbours(10.0, 25.0))
    assert row["value"] == pytest.approx(2.5)
    assert "rough bracket" in row["note"]


def test_neighbours_that_agree_add_no_row():
    assert spread_row(neighbours(12.0, 12.0, 12.0)) is None
    assert spread_row(neighbours(12.0)) is None


def test_the_assay_table_says_its_numbers_are_not_clsi_comparable():
    """The first question a reviewer or clinical microbiologist asks about these conditions."""
    built = condition_set()
    for text in (built.comparability_en, built.comparability_zh):
        assert text
    assert "not CLSI or EUCAST" in built.comparability_en
    assert "Mueller-Hinton" in built.comparability_en
    assert "second plate under CLSI conditions" in built.comparability_en
    assert "CLSI" in built.comparability_zh and "折点" in built.comparability_zh
    assert built.as_dict()["comparability_zh"] == built.comparability_zh
