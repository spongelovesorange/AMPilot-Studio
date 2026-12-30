"""Every number the planner emits, as an object that carries what it is a number OF.

A value matching a value is not a check. 12.4 is the right number and the wrong claim if the
endpoint is haemolysis rather than MIC, if the unit is ug/ml rather than micromolar, if the
subject is a different peptide, if the organism is a different one, or if the premise the
guarantee rests on does not hold. Each of those produces a sentence whose digits are all
correct, and each has happened in this repository: §27 of docs/measurement_provenance.md is a
published integer threshold compared against a pH-dependent fraction, and §32 is both halves
of a unit seam.

So the rendering does not take a number and a template. It takes a `Claim` -- value, unit,
quantity, endpoint, subject, target, basis, conditions, model version, the region the model
was fitted on, and the scope the claim does not reach past -- and writes the sentence FROM
it. A claim that cannot be rendered consistently cannot be rendered at all: `validate` raises,
and `tests/science/test_a_number_is_not_a_claim.py` holds it to the cases that matter.

`claims_for_plan` turns a measurement plan into these objects, so the endpoint's own numbers
go through the same gate as anything else that would be written down.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

# quantity -> the units it may be stated in. A unit outside its quantity's list is not a
# formatting slip; it is a different measurement.
UNITS: dict[str, tuple[str, ...]] = {
    "mic": ("uM",),
    "mic_interval": ("uM",),
    "haemolysis_percent": ("percent",),
    "probability": ("probability",),
    "study_offset": ("log2_uM",),
    "information_retained": ("fraction",),
    "margin": ("log2_uM",),
}
ENDPOINTS = ("mic", "haemolysis_percent", "study_effect", "decision")
BASES = ("measurement", "model_posterior", "declared")

# Which endpoint a quantity can belong to. A probability belongs to a decision, not to MIC:
# "P(this peptide is at or below 8 uM)" is a statement about a call, and filing it under the
# MIC endpoint is how a probability ends up read as a concentration.
QUANTITY_ENDPOINT: dict[str, tuple[str, ...]] = {
    "mic": ("mic",),
    "mic_interval": ("mic",),
    "haemolysis_percent": ("haemolysis_percent",),
    "probability": ("decision",),
    "study_offset": ("study_effect",),
    "information_retained": ("decision",),
    "margin": ("decision",),
}


class InvalidClaim(ValueError):
    """A claim whose parts do not describe one measurement."""


@dataclass(frozen=True)
class Claim:
    quantity: str
    value: float
    unit: str
    endpoint: str
    subject: str
    basis: str
    target: str = ""
    upper: float | None = None
    conditions: dict[str, Any] = field(default_factory=dict)
    model_version: str = ""
    fitted_on: str = ""
    scope: str = ""

    def validate(self) -> "Claim":
        if self.quantity not in UNITS:
            raise InvalidClaim(f"unknown quantity {self.quantity!r}")
        if self.unit not in UNITS[self.quantity]:
            raise InvalidClaim(
                f"{self.quantity} is stated in {UNITS[self.quantity]}, not {self.unit!r}")
        if self.endpoint not in ENDPOINTS:
            raise InvalidClaim(f"unknown endpoint {self.endpoint!r}")
        if self.endpoint not in QUANTITY_ENDPOINT[self.quantity]:
            raise InvalidClaim(
                f"a {self.quantity} is not a statement about the {self.endpoint} endpoint")
        if self.basis not in BASES:
            raise InvalidClaim(f"unknown basis {self.basis!r}")
        if not str(self.subject).strip():
            raise InvalidClaim("a claim with no subject is about nothing")
        if not math.isfinite(float(self.value)):
            raise InvalidClaim("a claim's value has to be a number")
        if self.unit in ("probability", "fraction") and not 0.0 <= self.value <= 1.0:
            raise InvalidClaim(f"{self.value} is outside [0, 1] for a {self.unit}")
        if self.unit == "uM" and self.value <= 0:
            raise InvalidClaim("a concentration is positive")
        if self.unit == "percent" and not 0.0 <= self.value <= 100.0:
            raise InvalidClaim(f"{self.value} is outside [0, 100] for a percentage")
        if self.quantity == "mic_interval":
            if self.upper is None or self.upper <= self.value:
                raise InvalidClaim("an interval's upper end has to be above its lower end")
        elif self.upper is not None:
            raise InvalidClaim(f"a {self.quantity} is one number, not two")
        if self.basis == "model_posterior" and not (self.model_version and self.fitted_on):
            raise InvalidClaim(
                "a model's statement has to name the model and the data it was fitted on")
        if self.basis == "measurement" and self.model_version:
            raise InvalidClaim("a measurement does not come from a model version")
        if self.quantity == "probability" and "threshold_um" not in self.conditions:
            raise InvalidClaim("a probability of what? a threshold claim states its threshold")
        if self.endpoint == "mic" and not str(self.target).strip():
            raise InvalidClaim("a MIC is against an organism; this one names none")
        return self

    def render(self, *, zh: bool = False) -> str:
        """The sentence, written from the object. There is no path that formats a bare value."""
        self.validate()
        subject = self.subject
        target = self.target
        if self.quantity == "mic":
            return (f"{subject} 对 {target} 的预测 MIC 为 {self.value:g} µM" if zh else
                    f"predicted MIC of {subject} against {target} is {self.value:g} µM")
        if self.quantity == "mic_interval":
            return (f"{subject} 对 {target} 的预测 MIC 的 68% 区间为 "
                    f"{self.value:g}–{self.upper:g} µM" if zh else
                    f"the 68% interval for the predicted MIC of {subject} against {target} is "
                    f"{self.value:g}–{self.upper:g} µM")
        if self.quantity == "probability":
            # "has a MIC at or below" is a statement about the peptide's true MIC -- the
            # latent mean -- and that is not what the number is. threshold_decisions reports
            # the probability that the NEXT READING comes back at or below the threshold,
            # which includes the within-study spread an assay actually has (1.918 log2 on
            # this table) and is therefore the more cautious of the two. A sentence that
            # promised the first while carrying the second is the single substitution this
            # whole module exists to prevent, so it says "a repeat measurement".
            threshold = self.conditions["threshold_um"]
            return (f"{subject} 对 {target} 的下一次测量读到不高于 {threshold:g} µM 的概率为 "
                    f"{self.value:.0%}" if zh else
                    f"the probability that a repeat measurement of {subject} against "
                    f"{target} reads at or below {threshold:g} µM is {self.value:.0%}")
        if self.quantity == "study_offset":
            # A signed number reads badly in Chinese after 偏高 -- "higher by -0.57" -- so the
            # direction is a word and the magnitude is unsigned. Same quantity, two renderings,
            # which is the reason the sentence is written from the object rather than formatted.
            if zh:
                direction = "偏高" if self.value >= 0 else "偏低"
                return f"这批测量相对基础模型整体{direction} {abs(self.value):.2f} 个倍比稀释"
            above = "above" if self.value >= 0 else "below"
            return (f"this study's readings sit {abs(self.value):.2f} doublings {above} the "
                    "base model's")
        if self.quantity == "information_retained":
            return (f"在检出上限之后，测量 {subject} 仍保留 {self.value:.0%} 的信息" if zh else
                    f"after its detection bound, measuring {subject} retains {self.value:.0%} "
                    "of the information")
        return (f"{subject} 领先第二名 {self.value:.2f} 个倍比稀释" if zh else
                f"{subject} leads the runner-up by {self.value:.2f} doublings")

    def to_dict(self) -> dict[str, Any]:
        self.validate()
        payload = {
            "quantity": self.quantity, "value": self.value, "unit": self.unit,
            "endpoint": self.endpoint, "subject": self.subject, "target": self.target,
            "basis": self.basis, "conditions": dict(self.conditions),
            "model_version": self.model_version, "fitted_on": self.fitted_on,
            "scope": self.scope, "statement": self.render(),
            "statement_zh": self.render(zh=True),
        }
        if self.upper is not None:
            payload["upper"] = self.upper
        return payload


MODEL_SCOPE = ("A model's posterior under this study's own readings. Not a measurement, not "
               "a latent mean, and not a clinical outcome.")
OFFSET_SCOPE = ("How far this laboratory's readings sit from the base model's. It cancels in "
                "a ranking comparison and is the whole of an absolute threshold call.")


def claims_for_plan(plan: dict[str, Any]) -> list[Claim]:
    """Every number in a measurement plan, as a claim that carries what it is a number of."""
    model = plan.get("model", {})
    version = str(model.get("base", "")) + "/r" + str(
        model.get("prediction_study_basis_dimension", ""))
    fitted = str(model.get("base_training_readings", "")) + " development-region readings"
    out: list[Claim] = []
    offset = plan.get("study_state", {}).get("study_offset_log2")
    if offset is not None:
        out.append(Claim(quantity="study_offset", value=float(offset), unit="log2_uM",
                         endpoint="study_effect", subject="this study",
                         basis="model_posterior", model_version=version, fitted_on=fitted,
                         conditions={"readings": plan["study_state"]
                                     .get("reference_readings_used", 0)},
                         scope=OFFSET_SCOPE).validate())
    threshold = plan.get("threshold_um")
    for row in plan.get("candidates", []):
        target = row.get("organism", "")
        out.append(Claim(quantity="mic", value=float(row["predicted_mic_um"]), unit="uM",
                         endpoint="mic", subject=row["sequence"], target=target,
                         basis="model_posterior", model_version=version, fitted_on=fitted,
                         scope=MODEL_SCOPE).validate())
        interval = row.get("central_68_percent_um")
        if interval and interval[1] > interval[0]:
            out.append(Claim(quantity="mic_interval", value=float(interval[0]),
                             upper=float(interval[1]), unit="uM", endpoint="mic",
                             subject=row["sequence"], target=target, basis="model_posterior",
                             model_version=version, fitted_on=fitted,
                             scope=MODEL_SCOPE).validate())
        if threshold and row.get("probability_at_or_below_threshold") is not None:
            out.append(Claim(quantity="probability",
                             value=float(row["probability_at_or_below_threshold"]),
                             unit="probability", endpoint="decision", subject=row["sequence"],
                             target=target, basis="model_posterior", model_version=version,
                             fitted_on=fitted,
                             conditions={"threshold_um": float(threshold),
                                         "determined": bool(row.get("determined", False))},
                             scope=MODEL_SCOPE).validate())
    for suggestion in plan.get("next_measurements", []):
        out.append(Claim(quantity="information_retained",
                         value=float(suggestion["retained_after_detection_bound"]),
                         unit="fraction", endpoint="decision",
                         subject=suggestion["sequence"], target=suggestion.get("organism", ""),
                         basis="model_posterior", model_version=version, fitted_on=fitted,
                         conditions={"detection_bound_um": suggestion.get("detection_bound_um")},
                         scope=("What the assay's detection bound would leave of this "
                                "measurement, under the planning posterior.")).validate())
    return out


def rendered(claims: Sequence[Claim], *, zh: bool = False) -> list[str]:
    return [claim.render(zh=zh) for claim in claims]
