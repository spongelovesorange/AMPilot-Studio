"""Which measurement to take next, when the point is to decide and not to know.

The rule this package proposes and the rules it has to beat, all in one place and all reading
the same posterior, so that a comparison between them is a comparison of objectives rather
than of implementations.

The proposal, frozen before it was measured. With the latent mean written f_i = mu_i +
u_i^T beta, take i* as the candidate with the lowest posterior mean and, for a stated
tolerance epsilon in log2 MIC:

    c_j = u_j - u_{i*}
    v_j = Var(f_j - f_{i*})
    p_j = P(f_j < f_{i*} - epsilon)
    w_j = 4 p_j (1 - p_j)

    a = argmax_a  (1 / cost(a)) * sum_{j != i*}  w_j * G(a; c_j) / (v_j + epsilon^2)

The weight is largest at p = 1/2 and vanishes at both ends, which puts the attention on
competitors that might really change the choice and are not yet settled; the denominator puts
contrasts of different scales on comparable footing. epsilon is how far from the best a
recommendation may land and still be acceptable -- a quantity with a unit and a meaning, not
a hyper-parameter to be tuned on the sealed region.

It is a proposed rule. Nothing here proves it optimal, and the four strong alternatives below
exist because a measurement policy that only beats random selection has not been tested:

    random                  the floor
    greedy_mean             measure the candidate that currently looks best
    max_predictive_variance measure where the model is least certain
    c_optimal_unweighted    the same contrasts, no weights, no scaling -- classical c-optimal
    censored_bald           the expected reduction in the posterior entropy of beta, in the
                            same single-step Gaussian form, so the only difference from the
                            proposal is WHAT it targets: the parameters or the decision
    thompson                sample beta, measure the candidate that sample prefers
    knowledge_gradient      the expected improvement in the chosen candidate's value, with
                            re-selection allowed after the reading
    pes_argmin_entropy      the expected reduction in the entropy of which candidate is best

`censored_bald` and `pes_argmin_entropy` are low-dimensional discrete adaptations of
published acquisition functions (C-BALD, ECML-PKDD 2025; COBALT, UAI 2026), not
reproductions of those papers' models. They are here as the acquisition contrast the proposal
has to face; calling them a reproduction of either paper would be wrong.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

import numpy as np

from .adaptation import StudyModel
from .censored import information_retention, normal_cdf
from .oracle import Candidate

RANKING = "ranking"
THRESHOLD = "threshold"
DECISIONS = (RANKING, THRESHOLD)

RANDOM = "random"
GREEDY_MEAN = "greedy_mean"
MAX_VARIANCE = "max_predictive_variance"
C_OPTIMAL = "c_optimal_unweighted"
CENSORED_BALD = "censored_bald"
THOMPSON = "thompson"
KNOWLEDGE_GRADIENT = "knowledge_gradient"
PES = "pes_argmin_entropy"
TARGET_CONTRAST = "target_contrast_weighted"
POLICIES = (RANDOM, GREEDY_MEAN, MAX_VARIANCE, C_OPTIMAL, CENSORED_BALD, THOMPSON,
            KNOWLEDGE_GRADIENT, PES, TARGET_CONTRAST)

# log2 MIC. One doubling is the resolution of a two-fold dilution series, so a recommendation
# within one doubling of the best is a recommendation nobody could have improved on by
# reading the plate. Declared here, in the units of the measurement, and frozen.
DEFAULT_EPSILON = 1.0


@dataclass(frozen=True)
class DecisionProblem:
    """The choice a measurement is supposed to help with.

    `candidates` are the peptides being chosen between, each as a (sequence, organism,
    organism class) triple -- the decision set. It is deliberately not the same thing as the
    set of measurements available, which is the reference pool: the two differ, and keeping
    them apart is the transductive setting Fiez et al. (NeurIPS 2019) describe.

    `kind` is which of the two questions is being asked, and the two are not interchangeable:

      ranking    which candidate is best. The contrast is u_i - u_j, and the study's overall
                 offset CANCELS in it. Knowing precisely how high this laboratory's readings
                 run tells you nothing about which peptide to pick.
      threshold  which candidates clear an absolute activity threshold. The contrast is u_i,
                 and the offset is the whole question.

    The method note says these cannot share one uncertainty number, and the measurements in
    tools/measure_study_adaptation.py say what that costs: the base model already ranks a
    study's peptides well, and is wrong about where their values sit.
    """

    candidates: tuple[tuple[str, str, str], ...]
    epsilon: float = DEFAULT_EPSILON
    kind: str = RANKING
    threshold_log2: float = 3.0      # 8 uM, declared; see tools/measure_study_adaptation.py


@dataclass
class PolicyState:
    """Everything a policy may look at, assembled once per round."""

    model: StudyModel
    problem: DecisionProblem
    actions: tuple[Candidate, ...]
    means: np.ndarray            # posterior mean of f over the decision set
    designs: np.ndarray          # u(x) over the decision set
    action_designs: np.ndarray   # u(x) over the actions
    action_means: np.ndarray     # posterior mean of f for each action's peptide and target
    best: int                    # index into the decision set

    @classmethod
    def build(cls, model: StudyModel, problem: DecisionProblem,
              actions: Sequence[Candidate]) -> "PolicyState":
        base = model.base.predict_at(list(problem.candidates))
        designs = np.array([model.basis.design(sequence)
                            for sequence, _, _ in problem.candidates])
        shift = np.array([model.grid.contrast(design)[0] for design in designs])
        means = np.array([prediction.mean for prediction in base]) + shift
        action_designs = np.array([model.basis.design(action.sequence) for action in actions])
        action_base = model.base.predict_at(
            [(action.sequence, action.organism, action.organism_class) for action in actions])
        action_shift = np.array([model.grid.contrast(design)[0] for design in action_designs])
        action_means = np.array([p.mean for p in action_base]) + action_shift
        return cls(model=model, problem=problem, actions=tuple(actions), means=means,
                   designs=designs, action_designs=action_designs, action_means=action_means,
                   best=int(np.argmin(means)))

    def standardised_bound(self, index: int) -> float:
        """z_a for one action: how far its detection bound sits above what is expected."""
        action = self.actions[index]
        if not math.isfinite(action.planning_bound_log2):
            return math.inf
        design = self.action_designs[index]
        variance = self.model.grid.contrast(design)[1] + self.model.prior.sigma ** 2
        return (action.planning_bound_log2 - self.action_means[index]) / math.sqrt(
            max(variance, 1e-12))

    def contrasts(self) -> list[tuple[int, np.ndarray, float, float]]:
        """(index, c, v, p) for every comparison this decision turns on.

        Ranking: one row per competitor of the current best, with c = u_j - u_{i*}, and p the
        posterior probability that the competitor is better by more than epsilon.

        Threshold: one row per candidate, with c = u_i -- the intercept does not cancel -- and
        p the probability that the candidate is on the other side of the threshold from where
        it is currently placed. A candidate the model is sure about contributes nothing, which
        is the same weighting rule as in the ranking case and for the same reason.
        """
        out = []
        if self.problem.kind == THRESHOLD:
            for index, design in enumerate(self.designs):
                variance = self.model.grid.contrast(design)[1]
                shift = self.model.grid.contrast(design)[0]
                base = self.means[index] - shift
                # P(f_i <= theta) = P(u_i^T beta <= theta - base)
                probability = self.model.grid.probability_below(
                    design, self.problem.threshold_log2 - base)
                out.append((index, design, float(variance), float(probability)))
            return out
        reference = self.designs[self.best]
        for index, design in enumerate(self.designs):
            if index == self.best:
                continue
            contrast = design - reference
            variance = self.model.grid.contrast(contrast)[1]
            gap = self.means[index] - self.means[self.best]
            # P(f_j < f_i* - eps) under the current posterior, from the mixture rather than
            # from a normal approximation to it.
            threshold = -(gap - self.model.grid.contrast(contrast)[0]) - self.problem.epsilon
            probability = self.model.grid.probability_below(contrast, threshold)
            out.append((index, contrast, float(variance), float(probability)))
        return out


def _single_step_value(state: PolicyState, index: int, contrast: np.ndarray) -> float:
    """G(a; c) in the Gaussian single-step form, from the current posterior's moments."""
    design = state.action_designs[index]
    covariance = state.model.gaussian.covariance
    covariance_u = covariance @ design
    total = float(design @ covariance_u) + state.model.prior.sigma ** 2
    if total <= 0:
        return 0.0
    coupling = float(contrast @ covariance_u)
    return (coupling ** 2 / total) * information_retention(state.standardised_bound(index))


def _random(state: PolicyState, rng: np.random.Generator) -> int:
    return int(rng.integers(len(state.actions)))


def _greedy_mean(state: PolicyState, rng: np.random.Generator) -> int:
    return int(np.argmin(state.action_means))


def _max_variance(state: PolicyState, rng: np.random.Generator) -> int:
    scores = []
    for index, design in enumerate(state.action_designs):
        variance = state.model.grid.contrast(design)[1] + state.model.prior.sigma ** 2
        scores.append(variance * information_retention(state.standardised_bound(index))
                      / state.actions[index].cost)
    return int(np.argmax(scores))


def _c_optimal(state: PolicyState, rng: np.random.Generator) -> int:
    contrasts = state.contrasts()
    if not contrasts:
        return _greedy_mean(state, rng)
    scores = [sum(_single_step_value(state, index, contrast)
                  for _, contrast, _, _ in contrasts) / state.actions[index].cost
              for index in range(len(state.actions))]
    return int(np.argmax(scores))


def _censored_bald(state: PolicyState, rng: np.random.Generator) -> int:
    """Expected reduction in the posterior entropy of beta, with the censoring factor.

    The same single-step Gaussian form as the proposal, so the comparison isolates the
    objective: this one asks what reduces uncertainty about the study's parameters, the
    proposal asks what reduces uncertainty about the comparison being decided.
    """
    covariance = state.model.gaussian.covariance
    scores = []
    for index, design in enumerate(state.action_designs):
        quadratic = float(design @ covariance @ design)
        ratio = quadratic / max(state.model.prior.sigma ** 2, 1e-12)
        gain = 0.5 * math.log1p(max(ratio, 0.0))
        scores.append(gain * information_retention(state.standardised_bound(index))
                      / state.actions[index].cost)
    return int(np.argmax(scores))


def _thompson(state: PolicyState, rng: np.random.Generator) -> int:
    """Sample beta from the posterior mixture and measure what that sample prefers."""
    weights = state.model.grid.weights
    draw = int(rng.choice(len(weights), p=weights))
    beta = state.model.grid.points[draw]
    values = []
    for index, design in enumerate(state.action_designs):
        base = state.action_means[index] - state.model.grid.contrast(design)[0]
        values.append(base + float(design @ beta))
    return int(np.argmin(values))


def _threshold_decisions(state: PolicyState, grid) -> np.ndarray:
    """P(candidate clears the threshold) under one posterior mixture."""
    probabilities = []
    for index, design in enumerate(state.designs):
        base = state.means[index] - state.model.grid.contrast(design)[0]
        probabilities.append(grid.probability_below(
            design, state.problem.threshold_log2 - base))
    return np.asarray(probabilities, dtype=float)


def _knowledge_gradient(state: PolicyState, rng: np.random.Generator) -> int:
    """Expected improvement in the chosen candidate's value, re-selection allowed.

    Integrates over what the reading could be, on the predictive distribution, including the
    censored event. One step and no further, which is what makes it affordable here and what
    makes it a lower bound on the value of a longer-horizon rule rather than a stand-in.
    """
    nodes, weights = np.polynomial.hermite_e.hermegauss(12)
    weights = weights / weights.sum()
    threshold = state.problem.kind == THRESHOLD

    def utility(grid) -> float:
        """What the decision is worth under a posterior: the best value, or how many
        candidates the model would classify correctly if its own probabilities were right."""
        if threshold:
            probabilities = _threshold_decisions(state, grid)
            return float(np.sum(np.maximum(probabilities, 1.0 - probabilities)))
        shifted = state.means - np.array(
            [state.model.grid.contrast(d)[0] for d in state.designs]) + np.array(
            [grid.contrast(d)[0] for d in state.designs])
        return -float(np.min(shifted))

    current = utility(state.model.grid)
    scores = []
    for index, action in enumerate(state.actions):
        design = state.action_designs[index]
        variance = state.model.grid.contrast(design)[1] + state.model.prior.sigma ** 2
        sd = math.sqrt(max(variance, 1e-12))
        bound = action.planning_bound_log2
        expected = 0.0
        mass = 0.0
        offset = state.action_means[index] - state.model.grid.contrast(design)[0]
        for node, weight in zip(nodes, weights):
            value = state.action_means[index] + sd * float(node)
            if math.isfinite(bound) and value >= bound:
                continue
            updated = state.model.grid.update(design, value, value,
                                              state.model.prior.sigma, offset)
            expected += weight * utility(updated)
            mass += weight
        if math.isfinite(bound) and mass < 1.0:
            updated = state.model.grid.update(design, bound, math.inf,
                                              state.model.prior.sigma, offset)
            expected += (1.0 - mass) * utility(updated)
            mass = 1.0
        if mass <= 0:
            scores.append(0.0)
            continue
        scores.append((expected / mass - current) / action.cost)
    return int(np.argmax(scores))


def _pes(state: PolicyState, rng: np.random.Generator) -> int:
    """Expected reduction in the entropy of "which candidate is best".

    The argmin distribution is computed over the posterior mixture's own nodes, so this is a
    discrete, low-dimensional version of predictive entropy search rather than a
    reproduction of a GP implementation of it.
    """
    # The base predictions, with the current posterior's shift taken back out, so that a
    # candidate beta can be put in its place.
    base_only = state.means - np.array(
        [state.model.grid.contrast(design)[0] for design in state.designs])

    def decision_entropy(grid) -> float:
        if state.problem.kind == THRESHOLD:
            # The decision is one binary call per candidate, so its entropy is the sum of
            # theirs. A candidate the model is sure about contributes nothing to reduce.
            probabilities = _threshold_decisions(state, grid)
            clipped = np.clip(probabilities, 1e-12, 1 - 1e-12)
            return float(-np.sum(clipped * np.log(clipped)
                                 + (1 - clipped) * np.log(1 - clipped)))
        counts = np.zeros(len(state.designs))
        for weight, beta in zip(grid.weights, grid.points):
            counts[int(np.argmin(base_only + state.designs @ beta))] += weight
        probabilities = counts[counts > 0]
        return float(-np.sum(probabilities * np.log(probabilities)))

    before = decision_entropy(state.model.grid)
    nodes, weights = np.polynomial.hermite_e.hermegauss(8)
    weights = weights / weights.sum()
    scores = []
    for index, action in enumerate(state.actions):
        design = state.action_designs[index]
        variance = state.model.grid.contrast(design)[1] + state.model.prior.sigma ** 2
        sd = math.sqrt(max(variance, 1e-12))
        offset = state.action_means[index] - state.model.grid.contrast(design)[0]
        after = 0.0
        mass = 0.0
        for node, weight in zip(nodes, weights):
            value = state.action_means[index] + sd * float(node)
            if math.isfinite(action.planning_bound_log2) and value >= action.planning_bound_log2:
                continue
            updated = state.model.grid.update(design, value, value,
                                              state.model.prior.sigma, offset)
            after += weight * decision_entropy(updated)
            mass += weight
        if math.isfinite(action.planning_bound_log2) and mass < 1.0:
            updated = state.model.grid.update(design, action.planning_bound_log2, math.inf,
                                              state.model.prior.sigma, offset)
            after += (1.0 - mass) * decision_entropy(updated)
            mass = 1.0
        if mass <= 0:
            scores.append(0.0)
            continue
        scores.append((before - after / mass) / action.cost)
    return int(np.argmax(scores))


def _target_contrast(state: PolicyState, rng: np.random.Generator) -> int:
    """The proposal. Weighted by whether a competitor could change the choice."""
    contrasts = state.contrasts()
    if not contrasts:
        return _greedy_mean(state, rng)
    epsilon = state.problem.epsilon
    scores = []
    for index, action in enumerate(state.actions):
        total = 0.0
        for _, contrast, variance, probability in contrasts:
            weight = 4.0 * probability * (1.0 - probability)
            if weight <= 0.0:
                continue
            total += weight * _single_step_value(state, index, contrast) / (
                variance + epsilon ** 2)
        scores.append(total / action.cost)
    if max(scores) <= 0.0:
        # Every action scores zero. That is not "the answer is settled": it is a degenerate
        # basis, a reference pool with nothing in it that bears on the comparison, or a
        # posterior that has collapsed. The caller is told by the return value's provenance,
        # and the replay records it.
        return _c_optimal(state, rng)
    return int(np.argmax(scores))


_IMPLEMENTATIONS: dict[str, Callable[[PolicyState, np.random.Generator], int]] = {
    RANDOM: _random,
    GREEDY_MEAN: _greedy_mean,
    MAX_VARIANCE: _max_variance,
    C_OPTIMAL: _c_optimal,
    CENSORED_BALD: _censored_bald,
    THOMPSON: _thompson,
    KNOWLEDGE_GRADIENT: _knowledge_gradient,
    PES: _pes,
    TARGET_CONTRAST: _target_contrast,
}


def choose(policy: str, model: StudyModel, problem: DecisionProblem,
           actions: Sequence[Candidate], *, rng: np.random.Generator) -> Candidate:
    """The next measurement, chosen by one named policy from the same posterior as the rest."""
    if policy not in _IMPLEMENTATIONS:
        raise ValueError(f"unknown policy: {policy}")
    if not actions:
        raise ValueError("no measurement is available to take")
    state = PolicyState.build(model, problem, actions)
    index = _IMPLEMENTATIONS[policy](state, rng)
    return state.actions[int(index)]


def recommend(model: StudyModel, problem: DecisionProblem) -> tuple[int, float, float]:
    """(index of the recommended candidate, its posterior mean, the margin over the runner-up).

    The margin is in log2 MIC and is what a stopping rule reads. It is a statement about this
    model's posterior, not a confidence interval and not a guarantee.
    """
    state = PolicyState.build(model, problem, ())
    order = np.argsort(state.means)
    best = int(order[0])
    margin = float(state.means[order[1]] - state.means[best]) if len(order) > 1 else math.inf
    return best, float(state.means[best]), margin


def threshold_decisions(model: StudyModel, problem: DecisionProblem,
                        *, undetermined_band: tuple[float, float] = (0.2, 0.8)
                        ) -> list[dict[str, float]]:
    """Per candidate: P(its next reading clears the threshold), the call, and whether it is
    a call at all.

    A probability inside the band is reported as undetermined rather than rounded to a
    decision. Returning "not established" is a result, and the alternative -- a coin flip
    presented as a classification -- is the behaviour this repository treats as a defect.

    THE NEXT READING, not the latent mean, and until 2026-10-15 this was the latent mean.
    `grid.probability_below` sums posterior weight over the values the study's underlying
    mean could take, which is a narrower distribution than the one a new assay would draw
    from -- it omits the within-study noise entirely. So the old number answered "is this
    peptide's true MIC below the threshold" while every control it was compared against, and
    every researcher reading it, was asking "will the next plate come back below the
    threshold". The second question is the one a plan is made under, and it is the harder one:
    the probabilities move toward 0.5 and more candidates are reported undetermined.
    It is also the same quantity `measure_study_adaptation.py` reports for all three of its
    arms, so the measurement and the product now agree.

    The within-study sigma is added rather than the repeat noise: a next reading from this
    study differs from its mean by the study's own spread, which is what prior.sigma is.
    """
    state = PolicyState.build(model, problem, ())
    low, high = undetermined_band
    out = []
    for index, design in enumerate(state.designs):
        variance = model.grid.contrast(design)[1] + model.prior.sigma ** 2
        standard_deviation = math.sqrt(max(variance, 1e-12))
        probability = normal_cdf(
            (problem.threshold_log2 - state.means[index]) / standard_deviation)
        out.append({
            "index": float(index),
            "probability_active": float(probability),
            "called_active": float(probability >= 0.5),
            "undetermined": float(low <= probability <= high),
            "predicted_log2": float(state.means[index]),
        })
    return out


def certainty(model: StudyModel, problem: DecisionProblem) -> dict[str, float]:
    """How settled the choice is, as probabilities over the posterior mixture."""
    state = PolicyState.build(model, problem, ())
    probabilities = []
    for index, design in enumerate(state.designs):
        if index == state.best:
            continue
        contrast = design - state.designs[state.best]
        gap = state.means[index] - state.means[state.best]
        shift = state.model.grid.contrast(contrast)[0]
        threshold = -(gap - shift) - problem.epsilon
        probabilities.append(state.model.grid.probability_below(contrast, threshold))
    return {
        "best_index": float(state.best),
        "largest_competitor_probability": float(max(probabilities)) if probabilities else 0.0,
        "probability_any_competitor_better_by_epsilon": float(
            1.0 - np.prod([1.0 - p for p in probabilities])) if probabilities else 0.0,
    }
