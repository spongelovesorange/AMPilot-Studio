from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from amp.domain.certainty import CertaintyLevel, FeatureCard, UseInDecision
from .sequence_assumptions import RULE_COMPUTED_ASSUMPTION, RULE_COMPUTED_LIMITATION


class RuleComputedValue(BaseModel):
    value: Any
    method: str
    assumption: str = RULE_COMPUTED_ASSUMPTION
    limitation: str = RULE_COMPUTED_LIMITATION
    certainty_level: CertaintyLevel = CertaintyLevel.RULE_COMPUTED

    model_config = ConfigDict(use_enum_values=True, extra="forbid")


def build_sequence_feature_cards(
    deterministic_profile: dict[str, Any],
    rule_computed_profile: dict[str, Any],
) -> list[dict[str, Any]]:
    cards: list[dict[str, Any]] = []
    for key, value in deterministic_profile.items():
        if key in {"certainty_level"}:
            continue
        card = FeatureCard(
            name=key,
            value=value,
            certainty_level=CertaintyLevel.INPUT_DETERMINISTIC,
            method="Directly computed from the provided input sequence.",
            limitation="Input-deterministic only; not biological validation.",
            use_in_decision=UseInDecision.DISPLAY_FACT,
        )
        cards.append(card.model_dump())
    for key, wrapped in rule_computed_profile.items():
        if key in {"certainty_level", "not_claimed"}:
            continue
        value = wrapped
        method = ""
        assumption = RULE_COMPUTED_ASSUMPTION
        limitation = RULE_COMPUTED_LIMITATION
        if isinstance(wrapped, dict):
            value = wrapped.get("value")
            method = str(wrapped.get("method") or "")
            assumption = str(wrapped.get("assumption") or assumption)
            limitation = str(wrapped.get("limitation") or limitation)
        card = FeatureCard(
            name=key,
            value=value,
            certainty_level=CertaintyLevel.RULE_COMPUTED,
            method=method,
            assumption=assumption,
            limitation=limitation,
            use_in_decision=UseInDecision.REVIEW_CONTEXT,
        )
        cards.append(card.model_dump())
    return cards
