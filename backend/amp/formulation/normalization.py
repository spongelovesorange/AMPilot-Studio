"""Term normalization helpers for formulation evidence."""
from __future__ import annotations

import re
from typing import Iterable, List

from .schemas import ApplicationContext, DesiredRelease, EnvironmentContext, FormulationType


def _contains(text: str, *patterns: str) -> bool:
    return any(re.search(pattern, text, flags=re.I) for pattern in patterns)


def normalize_formulation_type(text: str | None) -> FormulationType:
    t = text or ""
    # Checked first, ahead of hydrogel/coating/film: literature framed around a
    # catheter or a food/agriculture use case is valuable to bucket by that
    # use case even when it also mentions a generic material term (e.g. "catheter
    # hydrogel coating", "food packaging film") -- mirrors the same ordering in
    # normalize_application_context() below.
    if _contains(t, r"catheter"):
        return FormulationType.CATHETER_COATING
    if _contains(t, r"food packaging", r"\bfood\b", r"agricultur", r"\bcrop\b", r"post[- ]?harvest"):
        return FormulationType.FOOD_AGRICULTURE
    if _contains(t, r"hydrogel", r"gel\b"):
        return FormulationType.HYDROGEL
    if _contains(t, r"nanoparticle", r"nano[- ]?particle", r"NP\b"):
        return FormulationType.NANOPARTICLE
    if _contains(t, r"liposome", r"liposomal"):
        return FormulationType.LIPOSOME
    if _contains(t, r"polymer film", r"film"):
        return FormulationType.POLYMER_FILM
    if _contains(t, r"coating", r"coated", r"surface"):
        return FormulationType.COATING
    if _contains(t, r"wound dressing", r"dressing"):
        return FormulationType.WOUND_DRESSING
    if _contains(t, r"cream"):
        return FormulationType.CREAM
    if _contains(t, r"ointment"):
        return FormulationType.OINTMENT
    if _contains(t, r"emulsion"):
        return FormulationType.EMULSION
    if _contains(t, r"scaffold"):
        return FormulationType.SCAFFOLD
    if _contains(t, r"solution", r"buffer"):
        return FormulationType.SOLUTION
    return FormulationType.UNKNOWN


def normalize_application_context(text: str | None) -> ApplicationContext:
    t = text or ""
    if _contains(t, r"catheter"):
        return ApplicationContext.CATHETER_COATING
    if _contains(t, r"wound", r"dressing"):
        return ApplicationContext.WOUND
    if _contains(t, r"topical", r"skin", r"dermal"):
        return ApplicationContext.TOPICAL
    if _contains(t, r"hydrogel"):
        return ApplicationContext.HYDROGEL
    if _contains(t, r"liposome"):
        return ApplicationContext.LIPOSOME
    if _contains(t, r"nanoparticle"):
        return ApplicationContext.NANOPARTICLE
    if _contains(t, r"surface", r"coating", r"coated"):
        return ApplicationContext.SURFACE_COATING
    if _contains(t, r"material", r"polymer", r"film"):
        return ApplicationContext.MATERIAL
    if _contains(t, r"food", r"agriculture", r"crop"):
        return ApplicationContext.FOOD_AGRICULTURE
    if _contains(t, r"systemic", r"intravenous", r"parenteral"):
        return ApplicationContext.SYSTEMIC_EXPLORATION
    return ApplicationContext.UNKNOWN


def normalize_release(text: str | None) -> DesiredRelease:
    t = text or ""
    if _contains(t, r"sustain", r"slow release", r"controlled release", r"release profile"):
        return DesiredRelease.SUSTAINED
    if _contains(t, r"retained", r"surface[- ]?retained", r"immobilized", r"immobilised"):
        return DesiredRelease.SURFACE_RETAINED
    if _contains(t, r"immediate", r"rapid release"):
        return DesiredRelease.IMMEDIATE
    return DesiredRelease.UNKNOWN


def normalize_environment_context(text: str | None) -> List[EnvironmentContext]:
    t = text or ""
    contexts: List[EnvironmentContext] = []
    if _contains(t, r"salt", r"salinity", r"ionic strength"):
        contexts.append(EnvironmentContext.SALT)
    if _contains(t, r"serum", r"plasma", r"protein binding"):
        contexts.append(EnvironmentContext.SERUM)
    if _contains(t, r"protease", r"enzyme degradation", r"trypsin"):
        contexts.append(EnvironmentContext.PROTEASE)
    if _contains(t, r"\bpH\b", r"acidic", r"alkaline"):
        contexts.append(EnvironmentContext.PH)
    if _contains(t, r"biofilm"):
        contexts.append(EnvironmentContext.BIOFILM)
    if _contains(t, r"wound fluid", r"exudate"):
        contexts.append(EnvironmentContext.WOUND_FLUID)
    if _contains(t, r"surface", r"material", r"coating", r"polymer"):
        contexts.append(EnvironmentContext.MATERIAL_SURFACE)
    return contexts or [EnvironmentContext.UNKNOWN]


def unique_strings(values: Iterable[str | None]) -> List[str]:
    seen = set()
    out: List[str] = []
    for value in values:
        clean = (value or "").strip()
        if clean and clean.lower() not in seen:
            seen.add(clean.lower())
            out.append(clean)
    return out
