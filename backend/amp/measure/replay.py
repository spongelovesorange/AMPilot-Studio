"""One study, one budget, one recommendation, scored against readings nobody could see.

The loop a replay runs, for one held-out study:

    1. The study's own readings are sealed in an `Oracle`. The policy sees candidates with no
       values on them.
    2. The decision is a choice between the study's peptides on one target -- the one it
       measured most -- with a tolerance epsilon in log2 MIC.
    3. Until the budget is spent: the policy names a measurement, the oracle reveals that one
       reading and charges for it, and the study model takes it in through the channel the
       reading actually used.
    4. The model recommends. The loss is the recommended peptide's declared truth minus the
       best available, both from readings that were never revealed unless the policy paid for
       them.

Three things this is careful about, because each is a way a replay flatters itself:

  * **The truth is declared in advance and is identifiable.** log2 MIC truncated at the
    study's own top tested dose, right-censored readings mapped to that ceiling
    (`oracle.truncated_truth`). The latent mean is not identifiable from one historical
    reading, and the untruncated regret is not identifiable at all when the best candidate is
    censored. A result on the truncated target is not a result on the latent mean.
  * **The budget is smaller than the decision set.** Otherwise the problem is "measure
    everything" and every policy solves it. With 6 to 35 peptides per study and a budget of
    a handful, which wells to run is the question.
  * **There is a shuffle control.** `shuffle_truth` permutes the study's readings among its
    own (peptide, target) pairs, which destroys the structure a policy could exploit while
    keeping every marginal distribution identical. A gain that survives the shuffle is not a
    gain; it is the harness.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Sequence

import numpy as np

from .adaptation import StudyBasis, StudyModel, StudyPrior, plug_in_offset
from .baselines import FittedBaseline
from .observations import EXACT, RIGHT, Observation
from .oracle import (BudgetExhausted, Candidate, Oracle, loss_bounds, truncated_bounds,
                     truncated_truth, unidentified_pairs)
from .policies import (DECISIONS, POLICIES, RANKING, THRESHOLD, DecisionProblem, certainty,
                       choose, recommend, threshold_decisions)

POOL_ALL = "all"
POOL_OTHER_TARGETS = "other_targets"


@dataclass
class RoundRecord:
    index: int
    chosen_sequence: str
    chosen_target: str
    channel: str
    recommended_sequence: str
    margin_log2: float
    loss_so_far: float


@dataclass
class ReplayResult:
    study: str
    policy: str
    target: str
    budget: int
    decision_set: int
    reference_pool: int
    kind: str = RANKING
    # The threshold task's outcome. Error is the share of candidates called wrongly, and
    # balanced error weights the two classes equally, because a study where everything is
    # active would otherwise flatter a model that calls everything active.
    error_rate: float = float("nan")
    balanced_error_rate: float = float("nan")
    undetermined_share: float = float("nan")
    active_share: float = float("nan")
    mean_probability_error: float = float("nan")
    recommended_sequence: str = ""
    loss_log2: float = float("nan")
    best_possible_log2: float = float("nan")
    # Three outcomes, not two. `acceptable` and `found_the_best` are now CLEARLY satisfied --
    # the whole identified interval satisfies the criterion -- and the `_undetermined` pair is
    # the share the record cannot settle because the interval straddles it. Clearly-failed is
    # the remainder, so the three shares sum to one. Reading the point imputation alone, as
    # these two did, reports a verdict the readings do not support.
    acceptable: bool = False
    acceptable_undetermined: bool = False
    found_the_best: bool = False
    found_the_best_undetermined: bool = False
    # The loss has no upper bound at all: a left-censored competitor puts no floor under how
    # good the best alternative could be. Counted so it cannot quietly make a whole study's
    # columns undetermined.
    loss_unbounded: bool = False
    margin_log2: float = float("nan")
    probability_a_competitor_is_better: float = float("nan")
    censored_reveals: int = 0
    # How much of this replay's truth the record does not pin down. `truncated_truth` picks
    # the upper end of the interval a censored reading leaves open, so a loss computed from
    # it is carrying a sensitivity analysis; these two fields are its size, reported rather
    # than assumed away. See oracle.unidentified_pairs.
    unidentified_pairs: int = 0
    widest_unidentified_log2: float = 0.0
    # The loss as the record BOUNDS it, rather than as the point imputation puts it.
    # loss_log2 is the point value and stays the headline for continuity; these two say how
    # far it could be from the truth given only what the readings establish. Where every
    # pair is point-identified -- the common case -- all three coincide.
    loss_lower_log2: float = float("nan")
    loss_upper_log2: float = float("nan")
    # Threshold candidates whose interval straddles the threshold, so the record does not
    # say whether they are active. They are EXCLUDED from the error rates rather than
    # counted as whatever the upper end implies.
    truth_undetermined: int = 0
    gaussian_gap: float = float("nan")
    ledger: dict = field(default_factory=dict)
    rounds: list[RoundRecord] = field(default_factory=list)
    note: str = ""


def decision_target(rows: Sequence[Observation]) -> str:
    """The target this study measured most widely, by how many of its peptides reached it."""
    peptides: dict[str, set[str]] = defaultdict(set)
    for observation in rows:
        peptides[observation.target_key].add(observation.sequence)
    if not peptides:
        return ""
    return max(sorted(peptides), key=lambda key: (len(peptides[key]), key))


def _shuffled(rows: Sequence[Observation], seed: int) -> list[Observation]:
    """The same readings, reassigned among the study's own (peptide, target) pairs.

    Every marginal stays what it was -- the same values, the same channels, the same pairs --
    and only the pairing between a reading and the pair it was measured on is destroyed. A
    policy that still looks good here is reading the harness.
    """
    import dataclasses
    import random as _random

    rng = _random.Random(seed)
    order = list(range(len(rows)))
    rng.shuffle(order)
    out = []
    for observation, source in zip(rows, (rows[index] for index in order)):
        out.append(dataclasses.replace(
            observation,
            channel=source.channel, value_um=source.value_um,
            low_um=source.low_um, high_um=source.high_um,
            reported_value=source.reported_value, reported_unit=source.reported_unit))
    return out


def replay_study(rows: Sequence[Observation], *, base: FittedBaseline, basis: StudyBasis,
                 prior: StudyPrior, policy: str, budget: int, seed: int,
                 epsilon: float = 1.0, pool: str = POOL_ALL, shuffle_truth: bool = False,
                 study: str = "", nodes: int = 10, kind: str = RANKING,
                 threshold_log2: float = 3.0,
                 planning: dict[str, float] | None = None) -> ReplayResult:
    if policy not in POLICIES:
        raise ValueError(f"unknown policy: {policy}")
    if kind not in DECISIONS:
        raise ValueError(f"unknown decision: {kind}")
    rows = list(rows)
    if shuffle_truth:
        rows = _shuffled(rows, seed)
    target = decision_target(rows)
    on_target = [o for o in rows if o.target_key == target]
    ceiling = max((o.log2_bounds()[0] if o.channel == RIGHT else math.log2(o.value_um))
                  for o in on_target if o.channel in (EXACT, RIGHT)) if on_target else math.inf
    truth = truncated_truth(on_target, ceiling)
    open_intervals = unidentified_pairs(on_target, ceiling)
    sequences = sorted({sequence for sequence, _ in truth})
    result = ReplayResult(study=study, policy=policy, target=target, budget=budget,
                          decision_set=len(sequences), reference_pool=0, kind=kind)
    result.unidentified_pairs = len(open_intervals)
    result.widest_unidentified_log2 = (max(open_intervals.values())
                                       if open_intervals else 0.0)
    if len(sequences) < 3:
        result.note = "fewer than three candidates carry a reading on the decision target"
        return result

    candidates = tuple((sequence, on_target[0].organism, on_target[0].organism_class)
                       for sequence in sequences)
    problem = DecisionProblem(candidates=candidates, epsilon=epsilon, kind=kind,
                              threshold_log2=threshold_log2)
    pool_rows = rows if pool == POOL_ALL else [o for o in rows if o.target_key != target]
    if not pool_rows:
        result.note = "the reference pool is empty"
        return result
    result.reference_pool = len(pool_rows)
    oracle = Oracle.seal(pool_rows, budget=budget, planning_bounds=planning or {})
    model = StudyModel.start(base, basis, prior, nodes=nodes)
    rng = np.random.default_rng(seed)

    best_value = min(truth[(sequence, target)] for sequence in sequences)
    bounds = truncated_bounds(on_target, ceiling)
    for index in range(budget):
        available: list[Candidate] = oracle.candidates()
        if not available:
            break
        try:
            action = choose(policy, model, problem, available, rng=rng)
            observation = oracle.reveal(action.observation_id, policy=policy)
        except BudgetExhausted:
            break
        model = model.observe(observation)
        if observation.channel != EXACT:
            result.censored_reveals += 1
        chosen, _, margin = recommend(model, problem)
        current = (truth[(sequences[chosen], target)] - best_value if kind == RANKING
                   else _threshold_error(model, problem, sequences, target, truth,
                                         bounds)[0])
        result.rounds.append(RoundRecord(
            index=index + 1, chosen_sequence=action.sequence, chosen_target=action.target_key,
            channel=observation.channel, recommended_sequence=sequences[chosen],
            margin_log2=margin, loss_so_far=current))

    chosen, _, margin = recommend(model, problem)
    result.recommended_sequence = sequences[chosen]
    result.best_possible_log2 = best_value
    result.loss_log2 = truth[(sequences[chosen], target)] - best_value
    result.loss_lower_log2, result.loss_upper_log2 = loss_bounds(
        bounds, [(sequence, target) for sequence in sequences],
        (sequences[chosen], target))
    # Off the bracket, not off the point. Where every pair is identified the bracket
    # collapses and these agree with the old definitions exactly; the isnan fallback covers
    # a decision set whose bounds could not be formed at all.
    lower = (result.loss_log2 if math.isnan(result.loss_lower_log2)
             else result.loss_lower_log2)
    upper = (result.loss_log2 if math.isnan(result.loss_upper_log2)
             else result.loss_upper_log2)
    # An UNBOUNDED upper end means a left-censored competitor: "< x" puts no floor under how
    # good the best alternative could be, so the loss genuinely has no upper bound and every
    # candidate in that study is unsettleable. Zero of the 30 development-region studies has
    # a left-censored reading on its decision target, so this path is unreachable on today's
    # table -- it is counted rather than left to turn every column undetermined in silence
    # the first time an import brings one in.
    result.loss_unbounded = not math.isfinite(upper)
    # 1e-5 and not 1e-9. The bracket of a two-fold dilution transcribed to six significant
    # figures -- 3.17085 to 6.34171 uM, ratio 2.0000045 -- is 1.0000023 doublings wide, which
    # exceeds epsilon = 1 by 2.3e-6 and flipped `acceptable` from clearly-true to undetermined
    # for 8 of 246 decision-target brackets. That is source-transcription noise, not a
    # measurement difference; the smallest difference anyone would act on is a thousand times
    # larger than this tolerance.
    tolerance = 1e-5 * max(1.0, abs(epsilon))
    result.acceptable = upper <= epsilon + tolerance
    result.acceptable_undetermined = ((lower <= epsilon + tolerance)
                                      and not result.acceptable)
    result.found_the_best = upper <= tolerance
    result.found_the_best_undetermined = (lower <= tolerance) and not result.found_the_best
    result.margin_log2 = margin
    if kind == THRESHOLD:
        (result.error_rate, result.balanced_error_rate, result.undetermined_share,
         result.active_share, result.mean_probability_error,
         result.truth_undetermined) = _threshold_error(
            model, problem, sequences, target, truth, bounds)
    settled = certainty(model, problem)
    result.probability_a_competitor_is_better = settled[
        "probability_any_competitor_better_by_epsilon"]
    reference = basis.design(sequences[chosen]) - basis.design(
        sequences[0 if chosen else min(1, len(sequences) - 1)])
    result.gaussian_gap = model.gaussian_gap(reference)
    result.ledger = oracle.ledger()
    return result


def _threshold_error(model: StudyModel, problem: DecisionProblem, sequences: Sequence[str],
                     target: str, truth: dict, bounds: dict | None = None
                     ) -> tuple[float, float, float, float, float, int]:
    """(error, balanced error, undetermined share, active share, probability error, excluded).

    The truth is the declared truncated target, so "active" means that number is at or below
    the threshold. A right-censored reading whose bound IS the ceiling maps to the ceiling and
    is unambiguously inactive, which is the one thing such a reading does say.

    A candidate whose truncated value the record only pins to an interval is a different
    matter, and this used to score it as whatever the upper end implied. If that interval
    STRADDLES the threshold then the record does not say whether the candidate is active, and
    scoring a model against a label the data does not carry measures the imputation rather
    than the model. Those candidates are now excluded from all four rates and counted in the
    sixth return value instead. Where every pair is point-identified -- 241 of 246 on the
    development region's decision targets -- nothing is excluded and the numbers are as
    before.
    """
    calls = threshold_decisions(model, problem)
    threshold = problem.threshold_log2
    keep, actual = [], []
    excluded = 0
    for index, sequence in enumerate(sequences):
        low, high = (bounds or {}).get((sequence, target), (None, None))
        if low is not None and low <= threshold + 1e-9 < high - 1e-9:
            # The interval contains the threshold: the record is silent on this candidate.
            excluded += 1
            continue
        keep.append(index)
        actual.append(truth[(sequence, target)] <= threshold + 1e-9)
    if not keep:
        return (float("nan"), float("nan"),
                float(np.mean([call["undetermined"] for call in calls])),
                float("nan"), float("nan"), excluded)
    kept_calls = [calls[index] for index in keep]
    wrong = [bool(call["called_active"]) != is_active
             for call, is_active in zip(kept_calls, actual)]
    positives = [w for w, a in zip(wrong, actual) if a]
    negatives = [w for w, a in zip(wrong, actual) if not a]
    balanced = float(np.mean([
        float(np.mean(group)) for group in (positives, negatives) if group]))
    probability_error = float(np.mean([
        abs(call["probability_active"] - float(is_active))
        for call, is_active in zip(kept_calls, actual)]))
    return (float(np.mean(wrong)), balanced,
            float(np.mean([call["undetermined"] for call in calls])),
            float(np.mean(actual)), probability_error, excluded)


def summarise(results: Sequence[ReplayResult]) -> dict:
    """Per-policy means over studies, and the counts that say what they rest on."""
    usable = [r for r in results if not r.note]
    if not usable:
        return {"studies": 0}
    by_policy: dict[str, list[ReplayResult]] = defaultdict(list)
    for result in usable:
        by_policy[result.policy].append(result)
    out = {"studies": len({r.study for r in usable}), "policies": {}}
    for policy, rows in sorted(by_policy.items()):
        losses = [r.loss_log2 for r in rows if not math.isnan(r.loss_log2)]
        def mean(attribute: str) -> float:
            values = [getattr(r, attribute) for r in rows]
            values = [v for v in values if isinstance(v, (int, float)) and not math.isnan(v)]
            return float(np.mean(values)) if values else float("nan")
        out["policies"][policy] = {
            "replays": len(rows),
            "error_rate": mean("error_rate"),
            "balanced_error_rate": mean("balanced_error_rate"),
            "undetermined_share": mean("undetermined_share"),
            "active_share": mean("active_share"),
            "mean_probability_error": mean("mean_probability_error"),
            "mean_loss_log2": float(np.mean(losses)) if losses else float("nan"),
            # The same mean, computed from the interval the record bounds rather than from
            # the point imputation. Identical wherever every pair is point-identified.
            "mean_loss_lower_log2": mean("loss_lower_log2"),
            "mean_loss_upper_log2": mean("loss_upper_log2"),
            "truth_undetermined": sum(r.truth_undetermined for r in rows),
            "median_loss_log2": float(np.median(losses)) if losses else float("nan"),
            "acceptable_within_epsilon": float(np.mean([r.acceptable for r in rows])),
            "acceptable_undetermined": float(np.mean(
                [r.acceptable_undetermined for r in rows])),
            "found_the_best_undetermined": float(np.mean(
                [r.found_the_best_undetermined for r in rows])),
            "loss_unbounded": sum(r.loss_unbounded for r in rows),
            "found_the_best": float(np.mean([r.found_the_best for r in rows])),
            "mean_censored_reveals": float(np.mean([r.censored_reveals for r in rows])),
            "mean_margin_log2": float(np.mean([r.margin_log2 for r in rows
                                               if math.isfinite(r.margin_log2)] or [float("nan")])),
            "mean_probability_a_competitor_is_better": float(np.mean(
                [r.probability_a_competitor_is_better for r in rows])),
            "channels_revealed": dict(sorted(Counter(
                channel for r in rows for channel, count in
                r.ledger.get("revealed_by_channel", {}).items() for _ in range(count)).items())),
        }
    return out
