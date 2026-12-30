"""Describe saved prediction evidence without changing historical model values."""
from __future__ import annotations

import math


def has_finite_value(value):
    if isinstance(value, bool):
        return False
    if isinstance(value, (int, float)):
        return math.isfinite(value)
    if isinstance(value, dict):
        return any(has_finite_value(v) for v in value.values())
    return False


def prediction_evidence(prediction, readiness):
    model = next((m for m in readiness.get("models", [])
                  if m.get("model_name") == prediction.get("model_name")), {})
    available = has_finite_value(prediction.get("value"))
    qualified = available and model.get("gate_passed") is True and not prediction.get("out_of_domain", True)
    blockers = list(model.get("blockers", []))
    if not model:
        blockers.append("validation_record_missing")
    if not available:
        blockers.append("prediction_unavailable")
    if prediction.get("out_of_domain", True):
        blockers.append("outside_or_unknown_model_domain")
    return {**prediction, "status": "computed" if available else "unavailable",
            "validation_status": "qualified_computational_prediction" if qualified else "exploratory_only" if available else "unavailable",
            "validation_blockers": sorted(set(blockers)),
            "supports_efficacy_or_safety_ranking": False,
            "interpretation": "A computed baseline is not measured performance. Do not infer strain-specific potency, safety, or coating performance from these values.",
            "not_measured": True}


def evidence_summary(candidates, readiness):
    predictions = [prediction_evidence(p, readiness) for c in candidates for p in c.get("predictions", [])]
    computed = sum(p["status"] == "computed" for p in predictions)
    qualified = sum(p["validation_status"] == "qualified_computational_prediction" for p in predictions)
    return {"computed_prediction_count": computed,
            "qualified_prediction_count": qualified,
            "unavailable_prediction_count": len(predictions) - computed,
            "selection_basis": "exploratory_test_panel" if not qualified else "computational_review_with_domain_limits",
            "endpoint_coverage": readiness.get("task_coverage", {}),
            "registry_diagnostics": readiness.get("registry_diagnostics", {}),
            "interpretation": "Model execution, validation quality and experimental confirmation are separate. Do not convert a descriptor-based comparison into a biological efficacy or safety ranking."}
