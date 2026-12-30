"""What a few readings from an unfamiliar study tell you about the rest of its candidates.

A database says this peptide is good. A researcher in a different lab, with a different
strain, a different medium and a different inoculum, asks whether that still holds. The
honest answer is a distribution, and the useful question is what a handful of reference
measurements does to it.

With the base prediction mu(x) frozen, this module estimates the study's departure from it:

    Y = mu(x) + u(x)^T beta + eps,   eps ~ N(0, sigma^2),   beta ~ N(0, V)

  r = 1   u(x) = [1]                      the study is offset from the base prediction
  r = 2   u(x) = [1, charge]              and tilted along one molecular direction
  r = 3   u(x) = [1, charge, hydropathy]  and along a second, independent one

r = 3 is the formal choice, for a reason that is not "more is better": with an intercept and
ONE direction every ranking contrast u_i - u_j is a multiple of that direction, so a
measurement-planning rule built on the contrast variance cannot tell two decisions apart.
`tests/science/test_a_bound_is_information_not_a_number.py` measures that collapse rather
than asserting it. r = 1 and r = 2 stay as ablations, which is also how the degeneracy stays
visible: if r = 2 performs as well as r = 3 at predicting, the second direction is earning
its place in the DECISION layer and nowhere else, and that has to be said in those words.

The two directions are declared, not searched: net charge and GRAVY hydropathy, the two axes
the AMP literature has used to describe these peptides for thirty years, standardised on the
development region. `effective_rank` checks that they actually vary in the candidate pool,
because a basis that is degenerate on the data is a basis with fewer columns than it claims.

beta is shared by every reading in the study and that is the whole point: one reference
measurement on one peptide moves the predictions for all of them. The prior scales and sigma
are fitted in the calibration region by `fit_prior`, never chosen here.
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Sequence

import numpy as np

from ..tools.sequence_utils import calculate_sequence_metrics
from .baselines import FittedBaseline, Prediction
from .censored import EXACT as CHANNEL_EXACT
from .censored import (GaussianPosterior, GridPosterior, _dot, information_retention,
                       log_likelihood, repeat_noise_sd)
from .observations import EXACT, Observation

NO_ADAPTATION = "none"
PLUG_IN_OFFSET = "plug_in_offset"
BAYES = "bayes_r{dimension}"


@dataclass(frozen=True)
class StudyBasis:
    """u(x), with the standardisation it was fitted with."""

    dimension: int
    charge_mean: float = 0.0
    charge_sd: float = 1.0
    gravy_mean: float = 0.0
    gravy_sd: float = 1.0

    @classmethod
    def fit(cls, observations: Iterable[Observation], dimension: int) -> "StudyBasis":
        if dimension not in (1, 2, 3):
            raise ValueError(f"the study basis holds 1, 2 or 3 columns, not {dimension}")
        charges, gravies = [], []
        for sequence in {o.sequence for o in observations}:
            metrics = calculate_sequence_metrics(sequence)
            charges.append(float(metrics.get("net_charge") or 0.0))
            gravies.append(float(metrics.get("hydrophobicity") or 0.0))
        if not charges:
            return cls(dimension=dimension)
        return cls(dimension=dimension,
                   charge_mean=float(np.mean(charges)),
                   charge_sd=max(float(np.std(charges)), 1e-6),
                   gravy_mean=float(np.mean(gravies)),
                   gravy_sd=max(float(np.std(gravies)), 1e-6))

    def design(self, sequence: str) -> np.ndarray:
        if self.dimension == 1:
            return np.array([1.0])
        metrics = calculate_sequence_metrics(sequence)
        charge = (float(metrics.get("net_charge") or 0.0) - self.charge_mean) / self.charge_sd
        if self.dimension == 2:
            return np.array([1.0, charge])
        gravy = (float(metrics.get("hydrophobicity") or 0.0) - self.gravy_mean) / self.gravy_sd
        return np.array([1.0, charge, gravy])

    def effective_rank(self, sequences: Sequence[str], tolerance: float = 1e-6) -> int:
        """The rank of the CONTRAST matrix over a candidate pool, which is what decides.

        Ranking compares u_i - u_j, and the intercept cancels in every such difference. A
        pool whose contrast matrix has rank 1 cannot distinguish two comparisons however many
        columns the basis declares, so this is the quantity to check, not the rank of u.
        """
        if len(sequences) < 2:
            return 0
        designs = np.array([self.design(sequence) for sequence in sequences])
        contrasts = designs[1:] - designs[0]
        if contrasts.size == 0:
            return 0
        singular = np.linalg.svd(contrasts, compute_uv=False)
        return int(np.sum(singular > tolerance * max(singular[0], 1e-30)))


@dataclass
class StudyPrior:
    """How much studies differ, and how far a reading sits from its own study's fit.

    `sigma` is the second of those: the within-study residual scale, which is what the
    likelihood needs. It is NOT the repeat-measurement noise, and the difference matters. A
    repeat of the same peptide against the same organism inside the same record differs by
    1.06 log2 units in this catalogue, and that is a measurement-noise estimate; a reading's
    distance from its own study's fitted line is larger, because the base model is also wrong
    about that peptide. Using the repeat figure as the likelihood's sigma makes every reading
    look more informative than it is, and the prior scales fitted against it come out too
    wide -- which is how the first version of this reached a slope prior of 1.97 log2 units
    per standard deviation of charge, wider than the pooled spread of the whole endpoint.

    `repeat_sigma` is kept beside it because the pair is a decomposition worth reporting:
    measurement noise against model error inside one study.
    """

    intercept_sd: float
    slope_sd: float
    sigma: float
    repeat_sigma: float = float("nan")
    studies_used: int = 0
    repeat_degrees_of_freedom: int = 0
    residual_degrees_of_freedom: int = 0
    notes: dict[str, float] = field(default_factory=dict)


def _robust_sd(values: Sequence[float]) -> float:
    """1.4826 * median absolute deviation: a spread one broken study cannot set.

    The first version of this function used the sample variance, and a handful of studies
    whose peptides barely vary in charge gave least-squares slopes in the hundreds. The prior
    came out at an intercept sd of 369 log2 units -- a study offset of 2^369 -- and every
    posterior built on it was flat, every margin was in the hundreds, and the adaptation
    could not move. A single pathological study cannot do that to a median.
    """
    if len(values) < 3:
        return float("nan")
    array = np.asarray(sorted(float(value) for value in values), dtype=float)
    median = float(np.median(array))
    deviation = float(np.median(np.abs(array - median)))
    return 1.4826 * deviation


# A study is a laboratory, a medium, an inoculum and a strain collection. It is not a change
# of units: an offset beyond eight doublings is a data error, not a study effect, and the
# prior says so rather than widening to accommodate it. Both ends are declared and the fit
# reports when it hit one.
PRIOR_SD_FLOOR = 0.05
PRIOR_SD_CEILING = 8.0
# A study's own slope is only estimable where its peptides actually vary along the basis
# directions. The smallest singular value of its centred design has to clear this, or the
# study contributes to the intercept prior and to nothing else.
MINIMUM_DESIGN_SPREAD = 1.0


def fit_prior(observations: Sequence[Observation], base: FittedBaseline, basis: StudyBasis,
              *, minimum_readings: int = 6, minimum_slope_readings: int = 12) -> StudyPrior:
    """Fit the within-study scale and the prior scales on one region's readings.

    A two-level decomposition, in the order the levels depend on each other:

      1. For every study with enough readings, fit its own least squares of the base model's
         residual on u(x). The pooled residual mean square of those fits is `sigma`: how far
         a reading sits from its own study's line, which is measurement noise AND the base
         model being wrong about that peptide. This is the scale the likelihood uses.
      2. The spread of the fitted coefficients across studies, with the sampling variance of
         each fit -- computed with the sigma from step 1, not with the repeat noise --
         subtracted off. A study with six readings contributes its own noise to that spread,
         and without the correction the prior comes out too wide and every adaptation looks
         timid.

    The repeat-measurement noise is estimated as well and reported, because the pair of
    numbers is the interesting decomposition and because using the smaller of them as the
    likelihood's sigma is the mistake this docstring exists to prevent.

    Both prior scales are robust spreads -- a median absolute deviation, not a variance -- and
    both are clamped to a declared range, with the clamp reported. A study is a laboratory, a
    medium and an inoculum; an offset beyond eight doublings is a data error, not a study
    effect, and the prior should not widen to accommodate one.
    """
    exact = [o for o in observations if o.channel == EXACT]
    repeats: dict[tuple[str, str, str], list[float]] = defaultdict(list)
    for observation in exact:
        key = (observation.sequence, observation.target_key, observation.study_key)
        repeats[key].append(math.log2(observation.value_um))
    repeat_sigma, repeat_degrees = repeat_noise_sd(
        [values for values in repeats.values() if len(values) > 1])

    by_study: dict[str, list[Observation]] = defaultdict(list)
    for observation in exact:
        if observation.study_key:
            by_study[observation.study_key].append(observation)

    intercepts: list[float] = []
    slopes: list[float] = []
    leverage_intercept: list[float] = []
    leverage_slope: list[float] = []
    squared_error = 0.0
    residual_degrees = 0
    skipped_for_spread = 0
    for rows in by_study.values():
        if len(rows) < minimum_readings:
            continue
        predictions = base.predict(rows)
        residual = np.array([math.log2(o.value_um) - p.mean
                             for o, p in zip(rows, predictions)])
        intercepts.append(float(np.mean(residual)))
        leverage_intercept.append(1.0 / len(rows))
        design = np.array([basis.design(o.sequence) for o in rows])
        fitted_slope = False
        if basis.dimension > 1 and len(rows) >= minimum_slope_readings:
            # One direction at a time. A joint fit of all r - 1 slopes needs a study whose
            # peptides vary along every direction at once, and at r = 3 only 6 of 35
            # calibration studies do, which is too few to set a prior scale from. A marginal
            # slope is not the partial slope the model will estimate, but as a SCALE for how
            # much studies tilt along a molecular direction it uses 17 to 25 studies instead
            # of 6, and that trade is declared rather than discovered later.
            for column in range(1, basis.dimension):
                values = design[:, column]
                if float(np.std(values)) * math.sqrt(len(values)) < MINIMUM_DESIGN_SPREAD:
                    skipped_for_spread += 1
                    continue
                marginal = np.column_stack([np.ones(len(rows)), values])
                gram = marginal.T @ marginal
                try:
                    inverse = np.linalg.inv(gram)
                except np.linalg.LinAlgError:
                    skipped_for_spread += 1
                    continue
                coefficients = inverse @ marginal.T @ residual
                slopes.append(float(coefficients[1]))
                leverage_slope.append(float(np.diag(inverse)[1]))
                fitted_slope = True
        # The residual scale comes from the intercept-only fit in every case, so that it is
        # the same quantity for every study whatever its design supports: how far a reading
        # sits from its own study's LEVEL. A per-study slope fitted on twelve readings would
        # otherwise take a bite out of sigma that a six-reading study cannot take.
        squared_error += float(np.sum((residual - np.mean(residual)) ** 2))
        residual_degrees += len(rows) - 1
    sigma = math.sqrt(squared_error / residual_degrees) if residual_degrees > 0 else float("nan")
    if not math.isfinite(sigma) or sigma <= 0:
        sigma = repeat_sigma if math.isfinite(repeat_sigma) and repeat_sigma > 0 else 1.0

    def corrected(values: Sequence[float], leverage: Sequence[float],
                  fallback: float) -> tuple[float, bool]:
        spread = _robust_sd(values)
        if not math.isfinite(spread):
            return fallback, True
        noise = float(np.mean(leverage)) * sigma ** 2 if len(leverage) else 0.0
        estimate = math.sqrt(max(spread ** 2 - noise, PRIOR_SD_FLOOR ** 2))
        clamped = min(max(estimate, PRIOR_SD_FLOOR), PRIOR_SD_CEILING)
        return clamped, clamped != estimate

    intercept_sd, intercept_clamped = corrected(intercepts, leverage_intercept, 1.0)
    if basis.dimension == 1:
        slope_sd, slope_clamped = PRIOR_SD_FLOOR, False
    else:
        slope_sd, slope_clamped = corrected(slopes, leverage_slope, 0.2)
    return StudyPrior(
        intercept_sd=intercept_sd, slope_sd=slope_sd, sigma=sigma, repeat_sigma=repeat_sigma,
        studies_used=len(intercepts), repeat_degrees_of_freedom=repeat_degrees,
        residual_degrees_of_freedom=residual_degrees,
        notes={
            "studies_with_a_slope": float(len(slopes) // max(basis.dimension - 1, 1)),
            "studies_without_enough_molecular_spread": float(skipped_for_spread),
            "raw_intercept_spread": float(_robust_sd(intercepts)) if len(intercepts) > 2 else 0.0,
            "raw_slope_spread": float(_robust_sd(slopes)) if len(slopes) > 2 else 0.0,
            "intercept_clamped": float(intercept_clamped),
            "slope_clamped": float(slope_clamped),
            "pooled_base_sd": float(base.sd),
        })


@dataclass
class StudyModel:
    """The frozen base, plus what has been learned about one unfamiliar study.

    Two posteriors are carried deliberately. The Gaussian one is exact while every reading is
    exact and is the closed form the measurement-value rule uses; the grid integrates the
    censored channel without assuming a shape. Keeping both is what makes the approximation
    error visible instead of assumed away.
    """

    base: FittedBaseline
    basis: StudyBasis
    prior: StudyPrior
    gaussian: GaussianPosterior
    grid: GridPosterior
    observed: int = 0
    censored_observed: int = 0

    @classmethod
    def start(cls, base: FittedBaseline, basis: StudyBasis, prior: StudyPrior,
              *, nodes: int = 12) -> "StudyModel":
        gaussian = GaussianPosterior.prior(basis.dimension, prior.intercept_sd, prior.slope_sd)
        return cls(base=base, basis=basis, prior=prior, gaussian=gaussian,
                   grid=GridPosterior.from_gaussian(gaussian, nodes))

    def copy(self) -> "StudyModel":
        return StudyModel(self.base, self.basis, self.prior, self.gaussian.copy(),
                          self.grid.copy(), self.observed, self.censored_observed)

    def base_mean(self, observation: Observation) -> float:
        return self.base.predict([observation])[0].mean

    def observe(self, observation: Observation, *, base_mean: float | None = None) -> "StudyModel":
        """Take one reading of any channel into both posteriors."""
        design = self.basis.design(observation.sequence)
        offset = self.base_mean(observation) if base_mean is None else base_mean
        low, high = observation.log2_bounds()
        updated = self.copy()
        updated.grid = self.grid.update(design, low, high, self.prior.sigma, offset)
        if observation.channel == EXACT:
            updated.gaussian = self.gaussian.update_exact(design, low - offset,
                                                          self.prior.sigma)
        else:
            # The Gaussian posterior has no exact update for an interval. Rather than invent
            # one, it takes the grid's first two moments -- which is the Gaussian
            # APPROXIMATION to a posterior that is no longer Gaussian, and is labelled as one
            # wherever a number comes out of it.
            mean = updated.grid.mean()
            points = updated.grid.points - mean
            covariance = _dot(points.T * updated.grid.weights, points)
            updated.gaussian = GaussianPosterior(mean=mean, covariance=covariance)
        updated.observed = self.observed + 1
        updated.censored_observed = self.censored_observed + (observation.channel != EXACT)
        return updated

    def observe_all(self, observations: Iterable[Observation]) -> "StudyModel":
        model = self
        for observation in observations:
            model = model.observe(observation)
        return model

    def predict(self, observations: Sequence[Observation], *, use_grid: bool = True
                ) -> list[Prediction]:
        """Base prediction plus the study's departure, with the posterior's own width in it."""
        if not observations:
            return []
        base = self.base.predict(observations)
        out = []
        for observation, prediction in zip(observations, base):
            design = self.basis.design(observation.sequence)
            if use_grid:
                mean, variance = self.grid.contrast(design)
            else:
                mean, variance = self.gaussian.predict(design)
            total = math.sqrt(max(variance, 0.0) + self.prior.sigma ** 2)
            out.append(Prediction(mean=prediction.mean + mean, sd=total))
        return out

    def contrast(self, left: Observation, right: Observation, *, use_grid: bool = True
                 ) -> tuple[float, float]:
        """(mean, variance) of the difference in latent means between two candidates.

        This is what a choice between two candidates turns on, and the intercept cancels in
        it, which is why knowing a study's overall offset precisely does not settle a ranking.
        """
        design = self.basis.design(left.sequence) - self.basis.design(right.sequence)
        base = self.base.predict([left, right])
        difference = base[0].mean - base[1].mean
        if use_grid:
            mean, variance = self.grid.contrast(design)
        else:
            mean, variance = self.gaussian.predict(design)
        return difference + mean, variance

    def gaussian_gap(self, contrast: np.ndarray) -> float:
        """How far the Gaussian form has drifted from the integrated one, as a variance ratio.

        1.0 while every reading has been exact. Reported rather than assumed: the closed-form
        measurement value is computed from the Gaussian posterior, and this says what that
        rests on after a censored reading has arrived.
        """
        integrated = self.grid.contrast_variance(contrast)
        approximated = self.gaussian.contrast_variance(contrast)
        if integrated <= 0:
            return float("nan")
        return approximated / integrated


def plug_in_offset(base: FittedBaseline, support: Sequence[Observation]) -> float:
    """The simple correction the Bayesian machinery has to beat: one mean residual.

    Censored readings enter at their bound, which is the only thing a mean can do with them
    and is exactly why this is the baseline rather than the method.
    """
    if not support:
        return 0.0
    predictions = base.predict(support)
    residuals = []
    for observation, prediction in zip(support, predictions):
        low, high = observation.log2_bounds()
        value = low if math.isfinite(low) else high
        residuals.append(float(value) - prediction.mean)
    return float(np.mean(residuals))


def support_and_query(rows: Sequence[Observation], *, max_support: int, seed: int,
                      one_per_peptide: bool = True) -> tuple[list[Observation], list[Observation]]:
    """A nested support pool and the query set every support size is scored on.

    The query set is fixed FIRST and is the same for 0, 1, 3 and 5 reference measurements, so
    a support curve is a curve over one evaluation set rather than four. The support pool is
    shuffled once, and support(k) is its first k, so the sets are nested and a larger support
    can never be a luckier draw.

    `one_per_peptide` keeps the pool to one reading per peptide: two readings of the same
    peptide against the same organism are a repeat, and a "reference measurement" that is a
    repeat of the previous one is not what a researcher would offer.
    """
    import random as _random

    ordered = sorted(rows, key=lambda o: o.observation_id)
    rng = _random.Random(seed)
    pool_candidates = list(ordered)
    rng.shuffle(pool_candidates)
    pool: list[Observation] = []
    seen: set[str] = set()
    for observation in pool_candidates:
        key = observation.sequence if one_per_peptide else observation.observation_id
        if key in seen:
            continue
        seen.add(key)
        pool.append(observation)
        if len(pool) >= max_support:
            break
    chosen = {observation.observation_id for observation in pool}
    query = [observation for observation in ordered if observation.observation_id not in chosen]
    return pool, query
