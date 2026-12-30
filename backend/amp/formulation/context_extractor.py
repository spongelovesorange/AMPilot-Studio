"""Deterministic formulation/use-context extraction for scenario intake."""
from __future__ import annotations

import hashlib
from typing import Optional

from .normalization import normalize_application_context, normalize_environment_context, normalize_release
from .schemas import ApplicationContext, FormulationContext


def _stable_id(prefix: str, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]
    return f"{prefix}-{digest}"


def extract_formulation_context(user_text: str, project_id: Optional[str] = None) -> FormulationContext:
    """Extract a high-level FormulationContext without hallucinating specifics.

    If no formulation/use-context signal is present, application_context remains
    unknown and unknowns explicitly record that downstream review is needed.
    """
    text = user_text or ""
    app_context = normalize_application_context(text)
    release = normalize_release(text)
    env = normalize_environment_context(text)
    unknowns = []
    constraints = []
    safety_notes = [
        "Formulation context is for high-level review only; no executable lab or clinical recommendation is implied."
    ]

    if app_context == ApplicationContext.UNKNOWN:
        unknowns.append("Intended formulation/use context was not specified by the user.")
    if release == "unknown" or getattr(release, "value", release) == "unknown":
        unknowns.append("Desired release behavior is not specified.")
    if len(env) == 1 and (env[0] == "unknown" or getattr(env[0], "value", env[0]) == "unknown"):
        unknowns.append("Relevant salt/serum/protease/pH/biofilm/material environment is not specified.")

    lower = text.lower()
    if "short" in lower or "短" in lower:
        constraints.append("short peptide design preference")
    if "cationic" in lower or "阳离子" in lower:
        constraints.append("cationic AMP design preference")
    if "safe surrogate" in lower or "安全替代" in lower:
        constraints.append("safe surrogate organism screening context")
        safety_notes.append("Keep organism and assay handling details non-operational.")

    route_or_use_context = app_context.value if hasattr(app_context, "value") else str(app_context)
    if route_or_use_context == "unknown":
        route_or_use_context = "unknown"

    return FormulationContext(
        context_id=_stable_id("formctx", text + (project_id or "")),
        project_id=project_id,
        application_context=app_context,
        route_or_use_context=route_or_use_context,
        desired_release=release,
        environment_context=env,
        formulation_constraints=constraints,
        unknowns=unknowns,
        safety_notes=safety_notes,
    )
