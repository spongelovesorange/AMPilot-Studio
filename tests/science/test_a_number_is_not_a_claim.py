"""12.4 is the right number and the wrong claim if it is a haemolysis percentage.

A value matching a value is not a check. The same digits are correct and wrong depending on
the endpoint they belong to, the unit they are in, the peptide they are about, the organism
they were measured against and the premise a guarantee rests on. Every one of those has gone
wrong in this repository before: §27 of docs/measurement_provenance.md is a published integer
threshold compared against a pH-dependent fraction, §32 is both halves of a unit seam.

`amp.measure.claims` is the gate for the numbers the measurement planner emits. The sentence
is written FROM the object, so there is no path that formats a bare value, and the negative
cases below are the ones that would otherwise read as correct.
"""
from __future__ import annotations

import pytest

from amp.measure.claims import Claim, InvalidClaim, claims_for_plan, rendered


def mic(**overrides) -> Claim:
    base = dict(quantity="mic", value=12.4, unit="uM", endpoint="mic",
                subject="KRWWKWWRRWKK", target="Staphylococcus aureus",
                basis="model_posterior", model_version="B/r1", fitted_on="31023 readings")
    base.update(overrides)
    return Claim(**base)


def test_the_sentence_is_written_from_the_object():
    claim = mic().validate()
    assert claim.render() == ("predicted MIC of KRWWKWWRRWKK against Staphylococcus aureus "
                              "is 12.4 µM")
    assert "µM" in claim.render(zh=True) and "MIC" in claim.render(zh=True)
    payload = claim.to_dict()
    assert payload["statement"] == claim.render()
    assert payload["unit"] == "uM" and payload["endpoint"] == "mic"


def test_the_same_digits_in_the_wrong_unit_are_refused():
    with pytest.raises(InvalidClaim, match="stated in"):
        mic(unit="ug/ml").validate()
    with pytest.raises(InvalidClaim, match="stated in"):
        mic(unit="percent").validate()


def test_the_same_digits_under_the_wrong_endpoint_are_refused():
    """12.4 µM as a haemolysis percentage is the defect this exists for."""
    with pytest.raises(InvalidClaim, match="not a statement about"):
        mic(endpoint="haemolysis_percent").validate()
    with pytest.raises(InvalidClaim, match="not a statement about"):
        Claim(quantity="probability", value=0.7, unit="probability", endpoint="mic",
              subject="KRWWKWWRRWKK", target="E. coli", basis="model_posterior",
              model_version="v", fitted_on="x", conditions={"threshold_um": 8}).validate()


def test_a_claim_about_nobody_and_against_nothing_is_refused():
    with pytest.raises(InvalidClaim, match="no subject"):
        mic(subject="  ").validate()
    with pytest.raises(InvalidClaim, match="names none"):
        mic(target="").validate()


def test_a_probability_states_the_threshold_it_is_a_probability_of():
    with pytest.raises(InvalidClaim, match="probability of what"):
        Claim(quantity="probability", value=0.7, unit="probability", endpoint="decision",
              subject="KRWWKWWRRWKK", target="E. coli", basis="model_posterior",
              model_version="v", fitted_on="x").validate()
    good = Claim(quantity="probability", value=0.7, unit="probability", endpoint="decision",
                 subject="KRWWKWWRRWKK", target="E. coli", basis="model_posterior",
                 model_version="v", fitted_on="x", conditions={"threshold_um": 8.0})
    assert "at or below 8 µM" in good.render()
    assert "70%" in good.render()


def test_a_number_outside_its_own_scale_is_refused():
    with pytest.raises(InvalidClaim, match=r"outside \[0, 1\]"):
        Claim(quantity="probability", value=1.4, unit="probability", endpoint="decision",
              subject="x", target="y", basis="model_posterior", model_version="v",
              fitted_on="z", conditions={"threshold_um": 8}).validate()
    with pytest.raises(InvalidClaim, match="positive"):
        mic(value=0.0).validate()
    with pytest.raises(InvalidClaim, match="has to be a number"):
        mic(value=float("nan")).validate()


def test_a_model_statement_names_the_model_and_a_measurement_does_not():
    with pytest.raises(InvalidClaim, match="name the model"):
        mic(model_version="").validate()
    with pytest.raises(InvalidClaim, match="name the model"):
        mic(fitted_on="").validate()
    with pytest.raises(InvalidClaim, match="does not come from a model"):
        mic(basis="measurement").validate()
    assert mic(basis="measurement", model_version="", fitted_on="").validate()


def test_an_interval_has_two_ends_and_a_value_has_one():
    with pytest.raises(InvalidClaim, match="upper end"):
        Claim(quantity="mic_interval", value=4.0, unit="uM", endpoint="mic", subject="x",
              target="y", basis="model_posterior", model_version="v",
              fitted_on="z").validate()
    with pytest.raises(InvalidClaim, match="one number, not two"):
        mic(upper=20.0).validate()
    interval = Claim(quantity="mic_interval", value=4.0, upper=20.0, unit="uM", endpoint="mic",
                     subject="KRWWKWWRRWKK", target="S. aureus", basis="model_posterior",
                     model_version="v", fitted_on="z")
    assert "4–20 µM" in interval.render()


def test_a_plan_turns_into_claims_that_all_pass_the_gate():
    plan = {
        "threshold_um": 8.0,
        "model": {"base": "B_per_reading_censored_dropped",
                  "prediction_study_basis_dimension": 1, "base_training_readings": 31023},
        "study_state": {"study_offset_log2": -0.57, "reference_readings_used": 1},
        "candidates": [{"sequence": "KRWWKWWRRWKK", "organism": "Staphylococcus aureus",
                        "predicted_mic_um": 5.11, "central_68_percent_um": [1.09, 23.9],
                        "probability_at_or_below_threshold": 0.7, "determined": False}],
        "next_measurements": [{"sequence": "KRWWKWWRRWKK", "organism": "Staphylococcus aureus",
                               "retained_after_detection_bound": 0.9,
                               "detection_bound_um": 64.0}],
    }
    claims = claims_for_plan(plan)
    kinds = [claim.quantity for claim in claims]
    assert kinds == ["study_offset", "mic", "mic_interval", "probability",
                     "information_retained"]
    for claim in claims:
        assert claim.scope, "a claim with no stated scope reaches further than it should"
        assert claim.validate() is claim
    sentences = rendered(claims)
    assert any("doublings below" in sentence for sentence in sentences)  # the offset is -0.57
    assert any("at or below 8 µM" in sentence for sentence in sentences)
    assert len(rendered(claims, zh=True)) == len(sentences)


def test_the_offset_reads_in_both_directions_in_both_languages():
    """"higher by -0.57" is the sentence a format string writes and an object does not."""
    def offset(value):
        return Claim(quantity="study_offset", value=value, unit="log2_uM",
                     endpoint="study_effect", subject="this study", basis="model_posterior",
                     model_version="v", fitted_on="x")
    assert "0.57 doublings below" in offset(-0.57).render()
    assert "0.57 doublings above" in offset(0.57).render()
    assert "偏低 0.57" in offset(-0.57).render(zh=True)
    assert "偏高 0.57" in offset(0.57).render(zh=True)
    assert "-" not in offset(-0.57).render(zh=True)


def test_the_offset_claim_says_what_it_does_not_reach():
    plan = {"model": {"base": "B", "prediction_study_basis_dimension": 1,
                      "base_training_readings": 1},
            "study_state": {"study_offset_log2": 1.5, "reference_readings_used": 2},
            "candidates": [], "next_measurements": []}
    offset = claims_for_plan(plan)[0]
    assert "cancels in a ranking" in offset.scope
    assert offset.conditions["readings"] == 2
