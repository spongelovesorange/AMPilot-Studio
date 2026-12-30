"""A study's overall offset cancels in every ranking comparison. The algebra is the test.

The method rests on a distinction that is easy to state and easy to lose: knowing precisely
how high an unfamiliar laboratory's readings run tells you nothing about which of its peptides
to pick, and everything about whether any of them clears an absolute activity threshold. The
comparison a ranking turns on is u_i - u_j, and a common intercept is zero in it.

If this ever stops holding, the measurements in docs/method_measurements.md stop meaning what
they say: `tools/measure_study_adaptation.py` reports a ranking loss that moves by exactly
0.0000 under an offset correction in 30 of 30 held-out studies, and that figure is this
algebra showing up in the data rather than a coincidence.

What a pass establishes: the offset cancels in ranking and does not in a threshold decision;
the contrast rank is 0, 1 and 2 at r = 1, 2 and 3, so only r = 3 can tell two ranking
decisions apart; and the prior's two levels add up to the pooled spread they were taken from.
"""
from __future__ import annotations

import hashlib

import math

import numpy as np
import pytest

from amp.measure.adaptation import StudyBasis, StudyModel, StudyPrior, fit_prior, plug_in_offset
from amp.measure.baselines import (PER_READING_DROPPED, fit_baseline)
from amp.measure.observations import EXACT, MIC, load_observations
from amp.measure.policies import (DecisionProblem, PolicyState, RANKING, THRESHOLD,
                                  recommend, threshold_decisions)
from amp.measure.splits import CALIBRATION, DEVELOPMENT, study_groups, three_way
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


def test_the_contrast_rank_is_what_each_basis_can_actually_distinguish():
    """r = 1 cannot tell two ranking decisions apart; that is why r = 3 is the formal choice."""
    sequences = ["GIGKFLHSAKKFGKAFVGEIMNS", "KWKLFKKIGIGKFLHSAKKF",
                 "FLPIIGKLLSGLL", "RWRWRWRWRW", "AAAAAAKKKKWWW", "GLFDIIKKIAESF"]
    assert StudyBasis(dimension=1).effective_rank(sequences) == 0
    assert StudyBasis.fit([], 2).dimension == 2
    # Fitted on a real spread so the standardisation is not degenerate.
    basis2 = StudyBasis(dimension=2, charge_mean=2.0, charge_sd=2.0)
    basis3 = StudyBasis(dimension=3, charge_mean=2.0, charge_sd=2.0,
                        gravy_mean=0.0, gravy_sd=0.5)
    assert basis2.effective_rank(sequences) == 1
    assert basis3.effective_rank(sequences) == 2
    with pytest.raises(ValueError):
        StudyBasis.fit([], 4)


def test_a_common_offset_moves_every_prediction_and_no_ranking():
    """The whole reason the decision layer needs more than an intercept."""
    designs = [StudyBasis(dimension=1).design(sequence) for sequence in ("AAAKK", "WWWRR")]
    assert all(np.allclose(design, [1.0]) for design in designs)
    offset = designs[0] - designs[1]
    assert np.allclose(offset, [0.0]), (
        "the difference of two intercept-only designs is not zero, so the claim that a study "
        "offset cancels in a ranking comparison no longer holds")
    # And at r = 3 it does not vanish: the molecular directions survive the difference.
    basis = StudyBasis(dimension=3, charge_mean=2.0, charge_sd=2.0, gravy_mean=0.0, gravy_sd=0.5)
    difference = basis.design("AAAKK") - basis.design("WWWRR")
    assert difference[0] == 0.0
    assert np.any(np.abs(difference[1:]) > 1e-6)


def _every_third_peptide(observations):
    """A third of the peptides, chosen by a hash of the sequence so the subset is fixed.

    The identities this module checks -- the two levels of the prior adding up to the spread
    they came from, an offset leaving a ranking alone, the plug-in being a mean residual --
    are properties of the estimator and hold at any sample size. Fitting the base on all
    31,023 development readings cost 5.8 s of a CI job that is capped at ten minutes and has
    been killed at that cap once; a third costs under two. The full-size figures are the
    measurement tools' job and docs/measurement_decision_method.md reports them from there.

    By hash and not by the first N: the catalogue is ordered by accession, so a head slice
    would be one alphabetical corner of it, and families cluster by accession.
    """
    keep = set()
    for observation in observations:
        if hashlib.sha256(observation.sequence.encode()).digest()[0] % 3 == 0:
            keep.add(observation.sequence)
    return [o for o in observations if o.sequence in keep]


@pytest.fixture(scope="module")
def fitted():
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    observations = load_observations(MIC)
    if not observations:
        pytest.skip("the AMP catalogue has no MIC readings")
    observations = _every_third_peptide(observations)
    partition = three_way(observations)
    development = partition.select(observations, DEVELOPMENT)
    calibration = partition.select(observations, CALIBRATION)
    base = fit_baseline(PER_READING_DROPPED, development).calibrate(calibration)
    basis = StudyBasis.fit(development, 3)
    prior = fit_prior(calibration, base, basis)
    return observations, partition, development, calibration, base, basis, prior


def test_the_two_levels_of_the_prior_add_up_to_the_spread_they_came_from(fitted):
    """between-study variance + within-study variance = the pooled residual variance.

    The check that caught the first version of this fit, which took the likelihood's sigma
    from repeat measurements -- a measurement-noise figure -- and then fitted the prior
    scales against it. The slope prior came out at 1.97 log2 units per standard deviation of
    charge, wider than the pooled spread of the whole endpoint, and no decomposition of
    anything could have added up.
    """
    *_, base, basis, prior = fitted
    combined = math.sqrt(prior.intercept_sd ** 2 + prior.sigma ** 2)
    assert combined == pytest.approx(base.sd, rel=0.15), (
        f"study offset {prior.intercept_sd:.3f} and within-study {prior.sigma:.3f} combine to "
        f"{combined:.3f}, against a pooled predictive sd of {base.sd:.3f}")
    # The repeat noise is a measurement-only figure and must be the SMALLER of the two.
    assert prior.repeat_sigma < prior.sigma, (
        "the within-study residual is no larger than the repeat noise, which would mean the "
        "base model is as good as the assay is repeatable")
    assert prior.studies_used >= 10
    assert prior.repeat_degrees_of_freedom > 100
    assert prior.notes["intercept_clamped"] == 0.0


def test_an_offset_correction_cannot_change_which_candidate_is_recommended(fitted):
    """On a real held-out study, with real readings, and on EVERY target it measured.

    This test used to pick one target:

        target = max({o.target_key for o in rows},
                     key=lambda key: len({o.sequence for o in rows if o.target_key == key}))

    and `max` returns the FIRST maximal element in iteration order. Eleven of this study's
    fifteen targets tie at eight distinct sequences, and the iteration order of a set of
    strings is randomised per process, so each run silently tested one of eleven different
    things. It failed in two of five full-suite runs and passed alone, which reads like
    cross-test pollution -- the live catalogue being written underneath it, the family cache
    in runtime_root() -- and was neither: it fails alone too, one run in six, because the
    lottery is inside the test.

    Enumerating all fifteen targets in one process located it without roulette, and the
    assertion that was failing is NOT the ranking identity. That one holds on every target,
    and holds exactly: the posterior means move by a single shared scalar, bitwise, so the
    spread of the per-candidate shift is 0.0 and not merely small. What failed is the other
    half, the floor on how far a threshold probability moves, and the cause is dated:

        target                         latent mean   next reading
        Bacillus subtilis|KCTC 1918         0.0276         0.0064   <- under the 0.01 floor
        Bacillus subtilis                   0.0272         0.0113
        Bacillus megaterium|KCTC 1096       0.0409         0.0125
        Staphylococcus aureus               0.0665         0.0643
        Escherichia coli                    0.2594         0.0894

    `threshold_decisions` reported the latent mean's probability until 2026-10-15 and now
    reports the next reading's, which adds the study's own sigma (1.80 log2 here) in
    quadrature. A wider predictive distribution moves less under five readings, so every
    one of the fifteen cleared 0.01 before that change and one no longer does. The floor was
    calibrated against a quantity the code had stopped reporting.

    So the test now does three things instead of one, and no run picks a different one:

      * every target with support readings is checked, so the identity is established fifteen
        times rather than once by lottery;
      * the identity is asserted as the identity -- one shared shift -- rather than through
        the single consequence that the top candidate is unchanged, which a near-tie could
        satisfy by accident;
      * the threshold half asserts what the algebra actually guarantees, that the movement is
        non-zero on every target, plus one material movement somewhere in the study. The
        smallest movement is left unasserted on purpose: it is a property of the current
        predictive form, 0.0064 today, and pinning it would be pinning a modelling choice
        inside a test about algebra.
    """
    observations, partition, development, _, base, basis, prior = fitted
    study = study_groups(observations, partition, DEVELOPMENT)[0]
    rows = [o for o in development if o.study_key == study]

    intercept_only = StudyBasis.fit(development, 1)
    model = StudyModel.start(base, intercept_only,
                             StudyPrior(intercept_sd=prior.intercept_sd, slope_sd=0.05,
                                        sigma=prior.sigma))

    movements: dict[str, float] = {}
    for target in sorted({o.target_key for o in rows}):
        query = [o for o in rows if o.target_key == target]
        support = [o for o in rows if o.target_key != target and o.channel == EXACT][:5]
        if not support:
            continue
        candidates = tuple((o.sequence, o.organism, o.organism_class) for o in query)
        adapted = model.observe_all(support)
        ranking = DecisionProblem(candidates=candidates, kind=RANKING)

        before_means = np.asarray(PolicyState.build(model, ranking, ()).means, dtype=float)
        after_means = np.asarray(PolicyState.build(adapted, ranking, ()).means, dtype=float)
        shift = after_means - before_means
        spread = float(shift.max() - shift.min())
        assert spread <= 1e-12, (
            f"on {target} an intercept-only adaptation shifted candidates by DIFFERENT "
            f"amounts (spread {spread:.3e}), so it is not an offset and the algebra that "
            f"makes a ranking offset-free does not apply")
        assert recommend(model, ranking)[0] == recommend(adapted, ranking)[0], (
            f"on {target} an intercept-only adaptation changed which candidate is "
            f"recommended, which the algebra forbids")

        problem = DecisionProblem(candidates=candidates, kind=THRESHOLD, threshold_log2=3.0)
        settled_before = threshold_decisions(model, problem)
        settled_after = threshold_decisions(adapted, problem)
        movements[target] = max(abs(a["probability_active"] - b["probability_active"])
                                for a, b in zip(settled_before, settled_after))
        assert movements[target] > 0.0, (
            f"on {target} five reference readings moved no threshold probability at all, so "
            f"the adaptation is not reaching the decision it is supposed to inform")

    assert len(movements) >= 10, (
        f"only {len(movements)} targets of this study were checked; the identity is supposed "
        f"to be established across the study, not on one target")
    assert max(movements.values()) > 0.05, (
        f"the largest threshold movement anywhere in this study is "
        f"{max(movements.values()):.4f}; five readings should move at least one decision "
        f"materially, or the adaptation informs nothing")


def test_the_plug_in_offset_is_the_mean_residual_and_nothing_cleverer(fitted):
    """It is the baseline, so it has to be exactly what it says it is."""
    observations, partition, development, _, base, _, _ = fitted
    study = study_groups(observations, partition, DEVELOPMENT)[0]
    rows = [o for o in development if o.study_key == study and o.channel == EXACT][:6]
    offset = plug_in_offset(base, rows)
    predictions = base.predict(rows)
    expected = float(np.mean([math.log2(o.value_um) - p.mean
                              for o, p in zip(rows, predictions)]))
    assert offset == pytest.approx(expected)
    assert plug_in_offset(base, []) == 0.0


def test_calibration_rejects_training_peptides_even_with_new_observation_ids(fitted):
    from dataclasses import replace
    _, _, development, _, base, _, _ = fitted
    disguised = [replace(o, observation_id=f"new-{i}", study_key="new-study")
                 for i, o in enumerate(development[:60])]
    with pytest.raises(ValueError, match="overlaps"):
        base.calibrate(disguised)


def test_calibration_rejects_a_training_study_even_with_new_peptides(fitted):
    from dataclasses import replace
    _, _, development, calibration, base, _, _ = fitted
    study = next(o.study_key for o in development if o.study_key)
    disguised = [replace(o, study_key=study) for o in calibration[:60]]
    with pytest.raises(ValueError, match="overlaps"):
        base.calibrate(disguised)


def test_legacy_models_remain_predictable_but_cannot_be_silently_recalibrated(fitted):
    from dataclasses import replace
    _, _, _, calibration, base, _, _ = fitted
    legacy = replace(base, notes={})
    assert legacy.predict(calibration[:1]) == base.predict(calibration[:1])
    with pytest.raises(ValueError, match="legacy model"):
        legacy.calibrate(calibration)
