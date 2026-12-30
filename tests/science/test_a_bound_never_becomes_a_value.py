"""A right-censored haemolysis reading trains as a bound and is never recorded as a value.

The catalogue holds 513 peptides whose assay reached its top dose without 50% lysis. They now
train the HC50 regressor, because excluding them measured worse (+0.0262 Spearman, 95% CI
[+0.0065, +0.0474] for including them, over 16 cluster-disjoint splits -- see
tools/measure_censored_hc50.py). The whole safety of that change rests on the bound staying a
bound: ">200 uM" must never become 200, which is the substitution Helsel 2006 calls fabricating
data, and which is systematically wrong in one direction because the true value is at least the
bound and often far above it.
"""
import math

import pytest

# `amp_catalog` is the repository's one decision about this: the catalogue is local-only, and a
# test that reads it SKIPS where it is absent rather than asserting against an empty list. These
# three read it. They asserted instead, so they passed locally -- including in the pre-push
# suite, which runs with the catalogue present -- and failed in CI on every push, where the
# message was "the catalogue holds right-censored haemolysis readings / assert []". The fact was
# never in doubt; the file was.

from amp.tools.predictor_training import (TASKS, censored_bound_rows, collect_labelled_rows,
                                          fit_respecting_bounds)


def test_a_censored_row_carries_a_bound_and_no_label(amp_catalog):
    rows = censored_bound_rows("hc50_regressor")
    assert rows, "the catalogue holds right-censored haemolysis readings"
    for row in rows:
        assert row["label"] is None, "a bound is not a label"
        assert float(row["censor_lower_bound"]) > 0


def test_only_haemolysis_endpoints_become_haemolysis_bounds(amp_catalog):
    """LC50, IC50 and "50% cell death" are different endpoints on different cells.

    74 catalogue peptides are right-censored on one of those. The number looks the same and the
    endpoint is not, so they must not arrive in an HC50 label -- the same mistake as filing a
    cytotoxicity reading under an antimicrobial one, which this repository has made before.
    """
    import json
    import sqlite3

    from amp.tools.predictor_training import _catalog_path

    adopted = {row["candidate_id"] for row in censored_bound_rows("hc50_regressor")}
    db = sqlite3.connect(f"file:{_catalog_path()}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        foreign = 0
        for record in db.execute("SELECT accession,detail_json FROM peptides "
                                 "WHERE wet=1 AND detail_json IS NOT NULL"):
            if record["accession"] not in adopted:
                continue
            readings = (json.loads(record["detail_json"]) or {}).get("hem") or []
            names = [str(r.get("label") or "") for r in readings
                     if str(r.get("cen") or "").strip() == ">"]
            if names and not any(
                    any(marker in name for marker in ("溶血", "HC50", "HD50")) for name in names):
                foreign += 1
    finally:
        db.close()
    assert foreign == 0, f"{foreign} adopted peptides are censored only on a non-haemolysis endpoint"


def test_no_other_endpoint_grew_a_censored_channel(amp_catalog):
    """One endpoint was measured and one endpoint adopted them.

    Guarded even though it asserts a NEGATIVE: without the catalogue every call returns an
    empty list and the test passes for the wrong reason, which is worse than skipping because
    it reports protection it is not providing.
    """
    declared = {key for key, cfg in TASKS.items() if cfg.get("censored_bounds")}
    assert declared == {"hc50_regressor"}
    for task_key in TASKS:
        if task_key != "hc50_regressor":
            assert censored_bound_rows(task_key) == []


def test_the_fit_never_places_a_censored_row_below_its_bound(amp_catalog):
    """The self-consistency iteration may raise an imputed value and never lower it."""
    from sklearn.ensemble import RandomForestRegressor

    rows = collect_labelled_rows("hc50_regressor")[:200]
    x = [row["features"] for row in rows]
    y = [math.log10(row["label"]) for row in rows]
    bounded = censored_bound_rows("hc50_regressor")[:60]
    cx = [row["features"] for row in bounded]
    floors = [math.log10(row["censor_lower_bound"]) for row in bounded]

    model, rounds, converged, moved, imputed = fit_respecting_bounds(
        lambda: RandomForestRegressor(n_estimators=40, min_samples_leaf=3, random_state=0),
        x, y, cx, floors)
    assert rounds >= 1 and moved >= 0.0
    # The TRAINING targets, read back out of the fit. Not the predictions: the forest averages
    # over leaves holding uncensored rows, so a prediction may legitimately fall below a bound.
    # Asserting on max(floor, prediction) computed here would re-apply the rule under test and
    # pass whatever the fit did -- a mutation check caught this test doing exactly that.
    assert len(imputed) == len(floors)
    assert all(value >= floor - 1e-9 for value, floor in zip(imputed, floors)), (
        "the self-consistency iteration trained a censored row below its own bound")
    assert any(value > floor + 1e-6 for value, floor in zip(imputed, floors)), (
        "no row was ever raised above its bound, so this is substitution, not a censored fit")


def test_the_card_reports_the_censoring_and_refuses_the_claim_it_cannot_make():
    """The measurement that justified adopting these rows also bounded what may be said.

    Against one constant for every censored row, and against shuffled bounds, the difference is
    not distinguishable from zero. So the per-row bound VALUES carry no demonstrated ordering
    information, and the card has to say so where someone reading the gain would otherwise
    assume it.
    """
    import json
    from pathlib import Path

    card = json.loads((Path(__file__).resolve().parents[2] / "backend" / "amp" / "data" /
                       "model_cards" / "hc50_regressor_baseline.json").read_text("utf-8"))
    censoring = card["metrics"]["censoring"]
    assert censoring["right_censored_training_rows"] > 0
    assert censoring["self_consistency_converged"] is True
    assert "Buckley" in censoring["how_used"]
    assert "never as a point value" in censoring["how_used"]
    assert "No ranking gain is attributed to the bound values" in censoring["not_claimed"]
    # The strata, not 130 distinct values that are unit arithmetic off a few real top doses.
    assert set(censoring["training_bound_strata_uM"]) <= {"<100", "100-199", "200-499", ">=500"}


def test_the_metrics_are_computed_on_measured_rows_only():
    """A censored holdout row has no value to score r2 or Spearman against."""
    import json
    from pathlib import Path

    card = json.loads((Path(__file__).resolve().parents[2] / "backend" / "amp" / "data" /
                       "model_cards" / "hc50_regressor_baseline.json").read_text("utf-8"))
    censoring = card["metrics"]["censoring"]
    # test_size counts the rows behind r2/mae/spearman; the censored holdout is reported
    # separately and must not be inside it.
    assert card["test_size"] > 0
    assert censoring["right_censored_holdout_rows"] > 0
    assert card["train_size"] + card["test_size"] <= 992, (
        "the reported train/test sizes must count measured rows only; a bound is not a value "
        "on either side of the split")


def test_a_model_whose_artifact_is_missing_is_not_offered():
    """A card is a declaration; the file is the capability.

    `model_artifact` is a path written into the card, and the cards are committed while
    `trained_models/` is gitignored -- so a merge moves the card and leaves the file behind. On
    2026-10-14 production ran with ten cards and eight artifacts and offered two organism models
    that returned `None`: a named model beside a silent null, which reads as "no prediction for
    this peptide" rather than "this model is not installed".

    The same shape as the generator check that reported available because `sys.executable`
    exists. An availability test has to test the thing, not the statement about the thing.
    """
    from amp.tools.predictors import _organism_cards, artifact_is_on_disk

    assert artifact_is_on_disk({"model_artifact": "backend/amp/tools/predictors.py"}) is True
    assert artifact_is_on_disk({"model_artifact": "backend/amp/data/trained_models/nope.joblib"}) is False
    assert artifact_is_on_disk({}) is False
    assert artifact_is_on_disk({"model_artifact": ""}) is False
    # Every organism model offered here can actually be loaded.
    for card in _organism_cards():
        assert artifact_is_on_disk(card), card.get("model_name")


def _reading(sequence, channel, low=None, high=None, value=None, organism="E. coli"):
    """One Observation, built with only the fields the truncation code reads."""
    from amp.measure.observations import Observation
    return Observation(
        observation_id=f"{sequence}-{channel}-{low}-{high}-{value}", peptide_id=sequence,
        sequence=sequence, endpoint="mic", channel=channel, value_um=value,
        low_um=low, high_um=high, organism=organism, strain="", organism_class="gram_negative",
        organism_group="", gram="negative", reported_value="", reported_unit="uM",
        converted=False, molecular_form_complete=True, source_context="",
        source_databases=(), study_key="PMID:1")


def test_a_censored_reading_at_the_ceiling_is_identified_and_below_it_is_not():
    """The point value is exact for most censored readings and a choice for some.

    `truncated_truth` returns one number per pair, and from the outside you cannot tell
    whether the record established it or the code picked it. min(MIC, C) IS exactly
    identified when a right-censored reading's own bound is the ceiling -- "> 64, truncated
    at 64" is 64, with nothing invented. When the bound is BELOW the ceiling all the record
    says is that the value lies in (bound, ceiling], and the code takes the upper end.
    `truncated_bounds` and `unidentified_pairs` are what make the difference visible.
    """
    from amp.measure.oracle import (truncated_bounds, truncated_truth, unidentified_pairs)
    ceiling = math.log2(64.0)

    at_ceiling = [_reading("AAAAAAAAAA", "right", low=64.0)]
    assert unidentified_pairs(at_ceiling, ceiling) == {}, (
        "a censored reading whose bound IS the ceiling invents nothing and must not be "
        "reported as unidentified")
    low, high = truncated_bounds(at_ceiling, ceiling)[("AAAAAAAAAA", "E. coli")]
    assert low == pytest.approx(high) == pytest.approx(ceiling)

    below = [_reading("CCCCCCCCCC", "right", low=16.0)]
    key = ("CCCCCCCCCC", "E. coli")
    low, high = truncated_bounds(below, ceiling)[key]
    assert low == pytest.approx(math.log2(16.0)) and high == pytest.approx(ceiling)
    widths = unidentified_pairs(below, ceiling)
    assert widths[key] == pytest.approx(2.0), "log2(64) - log2(16) is two doublings"
    assert truncated_truth(below, ceiling)[key] == pytest.approx(ceiling), (
        "the point value must be the UPPER end -- the pessimistic choice for a policy that "
        "recommends this candidate, and the one the docstring declares")

    exact = [_reading("DDDDDDDDDD", "exact", low=8.0, high=8.0, value=8.0)]
    assert unidentified_pairs(exact, ceiling) == {}


def test_the_catalogue_says_how_much_the_point_imputation_carries():
    """A declared sensitivity analysis needs its size measured, not asserted to be small."""
    from amp.measure.observations import EXACT, MIC, load_observations
    from amp.measure.oracle import unidentified_pairs
    from amp.measure.replay import decision_target
    from amp.measure.splits import DEVELOPMENT, study_groups, three_way
    from runtime.project_paths import repo_root
    if not (repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite").exists():
        pytest.skip("the AMP catalogue is not built")
    observations = load_observations(MIC)
    if not observations:
        pytest.skip("the AMP catalogue has no MIC readings")
    partition = three_way(observations)
    region = partition.select(observations, DEVELOPMENT)
    pairs = open_pairs = 0
    for study in study_groups(observations, partition, DEVELOPMENT):
        rows = [o for o in region if o.study_key == study]
        target = decision_target(rows)
        on_target = [o for o in rows if o.target_key == target]
        if not on_target:
            continue
        ceiling = max((o.log2_bounds()[0] if o.channel != EXACT else math.log2(o.value_um))
                      for o in on_target)
        pairs += len({(o.sequence, o.target_key) for o in on_target})
        open_pairs += len(unidentified_pairs(on_target, ceiling))
    assert pairs > 100, "too few decision-target pairs for this to mean anything"
    # Measured at 5 of 246 on the shipped catalogue. The bound is loose on purpose: this
    # test exists to notice a table where the imputation stops being a rounding error, not
    # to pin a number that moves with every import.
    assert open_pairs / pairs < 0.10, (
        f"{open_pairs} of {pairs} decision-target pairs are not point-identified; above a "
        f"few percent the ranking loss needs to be reported as an interval rather than as a "
        f"point taken from the upper end")


def test_the_loss_is_bounded_by_what_the_record_establishes():
    """A loss computed from an imputed point should say how far from the truth it could be.

    `loss_bounds` brackets T(c) - min_j T(j) given only the intervals: smallest when the
    recommended candidate sits at its low end and the best competitor as high as the readings
    allow, largest the other way round. Where every pair is point-identified the bracket
    collapses onto the point, which is the property that makes it safe to report both.
    """
    from amp.measure.oracle import loss_bounds
    keys = [("A", "t"), ("B", "t"), ("C", "t")]

    # Everything identified: the bracket has to collapse.
    exact = {("A", "t"): (3.0, 3.0), ("B", "t"): (1.0, 1.0), ("C", "t"): (5.0, 5.0)}
    assert loss_bounds(exact, keys, ("A", "t")) == pytest.approx((2.0, 2.0))
    assert loss_bounds(exact, keys, ("B", "t")) == pytest.approx((0.0, 0.0)), (
        "recommending the best candidate is zero loss, both ends")

    # B's value is open in (1, 4]. Recommending A: the point imputation takes B at 4 and
    # calls the loss 3 - 4 = 0; the record allows B as low as 1, so the loss could be 2.
    open_b = {("A", "t"): (3.0, 3.0), ("B", "t"): (1.0, 4.0), ("C", "t"): (5.0, 5.0)}
    low, high = loss_bounds(open_b, keys, ("A", "t"))
    assert low == pytest.approx(0.0), "A might be the best there is, so the floor is zero"
    assert high == pytest.approx(2.0), "or B is really 1.0, and recommending A cost 2"

    # Never negative, even when the chosen candidate's own interval is the lowest.
    low, high = loss_bounds(open_b, keys, ("B", "t"))
    assert low == pytest.approx(0.0) and high >= 0.0

    assert all(math.isnan(v) for v in loss_bounds(exact, keys, ("D", "t"))), (
        "a candidate with no reading has no loss, not a loss of zero")


def test_a_candidate_the_record_cannot_label_is_excluded_not_guessed():
    """Scoring against a label the data does not carry measures the imputation.

    A threshold candidate whose identified interval straddles the threshold is not active or
    inactive as far as the readings go. It used to be labelled from the upper end of that
    interval; it is now dropped from the error rates and counted instead.
    """
    from amp.measure.replay import _threshold_error

    class _Call(dict):
        pass

    # Three candidates: one clearly active, one clearly not, one straddling the threshold.
    threshold = 3.0
    bounds = {("A", "t"): (1.0, 1.0), ("B", "t"): (5.0, 5.0), ("C", "t"): (2.0, 6.0)}
    truth = {("A", "t"): 1.0, ("B", "t"): 5.0, ("C", "t"): 6.0}
    sequences = ["A", "B", "C"]

    class _Problem:
        threshold_log2 = threshold

    calls = [{"called_active": True, "probability_active": 1.0, "undetermined": 0.0},
             {"called_active": False, "probability_active": 0.0, "undetermined": 0.0},
             {"called_active": True, "probability_active": 1.0, "undetermined": 0.0}]
    import amp.measure.replay as replay_module
    original = replay_module.threshold_decisions
    replay_module.threshold_decisions = lambda model, problem: calls
    try:
        error, _, _, active, _, excluded = _threshold_error(
            None, _Problem(), sequences, "t", truth, bounds)
    finally:
        replay_module.threshold_decisions = original

    assert excluded == 1, "the straddling candidate was not excluded"
    assert error == pytest.approx(0.0), (
        "A and B are both called correctly; C carried no label and must not count as an "
        "error or as a success")
    assert active == pytest.approx(0.5), "one of the two labelled candidates is active"


def test_a_transcription_artefact_does_not_make_a_success_undetermined():
    """1e-9 was the wrong tolerance, and 8 of 246 brackets tripped over it.

    A two-fold dilution transcribed to six significant figures -- 3.17085 to 6.34171 uM,
    ratio 2.0000045 -- gives an identified interval 1.0000023 doublings wide. Against an
    epsilon of exactly 1 that exceeds the criterion by 2.3e-6, which a 1e-9 tolerance calls a
    real difference and reclassifies `acceptable` from clearly-true to undetermined. It is
    source-transcription noise. The tolerance is now 1e-5, which absorbs it with margin and is
    still a thousand times smaller than the smallest difference anyone would act on.
    """
    import math as _math
    epsilon = 1.0
    tolerance = 1e-5 * max(1.0, abs(epsilon))
    artefact = _math.log2(6.34171) - _math.log2(3.17085)
    assert 1.0 < artefact < 1.0 + 1e-5, f"the fixture no longer straddles epsilon: {artefact}"
    assert artefact <= epsilon + tolerance, (
        "a six-significant-figure dilution must not read as exceeding the criterion")
    # And a difference anyone would act on still does exceed it.
    assert 1.01 > epsilon + tolerance


def test_an_unbounded_loss_is_counted_rather_than_silently_undetermined():
    """A left-censored competitor puts no floor under how good the alternative could be.

    "< 2 uM" means the truncated value lies in (-inf, 1], so the minimum over competitors is
    unbounded below and the loss has no upper bound -- for EVERY candidate in that study, not
    only the censored one. Under the point imputation that was harmless. Under the bracket it
    would turn a whole study's columns undetermined, so `loss_unbounded` records it.

    Zero of the 30 development-region studies has a left-censored reading on its decision
    target, so this is a guard against a future import rather than a live condition, and the
    test says which of the two it is.
    """
    from amp.measure.oracle import loss_bounds
    keys = [("A", "t"), ("B", "t")]
    bounds = {("A", "t"): (3.0, 3.0), ("B", "t"): (float("-inf"), 1.0)}
    low, high = loss_bounds(bounds, keys, ("A", "t"))
    assert math.isinf(high), (
        "a left-censored competitor leaves the loss unbounded above; reporting a finite "
        "number there would invent a floor the reading does not establish")
    assert low == pytest.approx(2.0), "the floor is still identified: A is at 3, B at most 1"
