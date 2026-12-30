"""The three step-10 measures: dose arithmetic, in-vivo liabilities, clinical precedent.

Every number here is arithmetic or a count. The cases are the ones that came out of live
runs -- a measured bound in ug/mL, a systemic route, a selectivity window that the bench
had already closed -- because those are the readings the earlier drafts got wrong.
"""
from __future__ import annotations

import pytest

from amp.bench.translation_risk import (
    TOPICAL_ANCHORS,
    dose_feasibility,
    in_vivo_liabilities,
    lysis_below_the_target,
    micromolar_to_ug_per_ml,
)


def test_micromolar_converts_through_the_mass():
    assert micromolar_to_ug_per_ml(10.0, 2000.0) == pytest.approx(20.0)
    assert micromolar_to_ug_per_ml(10.0, None) is None
    assert micromolar_to_ug_per_ml(None, 2000.0) is None


def test_a_measured_mic_in_mass_per_volume_needs_no_mass():
    """The researcher's plate reading is the number to use, and it arrives in ug/mL."""
    dose = dose_feasibility(None, None, multiple=10.0, mic_ug_per_ml=64.0)
    assert dose["computable"] and dose["mic_ug_per_ml"] == 64.0
    assert dose["target_ug_per_ml"] == 640.0
    assert dose["required_loading_percent"] == pytest.approx(0.064)
    assert "measured MIC in ug/mL" in dose["basis"]


def test_a_bound_makes_every_figure_a_floor():
    dose = dose_feasibility(None, 2823.5, multiple=10.0, mic_ug_per_ml=128.0, bounded=True)
    assert dose["required_loading_percent"] == pytest.approx(0.128)
    assert "at least this" in dose["bound_reading"]
    # 0.128 % sits inside the anchor's 0.8 %, so the anchor warning must stay silent.
    assert "past_the_anchor" not in dose


def test_past_the_anchor_fires_only_above_the_furthest_product_s_loading():
    anchor = TOPICAL_ANCHORS[0]["loading_percent"]
    dose = dose_feasibility(None, None, multiple=10.0, mic_ug_per_ml=2000.0, bounded=True)
    assert dose["required_loading_percent"] > anchor
    assert "past the loading" in dose["past_the_anchor"]


def test_a_systemic_route_states_the_concentration_and_withholds_the_comparison():
    dose = dose_feasibility(8.0, 2000.0, route="intravenous")
    assert dose["mic_ug_per_ml"] == pytest.approx(16.0)
    assert dose["target_ug_per_ml"] == pytest.approx(160.0)
    assert "pharmacokinetics" in dose["comparison_withheld"]
    assert "what_this_does_not_say" not in dose


def test_a_known_loading_is_reported_as_a_multiple_of_the_mic():
    dose = dose_feasibility(None, None, multiple=10.0, mic_ug_per_ml=16.0, loading_percent=0.8)
    assert dose["achievable_ug_per_ml"] == pytest.approx(8000.0)
    assert "500.0x the MIC" in dose["reading"]


def test_a_missing_mic_is_not_computable():
    assert dose_feasibility(None, None)["computable"] is False


def test_liabilities_are_counted_from_the_sequence_and_name_their_basis():
    found = in_vivo_liabilities({"average_mass_da": 2500.0, "trypsin_like_sites": 4,
                                 # Above the published 2.48 line. This read 2.4 against a threshold of 2.0, both of
                                 # which belonged to a composition blend that has been replaced by Boman's
                                 # own index; the probe moves with the threshold it is testing.
                                 "elastase_like_sites": 2, "boman_index": 2.6})["liabilities"]
    named = {entry["liability"]: entry for entry in found}
    assert set(named) == {"renal_clearance", "serum_protease_cleavage",
                          "inflammatory_protease_cleavage", "protein_binding"}
    assert all(entry["basis"] and entry["in_vivo_meaning"] for entry in found)


def test_a_large_peptide_carries_no_renal_liability():
    found = in_vivo_liabilities({"average_mass_da": 6000.0})["liabilities"]
    assert [entry["liability"] for entry in found] == []


def test_a_measured_mic_replaces_the_predicted_denominator_of_the_window():
    """The stored ratio divides by a MIC the bench has already replaced.

    This is the pig-surface case: the models put the window at 45x, the researcher measured
    a MIC eight times worse than predicted, and against that measurement the window is 2.6x.
    """
    values = {"average_mass_da": 2823.5, "selectivity_hc50_over_mic": 45.0,
              "predicted_hc50_um": 118.0, "measured_mic_ug_per_ml": 128.0}
    window = [entry for entry in in_vivo_liabilities(values)["liabilities"]
              if entry["liability"] == "narrow_selectivity_window"]
    assert len(window) == 1
    assert window[0]["value"] == pytest.approx(2.6, abs=0.05)
    assert "measured MIC" in window[0]["basis"]
    # Without the measurement the stored ratio stands, and 45x clears the watch.
    del values["measured_mic_ug_per_ml"]
    assert not [entry for entry in in_vivo_liabilities(values)["liabilities"]
                if entry["liability"] == "narrow_selectivity_window"]


def test_an_inverted_window_is_stated_as_a_sequence_problem():
    window = lysis_below_the_target(1280.0, 118.0, 2823.5)
    assert window["inverted"] is True
    assert window["hc50_ug_per_ml"] == pytest.approx(333.2, abs=0.2)
    assert "Formulation does not fix" in window["reading"]
    assert "HC50 side is predicted" in window["reading"]


def test_a_window_above_the_target_is_reported_as_a_multiple():
    window = lysis_below_the_target(100.0, 118.0, 2823.5)
    assert window["inverted"] is False
    assert "3.3x" in window["reading"]


def test_the_window_needs_both_sides():
    assert lysis_below_the_target(1280.0, None, 2823.5) is None
    assert lysis_below_the_target(None, 118.0, 2823.5) is None
    assert lysis_below_the_target(0, 118.0, 2823.5) is None
