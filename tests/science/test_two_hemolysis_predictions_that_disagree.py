"""Two saved predictions about the same thing that cannot both be true.

An HC50 is the concentration at which half the red cells lyse. A percent-at-concentration
model reporting less than half lysis at or above that concentration contradicts it
arithmetically. A handoff for an intravenous candidate printed both: HC50 68.83 uM from the
external program, and 19.08% lysis at 100 uM from the local baseline. Neither number is wrong
on its own and nothing compared them, so the document quoted whichever suited the sentence.

Four of the seven candidates in that batch disagreed this way.
"""
from studio.screening import hemolysis_predictions_that_disagree


def candidate(hc50=None, percents=None, cid="AMP-test-001"):
    predictions = []
    if hc50 is not None:
        predictions.append({"task": "hemolysis HC50 regression baseline",
                            "model_name": "hc50_baseline", "value": {"hc50_uM": hc50}})
    if percents:
        predictions.append({"task": "hemolysis percent at a stated concentration",
                            "model_name": "percent_baseline",
                            "value": {f"at_{c}_uM": v for c, v in percents.items()}})
    return {"candidate_id": cid, "predictions": predictions}


def test_the_pair_from_the_live_batch_is_caught():
    found = hemolysis_predictions_that_disagree(
        candidate(hc50=84.07, percents={25: 16.15, 50: 17.77, 100: 19.08}))
    assert found and found["kind"] == "hemolysis_predictions_disagree"
    assert found["percent_at_concentration"] == {"uM": 100, "percent": 19.08}
    assert "hc50_baseline" in found["why"] and "percent_baseline" in found["why"]


def test_predictions_that_agree_are_not_flagged():
    """Half lysis at 30 uM, and 72% at 100 uM: consistent."""
    assert hemolysis_predictions_that_disagree(
        candidate(hc50=30.0, percents={25: 41.0, 100: 72.0})) is None


def test_a_percent_below_the_hc50_says_nothing():
    """19% at 25 uM with an HC50 of 84 uM is exactly what an HC50 of 84 implies."""
    assert hemolysis_predictions_that_disagree(
        candidate(hc50=84.07, percents={25: 16.15})) is None


def test_one_prediction_alone_is_not_a_disagreement():
    assert hemolysis_predictions_that_disagree(candidate(hc50=84.07)) is None
    assert hemolysis_predictions_that_disagree(candidate(percents={100: 19.08})) is None
    assert hemolysis_predictions_that_disagree(candidate()) is None


def test_it_reports_rather_than_resolves():
    """Which model to believe is a judgement; both are exploratory. The finding is that they
    disagree, and it names both so the document cannot quote the kinder one silently."""
    found = hemolysis_predictions_that_disagree(
        candidate(hc50=84.07, percents={100: 19.08}))
    said = found["why"]
    assert "Both cannot hold" in said
    assert "judgement" in said and "exploratory" in said
