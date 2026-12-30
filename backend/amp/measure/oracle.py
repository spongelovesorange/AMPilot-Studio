"""The historical readings, revealed one at a time, against a budget that is spent.

A replay is only evidence if the policy could not have read the answers. The guard here is
not a convention but the type a policy is given: `Candidate` carries the sequence, the
organism, the strain and the assay's nominal top dose, and it carries no value, no bound and
no channel. There is no field on it to peek at. The readings live in a private dictionary
that only `reveal` opens, and `reveal` charges the budget and writes the ledger.

Three rules the ledger enforces, each of which is a way a replay stops being one:

  * One reveal per reading. Asking twice returns the same reading and costs nothing, and the
    ledger counts it as a repeat -- reading a recorded number again is not a new experiment,
    and a policy that "measures" the same well twice has not spent two measurements.
  * The budget is spent, not advisory. A reveal past it raises.
  * Every reveal is logged in order, with the policy that asked and what it cost, so the run
    can be replayed and the count checked against the ledger rather than against the code's
    own idea of how many it took.

What this cannot do is manufacture a truth it does not have. A single historical reading is
not the latent mean of the peptide against that organism, and for a right-censored reading
the true value is not identifiable at all. So the evaluation target is declared in advance
and is identifiable from the record: log2 MIC truncated at the study's own top tested dose,
with a right-censored reading mapped to that ceiling. `truncated_truth` is that definition,
in one place, and it is not the latent-mean quantity the method's confidence statements are
about.
"""
from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from .observations import EXACT, LEFT, RIGHT, Observation


@dataclass(frozen=True, slots=True)
class Candidate:
    """What a policy may know about a measurement nobody has taken yet."""

    observation_id: str
    sequence: str
    organism: str
    strain: str
    target_key: str
    organism_class: str
    planning_bound_log2: float
    cost: float = 1.0


class BudgetExhausted(RuntimeError):
    pass


@dataclass
class Oracle:
    """A sealed set of readings and a budget for looking at them."""

    budget: float
    _sealed: dict[str, Observation] = field(default_factory=dict)
    _bounds: dict[str, float] = field(default_factory=dict)
    _revealed: dict[str, Observation] = field(default_factory=dict)
    _log: list[dict] = field(default_factory=list)
    spent: float = 0.0
    repeats: int = 0

    @classmethod
    def seal(cls, observations: Iterable[Observation], *, budget: float,
             planning_bounds: dict[str, float] | None = None,
             cost: float = 1.0) -> "Oracle":
        oracle = cls(budget=float(budget))
        for observation in observations:
            oracle._sealed[observation.observation_id] = observation
        oracle._bounds = dict(planning_bounds or {})
        oracle._cost = float(cost)
        return oracle

    _cost: float = 1.0

    def planning_bound(self, observation: Observation) -> float:
        """The top dose this assay is expected to reach, in log2 micromolar.

        A quantity known BEFORE the reading, which is what the measurement-value formula
        requires of it: it comes from other studies' readings against the same organism, never
        from the reading being planned. `+inf` where nothing is known, which makes the
        censoring factor 1 and says so.
        """
        for key in (observation.target_key, observation.organism, observation.organism_class):
            if key in self._bounds:
                return self._bounds[key]
        return self._bounds.get("", math.inf)

    def candidates(self) -> list[Candidate]:
        """Every reading not yet revealed, stripped of everything it would be cheating to see."""
        return [
            Candidate(observation_id=observation.observation_id,
                      sequence=observation.sequence,
                      organism=observation.organism,
                      strain=observation.strain,
                      target_key=observation.target_key,
                      organism_class=observation.organism_class,
                      planning_bound_log2=self.planning_bound(observation),
                      cost=self._cost)
            for identifier, observation in sorted(self._sealed.items())
            if identifier not in self._revealed
        ]

    @property
    def remaining(self) -> float:
        return self.budget - self.spent

    def reveal(self, observation_id: str, *, policy: str = "") -> Observation:
        if observation_id in self._revealed:
            self.repeats += 1
            self._log.append({"observation_id": observation_id, "policy": policy,
                              "cost": 0.0, "repeat": True})
            return self._revealed[observation_id]
        if observation_id not in self._sealed:
            raise KeyError(f"no such reading in this oracle: {observation_id}")
        if self.remaining < self._cost - 1e-12:
            raise BudgetExhausted(
                f"budget {self.budget} is spent ({self.spent}); a reveal past it would be a "
                "measurement the experiment did not pay for")
        observation = self._sealed[observation_id]
        self._revealed[observation_id] = observation
        self.spent += self._cost
        self._log.append({"observation_id": observation_id, "policy": policy,
                          "cost": self._cost, "repeat": False,
                          "channel": observation.channel,
                          "target": observation.target_key})
        return observation

    def revealed(self) -> list[Observation]:
        return [self._revealed[key] for key in sorted(self._revealed)]

    def ledger(self) -> dict:
        channels = Counter(entry.get("channel", "") for entry in self._log
                           if not entry.get("repeat"))
        return {
            "schema": "amp_measure_reveal_ledger_v1",
            "budget": self.budget,
            "spent": self.spent,
            "reveals": sum(1 for entry in self._log if not entry.get("repeat")),
            "repeat_requests": self.repeats,
            "sealed_readings": len(self._sealed),
            "revealed_by_channel": dict(sorted(channels.items())),
            "entries": list(self._log),
        }


def planning_bounds(observations: Sequence[Observation]) -> dict[str, float]:
    """The top dose each organism's assays reach, in log2 micromolar, from a training region.

    Taken as the median of the right-censored bounds for that organism where there are any --
    a right-censored reading IS the top dose, by definition -- and otherwise as the 95th
    percentile of its exact readings, which is the highest dose anyone is seen to have tried.
    Both are computed from the region passed in, so a study's own readings never set the bound
    used to plan a measurement in that study.
    """
    censored: dict[str, list[float]] = defaultdict(list)
    exact: dict[str, list[float]] = defaultdict(list)
    for observation in observations:
        if observation.channel == RIGHT:
            low, _ = observation.log2_bounds()
            for key in (observation.target_key, observation.organism,
                        observation.organism_class, ""):
                censored[key].append(low)
        elif observation.channel == EXACT:
            value = math.log2(observation.value_um)
            for key in (observation.target_key, observation.organism,
                        observation.organism_class, ""):
                exact[key].append(value)
    out: dict[str, float] = {}
    for key in set(censored) | set(exact):
        if len(censored.get(key, ())) >= 3:
            values = sorted(censored[key])
            out[key] = values[len(values) // 2]
        elif len(exact.get(key, ())) >= 20:
            values = sorted(exact[key])
            out[key] = values[min(len(values) - 1, int(0.95 * len(values)))]
    return out


def truncated_bounds(observations: Sequence[Observation], ceiling_log2: float
                     ) -> dict[tuple[str, str], tuple[float, float]]:
    """(sequence, target) -> the interval the record identifies for min(MIC, ceiling).

    `truncated_truth` returns one number per pair. For most pairs that number is exactly what
    the record establishes; for some it is a choice inside an interval the record leaves open,
    and from the outside the two are indistinguishable. This returns the interval, so a caller
    can tell which is which:

      * an exact reading below the ceiling, and a right-censored reading whose own bound IS
        the ceiling, give (v, v) -- a width of zero, point-identified
      * a right-censored reading whose bound lies BELOW the ceiling gives (bound, ceiling):
        all the record says is that the truncated value is somewhere in there
      * a left-censored reading gives (-inf, min(high, ceiling)] -- an upper bound only
      * an interval reading gives its truncated interval

    A pair is point-identified exactly when its width is zero. For the open cases
    `truncated_truth` picks the upper end of a RIGHT-censored interval and the MIDPOINT of an
    interval reading -- two different rules, and an earlier version of this docstring
    described only the first. Nor is "the upper end" pessimistic in the way it sounds: the
    recommendation loss is T(c) - min_j T(j), and imputing a COMPETITOR high lowers the loss,
    so the point value can sit at either end of the bracket depending on which candidate the
    open interval belongs to. `unidentified_pairs` reports how wide the choice is and
    `loss_bounds` brackets what it can cost. Measured on the 30 replayed studies: one right-censored reading of two
    on the decision targets, 0.356 log2 wide, and no threshold label affected either way.

    The honest end state is a loss reported as an interval rather than a point. That is a
    larger change than this -- every consumer of `truncated_truth` would return a pair of
    numbers -- and until it is made, this function plus `unidentified_pairs` is what keeps
    the point imputation a declared sensitivity analysis rather than a hidden one.
    """
    spans: dict[tuple[str, str], list[tuple[float, float]]] = defaultdict(list)
    for observation in observations:
        key = (observation.sequence, observation.target_key)
        low, high = observation.log2_bounds()
        if observation.channel == EXACT:
            spans[key].append((min(low, ceiling_log2), min(low, ceiling_log2)))
        elif observation.channel == RIGHT:
            # Known only to be at or above `low`, and truncation caps it at the ceiling.
            spans[key].append((min(low, ceiling_log2), ceiling_log2))
        elif observation.channel == LEFT:
            spans[key].append((float("-inf"), min(high, ceiling_log2)))
        else:
            spans[key].append((min(low, ceiling_log2), min(high, ceiling_log2)))
    out: dict[tuple[str, str], tuple[float, float]] = {}
    for key, items in spans.items():
        # Several readings of a pair are averaged after truncation, so the identified
        # interval of the average is the average of the ends.
        lows = [low for low, _ in items]
        highs = [high for _, high in items]
        out[key] = (sum(lows) / len(lows) if all(math.isfinite(v) for v in lows)
                    else float("-inf"),
                    sum(highs) / len(highs))
    return out


def loss_bounds(bounds: dict[tuple[str, str], tuple[float, float]],
                keys: Sequence[tuple[str, str]],
                chosen: tuple[str, str]) -> tuple[float, float]:
    """How far the recommendation loss could be from its point value, given only the record.

    The loss of recommending c is T(c) - min_j T(j). With each T known only to lie in an
    interval, the loss is smallest when the chosen candidate sits at its low end and the best
    competitor is as HIGH as the readings allow, and largest the other way round. Clamped at
    zero, because a loss cannot be negative.

    Looser than the tightest possible bound -- it treats the pairs as free to move
    independently, which they are, but it also lets the chosen candidate be the argmin in one
    direction and not the other. That is the right side to err on for a bound.
    """
    spans = [bounds[key] for key in keys if key in bounds]
    if not spans or chosen not in bounds:
        return (float("nan"), float("nan"))
    low, high = bounds[chosen]
    return (max(0.0, float(low - min(span[1] for span in spans))),
            float(high - min(span[0] for span in spans)))


def unidentified_pairs(observations: Sequence[Observation], ceiling_log2: float
                       ) -> dict[tuple[str, str], float]:
    """The pairs whose truncated value the record does NOT pin down, and by how much.

    Returned as key -> width in log2 micromolar. An empty result means every point in
    `truncated_truth` is exactly what the record established; a non-empty one is the size of
    the sensitivity analysis a ranking loss computed from those points is carrying.
    """
    widths = {}
    for key, (low, high) in truncated_bounds(observations, ceiling_log2).items():
        if not math.isfinite(low):
            widths[key] = float("inf")
        elif high - low > 1e-9:
            widths[key] = float(high - low)
    return widths


def truncated_truth(observations: Sequence[Observation], ceiling_log2: float
                    ) -> dict[tuple[str, str], float]:
    """(sequence, target) -> log2 MIC truncated at `ceiling_log2`, the declared target.

    `ceiling_log2` is not a constant. Each caller computes it from the readings in front of
    it -- the highest dose actually tested on that study's decision target (replay.py), or
    the highest right-censored bound on an external panel (external.py) -- so the truncation
    point is the record's own top of range.

    Declared in advance, and MOSTLY identifiable from the record, which the latent mean is
    not:

      * an exact reading below the ceiling is itself, in log2 micromolar
      * an exact reading above the ceiling, and every right-censored reading, is the ceiling
      * a left-censored reading is its bound, which is below the ceiling by construction
      * an interval reading is the MIDPOINT of its interval -- the one mapping here that is
        a point inside what the reading established rather than an end of it
      * several readings of one pair are averaged after truncation, because the evaluation
        target is a number per pair and the alternative -- taking the minimum, as the shipped
        pipeline does -- is the aggregation this whole package exists to stop using

    Where "mostly" bites, because a reviewer was right that the first version of this
    docstring claimed more than the code delivers. min(latent, C) is EXACTLY identified when
    a right-censored reading's own bound IS the ceiling -- the common case, and all 854
    censored readings of the external panel. Where the bound lies BELOW the ceiling, all the
    record establishes is that the truncated value lies in (bound, ceiling], and this takes
    its upper end. That is the largest value the record allows, so it is the pessimistic
    choice for any policy that recommends such a candidate, but it is a choice and not an
    identification. On the 30 replayed studies it affected one right-censored reading out of
    two on the decision targets, biased high by 0.356 log2, and no threshold label at all.

    Where the point value is and is not used: it reaches the ranking loss and the threshold
    labels only. It never enters a fit, a log score or a MAE -- those read the bounds through
    the censored likelihood, which is the whole point of the four channels.

    This is NOT the quantity the method's model-internal confidence statements are about, and
    a result on it must not be reported as one. It is what a replay of real records can
    identify, and nothing more.
    """
    values: dict[tuple[str, str], list[float]] = defaultdict(list)
    for observation in observations:
        key = (observation.sequence, observation.target_key)
        low, high = observation.log2_bounds()
        if observation.channel == EXACT:
            values[key].append(min(low, ceiling_log2))
        elif observation.channel == RIGHT:
            values[key].append(ceiling_log2)
        elif observation.channel == LEFT:
            values[key].append(min(high, ceiling_log2))
        else:
            values[key].append(min(0.5 * (low + high), ceiling_log2))
    return {key: sum(items) / len(items) for key, items in values.items()}
