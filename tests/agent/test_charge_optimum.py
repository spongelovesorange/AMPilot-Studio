"""Charge past the optimum, and the predicted HC50 that disagrees with the measured series.

A researcher stated that higher net charge means more Gram-negative activity and asked for +10.
The software generated at that charge, screened at >= +10, and handed back one candidate at
+10.54 with a predicted HC50 of 205.85 uM -- about 534 ug/mL, which reads as safe. The
structure-activity series says the opposite: on the V13K framework, one added polar-face charge
from +8 to +9 raised haemolysis more than 32-fold, HC50 falling from 250 ug/mL to below 7.8.
Nothing in this software knew that, and the final answer never mentioned charge at all.
"""
import json, pathlib, sys
import pytest

from amp.design.charge_optimum import (charge_against_the_optimum, batch_against_the_optimum,
                                     ACTIVITY_OPTIMUM, HEMOLYSIS_CLIFF_CHARGE, HEMOLYSIS_CLIFF_FOLD)

FIXTURE = pathlib.Path(__file__).resolve().parents[1] / "fixtures" / "high_charge_evaluation.json"


def test_the_optimum_window_itself_says_nothing():
    """Charge inside the documented optimum is not a finding; only past it is."""
    for charge in (0, 2, ACTIVITY_OPTIMUM[0], ACTIVITY_OPTIMUM[1]):
        assert charge_against_the_optimum(charge) is None
    assert charge_against_the_optimum(None) is None
    assert charge_against_the_optimum("high") is None


def test_past_the_optimum_but_below_the_cliff_is_distinguished_from_the_cliff():
    middle = charge_against_the_optimum(ACTIVITY_OPTIMUM[1] + 1)
    assert middle["past_the_activity_optimum"] and not middle["at_or_past_the_hemolysis_cliff"]
    cliff = charge_against_the_optimum(HEMOLYSIS_CLIFF_CHARGE)
    assert cliff["at_or_past_the_hemolysis_cliff"]
    assert str(HEMOLYSIS_CLIFF_FOLD) in cliff["reading"]


def test_it_is_a_cost_not_a_refusal():
    found = charge_against_the_optimum(10.54)
    assert "not_a_refusal" in found
    assert "haemolysis of this sequence" in found["not_established"]


def test_a_safe_looking_prediction_is_set_against_the_measured_series():
    found = charge_against_the_optimum(10.54, predicted_hc50_ug_per_ml=533.6)
    disagreement = found["prediction_disagrees_with_the_series"]
    assert "533.6" in disagreement and "7.8" in disagreement
    assert "haemolysis assay" in found["required_next_action"]
    # A prediction already below the measured cliff value does not disagree with it.
    assert "prediction_disagrees_with_the_series" not in charge_against_the_optimum(
        10.54, predicted_hc50_ug_per_ml=4.0)


def test_a_batch_reports_how_much_of_it_sits_past_the_optimum():
    found = batch_against_the_optimum([2.0, 4.5, 6.0, 9.2, 10.54])
    assert found["candidates"] == 5
    assert found["past_the_activity_optimum"] == 3
    assert found["at_or_past_the_hemolysis_cliff"] == 2
    assert found["highest_net_charge"] == 10.54
    # A batch entirely inside the optimum is not a finding.
    assert batch_against_the_optimum([1.0, 3.0, 5.0]) is None
    assert batch_against_the_optimum([]) is None


@pytest.mark.skipif(not FIXTURE.exists(), reason="evaluation fixture not present")
def test_it_fires_through_screening_on_a_real_evaluation_payload(tmp_path):
    """The summary row calls it `charge` and the screening profile calls it `net_charge`, while
    `charge_ph` is the pH. Reading charge_ph as the charge put 7.4 into a cliff test at +9, and
    the finding silently never fired -- with every unit test above still passing.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "净电荷 +10 的 20 aa 候选，打耐药鲍曼不动杆菌", "request", [])
    store.start(task["id"])
    payload = json.loads(FIXTURE.read_text())
    item = store.save_item(thread, task["id"], "evaluation", "Fixture evaluation",
                           "Real-shaped payload from a live run", payload)
    result = StudioTools(store, thread, task["id"]).screen_candidates(
        item["id"], {"min_net_charge": 10}, gate_source="researcher_stated")
    found = result["charge_past_the_optimum"]
    assert found["candidate_id"] == "AMP-03aa72-008"
    assert found["net_charge"] == pytest.approx(10.54, abs=0.01)
    assert found["at_or_past_the_hemolysis_cliff"]
    # The predicted HC50 is converted to ug/mL from the candidate's own mass and compared.
    assert "prediction_disagrees_with_the_series" in found
    assert "32-fold" in result["required_next_action"]


# ---------------------------------------------------------------------------
# The published thresholds are integer design charges, and they were being compared
# against a Henderson-Hasselbalch fraction at a researcher-chosen pH.
# ---------------------------------------------------------------------------

PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"      # MSI-78, formal charge exactly +9
HISTATIN5 = "DSHAKRHHGYKRKFHEKHHSHRGY"    # seven histidines: the residue the two differ on


def fractional(sequence, ph):
    from amp.analysis.candidate_evidence_dossier import whole_peptide_charge_at_ph
    return whole_peptide_charge_at_ph(sequence, ph, True, True)


def test_the_published_thresholds_are_integers():
    """Jiang et al. state a polar-face charge series; +8 to +9 is one added charge, not 0.47."""
    from amp.design.charge_optimum import ACTIVITY_OPTIMUM, HEMOLYSIS_CLIFF_CHARGE
    assert all(isinstance(v, int) for v in ACTIVITY_OPTIMUM)
    assert isinstance(HEMOLYSIS_CLIFF_CHARGE, int)


def test_pexiganan_sits_exactly_on_the_published_cliff_by_the_published_convention():
    """The case that was silent. MSI-78 reached clinical trials, and its formal charge is the
    published cliff value exactly."""
    from amp.design.charge_optimum import HEMOLYSIS_CLIFF_CHARGE, charge_against_the_optimum
    from amp.tools.sequence_utils import formal_charge

    assert formal_charge(PEXIGANAN) == HEMOLYSIS_CLIFF_CHARGE == 9
    found = charge_against_the_optimum(formal_charge(PEXIGANAN), basis="formal_integer")
    assert found["at_or_past_the_hemolysis_cliff"] is True


def test_the_fraction_at_ph_7_4_would_have_missed_it():
    """Why this is a defect and not a preference: the same peptide, the wrong quantity, and
    the 32-fold haemolysis warning does not fire."""
    from amp.design.charge_optimum import charge_against_the_optimum

    fraction = fractional(PEXIGANAN, 7.4)
    assert fraction == pytest.approx(8.53, abs=0.01)
    missed = charge_against_the_optimum(fraction, basis="henderson_hasselbalch_fraction")
    assert missed["at_or_past_the_hemolysis_cliff"] is False, (
        "the fraction at pH 7.4 is below the integer cliff, which is the whole defect")


def test_the_fraction_makes_the_safety_warning_depend_on_a_chosen_ph():
    """histatin-5 moves 5.6 charge units between two pH values a researcher may legitimately
    pick, flipping the warning from absent to past-the-cliff. The integer does not move."""
    from amp.design.charge_optimum import charge_against_the_optimum
    from amp.tools.sequence_utils import formal_charge

    at_74, at_55 = fractional(HISTATIN5, 7.4), fractional(HISTATIN5, 5.5)
    assert at_55 - at_74 > 5.0
    assert charge_against_the_optimum(at_74) is None            # below the optimum's top
    assert charge_against_the_optimum(at_55)["at_or_past_the_hemolysis_cliff"] is True
    assert formal_charge(HISTATIN5) == 5
    assert charge_against_the_optimum(formal_charge(HISTATIN5)) is None, (
        "by the published convention histatin-5 is at the top of the activity optimum")


def test_the_finding_names_which_charge_it_compared():
    """Neither quantity is reported anonymously, because they are not interchangeable."""
    from amp.design.charge_optimum import charge_against_the_optimum

    integer = charge_against_the_optimum(9, basis="formal_integer")
    fraction = charge_against_the_optimum(9.0, basis="henderson_hasselbalch_fraction")
    assert integer["charge_basis"] == "formal_integer"
    assert "histidine 0" in integer["charge_basis_note"]
    assert fraction["charge_basis"] == "henderson_hasselbalch_fraction"
    assert "NOT the quantity" in fraction["charge_basis_note"]


def test_a_payload_saved_before_the_integer_existed_still_fires_and_says_so(tmp_path):
    """The fallback. The live fixture this check was written for carries `charge: 10.5423` and
    no formal charge; requiring the integer outright would have stopped the warning firing on
    every historical evaluation, silently -- the same defect one layer down.
    """
    import json as _json

    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    if not FIXTURE.exists():
        pytest.skip("evaluation fixture not present")
    payload = _json.loads(FIXTURE.read_text())
    assert "formal_charge" not in payload["summary"][0], (
        "the fixture gained a formal charge; this test needs a pre-integer payload")

    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "净电荷 +10 的候选", "request", [])
    store.start(task["id"])
    item = store.save_item(thread, task["id"], "evaluation", "Fixture", "pre-integer", payload)
    result = StudioTools(store, thread, task["id"]).screen_candidates(
        item["id"], {"min_net_charge": 10}, gate_source="researcher_stated")

    found = result["charge_past_the_optimum"]
    assert found["at_or_past_the_hemolysis_cliff"] is True
    assert found["charge_basis"] == "henderson_hasselbalch_fraction"
    assert "NOT the quantity" in found["charge_basis_note"]


def _screen(tmp_path, payload, gate):
    import json as _json

    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / f"w{abs(hash(_json.dumps(gate, sort_keys=True)))}.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "候选筛选", "request", [])
    store.start(task["id"])
    item = store.save_item(thread, task["id"], "evaluation", "Fixture", "payload", payload)
    return StudioTools(store, thread, task["id"]).screen_candidates(
        item["id"], gate, gate_source="researcher_stated")


def test_end_to_end_the_integer_charge_is_what_the_cliff_is_tested_against(tmp_path):
    """The discriminating integration case, which the unit tests above cannot provide.

    A candidate whose integer charge is the published +9 and whose pH-7.4 fraction is 8.53 --
    pexiganan's real pair of numbers. The integer fires the cliff; the fraction does not. Run
    through `screen_candidates` so the preference is proven where it actually happens, not
    just in the function that receives the number.
    """
    import copy
    import json as _json

    if not FIXTURE.exists():
        pytest.skip("evaluation fixture not present")
    base = _json.loads(FIXTURE.read_text())

    with_integer = copy.deepcopy(base)
    with_integer["summary"][0].update({"charge": 8.5349, "formal_charge": 9,
                                       "formal_charge_rule": "(K+R) - (D+E), histidine 0"})
    found = _screen(tmp_path, with_integer, {"min_net_charge": 8})["charge_past_the_optimum"]
    assert found["charge_basis"] == "formal_integer", (
        "the screen must prefer the integer charge the published series is stated in")
    assert found["net_charge"] == 9
    assert found["at_or_past_the_hemolysis_cliff"] is True

    # Same payload, integer removed: the fraction is used, named, and does NOT reach the cliff.
    without_integer = copy.deepcopy(with_integer)
    without_integer["summary"][0].pop("formal_charge")
    fell_back = _screen(tmp_path, without_integer, {"min_net_charge": 8})["charge_past_the_optimum"]
    assert fell_back["charge_basis"] == "henderson_hasselbalch_fraction"
    assert fell_back["net_charge"] == pytest.approx(8.53, abs=0.01)
    assert fell_back["at_or_past_the_hemolysis_cliff"] is False, (
        "8.53 is below the integer cliff -- this is the verdict the unit mismatch produced")
