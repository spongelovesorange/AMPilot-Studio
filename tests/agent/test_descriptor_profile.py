"""A sequence is judged on every computed axis, not on one predicted endpoint.

MIC is assay-dependent: medium, inoculum, plate material and reading rule all change
a measured value, so published MICs are not comparable between laboratories and a
model trained on pooled labels inherits that scatter. The evaluation already computed
roughly sixty descriptors per candidate and displayed six of them, which left the
weakest number in the set acting as the ranking.
"""
import pytest

from studio.descriptors import (CALCULATED, EXACT, HEURISTIC, PREDICTED,
                                         candidate_profile, comparison_table)
from tests.agent.test_constraint_screening import HOSTILE, evaluation_payload


def rich_candidate():
    """One candidate carrying the sections a real evaluation saves."""
    return {
        "candidate_id": "AMP-001",
        "predictions": [
            {"model_name": "mic_random_forest_baseline", "task": "target-aware MIC regression baseline",
             "prediction_type": "predicted MIC uM", "value": 17.77, "out_of_domain": False},
            {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression baseline",
             "prediction_type": "hemolysis risk / HC50", "value": {"risk": 0.9, "hc50_uM": 6.83}, "out_of_domain": False},
            {"model_name": "cytotoxicity_ic50_random_forest_baseline", "task": "mammalian cytotoxicity IC50 regression baseline",
             "prediction_type": "mammalian cytotoxicity risk", "value": 0.8, "ic50_uM": 43.63, "out_of_domain": False},
        ],
        "neighbors": [{"name": "HB504", "identity_percent": 47.6}],
        "dossier": {"candidate_dossier": {"metric_sections": {
            "calculated_exact": {
                "sequence_length": {"value": 21}, "unique_residue_types": {"value": 8},
                "sequence_complexity": {"value": 0.638758},
                "longest_hydrophobic_stretch": {"value": {"length": 2, "motif": "IV"}},
                "group_fractions": {"value": {"basic_KRH": 0.2857, "acidic_DE": 0.0476}},
            },
            "calculated_method_dependent": {
                "standard_linear_formula": {"value": {"formula": "C102H189N27O26",
                                                      "neutral_average_mass": 2209.78796,
                                                      "neutral_monoisotopic_mass": 2208.429709}},
                "charge_density_at_ph_7_4": {"value": 0.2379}, "charge_per_kda": {"value": 2.2607},
                "estimated_pI": {"value": 10.6}, "solubility_descriptor": {"value": 0.979},
                "aggregation_descriptor": {"value": 0.3619},
                "theoretical_extinction_coefficient": {"value": {"reduced": 0, "cystine_assumed": 0}},
                "sequence_physicochemical_indices": {"value": {"aliphatic_index": 134.757,
                                                               "boman_index": 1.833129,
                                                               "instability_watch_proxy": 0.457138}},
                "hydropathy_scale_summary": {"value": {
                    "kyte_doolittle": {"mean": 0.209524},
                    "eisenberg_consensus": {"mean": -0.122857}}},
                # The moments are not per-scale and no longer sit inside the scale entries.
                # This fixture used to carry them there, under `alpha_moment_100deg` and
                # `beta_moment_160deg` -- the second a key name that had already been renamed
                # to 180 degrees in the producer, so the fixture was asserting against a key
                # production had stopped emitting.
                "hydrophobic_moment_alpha_proxy": {"value": 1.303186},
                "hydrophobic_moment_beta": {"value": 0.374105},
            },
            "structure_propensity": {"values": {"helix_associated_fraction": 0.6667,
                                                "beta_associated_fraction": 0.2381,
                                                "turn_breaker_fraction": 0.0952,
                                                "possible_disulfide_pair_count": 0}},
            "rule_based_cleavage_map": {"sites": [{"position": 3, "rule": "basic_residue_site"},
                                                  {"position": 6, "rule": "basic_residue_site"},
                                                  {"position": 10, "motif": "KK", "rule": "simple_motif_watch"}],
                                        "flags": ["trypsin_like_basic_sites", "dibasic_cleavage_motif"]},
            "heuristic_risk_signals": [{"code": "deamidation", "label": "Deamidation review"}],
        }}},
    }


SUMMARY = {"candidate_id": "AMP-001", "length": 21, "charge": 4.59, "charge_ph": 7.4,
           "hydrophobic_fraction": 0.476, "nearest_identity_percent": 47.6, "neighbor_count": 3}


def axis(profile, name):
    return next(entry for entry in profile["axes"] if entry["axis"] == name)


def value(profile, name, metric):
    return next(row["value"] for row in axis(profile, name)["metrics"] if row["name"] == metric)


def test_every_axis_is_built_from_what_the_evaluation_already_computed():
    profile = candidate_profile(rich_candidate(), SUMMARY)
    assert [entry["axis"] for entry in profile["axes"]] == [
        "identity", "charge", "amphipathicity", "structure", "handling", "liabilities", "endpoints", "novelty"]
    # Amphipathicity is the classic AMP descriptor and was never displayed.
    assert value(profile, "amphipathicity", "hydrophobic_moment_alpha") == 1.303
    assert value(profile, "amphipathicity", "hydrophobic_moment_beta") == 0.374
    assert value(profile, "handling", "aliphatic_index") == 134.8
    assert value(profile, "handling", "boman_index") == 1.833
    assert value(profile, "charge", "isoelectric_point") == 10.6


def test_the_two_selectivity_views_are_both_reported():
    """IC50 was computed on every candidate and used nowhere."""
    profile = candidate_profile(rich_candidate(), SUMMARY)
    assert value(profile, "endpoints", "selectivity_hc50_over_mic") == round(6.83 / 17.77, 3)
    assert value(profile, "endpoints", "selectivity_ic50_over_mic") == round(43.63 / 17.77, 3)
    # They disagree here: poor hemolysis margin, wide cytotoxicity margin.
    assert value(profile, "endpoints", "selectivity_hc50_over_mic") < 1
    assert value(profile, "endpoints", "selectivity_ic50_over_mic") > 2


def test_an_absent_extinction_coefficient_is_reported_as_a_practical_consequence():
    profile = candidate_profile(rich_candidate(), SUMMARY)
    row = next(r for r in axis(profile, "handling")["metrics"] if r["name"] == "extinction_coefficient_280")
    assert row["value"] == 0 and "A280 cannot quantify" in row["note"]


def test_protease_liability_counts_the_actual_sites():
    profile = candidate_profile(rich_candidate(), SUMMARY)
    assert value(profile, "liabilities", "trypsin_like_sites") == 2
    assert value(profile, "liabilities", "dibasic_motif") is True


def test_each_metric_states_how_it_was_obtained():
    profile = candidate_profile(rich_candidate(), SUMMARY)
    bases = {row["basis"] for entry in profile["axes"] for row in entry["metrics"]}
    assert bases <= {EXACT, CALCULATED, HEURISTIC, PREDICTED}
    assert {EXACT, CALCULATED, HEURISTIC, PREDICTED} <= bases
    assert next(r for r in axis(profile, "identity")["metrics"] if r["name"] == "length")["basis"] == EXACT
    assert next(r for r in axis(profile, "endpoints")["metrics"] if r["name"] == "predicted_mic")["basis"] == PREDICTED


def test_the_comparison_table_puts_predictions_last():
    payload = {"summary": [SUMMARY], "candidates": [rich_candidate()]}
    table = comparison_table(payload)
    order = [column["basis"] for column in table["columns"]]
    assert order == sorted(order, key=lambda basis: {EXACT: 0, CALCULATED: 1, HEURISTIC: 2, PREDICTED: 3}[basis])
    assert order[0] == EXACT and order[-1] == PREDICTED
    assert "not comparable across laboratories" in table["reading_note"]
    assert table["rows"][0]["values"]["predicted_mic"] == 17.77


def test_a_sparse_candidate_degrades_to_the_axes_it_actually_has():
    """An evaluation without the richer sections must not raise or invent values."""
    profile = candidate_profile(*[{"candidate_id": "AMP-002", "predictions": []}, {"candidate_id": "AMP-002", "length": 12}])
    assert profile["candidate_id"] == "AMP-002"
    assert all(entry["metrics"] for entry in profile["axes"])
    assert not any(entry["axis"] == "endpoints" for entry in profile["axes"])


def test_real_batch_payloads_profile_without_error():
    payload = evaluation_payload(HOSTILE)
    table = comparison_table(payload)
    assert len(table["rows"]) == len(HOSTILE)
    assert any(column["name"] == "selectivity_hc50_over_mic" for column in table["columns"])


def test_a_real_reading_outranks_every_computed_number():
    """Imported observations already carried the prediction they can be checked
    against and the fold difference; none of it reached the candidate view."""
    from studio.descriptors import BASIS_ORDER, MEASURED
    candidate = rich_candidate()
    summary = {**SUMMARY, "measured": [
        {"endpoint": "MIC", "value": 4.0, "unit": "uM", "qualifier": "=", "condition": "MHB, CRAB clinical isolate",
         "predicted_value": 17.77, "fold_difference_from_prediction": 4.44},
        {"endpoint": "HC50", "value": 120.0, "unit": "uM", "qualifier": ">", "condition": "human RBC"},
    ]}
    profile = candidate_profile(candidate, summary)
    assert profile["has_measured_data"] is True
    measured = axis(profile, "measured")["metrics"]
    assert [row["name"] for row in measured] == ["MIC", "HC50"]
    assert measured[0]["basis"] == MEASURED
    assert "4.44x from the predicted 17.77" in measured[0]["note"]
    assert "MHB, CRAB clinical isolate" in measured[0]["note"]
    # A censored reading keeps its qualifier rather than being rounded into a number.
    assert measured[1]["value"] == "> 120.0"
    # Measured sorts ahead of everything, predicted stays last.
    assert BASIS_ORDER[MEASURED] < min(BASIS_ORDER[b] for b in ("exact", "calculated", "heuristic", "predicted"))


def test_a_batch_without_measurements_simply_has_no_measured_axis():
    profile = candidate_profile(rich_candidate(), SUMMARY)
    assert profile["has_measured_data"] is False
    assert not any(entry["axis"] == "measured" for entry in profile["axes"])
