"""The method, as something a researcher can call: adapt, predict, and say what to measure.

One bundle, trained once by `tools/scripts/train_measurement_model.py` and loaded here:

    the base model        a per-reading MIC regressor over peptide descriptors and the target
    the study basis       u(x), with the standardisation it was fitted with
    the prior             how much studies differ, and how far a reading sits from its study
    the split manifest    which region each of them was fitted on

`plan` takes a researcher's own readings and a candidate pool and returns three things, which
are the three the method is about:

  * what those readings established about this laboratory -- an offset, with its uncertainty
  * a distribution for every candidate, and for the threshold question a probability with an
    explicit "not established" where the evidence does not reach a call
  * which measurement to take next, and why that one

Everything is deterministic and local. No language model is called, nothing is stored.

The honesty rules it enforces, because they are the point and not decoration:

  * A ranking never claims to have been improved by a reference reading. The study offset
    cancels in it -- measured at exactly 0.0000 over 30 held-out studies -- and the response
    says so in the `limits` rather than letting a reader assume otherwise.
  * `probability_at_or_below_threshold` is the probability that A REPEAT MEASUREMENT of that
    candidate reads at or below the threshold -- the predictive distribution for one more
    reading from this study, including the within-study spread. It is NOT the probability
    that the peptide's true MIC is below the threshold; until 2026-10-15 it was, which made
    the field read as a claim about the peptide rather than about the next plate, and made it
    disagree with the arms it was measured against.
  * A threshold call inside the undetermined band comes back as `determined: false`. Returning
    "not established" is a result; a coin flip presented as a classification is not.
  * A measurement whose expected value is zero for every candidate is reported as a
    degenerate basis or an uninformative pool, never as "the answer is settled".
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import numpy as np

from .adaptation import StudyBasis, StudyModel, StudyPrior
from .baselines import FittedBaseline
from .censored import information_retention
from .claims import claims_for_plan
from .observations import EXACT, INTERVAL, LEFT, RIGHT, Observation
from .oracle import Candidate
from .policies import (DecisionProblem, RANKING, TARGET_CONTRAST, THRESHOLD, GREEDY_MEAN, RANDOM, PolicyState,
                       choose, recommend, threshold_decisions)

BUNDLE_NAME = "measure_study_model.joblib"
UNDETERMINED_BAND = (0.2, 0.8)


@dataclass
class Bundle:
    """The base model and all three study bases, each with the prior fitted for it.

    The dimensions are implementation choices, not an established accuracy ranking.
    Prediction defaults to the intercept-only r=1 adaptation. Planning uses r=3 so
    sequence-dependent contrasts remain available: an r=1 common offset cancels
    between candidates. The withdrawn dimension comparison does not establish an
    optimal dimension for either task.
    """

    base: FittedBaseline
    bases: dict[int, tuple[StudyBasis, StudyPrior]]
    planning_bounds: dict[str, float]
    manifest: dict[str, Any]
    default_dimension: int = 3

    @property
    def basis(self) -> StudyBasis:
        return self.bases[self.default_dimension][0]

    @property
    def prior(self) -> StudyPrior:
        return self.bases[self.default_dimension][1]

    def at(self, dimension: int) -> tuple[StudyBasis, StudyPrior]:
        if dimension not in self.bases:
            raise ValueError(f"this bundle carries r in {sorted(self.bases)}, not {dimension}")
        return self.bases[dimension]

    @classmethod
    def load(cls, path: str | Path | None = None) -> "Bundle | None":
        import joblib

        if path is None:
            from runtime.project_paths import repo_root

            path = repo_root() / "backend" / "amp" / "data" / "trained_models" / BUNDLE_NAME
        path = Path(path)
        if not path.exists():
            return None
        payload = joblib.load(path)
        bases = payload.get("bases")
        if bases is None:                     # a bundle from before all three were carried
            bases = {payload["basis"].dimension: (payload["basis"], payload["prior"])}
        return cls(base=payload["base"], bases={int(k): v for k, v in bases.items()},
                   planning_bounds=payload.get("planning_bounds", {}),
                   manifest=payload.get("manifest", {}),
                   default_dimension=int(payload.get("default_dimension",
                                                     max(int(k) for k in bases))))


def _observation(sequence: str, organism: str, strain: str, *, value_um: float | None,
                 qualifier: str, upper_um: float | None, index: int) -> Observation:
    """A researcher's reading, in the same four channels the catalogue records."""
    qualifier = (qualifier or "=").strip()
    channel, low, high = EXACT, value_um, value_um
    if qualifier == ">":
        channel, low, high = RIGHT, value_um, None
    elif qualifier == "<":
        channel, low, high = LEFT, None, value_um
    elif upper_um is not None and value_um is not None and float(upper_um) > float(value_um):
        channel, low, high = INTERVAL, value_um, float(upper_um)
    from .tools_support import organism_class_of

    return Observation(
        observation_id=f"reference-{index}", peptide_id=f"reference-{index}",
        sequence=sequence, endpoint="mic", channel=channel,
        value_um=value_um if channel == EXACT else None, low_um=low, high_um=high,
        organism=organism, strain=strain, organism_class=organism_class_of(organism),
        organism_group="", gram="", reported_value=str(value_um), reported_unit="uM",
        converted=False, molecular_form_complete=True, source_context="researcher",
        source_databases=(), study_key="this_study")


def plan(bundle: Bundle, *, candidates: Sequence[dict[str, Any]],
         references: Sequence[dict[str, Any]] = (), decision: str = RANKING,
         threshold_um: float = 8.0, budget: int = 1, tolerance_log2: float = 1.0,
         prediction_dimension: int = 1, planning_dimension: int = 3,
         selection_policy: str = GREEDY_MEAN) -> dict[str, Any]:
    """Adapt readings and expose the selection policy explicitly.

    Scalar prediction and the planning basis are separately identified. Their use
    is an implementation choice, not validation of the withdrawn r=1/r=2/r=3
    superiority comparison. The simple greedy baseline is the default; the
    target-contrast heuristic requires an explicit experimental selection.
    """
    from .tools_support import organism_class_of

    if decision not in (RANKING, THRESHOLD):
        raise ValueError(f"decision must be {RANKING!r} or {THRESHOLD!r}")
    if selection_policy not in (GREEDY_MEAN, RANDOM, TARGET_CONTRAST):
        raise ValueError("Unsupported measurement selection policy")
    threshold_log2 = math.log2(float(threshold_um))
    basis, prior = bundle.at(int(prediction_dimension))
    planning_basis, planning_prior = bundle.at(int(planning_dimension))
    readings = [
        _observation(str(row["sequence"]).upper(), str(row.get("organism") or ""),
                     str(row.get("strain") or ""),
                     value_um=float(row["value_um"]) if row.get("value_um") is not None else None,
                     qualifier=str(row.get("qualifier") or "="),
                     upper_um=row.get("upper_um"), index=index)
        for index, row in enumerate(references)]
    model = StudyModel.start(bundle.base, basis, prior, nodes=12)
    for reading in readings:
        if reading.value_um is None and reading.low_um is None and reading.high_um is None:
            continue
        model = model.observe(reading)

    planner = StudyModel.start(bundle.base, planning_basis, planning_prior, nodes=10)
    for reading in readings:
        if reading.value_um is None and reading.low_um is None and reading.high_um is None:
            continue
        planner = planner.observe(reading)

    pool = tuple((str(row["sequence"]).upper(), str(row.get("organism") or ""),
                  organism_class_of(str(row.get("organism") or "")))
                 for row in candidates)
    problem = DecisionProblem(candidates=pool, epsilon=float(tolerance_log2),
                              kind=decision, threshold_log2=threshold_log2)

    probes = [
        Observation(observation_id=f"candidate-{index}", peptide_id=f"candidate-{index}",
                    sequence=sequence, endpoint="mic", channel=EXACT, value_um=1.0,
                    low_um=1.0, high_um=1.0, organism=organism, strain="",
                    organism_class=klass, organism_group="", gram="", reported_value="",
                    reported_unit="uM", converted=False, molecular_form_complete=True,
                    source_context="candidate", source_databases=(), study_key="this_study")
        for index, (sequence, organism, klass) in enumerate(pool)]
    predictions = model.predict(probes)
    calls = threshold_decisions(model, problem, undetermined_band=UNDETERMINED_BAND) \
        if decision == THRESHOLD else []

    rows = []
    for index, (prediction, probe) in enumerate(zip(predictions, probes)):
        row = {
            "sequence": probe.sequence,
            "organism": probe.organism,
            "predicted_mic_um": round(2.0 ** prediction.mean, 4),
            "predicted_log2_mic": round(prediction.mean, 4),
            "predictive_sd_log2": round(prediction.sd, 4),
            "central_68_percent_um": [round(2.0 ** (prediction.mean - prediction.sd), 4),
                                      round(2.0 ** (prediction.mean + prediction.sd), 4)],
        }
        if calls:
            call = calls[index]
            row.update({
                "probability_at_or_below_threshold": round(call["probability_active"], 4),
                "called_active": bool(call["called_active"]) and not bool(call["undetermined"]),
                "determined": not bool(call["undetermined"]),
            })
        rows.append(row)

    best, best_mean, margin = recommend(model, problem)
    # The study's overall offset is the intercept direction of u(x): [1, 0, ... 0].
    intercept = np.zeros(basis.dimension)
    intercept[0] = 1.0
    offset_mean, offset_variance = model.grid.contrast(intercept)
    state = {
        "reference_readings_used": model.observed,
        "censored_reference_readings": model.censored_observed,
        "study_offset_log2": round(offset_mean, 4),
        "study_offset_sd_log2": round(math.sqrt(max(offset_variance, 0.0)), 4),
        "study_offset_prior_sd_log2": round(prior.intercept_sd, 4),
        "within_study_sigma_log2": round(prior.sigma, 4),
        "study_basis_dimension": basis.dimension,
        "what_the_offset_means": ("How far this laboratory's readings sit above the base "
                                  "model's, in doublings of concentration. It cancels in a "
                                  "ranking and is the whole of a threshold decision."),
    }

    suggestions = []
    if budget > 0 and pool:
        actions = tuple(
            Candidate(observation_id=f"action-{index}", sequence=sequence, organism=organism,
                      strain="", target_key=organism, organism_class=klass,
                      planning_bound_log2=bundle.planning_bounds.get(
                          organism, bundle.planning_bounds.get(klass, math.inf)))
            for index, (sequence, organism, klass) in enumerate(pool))
        state_view = PolicyState.build(planner, problem, actions)
        scored = []
        for index, action in enumerate(actions):
            z = state_view.standardised_bound(index)
            scored.append({
                "sequence": action.sequence,
                "organism": action.organism,
                # Plain floats: a numpy scalar reaching a JSON response is a 500 in FastAPI
                # and a different type in a test, and neither says which line produced it.
                "retained_after_detection_bound": round(float(information_retention(z)), 4),
                "detection_bound_um": (round(float(2.0 ** action.planning_bound_log2), 4)
                                       if math.isfinite(action.planning_bound_log2) else None),
            })
        taken: set[str] = set()
        working = planner
        for _ in range(min(int(budget), len(actions))):
            remaining = tuple(a for a in actions if a.observation_id not in taken)
            if not remaining:
                break
            action = choose(selection_policy, working, problem, remaining, rng=_rng())
            taken.add(action.observation_id)
            detail = next(row for row in scored if row["sequence"] == action.sequence
                          and row["organism"] == action.organism)
            suggestions.append({
                **detail,
                "bears_on": _bears_on(working, problem, actions, action),
                "selection_policy": selection_policy,
                "why": ("Simple baseline: measure the lowest current predicted mean among remaining candidates. This is not a validated biological ranking."
                        if selection_policy == GREEDY_MEAN else
                        "Random baseline with a fixed reproducible seed; no superiority claim."
                        if selection_policy == RANDOM else
                        "Experimental acquisition heuristic; superiority over random was not established in the corrected ranking replay. " + ("This measurement bears most on the comparisons that could still "
                        "change the decision, divided by what its detection bound would hide. "
                        "A candidate the model is already sure about can still be the right "
                        "thing to measure: the study's parameters are shared, so a reading on "
                        "one peptide moves the predictions for all of them."
                        if decision == RANKING else
                        "This measurement bears most on the candidates that are still too "
                        "close to the threshold to call. The study's parameters are shared, "
                        "so the reading does not have to be on the candidate in question.")),
            })
            # The suggestion list is what to measure NEXT, so the second entry is conditioned
            # on having taken the first -- two measurements' values do not add.
            working = working.observe(
                Observation(observation_id=action.observation_id, peptide_id=action.sequence,
                            sequence=action.sequence, endpoint="mic", channel=EXACT,
                            value_um=float(2.0 ** state_view.action_means[
                                [a.observation_id for a in actions].index(action.observation_id)]),
                            low_um=None, high_um=None, organism=action.organism, strain="",
                            organism_class=action.organism_class, organism_group="", gram="",
                            reported_value="", reported_unit="uM", converted=False,
                            molecular_form_complete=True, source_context="planned",
                            source_databases=(), study_key="this_study"))

    limits = [
        "MIC values are model estimates, not measured concentrations. Inspect the predictive interval and target scope before deciding on an assay.",
        "The proposed target_contrast policy is experimental; the default greedy_mean is a transparent baseline, not a claim of optimal measurement selection.",
        "Every number here is a model's statement about its own posterior, not a measurement.",
        ("A reference reading cannot improve a ranking: the study's offset cancels in the "
         "comparison between two candidates, measured at exactly 0.0000 over 30 held-out "
         "studies. What it improves is an absolute question -- whether a candidate clears a "
         "threshold -- where the offset is the whole of it."),
        (f"Predictions come from the r = {basis.dimension} study basis and the next-measurement "
         f"suggestions from r = {planning_basis.dimension}. The two are different questions: "
         "the historical r=1/r=2/r=3 superiority comparison is withdrawn. A scalar offset "
         "cannot distinguish ranking contrasts; this does not preclude a simple greedy baseline."),
        ("The study model is fitted on this catalogue's organisms. It does not extrapolate to "
         "a target nobody has measured."),
        ("The declared target of the measurements behind this is log2 MIC truncated at the "
         "study's own top tested dose. It is not a latent mean and not a clinical outcome."),
    ]
    if decision == THRESHOLD and rows and all(not row.get("determined", True) for row in rows):
        limits.append("No candidate could be called either way at this threshold. More "
                      "reference readings, or a different threshold, would be needed.")
    response = {
        "schema": "amp_measurement_plan_v1",
        "validation_status": "experimental_planning",
        "planning_assumptions": {
            "measurement_cost": "equal unit cost; heterogeneous costs are not evaluated here",
            "posterior": "approximate update for censored observations",
            "defaults": "threshold and budget are editable scenario settings, not validated optima",
            "policy_comparison": "shuffle and corrected threshold-policy comparisons remain to be evaluated",
        },
        "selection_policy": {
            "name": selection_policy,
            "status": "experimental" if selection_policy == TARGET_CONTRAST else "baseline",
            "evidence_scope": "Corrected ranking replay supports greedy_mean versus random; no direct superiority test against target_contrast and no corrected threshold-policy advantage are claimed.",
        },
        "context_scope": {
            "encoded": ["organism", "organism_class", "training_only_target_statistics"],
            "not_explicitly_encoded": ["strain", "culture_medium", "salt_concentration"],
            "adaptation": "Reference readings update a study-level distribution; they do not identify separate strain, medium or salt effects.",
            "interpretation": "This estimate is not a validated MIC prediction for a specified high-salt or other assay environment.",
        },
        "decision": decision,
        "threshold_um": float(threshold_um) if decision == THRESHOLD else None,
        "tolerance_log2": float(tolerance_log2),
        "study_state": state,
        "candidates": rows,
        "recommendation": {
            "sequence": pool[best][0] if pool else "",
            "organism": pool[best][1] if pool else "",
            "posterior_mean_log2_mic": round(best_mean, 4),
            "margin_over_runner_up_log2": (round(margin, 4) if math.isfinite(margin) else None),
            "note": ("The lowest posterior mean. The margin is this model's own, not a "
                     "confidence interval."),
        } if decision == RANKING else {
            "called_active": [row["sequence"] for row in rows if row.get("called_active")],
            "undetermined": [row["sequence"] for row in rows if not row.get("determined", True)],
            "note": ("A candidate inside the undetermined band is reported, not rounded. "
                     "The probability is that A REPEAT MEASUREMENT reads at or below the "
                     "threshold, not that the peptide's true MIC is below it -- it carries "
                     "the within-study spread a real assay has, so more candidates come "
                     "back undetermined than a statement about the underlying mean would "
                     "give."),
        },
        "next_measurements": suggestions,
        "model": {
            "base": bundle.base.treatment,
            "base_training_rows": bundle.base.train_rows,
            "prediction_study_basis_dimension": basis.dimension,
            "planning_study_basis_dimension": planning_basis.dimension,
            "why_two": ("Prediction and planning basis dimensions are named separately. The scalar offset cancels in ranking contrasts. No superiority of one dimension is claimed from the withdrawn comparison."),
            **{key: value for key, value in bundle.manifest.items() if key != "split"},
        },
        "limits": limits,
    }
    # Every number above, as an object that carries what it is a number OF -- the endpoint,
    # the unit, the subject, the organism, the model and the scope it does not reach past.
    # `claims_for_plan` validates each one, so a response that would state a probability as a
    # concentration, or a MIC against no organism, fails here rather than on the page.
    response["claims"] = [claim.to_dict() for claim in claims_for_plan(response)]
    return response


def _bears_on(model: StudyModel, problem: DecisionProblem, actions, action,
              limit: int = 3) -> list[dict[str, Any]]:
    """Which comparisons this measurement would sharpen most, and by how much.

    The score the policy maximises is a sum over comparisons, so its terms are the
    explanation: this is the top few, named by the candidate they are about. It answers the
    question a researcher asks of any suggestion -- why THAT one -- with the arithmetic that
    produced it rather than with a sentence about information.
    """
    from .censored import expected_variance_reduction

    state = PolicyState.build(model, problem, actions)
    index = [candidate.observation_id for candidate in actions].index(action.observation_id)
    terms = []
    for position, contrast, variance, probability in state.contrasts():
        weight = 4.0 * probability * (1.0 - probability)
        if weight <= 0.0:
            continue
        value = expected_variance_reduction(
            model.gaussian, state.action_designs[index], contrast, model.prior.sigma,
            standardised_bound=state.standardised_bound(index))
        terms.append({
            "candidate": problem.candidates[position][0],
            "still_unsettled": round(float(weight), 4),
            "variance_reduction": round(float(weight * value / (variance + problem.epsilon ** 2)), 6),
        })
    terms.sort(key=lambda row: -row["variance_reduction"])
    return terms[:limit]


def _rng():
    import numpy as np

    # Deterministic: the published endpoint returns the same plan for the same request.
    return np.random.default_rng(0)
