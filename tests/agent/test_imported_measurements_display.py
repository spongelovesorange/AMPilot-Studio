"""Results imported after the evaluation ran must reach the candidate they were measured on.

A researcher uploaded their own MIC and haemolysis results for three candidates whose
evaluation already existed: two showed no inhibition at 128 ug/mL where the model predicted
single-digit micromolar. The import worked -- seven rows, qualifiers and assay conditions
intact -- and the candidate table still showed "-" under Measured while a new report still
said no measured evidence was attached, because evaluate_candidates attaches wetlab readings
only while it is running.
"""
from studio.research import normalize_evaluation_display


def measurement(cid, endpoint, value, unit, qualifier="=", condition="S. hyicus, CAMHB, 18h"):
    return {"attachment_id": "file_a", "created": "2026-09-26T07:00:00+00:00",
            "payload": {"candidate_id": cid, "endpoint": endpoint, "value": value, "unit": unit,
                        "qualifier": qualifier, "condition": condition}}


def payload():
    return {"schema": "studio_evaluation_v1",
            "summary": [{"candidate_id": "AMP-9ba63a-010", "length": 22, "charge": 9.0, "charge_ph": 7.4,
                         "measured": []},
                        {"candidate_id": "AMP-9ba63a-014", "length": 24, "charge": 8.0, "charge_ph": 7.4,
                         "measured": []}],
            "candidates": [{"candidate_id": "AMP-9ba63a-010", "predictions": [
                                {"name": "predicted MIC uM", "model": "mic_random_forest_baseline",
                                 "task": "target-aware MIC regression baseline", "value": 3.9, "unit": "uM"}]},
                           {"candidate_id": "AMP-9ba63a-014", "predictions": []}],
            "model_readiness": {"models": []}}


def test_a_reading_imported_later_appears_beside_its_candidate():
    rows = [measurement("AMP-9ba63a-010", "MIC", 128.0, "ug/mL", ">"),
            measurement("AMP-9ba63a-010", "hemolysis_percent", 45.0, "percent",
                        condition="pig erythrocytes 4%, 32 ug/mL"),
            measurement("AMP-9ba63a-014", "MIC", 128.0, "ug/mL", ">")]
    shown = normalize_evaluation_display(payload(), rows)
    first = next(r for r in shown["summary"] if r["candidate_id"] == "AMP-9ba63a-010")
    assert [m["endpoint"] for m in first["measured"]] == ["MIC", "hemolysis_percent"]
    assert first["measured"][0]["qualifier"] == ">" and first["measured"][0]["value"] == 128.0
    assert first["measured"][0]["imported_after_this_evaluation"] is True
    assert first["measured"][0]["evidence_type"] == "user_reported_measurement"
    assert "CAMHB" in first["measured"][0]["condition"], 'the assay conditions travel with the number'
    assert first["evidence_type"] == "measured_and_computed"
    assert len(next(r for r in shown["summary"] if r["candidate_id"] == "AMP-9ba63a-014")["measured"]) == 1


def test_a_greater_than_reading_gets_no_fold_difference():
    """">128 ug/mL" against a prediction in uM is not a ratio anyone should compute."""
    shown = normalize_evaluation_display(payload(), [measurement("AMP-9ba63a-010", "MIC", 128.0, "ug/mL", ">")])
    reading = next(r for r in shown["summary"] if r["candidate_id"] == "AMP-9ba63a-010")["measured"][0]
    assert "fold_difference_from_prediction" not in reading


def test_nothing_changes_without_imported_results():
    assert normalize_evaluation_display(payload(), [])["summary"][0]["measured"] == []
    assert normalize_evaluation_display(payload(), None)["summary"][0]["measured"] == []


def test_a_reading_the_evaluation_already_holds_is_not_duplicated():
    already = payload()
    already["summary"][0]["measured"] = [{"endpoint": "MIC", "value": 128.0, "unit": "ug/mL",
                                          "qualifier": ">", "condition": "S. hyicus, CAMHB, 18h"}]
    shown = normalize_evaluation_display(already, [measurement("AMP-9ba63a-010", "MIC", 128.0, "ug/mL", ">")])
    assert len(shown["summary"][0]["measured"]) == 1


def test_a_reading_in_a_different_unit_gets_no_ratio_against_a_micromolar_prediction():
    """The live candidate table read "MIC =64 ug/mL · 9.69x from the predicted value".

    It had divided 64 ug/mL by a prediction of 6.6 uM. For that peptide's mass the reading is
    about 26 uM, so the real gap was roughly fourfold, and the number shown was an artefact of
    two different units. Converting needs the actual molecular form, which the record does not
    establish, so the ratio is withheld and the reason travels with the reading.
    """
    shown = normalize_evaluation_display(payload(), [measurement("AMP-9ba63a-010", "MIC", 64.0, "ug/mL")])
    reading = next(r for r in shown["summary"] if r["candidate_id"] == "AMP-9ba63a-010")["measured"][0]
    assert reading["predicted_value"] == 3.9 and reading["predicted_unit"] == "uM"
    assert "fold_difference_from_prediction" not in reading
    assert "ug/mL" in reading["prediction_not_comparable"]


def test_a_micromolar_reading_still_gets_its_fold_difference():
    for unit in ("uM", "µM", "μM", "umol/L"):
        shown = normalize_evaluation_display(payload(), [measurement("AMP-9ba63a-010", "MIC", 26.0, unit)])
        reading = next(r for r in shown["summary"] if r["candidate_id"] == "AMP-9ba63a-010")["measured"][0]
        assert reading["fold_difference_from_prediction"] == 6.67, unit
        assert "prediction_not_comparable" not in reading
