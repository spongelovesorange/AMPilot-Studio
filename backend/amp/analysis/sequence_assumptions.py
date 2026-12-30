from __future__ import annotations


DEFAULT_PH = 7.4

RULE_COMPUTED_ASSUMPTION = (
    "Computed from the provided amino-acid string under stated formula assumptions; "
    "not a biological validation or measured assay result."
)

RULE_COMPUTED_LIMITATION = (
    "Sequence-derived rule computation only. It does not establish MIC, toxicity, "
    "target-specific activity, formulation performance, or clinical utility."
)

NOT_CLAIMED = [
    "MIC",
    "validated antimicrobial activity",
    "validated toxicity",
    "target-specific activity",
    "formulation performance",
    "clinical utility",
]
