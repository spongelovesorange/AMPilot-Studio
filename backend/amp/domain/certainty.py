from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class CertaintyLevel(str, Enum):
    INPUT_DETERMINISTIC = "input_deterministic"
    RULE_COMPUTED = "rule_computed"
    SOURCE_REPORTED = "source_reported"
    EVIDENCE_SUPPORTED = "evidence_supported"
    HEURISTIC = "heuristic"
    UNKNOWN = "unknown"


class EvidenceLevel(str, Enum):
    E0_TEAM_WETLAB = "E0"
    E1_DIRECT_MEASURED = "E1"
    E2_CURATED_DATABASE = "E2"
    E3_CONTEXTUAL_LITERATURE = "E3"
    E4_COMPUTATIONAL_OR_HEURISTIC = "E4"
    E5_METADATA_OR_UNVERIFIED = "E5"
    UNKNOWN = "unknown"


class SourceType(str, Enum):
    DATABASE = "database"
    LITERATURE = "literature"
    OFFICIAL_REFERENCE = "official_reference"
    USER_IMPORT = "user_import"
    TEAM_WETLAB = "team_wetlab"
    COMPUTATIONAL = "computational"
    HEURISTIC = "heuristic"
    UNKNOWN = "unknown"


class ClaimSafetyLevel(str, Enum):
    SAFE_REVIEW = "safe_review"
    NEEDS_SOURCE = "needs_source"
    NEEDS_LIMITATION = "needs_limitation"
    BLOCKED_RECOMMENDATION = "blocked_recommendation"
    BLOCKED_OPERATIONAL = "blocked_operational"


class UseInDecision(str, Enum):
    DISPLAY_FACT = "display_fact"
    REVIEW_CONTEXT = "review_context"
    UNCERTAINTY_FLAG = "uncertainty_flag"
    HUMAN_REVIEW_ONLY = "human_review_only"
    DO_NOT_USE_AS_DECISION = "do_not_use_as_decision"


class FeatureCard(BaseModel):
    name: str = Field(..., min_length=1)
    value: object
    certainty_level: CertaintyLevel
    method: str = ""
    assumption: str = ""
    limitation: str = ""
    source_refs: list[str] = Field(default_factory=list)
    use_in_decision: UseInDecision = UseInDecision.REVIEW_CONTEXT

    model_config = ConfigDict(use_enum_values=True, extra="forbid")
