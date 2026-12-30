"""Five ways to organise the same readings, at the same capacity, scored the same way.

The claim this module exists to test is about observation semantics, not about model class,
so every treatment gets the same estimator, the same feature CONSTRUCTION, the same split and
the same
post-hoc calibration. What differs is only what each one is allowed to see and how it reads
a censored row:

    A  minimum                 one label per peptide -- the lowest MIC against any organism,
                               censored readings discarded. This is what the shipped models
                               train on, and it predicts the same number for every target.
    B  per reading, dropped    one row per reading, with the target in the features, and
                               every censored reading discarded. The naive upgrade.
    C  per reading, as values   the censored readings written in at their bound, which turns
                               "did not work at 64" into "worked at exactly 64".
    D  per reading, as bounds   the censored readings as bounds that the fit may not cross,
                               by the self-consistency the HC50 model already uses.

A is at a real disadvantage before anything is fitted: a minimum across organisms is
systematically below a particular organism's reading, so its errors would be mostly offset.
Letting that stand would make this a comparison of calibration rather than of content, so
every treatment is affine-recalibrated and given its own predictive scale.

That calibration has to be fitted on readings the model did not see, and the first version of
this module fitted it on the training readings instead. The effect was not subtle: a forest's
residuals on its own training rows are small, so the per-reading treatments were handed a
predictive sd of about 0.6 against a held-out error of 1.9, and the minimum-aggregating
model -- calibrated against readings its own fit had never touched -- won the log score by
1.3 nats while losing on every other metric. An overfitted sigma is not a better model; it is
a narrower claim about where the reading will land. `calibrate` therefore takes a separate
region, and `fit_baseline` leaves the scale undefined until it has one.

The primary metric is the censored log predictive score: the log probability the predictive
distribution gives to the interval each held-out reading established. It is the only one of
the metrics here that every channel can enter -- a right-censored row has no value to put in
a mean absolute error, and dropping those rows from the evaluation would score every
treatment on the subset that suits B.
"""
from __future__ import annotations

import contextlib
import hashlib
import os

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

import numpy as np

from ..tools.predictor_training import aac_features, _features, fit_respecting_bounds
from .censored import log_likelihood
from .observations import EXACT, INTERVAL, LEFT, RIGHT, Observation

MINIMUM = "A_minimum"
PAIR_MINIMUM = "E_pair_minimum"
PER_READING_DROPPED = "B_per_reading_censored_dropped"
PER_READING_AS_VALUES = "C_per_reading_censored_as_values"
PER_READING_AS_BOUNDS = "D_per_reading_censored_as_bounds"
# E is the arm that makes D - A decomposable, and it was missing until a reviewer asked what
# D - A is actually a contrast of. A aggregates to ONE minimum per peptide, which destroys the
# organism dimension -- there is no organism for the row, so A cannot carry organism features
# and still be A. B, C and D are per reading and do carry them. So D - A changes two things at
# once: the aggregation AND the conditioning, and the gain cannot be attributed to either.
#
# E aggregates to one minimum per (peptide, organism) PAIR and keeps the organism features:
#
#   E - A   moving to organism-level rows WITH the organism features. Four changes at once,
#           not one -- see below. This is not a feature ablation and the comment here said
#           "at the same aggregation", which line 63 above contradicts in the same breath
#   B - E   what keeping each reading is worth, at the same features and conditioning
#   D - B   what keeping the censored readings as bounds is worth, at the same rows
#
# What E - A bundles, measured on the catalogue: the sample unit (9,283 rows, one per peptide,
# against 38,715, one per pair), the TARGET VALUE (A's label is the minimum over every
# organism a peptide was measured against, up to 22 of them, against the minimum within one
# pair -- mean +2.358 against +3.306 log2, a full doubling apart), the weighting (7,721 of
# 9,283 peptides carry more than one organism) and the seven encoding columns. B - E and
# D - B hold the features fixed and are the clean ones. Isolating the features alone needs a
# sixth arm: E's rows and labels with the organism columns removed.
TREATMENTS = (MINIMUM, PAIR_MINIMUM, PER_READING_DROPPED, PER_READING_AS_VALUES,
              PER_READING_AS_BOUNDS)

# The shipped MIC recipe: 80 trees, leaf 3, sqrt features. Every treatment gets it.
#
# n_jobs stays 1 for any number that gets reported, and AMPILOT_MEASURE_FOREST_JOBS is
# for exploratory passes only. It is NOT a free speedup here, and the first version of
# this comment said it was.
#
# On a bare RandomForestRegressor it is: 6,000 x 487 random rows under the pinned
# scikit-learn 1.6.1, n_jobs=1 against n_jobs=-1, predictions agreeing to 3.3e-16, with
# 1 running 3.5x slower on this machine's ten cores. That is summation order, and it was
# measured, and it is the wrong thing to have measured. Treatment D does not fit a forest
# once. `fit_respecting_bounds` is Buckley-James self-consistency: up to twenty rounds of
# refitting, each censored row re-imputed at max(bound, the model's own prediction), to a
# tolerance of 2e-3. A difference of 1e-16 in round one can move a row across that max,
# and the converged fit then differs at the tolerance's own scale.
#
# Measured on the same held-out study, PMID:17961502, same 96 readings, changing nothing
# but n_jobs: log score -2.207 at 1 and -2.214 at -1 for the descriptor arm, -2.221 and
# -2.224 for the embedding arm. The perturbation is 0.007 and the difference the run
# exists to measure is 0.010. A confound the size of the effect is not a speedup.
#
# So the leave-one-study-out pass costs about three hours at 487 columns, and it costs
# that. `tools/measure_observation_model.py` prints the setting it ran under, so a number
# produced the fast way cannot be quoted as if it were produced the careful way.
FOREST = dict(n_estimators=80, min_samples_leaf=3, max_features="sqrt",
              n_jobs=int(os.getenv("AMPILOT_MEASURE_FOREST_JOBS") or 1))
# The alternative estimator, same features and same splits. It is here because the synthetic
# diagnosis in tools/measure_synthetic_mechanisms.py said the base model's own error is what
# the measurement-planning rule cannot see past -- so the next thing to try is a better base
# model, not a better policy. Gradient boosting is in the pinned sklearn. The embedding model
# that would be the other obvious try is NOT blocked, and this comment said "not installed and
# cannot be" until 2026-10-16: ops/generator-installed.lock, which is tracked, pins
# torch==2.1.0 and transformers==4.43.3 for the generator interpreter, and ESM2 t12 35M loads
# from models/esm2_t12_35M_UR50D with local_files_only=True. It has simply not been run as a
# baseline here -- see docs/measurement_decision_method.md section 9.
BOOSTING = dict(max_iter=300, learning_rate=0.08, min_samples_leaf=10, l2_regularization=1.0,
                early_stopping=False)
FOREST_ESTIMATOR = "forest"
BOOSTING_ESTIMATOR = "boosting"
ESTIMATORS = (FOREST_ESTIMATOR, BOOSTING_ESTIMATOR)
ORGANISM_CLASSES = ("gram_negative", "gram_positive", "fungus", "other")


#: What a peptide is, as numbers, for every treatment in this module.
#:
#: The descriptor set is the default and the shipped one. The alternative is a protein
#: language model's mean-pooled embedding, which is the comparison section 9 of
#: docs/measurement_decision_method.md owes: QMAP's own strong baseline is an ESM2 linear
#: probe, so there is a published number to aim at, and an earlier note in this file said
#: the model "cannot be run here", which was false.
#:
#: It is a module-level switch rather than an argument because `FittedBaseline.predict`
#: has to build features the same way the fit did, and threading a parameter through six
#: call sites and a dataclass is more ways to get it wrong than one scoped switch. Use
#: `feature_source`, never assign to this.
_FEATURE_SOURCE: dict[str, Any] = {"name": "descriptors", "lookup": None}

DESCRIPTOR_FEATURES = "descriptors"
EMBEDDING_FEATURES = "embeddings"


@contextlib.contextmanager
def feature_source(name: str, lookup: Mapping[str, Sequence[float]] | None = None):
    """Fit and predict on one representation, for the duration of the block.

    Scoped, because the failure it prevents is the quiet one: an arm that thinks it is
    running on embeddings and is actually running on descriptors produces a number that
    looks like a result and is a second copy of the control.
    """
    if name == EMBEDDING_FEATURES and not lookup:
        raise ValueError("the embedding arm needs a sequence -> vector lookup")
    previous = dict(_FEATURE_SOURCE)
    _FEATURE_SOURCE.update(name=name, lookup=dict(lookup) if lookup else None)
    try:
        yield
    finally:
        _FEATURE_SOURCE.update(previous)


def peptide_features(sequence: str) -> list[float]:
    """The 14 scalars and 20 amino-acid fractions the shipped MIC models use.

    Or, under `feature_source(EMBEDDING_FEATURES, ...)`, the cached embedding for this
    sequence. A sequence the cache does not hold is an ERROR and never a fallback to the
    descriptors: falling back would silently turn part of the embedding arm back into the
    control and report the mixture as a result.
    """
    lookup = _FEATURE_SOURCE["lookup"]
    if lookup is None:
        return _features(sequence) + aac_features(sequence)
    try:
        return list(lookup[sequence])
    except KeyError:
        raise KeyError(
            f"no cached embedding for a {len(sequence)}-residue sequence. Re-run "
            f"tools/embed_sequences_esm2.py over the sequence list this region draws from; "
            f"the alternative -- descriptors for the rows the cache misses -- would report "
            f"a mixture of the two arms as the embedding arm's score.") from None


@dataclass
class TargetEncoding:
    """What the training readings say about an organism, as features.

    3,349 organism|strain targets is far too many to one-hot, and the thing a model needs
    from a target is how hard it is: a class, how much evidence there is, and where that
    organism's readings sit. All three are computed from the TRAINING rows of the fold being
    fitted and from nothing else, so an unseen organism falls back to the pooled numbers
    rather than to its own held-out readings.
    """

    organism_mean: dict[str, float] = field(default_factory=dict)
    organism_count: dict[str, int] = field(default_factory=dict)
    class_mean: dict[str, float] = field(default_factory=dict)
    pooled_mean: float = 0.0

    @classmethod
    def fit(cls, observations: Iterable[Observation]) -> "TargetEncoding":
        values: dict[str, list[float]] = defaultdict(list)
        by_class: dict[str, list[float]] = defaultdict(list)
        pooled: list[float] = []
        for observation in observations:
            if observation.channel != EXACT:
                continue
            value = math.log2(observation.value_um)
            values[observation.organism].append(value)
            by_class[observation.organism_class].append(value)
            pooled.append(value)
        encoding = cls()
        encoding.pooled_mean = float(np.mean(pooled)) if pooled else 0.0
        encoding.organism_mean = {name: float(np.mean(v)) for name, v in values.items()}
        encoding.organism_count = {name: len(v) for name, v in values.items()}
        encoding.class_mean = {name: float(np.mean(v)) for name, v in by_class.items()}
        return encoding

    def features_for(self, organism: str, organism_class: str) -> list[float]:
        """The target's columns. It depends on the TARGET, never on the reading.

        Which is what lets a policy ask what a measurement would be worth without being
        handed the measurement: `oracle.Candidate` carries an organism and a strain and no
        value, and that is enough to reach this.
        """
        one_hot = [1.0 if organism_class == name else 0.0 for name in ORGANISM_CLASSES]
        count = self.organism_count.get(organism, 0)
        fallback = self.class_mean.get(organism_class, self.pooled_mean)
        mean = self.organism_mean.get(organism, fallback)
        return one_hot + [math.log1p(count), mean, fallback]

    def features(self, observation: Observation) -> list[float]:
        return self.features_for(observation.organism, observation.organism_class)


@dataclass
class Prediction:
    """A predictive distribution for one reading: where it should land and how wide."""

    mean: float
    sd: float


@dataclass
class FittedBaseline:
    treatment: str
    model: Any
    estimator: str
    encoding: TargetEncoding
    train_rows: int
    censored_rows: int
    slope: float = 1.0
    intercept: float = 0.0
    sd: float = float("nan")
    calibration_rows: int = 0
    notes: dict[str, Any] = field(default_factory=dict)

    def raw(self, observations: Sequence[Observation]) -> np.ndarray:
        design = [self._design(observation) for observation in observations]
        return np.asarray(self.model.predict(design), dtype=float)

    def _design(self, observation: Observation) -> list[float]:
        return self._design_at(observation.sequence, observation.organism,
                               observation.organism_class)

    def _design_at(self, sequence: str, organism: str, organism_class: str) -> list[float]:
        base = peptide_features(sequence)
        if self.treatment == MINIMUM:
            return base
        return base + self.encoding.features_for(organism, organism_class)

    def predict_at(self, pairs: Sequence[tuple[str, str, str]]) -> list[Prediction]:
        """Predict for (sequence, organism, organism class) triples rather than readings.

        The path a policy uses, so that planning a measurement never needs the reading.
        """
        if not pairs:
            return []
        if not math.isfinite(self.sd):
            raise RuntimeError(f"{self.treatment} has no predictive scale yet")
        design = [self._design_at(*pair) for pair in pairs]
        fitted = np.asarray(self.model.predict(design), dtype=float)
        return [Prediction(mean=self.intercept + self.slope * float(value), sd=self.sd)
                for value in fitted]

    def predict(self, observations: Sequence[Observation]) -> list[Prediction]:
        if not observations:
            return []
        if not math.isfinite(self.sd):
            raise RuntimeError(
                f"{self.treatment} has no predictive scale yet: call calibrate() on a region "
                "the model was not fitted on. A scale taken from the training rows is a "
                "forest's memory of them, not a statement about a held-out reading.")
        fitted = self.raw(observations)
        return [Prediction(mean=self.intercept + self.slope * float(value), sd=self.sd)
                for value in fitted]

    def calibrate(self, observations: Sequence[Observation]) -> "FittedBaseline":
        """Fit the affine map and the predictive scale on readings this model never saw."""
        provenance = self.notes.get("fit_membership")
        if provenance is None:
            raise ValueError("cannot recalibrate a legacy model without fit membership; refit first")
        overlap = set(provenance["sequence_sha256"]) & {
            hashlib.sha256(o.sequence.encode()).hexdigest() for o in observations}
        study_overlap = set(provenance["studies"]) & {
            o.study_key for o in observations if o.study_key}
        if overlap or study_overlap:
            raise ValueError("calibration overlaps fitting peptides or studies")
        rows, truth = _training_pairs(observations)
        if len(rows) < 50:
            raise ValueError(f"{len(rows)} exact readings is too few to calibrate on")
        raw = self.raw(rows)
        slope, intercept, sd = _calibrate(raw, truth)
        return FittedBaseline(self.treatment, self.model, self.estimator, self.encoding,
                              self.train_rows, self.censored_rows, slope, intercept, sd,
                              len(rows), dict(self.notes))


def _training_pairs(observations: Sequence[Observation]) -> tuple[list[Observation], list[float]]:
    rows = [o for o in observations if o.channel == EXACT]
    return rows, [math.log2(o.value_um) for o in rows]


def _calibrate(fitted: np.ndarray, truth: Sequence[float]) -> tuple[float, float, float]:
    """Least-squares affine map from a model's own scale to log2 micromolar, plus residual sd.

    Fitted on the rows `calibrate()` is handed, which is the CALIBRATION region -- not the
    training readings, and this docstring said "training readings only" until 2026-10-15,
    contradicting both the module docstring above and `predict`'s own refusal to run without
    an out-of-sample scale. A scale taken from the training rows made the worst model win by
    1.3 nats; that is the bug this whole affine map exists downstream of.

    It is here so that a treatment is not beaten by an offset -- the minimum-aggregating
    model's predictions are systematically low against a particular organism, and without
    this the comparison would be about that and nothing else.
    """
    if len(fitted) < 10:
        return 1.0, 0.0, 1.0
    design = np.column_stack([fitted, np.ones(len(fitted))])
    solution, *_ = np.linalg.lstsq(design, np.asarray(truth, dtype=float), rcond=None)
    slope, intercept = float(solution[0]), float(solution[1])
    residual = np.asarray(truth, dtype=float) - (intercept + slope * fitted)
    sd = float(np.sqrt(np.mean(residual ** 2)))
    return slope, intercept, max(sd, 1e-3)


def fit_baseline(treatment: str, train: Sequence[Observation], *,
                 random_state: int = 17,
                 estimator: str = FOREST_ESTIMATOR) -> FittedBaseline:
    """Fit one treatment on one region's readings. Same estimator, same split, same seed.

    NOT the same features: A is fitted on the sequence columns alone, because a per-peptide
    minimum has no organism to describe, while B, C, D and E each carry the seven
    TargetEncoding columns as well. That asymmetry is intrinsic to what A is, and it is why
    treatment E exists -- see the TREATMENTS comment above.

    NOT the same rows or labels either, across A and E: A has one row per peptide labelled
    with the minimum over every organism, E one row per (peptide, organism) pair labelled
    with the minimum within that pair. So E - A moves the sample unit, the target value, the
    weighting and the features together, and no part of its gain can be attributed to any
    one of them.
    """
    if treatment not in TREATMENTS:
        raise ValueError(f"unknown treatment: {treatment}")
    if estimator not in ESTIMATORS:
        raise ValueError(f"unknown estimator: {estimator}")
    from sklearn.ensemble import (HistGradientBoostingRegressor, RandomForestRegressor)

    def build():
        if estimator == BOOSTING_ESTIMATOR:
            return HistGradientBoostingRegressor(**BOOSTING, random_state=random_state)
        return RandomForestRegressor(**FOREST, random_state=random_state)

    encoding = TargetEncoding.fit(train)
    notes: dict[str, Any] = {"fit_membership": {
        "sequence_sha256": sorted({hashlib.sha256(o.sequence.encode()).hexdigest() for o in train}),
        "studies": sorted({o.study_key for o in train if o.study_key}),
    }}
    censored = [o for o in train if o.channel in (RIGHT, LEFT, INTERVAL)]

    if treatment == MINIMUM:
        minima: dict[str, float] = {}
        for observation in train:
            if observation.channel != EXACT:
                continue
            value = math.log2(observation.value_um)
            key = observation.sequence
            minima[key] = min(minima.get(key, value), value)
        sequences = sorted(minima)
        x = [peptide_features(sequence) for sequence in sequences]
        y = [minima[sequence] for sequence in sequences]
        model = build().fit(x, y)
        notes["peptides"] = len(sequences)
        return FittedBaseline(treatment, model, estimator, encoding,
                              train_rows=len(sequences), censored_rows=0, notes=notes)

    if treatment == PAIR_MINIMUM:
        # One row per (peptide, organism). NOT "the same aggregation A performs" -- that is
        # the withdrawn framing and it was still written here: A takes the minimum over EVERY
        # organism a peptide was measured against, E within one pair, so the labels are
        # different quantities (mean +2.358 against +3.306 log2 on this table). What E holds
        # fixed is the FEATURES against B, which is what makes B - E a clean contrast.
        # Censored readings are dropped, as in A and B.
        pairs: dict[tuple[str, str, str], float] = {}
        for observation in train:
            if observation.channel != EXACT:
                continue
            value = math.log2(observation.value_um)
            key = (observation.sequence, observation.organism, observation.organism_class)
            pairs[key] = min(pairs.get(key, value), value)
        keys = sorted(pairs)
        x = [peptide_features(sequence) + encoding.features_for(organism, organism_class)
             for sequence, organism, organism_class in keys]
        y = [pairs[key] for key in keys]
        model = build().fit(x, y)
        notes["pairs"] = len(keys)
        notes["peptides"] = len({sequence for sequence, _, _ in keys})
        return FittedBaseline(treatment, model, estimator, encoding,
                              train_rows=len(keys), censored_rows=0, notes=notes)

    exact = [o for o in train if o.channel == EXACT]
    x = [peptide_features(o.sequence) + encoding.features(o) for o in exact]
    y = [math.log2(o.value_um) for o in exact]

    make_model = build

    if treatment == PER_READING_DROPPED or not censored:
        model = make_model().fit(x, y)
        used = 0
    elif treatment == PER_READING_AS_VALUES:
        # A bound written in as a value. Included because it is what a pipeline does when
        # somebody notices the rows are missing and reaches for the obvious fix.
        extra_x, extra_y = [], []
        for observation in censored:
            low, high = observation.log2_bounds()
            value = low if math.isfinite(low) else high
            extra_x.append(peptide_features(observation.sequence)
                           + encoding.features(observation))
            extra_y.append(float(value))
        model = make_model().fit(x + extra_x, y + extra_y)
        used = len(extra_x)
    else:
        # Right-censored readings as floors the fit may not cross, by the self-consistency
        # the HC50 regressor already uses: initialise at the bound, replace with
        # max(bound, prediction), refit. Left-censored and interval rows have no single
        # floor, so they stay out of the fit and are scored like everything else.
        floors_x, floors = [], []
        for observation in censored:
            if observation.channel != RIGHT:
                continue
            low, _ = observation.log2_bounds()
            floors_x.append(peptide_features(observation.sequence)
                            + encoding.features(observation))
            floors.append(float(low))
        model, rounds, converged, moved, imputed = fit_respecting_bounds(
            make_model, x, y, floors_x, floors)
        used = len(floors_x)
        notes.update(self_consistency_rounds=rounds, converged=bool(converged),
                     mean_move_log2=round(float(moved), 6))
        if imputed:
            assert all(value >= floor - 1e-9 for value, floor in zip(imputed, floors)), (
                "a censored reading was fitted below its own bound, which turns a measured "
                "lower bound into a value the assay never produced")

    notes["censored_rows_used"] = used
    return FittedBaseline(treatment, model, estimator, encoding, train_rows=len(x),
                          censored_rows=len(censored), notes=notes)


def censored_log_score(predictions: Sequence[Prediction],
                       observations: Sequence[Observation]) -> float:
    """Mean log probability the predictive distribution gives each reading's own interval.

    The one metric every channel can enter. A right-censored reading contributes
    log P(Y > bound), which is how a proper score reads "it did not work up to here"; a mean
    absolute error cannot take that row at all, and an evaluation that drops it scores every
    treatment on the subset that suits the one which dropped it at training time.
    """
    if not observations:
        return float("nan")
    total = 0.0
    for prediction, observation in zip(predictions, observations):
        low, high = observation.log2_bounds()
        total += log_likelihood(low, high, prediction.mean, prediction.sd)
    return total / len(observations)


def metrics(predictions: Sequence[Prediction],
            observations: Sequence[Observation]) -> dict[str, Any]:
    """The log score over every channel, and the familiar numbers where they are defined."""
    from ..tools.predictor_training import _rank_correlation

    out: dict[str, Any] = {"readings": len(observations),
                           "log_score": censored_log_score(predictions, observations)}
    channels = Counter(observation.channel for observation in observations)
    out["by_channel"] = dict(sorted(channels.items()))
    exact = [(p, o) for p, o in zip(predictions, observations) if o.channel == EXACT]
    if exact:
        truth = [math.log2(o.value_um) for _, o in exact]
        guess = [p.mean for p, _ in exact]
        errors = [abs(a - b) for a, b in zip(truth, guess)]
        out.update(
            exact_readings=len(exact),
            mae_log2=float(np.mean(errors)),
            spearman=_rank_correlation(truth, guess),
            within_one_dilution=float(np.mean([error <= 1.0 for error in errors])),
            median_fold_error=float(2 ** np.median(errors)),
            log_score_exact_only=censored_log_score([p for p, _ in exact],
                                                    [o for _, o in exact]),
        )
    right = [(p, o) for p, o in zip(predictions, observations) if o.channel == RIGHT]
    if right:
        floors = [o.log2_bounds()[0] for _, o in right]
        out["right_censored_readings"] = len(right)
        out["bound_satisfaction"] = float(np.mean(
            [p.mean >= floor for (p, _), floor in zip(right, floors)]))
        shortfalls = [floor - p.mean for (p, _), floor in zip(right, floors) if p.mean < floor]
        out["median_shortfall_log2"] = float(np.median(shortfalls)) if shortfalls else 0.0
    return out
