"""Hemolysis is reported as percent lysis at a concentration, not as a derived HC50.

HC50 is a threshold someone else defined, and regressing it does not work: retrained
on the whole catalogue it scores R^2 -0.009 with a held-out rank correlation of 0.19,
which is why the screen refuses to rank on it. Percent lysis at a stated concentration
is what the source studies read off the plate, the catalogue holds about seven times
more of it, and the same estimator reaches rank correlation 0.34 -- enough to order
candidates, which is the whole point.

Deriving an HC50 back out of the percent model was measured and is far worse
(R^2 -37, rank correlation 0.17), so the percent value stays a percent value.
"""
import math

import pytest

from studio.screening import RANK_CORRELATION_FLOOR, model_quality, orderable_endpoints


def readiness(**metrics_by_task):
    return {"models": [{"model_name": name, "task": task, "gate_passed": False,
                        "metrics": metrics, "train_size": 100}
                       for name, (task, metrics) in metrics_by_task.items()]}


def test_ordering_is_decided_by_rank_correlation_not_r2():
    quality = model_quality({"model_readiness": readiness(
        mic_random_forest_baseline=("target-aware MIC regression baseline",
                                    {"r2": 0.0298, "spearman": 0.381, "mae": 30.33}),
        hc50_random_forest_baseline=("hemolysis HC50 regression baseline",
                                     {"r2": -0.0086, "spearman": 0.1928, "mae": 99.97}),
    )})
    # MIC's R^2 is near zero and it still orders candidates; HC50's does not.
    assert quality["mic"]["held_out_rank_correlation"] == 0.381
    assert quality["mic"]["ranks_candidates"] is True
    assert quality["hc50"]["ranks_candidates"] is False
    assert orderable_endpoints(quality) == {"mic"}


def test_a_negative_r2_with_a_good_ranking_is_still_usable():
    """MIC against E. coli measures R^2 -0.096 and rank correlation +0.409 on the same
    split: useless for stating a value, usable for ordering."""
    quality = model_quality({"model_readiness": readiness(
        mic_random_forest_baseline=("target-aware MIC regression baseline",
                                    {"r2": -0.0957, "spearman": 0.409, "mae": 42.56}))})
    assert quality["mic"]["ranks_candidates"] is True


def test_a_card_without_a_rank_score_remains_unassessable():
    """Old artifacts remain readable, but R2 does not establish rank eligibility."""
    quality = model_quality({"model_readiness": readiness(
        cytotoxicity_ic50_random_forest_baseline=("mammalian cytotoxicity IC50 regression baseline",
                                                  {"r2": 0.161, "mae": 52.9}))})
    assert quality["ic50"]["held_out_rank_correlation"] is None
    assert quality["ic50"]["ranks_candidates"] is False


def test_the_floor_separates_the_models_we_measured():
    assert 0.1928 < RANK_CORRELATION_FLOOR <= 0.3413


def test_the_percent_prediction_is_read_per_concentration():
    from studio.descriptors import _hemolysis_at
    candidate = {"predictions": [{"model_name": "hemolysis_percent_random_forest_baseline",
                                  "value": {"at_25_uM": 2.3, "at_50_uM": 7.5, "at_100_uM": 9.9}}]}
    assert _hemolysis_at(candidate, 50) == 7.5
    assert _hemolysis_at(candidate, 100) == 9.9
    assert _hemolysis_at(candidate, 200) is None          # not a reference point
    assert _hemolysis_at({"predictions": []}, 50) is None
    assert _hemolysis_at({}, 50) is None


def test_it_is_never_presented_as_an_hc50():
    from studio.descriptors import endpoint_axis
    candidate = {"predictions": [{"model_name": "hemolysis_percent_random_forest_baseline",
                                  "value": {"at_50_uM": 7.5, "at_100_uM": 9.9}}]}
    rows = {row["name"]: row for row in endpoint_axis(candidate, {}, {})}
    row = rows["predicted_hemolysis_percent_at_50um"]
    assert row["unit"] == "% lysis"
    assert "not an HC50" in row["note"]
    assert "ordering is usable" in row["note"].lower()


def test_the_dose_series_cannot_fall_as_the_dose_rises():
    """Percent lysis is not a quantity that can go down when you add more peptide.

    The regressor takes concentration as two more features and nothing ties its three answers
    together, so 194 of 316 saved candidates carried a series that fell somewhere. The worst
    read 62.36 % at 25 uM, 48.33 % at 50 and 52.25 % at 100.
    """
    from amp.tools.predictors import _non_decreasing

    for raw in ([62.36, 48.33, 52.25], [23.63, 25.57, 24.03], [90.0, 50.0, 10.0],
                [10.0, 20.0, 15.0], [0.0, 0.0, 0.0], [100.0, 100.0, 100.0]):
        fitted = _non_decreasing(raw)
        assert all(b >= a - 1e-9 for a, b in zip(fitted, fitted[1:])), f"{raw} -> {fitted}"
        assert math.isclose(sum(fitted), sum(raw), rel_tol=1e-9), "the projection moved the total"
        assert min(raw) - 1e-9 <= min(fitted) and max(fitted) <= max(raw) + 1e-9


def test_a_series_that_was_already_monotonic_is_returned_untouched():
    """The projection is only allowed to act on an impossible curve."""
    from amp.tools.predictors import _non_decreasing

    for raw in ([10.0, 20.0, 30.0], [1.5, 1.5, 99.0], [0.0, 50.0, 50.0]):
        assert _non_decreasing(raw) == pytest.approx(raw)


def test_the_repair_is_a_projection_and_not_a_running_maximum():
    """A running maximum is also monotone and is the wrong answer: it keeps the highest point
    and lifts everything after it, reporting 62 % at both 25 and 50 uM. The projection moves
    both, which is what "this model could not order these doses" looks like."""
    from amp.tools.predictors import _non_decreasing

    fitted = _non_decreasing([62.36, 48.33, 52.25])
    assert max(fitted) < 62.36, "the highest raw point was kept, so this is a running maximum"
    assert fitted[0] > 48.33, "the lowest raw point was kept, so this is a running minimum"


def test_a_repaired_series_says_so_with_the_raw_numbers(monkeypatch):
    """Repairing it quietly would launder the one thing a reader needs: that the dose response
    is unresolved for this peptide, however plausible the fitted numbers look."""
    from amp.tools import predictors

    class Stub:
        def predict(self, rows):
            return [62.36, 48.33, 52.25][: len(rows)]

    monkeypatch.setattr(predictors, "_load_model_artifact", lambda path: {"model": Stub()})
    out = predictors._trained_prediction(
        "hemolysis_percent_random_forest_baseline",
        {"model_artifact": "x.joblib", "task": "hemolysis percent"},
        {"sequence_length": 12})
    series = [out["value"][f"at_{c:g}_uM"] for c in predictors.HEMOLYSIS_REFERENCE_CONCENTRATIONS_UM]
    assert all(b >= a for a, b in zip(series, series[1:])), series

    told = out["dose_response_was_not_monotonic"]
    assert told["raw_percent"]["at_25_uM"] == 62.36 and told["raw_percent"]["at_50_uM"] == 48.33
    assert told["largest_move_points"] > 0
    assert "cannot happen" in told["note"]


def test_a_monotonic_series_carries_no_objection(monkeypatch):
    from amp.tools import predictors

    class Stub:
        def predict(self, rows):
            return [10.0, 20.0, 30.0][: len(rows)]

    monkeypatch.setattr(predictors, "_load_model_artifact", lambda path: {"model": Stub()})
    out = predictors._trained_prediction(
        "hemolysis_percent_random_forest_baseline",
        {"model_artifact": "x.joblib", "task": "hemolysis percent"},
        {"sequence_length": 12})
    assert "dose_response_was_not_monotonic" not in out
    assert out["value"]["at_100_uM"] == 30.0


def test_the_three_concentrations_carry_how_much_data_stands_behind_them(monkeypatch):
    """25, 50 and 100 uM are not the three densest concentrations in our own corpus.

    Measured over the 6,286 percent-lysis training rows, which carry 2,642 distinct
    concentrations: 100 uM has 600 rows, 50 uM has 411, 200 uM has 171, and 25 uM has 152. So
    200 uM is better supported than 25 and is not reported -- deliberately, because a
    therapeutic AMP's MIC is typically 2-32 uM, so lysis at 25 uM is a question about the
    working concentration while 200 uM is far above any dose. Choosing the denser but
    decision-irrelevant point would be worse science. What has to travel with the numbers is
    how unequally supported they are.
    """
    from amp.tools import predictors

    class Stub:
        def predict(self, rows):
            return [10.0, 20.0, 30.0][: len(rows)]

    monkeypatch.setattr(predictors, "_load_model_artifact", lambda path: {"model": Stub()})
    out = predictors._trained_prediction(
        "hemolysis_percent_random_forest_baseline",
        {"model_artifact": "x.joblib", "task": "hemolysis percent"},
        {"sequence_length": 12})

    support = out["training_rows_at_concentration"]
    assert support == {"at_25_uM": 151, "at_50_uM": 409, "at_100_uM": 597}
    assert out["training_rows_total"] == 6286
    # The least-supported point is the one a reader is most likely to over-read.
    assert support["at_25_uM"] < support["at_50_uM"] < support["at_100_uM"]


def test_the_support_counts_match_the_training_data():
    """A hard-coded count drifts the moment the catalogue is re-imported, so it is checked
    against the rows the trainer actually assembles."""
    import collections

    import pytest

    from amp.tools.predictor_training import hemolysis_percent_rows
    from amp.tools.predictors import (HEMOLYSIS_TRAINING_ROWS_AT_CONCENTRATION,
                                      HEMOLYSIS_TRAINING_ROWS_TOTAL)

    rows = hemolysis_percent_rows()
    if not rows:
        pytest.skip("the AMP catalogue is not built -- the counts cannot be checked")
    counts = collections.Counter()
    for row in rows:
        identifier = str(row.get("candidate_id") or "")
        if "@" in identifier:
            try:
                counts[round(float(identifier.split("@")[-1]), 4)] += 1
            except ValueError:
                continue
    assert len(rows) == HEMOLYSIS_TRAINING_ROWS_TOTAL, (
        f"the corpus has {len(rows)} percent-lysis rows, not {HEMOLYSIS_TRAINING_ROWS_TOTAL}")
    for concentration, expected in HEMOLYSIS_TRAINING_ROWS_AT_CONCENTRATION.items():
        assert counts[concentration] == expected, (
            f"{concentration} uM has {counts[concentration]} rows, not {expected}")
    # The claim that justifies not reporting 200 uM: it is denser than 25 and we know it.
    assert counts[200.0] > counts[25.0]
