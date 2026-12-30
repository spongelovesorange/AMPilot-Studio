"""When should choosing the measurement for the decision win, and does it win there?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_synthetic_mechanisms.py

H3 failed on real studies: the target-contrast rule beats random and does not beat greedy,
censored BALD or Thompson, and on a ranking decision it came last of nine. Two explanations
fit that, and they call for opposite next steps:

  the rule is wrong         it does not work even where its assumptions hold exactly
  the data had no structure  real studies differ mostly by an OFFSET, which cancels in every
                             ranking contrast, so there was nothing for a contrast-targeting
                             rule to target

This script decides between them, on data generated from the model itself, where the truth
is known and the mechanism is a dial:

  offset_only       studies differ by an intercept and nothing else      (slope sd = 0)
  mixed             intercept and molecular slopes, as fitted on real studies
  slope_heavy       mostly slopes: the regime the rule was designed for
  censored          mixed, with the detection bound at the median response
  misspecified      mixed, plus a base-model bias along a direction the basis cannot express
  base_error_heavy  the same bias, now larger than the study effect itself -- which is what
                    the real catalogue looks like: study offset sd 1.39 against a
                    within-study residual of 1.92

Synthetic data is not biology and nothing here is evidence about peptides. It is evidence
about the rule: a policy that cannot win in `slope_heavy`, where every assumption it makes
is true by construction, is a broken rule; one that wins there and loses on real studies is
a rule whose regime the data does not visit.
"""
import argparse
import collections
import math
import statistics
import sys

import numpy as np

sys.path.insert(0, "backend")

from amp.measure.adaptation import StudyBasis, StudyModel, StudyPrior
from amp.measure.baselines import Prediction
from amp.measure.oracle import Candidate
from amp.measure.policies import (CENSORED_BALD, DecisionProblem, GREEDY_MEAN, RANDOM, RANKING,
                                  TARGET_CONTRAST, THOMPSON, THRESHOLD, choose, recommend,
                                  threshold_decisions)

POLICIES = (RANDOM, GREEDY_MEAN, CENSORED_BALD, THOMPSON, TARGET_CONTRAST)

MECHANISMS = {
    #                 intercept sd, slope sd, censor at quantile, base bias along an
    #                                                             unmodelled direction
    "offset_only":  (1.4, 0.0, None, 0.0),
    "mixed":        (1.4, 1.0, None, 0.0),
    "slope_heavy":  (0.3, 2.0, None, 0.0),
    "censored":     (1.4, 1.0, 0.5, 0.0),
    "misspecified": (1.4, 1.0, None, 1.5),
    # The regime the real catalogue looks like once the numbers are in: the base model's
    # per-peptide error is LARGER than the whole study effect it is being corrected by.
    # Fitted on real studies, the study offset sd is 1.39 and the within-study residual --
    # measurement noise plus the base model being wrong about that peptide -- is 1.92.
    "base_error_heavy": (1.4, 1.0, None, 3.0),
}


class SyntheticBase:
    """A base model that is right about the mean and knows its own width.

    Stands in for the fitted forest so the mechanism is the only thing that varies. It
    carries the two methods `StudyModel` and `PolicyState` ask of a base and nothing else.
    """

    treatment = "synthetic_base"
    train_rows = 0
    calibration_rows = 0

    def __init__(self, means: dict[str, float], sd: float):
        self.means = means
        self.sd = sd

    def predict(self, observations):
        return [Prediction(mean=self.means[o.sequence], sd=self.sd) for o in observations]

    def predict_at(self, pairs):
        return [Prediction(mean=self.means[sequence], sd=self.sd) for sequence, _, _ in pairs]


def synthetic_study(rng, basis, intercept_sd, slope_sd, bias, candidates=8):
    """One study: its own beta, a candidate pool, and the truth for every candidate."""
    names = [f"P{index:02d}" for index in range(candidates)]
    # u(x) is built from charge and hydropathy on real sequences; here the design is drawn
    # directly, which is the same thing with the sequence step removed.
    designs = {name: np.concatenate([[1.0], rng.normal(0, 1, basis.dimension - 1)])
               for name in names}
    beta = np.concatenate([[rng.normal(0, intercept_sd)],
                           rng.normal(0, slope_sd, basis.dimension - 1)])
    base_means = {name: float(rng.normal(3.0, 2.0)) for name in names}
    # A bias the basis cannot express: the base model is wrong in a direction the study
    # model has no column for, which is what misspecification means here.
    unmodelled = {name: float(rng.normal(0, 1)) for name in names}
    truth = {name: base_means[name] + float(designs[name] @ beta) + bias * unmodelled[name]
             for name in names}
    return names, designs, base_means, truth


def run(mechanism, *, seeds, budget, dimension, decision, threshold, sigma=1.0):
    intercept_sd, slope_sd, censor_quantile, bias = MECHANISMS[mechanism]
    basis = StudyBasis(dimension=dimension)
    prior = StudyPrior(intercept_sd=max(intercept_sd, 0.05), slope_sd=max(slope_sd, 0.05),
                       sigma=sigma)
    losses = collections.defaultdict(list)
    errors = collections.defaultdict(list)
    for seed in seeds:
        rng = np.random.default_rng(seed)
        names, designs, base_means, truth = synthetic_study(
            rng, basis, intercept_sd, slope_sd, bias)
        bound = (float(np.quantile(list(truth.values()), censor_quantile))
                 if censor_quantile is not None else math.inf)
        base = SyntheticBase(base_means, sd=2.0)

        class FixedBasis(StudyBasis):
            def design(self, sequence):               # noqa: D401 - the drawn design
                return designs[sequence]

        fixed = FixedBasis(dimension=dimension)
        problem = DecisionProblem(candidates=tuple((name, "organism", "gram_negative")
                                                   for name in names),
                                  epsilon=1.0, kind=decision, threshold_log2=threshold)
        actions = tuple(Candidate(observation_id=name, sequence=name, organism="organism",
                                  strain="", target_key="organism",
                                  organism_class="gram_negative", planning_bound_log2=bound)
                        for name in names)
        best = min(truth.values())
        for index, policy in enumerate(POLICIES):
            model = StudyModel.start(base, fixed, prior, nodes=10)
            taken: set[str] = set()
            # The policy's POSITION, not hash(policy): Python randomises string hashes per
            # process, so a run seeded from one is a run nobody can reproduce.
            draw = np.random.default_rng(seed * 1000 + index)
            for _ in range(budget):
                available = tuple(a for a in actions if a.observation_id not in taken)
                if not available:
                    break
                action = choose(policy, model, problem, available, rng=draw)
                taken.add(action.observation_id)
                value = truth[action.sequence] + float(draw.normal(0, sigma))
                from amp.measure.observations import EXACT, Observation

                channel, low, high, exact = EXACT, value, value, value
                if value > bound:
                    channel, low, high, exact = "right", bound, None, None
                model = model.observe(Observation(
                    observation_id=action.observation_id, peptide_id=action.sequence,
                    sequence=action.sequence, endpoint="mic", channel=channel,
                    value_um=2.0 ** exact if exact is not None else None,
                    low_um=2.0 ** low if low is not None else None,
                    high_um=2.0 ** high if high is not None else None,
                    organism="organism", strain="", organism_class="gram_negative",
                    organism_group="", gram="", reported_value="", reported_unit="uM",
                    converted=False, molecular_form_complete=True, source_context="",
                    source_databases=(), study_key="s"))
            chosen, _, _ = recommend(model, problem)
            losses[policy].append(truth[names[chosen]] - best)
            if decision == THRESHOLD:
                calls = threshold_decisions(model, problem)
                actual = [truth[name] <= threshold for name in names]
                errors[policy].append(float(np.mean(
                    [abs(call["probability_active"] - float(is_active))
                     for call, is_active in zip(calls, actual)])))
    return losses, errors


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=120)
    parser.add_argument("--budget", type=int, default=3)
    parser.add_argument("--dimension", type=int, default=3)
    parser.add_argument("--threshold", type=float, default=3.0)
    args = parser.parse_args()
    seeds = list(range(args.seeds))

    for decision in (RANKING, THRESHOLD):
        print(f"\n################ {decision} decision, budget {args.budget}, "
              f"{len(seeds)} synthetic studies ################")
        header = f"  {'mechanism':<14}" + "".join(f"{policy[:13]:>15}" for policy in POLICIES)
        print(header)
        for mechanism in MECHANISMS:
            losses, errors = run(mechanism, seeds=seeds, budget=args.budget,
                                 dimension=args.dimension, decision=decision,
                                 threshold=args.threshold)
            table = errors if decision == THRESHOLD else losses
            line = f"  {mechanism:<14}"
            best = min(statistics.fmean(table[policy]) for policy in POLICIES)
            for policy in POLICIES:
                value = statistics.fmean(table[policy])
                mark = "*" if value <= best + 1e-9 else " "
                line += f"{value:>14.4f}{mark}"
            print(line)
        print("  lower is better; * marks the best in that row "
              + ("(mean probability error)" if decision == THRESHOLD
                 else "(mean recommendation loss)"))

    print("""
How to read it. `offset_only` is the regime the real studies turn out to live in: every
candidate moves together, the ranking contrast is empty, and no measurement rule can help a
ranking there. `slope_heavy` is the regime the target-contrast rule was designed for. If the
rule does not lead that row, it is a broken rule; if it leads that row and loses on real
data, the data does not visit its regime -- and the honest report is the second, which is
what docs/measurement_decision_method.md says.

None of this is evidence about antimicrobial peptides.""")


if __name__ == "__main__":
    main()
