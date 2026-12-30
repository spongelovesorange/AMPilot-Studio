"""Pydantic schemas for formulation-aware AMP decision support.

These models intentionally store high-level formulation evidence and review
categories only. They must not be used to emit executable wetlab SOPs,
pathogen-handling parameters, clinical advice, or validated efficacy claims.
"""
from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class _SafeBaseModel(BaseModel):
    """The settings every schema in this module shares.

    It was a compatibility layer for pydantic v1 and v2, written when which one would be
    installed was an open question. The project pins v2, so the v1 half was a branch that
    could not run, and the v1 API it was written against -- class Config, @validator,
    @root_validator, .dict() -- survives in v2 only as a shim that is removed in v3.
    """

    model_config = ConfigDict(use_enum_values=True, validate_assignment=True, extra="forbid")

    def as_dict(self) -> Dict[str, Any]:
        return self.model_dump()


class ApplicationContext(str, Enum):
    TOPICAL = "topical"
    WOUND = "wound"
    SURFACE_COATING = "surface_coating"
    MATERIAL = "material"
    FOOD_AGRICULTURE = "food_agriculture"
    CATHETER_COATING = "catheter_coating"
    HYDROGEL = "hydrogel"
    NANOPARTICLE = "nanoparticle"
    LIPOSOME = "liposome"
    SYSTEMIC_EXPLORATION = "systemic_exploration"
    UNKNOWN = "unknown"


class DesiredRelease(str, Enum):
    IMMEDIATE = "immediate"
    SUSTAINED = "sustained"
    SURFACE_RETAINED = "surface_retained"
    UNKNOWN = "unknown"


class EnvironmentContext(str, Enum):
    SALT = "salt"
    SERUM = "serum"
    PROTEASE = "protease"
    PH = "pH"
    BIOFILM = "biofilm"
    WOUND_FLUID = "wound_fluid"
    MATERIAL_SURFACE = "material_surface"
    UNKNOWN = "unknown"


class FormulationType(str, Enum):
    SOLUTION = "solution"
    HYDROGEL = "hydrogel"
    NANOPARTICLE = "nanoparticle"
    LIPOSOME = "liposome"
    POLYMER_FILM = "polymer_film"
    COATING = "coating"
    WOUND_DRESSING = "wound_dressing"
    EMULSION = "emulsion"
    CREAM = "cream"
    OINTMENT = "ointment"
    SCAFFOLD = "scaffold"
    # The formulation coverage matrix (core/amp/formulation/query_matrix.py's
    # FORMULATION_TYPES) has always listed catheter_coating and
    # food_agriculture as their own rows, but this enum never had matching
    # members -- no card could ever be tagged into either row, so both stayed
    # permanently at zero regardless of how much literature was indexed.
    # material_surface is deliberately NOT added here: unlike these two, it
    # has no keyword signal that reliably distinguishes it from the existing,
    # already-populated COATING/"surface_coating" bucket without a real risk
    # of misclassifying coating papers; it is left as an honest, documented
    # gap rather than a low-confidence guess.
    CATHETER_COATING = "catheter_coating"
    FOOD_AGRICULTURE = "food_agriculture"
    OTHER = "other"
    UNKNOWN = "unknown"


class SourceType(str, Enum):
    LITERATURE = "literature"
    DATABASE = "database"
    OFFICIAL_REFERENCE = "official_reference"
    PREDICTOR = "predictor"
    USER_NOTE = "user_note"
    WETLAB = "wetlab"


class EvidenceLevel(str, Enum):
    REVIEW = "review"
    PRIMARY_REPORT = "primary_report"
    DATABASE_RECORD = "database_record"
    OFFICIAL_REFERENCE = "official_reference"
    HEURISTIC = "heuristic"
    USER_PROVIDED = "user_provided"
    WETLAB_OBSERVATION = "wetlab_observation"
    UNKNOWN = "unknown"


class ExcipientRole(str, Enum):
    SOLUBILIZER = "solubilizer"
    STABILIZER = "stabilizer"
    PRESERVATIVE = "preservative"
    POLYMER_MATRIX = "polymer_matrix"
    LIPID_CARRIER = "lipid_carrier"
    SURFACTANT = "surfactant"
    BUFFER = "buffer"
    RELEASE_MODIFIER = "release_modifier"
    OTHER = "other"


class RecommendationLevel(str, Enum):
    COMPATIBLE_FOR_REVIEW = "compatible_for_review"
    NEEDS_FORMULATION_REVIEW = "needs_formulation_review"
    HIGH_UNCERTAINTY = "high_uncertainty"
    NOT_RECOMMENDED_WITHOUT_REVIEW = "not_recommended_without_review"


class FormulationContext(_SafeBaseModel):
    context_id: str = Field(..., min_length=1)
    project_id: Optional[str] = None
    application_context: ApplicationContext = ApplicationContext.UNKNOWN
    route_or_use_context: str = "unknown"
    desired_release: DesiredRelease = DesiredRelease.UNKNOWN
    environment_context: List[EnvironmentContext] = Field(default_factory=lambda: [EnvironmentContext.UNKNOWN])
    formulation_constraints: List[str] = Field(default_factory=list)
    unknowns: List[str] = Field(default_factory=list)
    safety_notes: List[str] = Field(default_factory=list)

    @field_validator("environment_context", mode="before")
    @classmethod
    def _normalize_env_context(cls, value: Any) -> List[Any]:
        if value is None or value == "":
            return [EnvironmentContext.UNKNOWN]
        if isinstance(value, str):
            return [value]
        return value


class FormulationRecord(_SafeBaseModel):
    formulation_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    formulation_type: FormulationType = FormulationType.UNKNOWN
    carrier_or_matrix: Optional[str] = None
    excipient_classes: List[str] = Field(default_factory=list)
    associated_amp_ids: List[str] = Field(default_factory=list)
    associated_candidate_ids: List[str] = Field(default_factory=list)
    application_contexts: List[ApplicationContext] = Field(default_factory=list)
    reported_purpose: str = ""
    source_refs: List[str] = Field(default_factory=list)
    evidence_level: EvidenceLevel = EvidenceLevel.UNKNOWN
    limitations: List[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ExcipientRecord(_SafeBaseModel):
    excipient_id: str = Field(..., min_length=1)
    name: str = Field(..., min_length=1)
    excipient_class: str = Field(..., alias="class")
    role: ExcipientRole = ExcipientRole.OTHER
    compatibility_notes: List[str] = Field(default_factory=list)
    safety_notes: List[str] = Field(default_factory=list)
    source_refs: List[str] = Field(default_factory=list)
    license: Optional[str] = None
    provenance: Optional[str] = None

    model_config = ConfigDict(use_enum_values=True, validate_assignment=True,
                              extra="forbid", populate_by_name=True)


class FormulationEvidenceCard(_SafeBaseModel):
    evidence_id: str = Field(..., min_length=1)
    claim: str = Field(..., min_length=3)
    source_type: SourceType
    source_name: str = "unknown_source"
    source_url: str = ""
    license: str = "metadata_only"
    retrieved_at: str = ""
    provenance: str = "formulation evidence metadata import"
    formulation_type: FormulationType = FormulationType.UNKNOWN
    amp_or_candidate_refs: List[str] = Field(default_factory=list)
    carrier_or_matrix_terms: List[str] = Field(default_factory=list)
    application_contexts: List[str] = Field(default_factory=list)
    environment_contexts: List[str] = Field(default_factory=list)
    concern_tags: List[str] = Field(default_factory=list)
    effect_tags: List[str] = Field(default_factory=list)
    evidence_snippet: str = ""
    paper_title: str = ""
    journal: str = ""
    publication_year: str = ""
    doi: str = ""
    pmid: str = ""
    pmcid: str = ""
    source_query: str = ""
    abstract_available: bool = False
    evidence_level: EvidenceLevel
    assay_context: str = "reported literature context; not an executable recommendation"
    formulation_context: Optional[FormulationContext] = None
    limitation: str = Field(..., min_length=3)
    use_in_decision: str = Field(..., min_length=3)
    not_protocol_recommendation: bool = True
    citation: Optional[str] = None
    url_or_ref: Optional[str] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    # Two, where the v1 root validator was one. Filling a missing value is a field's own
    # business and belongs in a field validator; the guardrails are checks over the whole
    # record and run after every field has validated, so a record with three things wrong
    # still reports three. Assigning to self in an after-validator would recurse here,
    # because validate_assignment is on.
    @field_validator("retrieved_at", mode="before")
    @classmethod
    def _stamp_when_it_was_retrieved(cls, value: Any) -> Any:
        if value:
            return value
        return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")

    @model_validator(mode="after")
    def _source_and_claim_guardrails(self) -> "FormulationEvidenceCard":
        source_types_needing_reference = {
            SourceType.LITERATURE.value,
            SourceType.DATABASE.value,
            SourceType.OFFICIAL_REFERENCE.value,
            SourceType.LITERATURE,
            SourceType.DATABASE,
            SourceType.OFFICIAL_REFERENCE,
        }
        if self.source_type in source_types_needing_reference and not (self.citation or self.url_or_ref):
            raise ValueError("literature/database/official formulation evidence requires citation or url_or_ref")
        prohibited_certainty = ["guaranteed", "proven safe", "validated active", "always improves", "一定", "保证"]
        claim = (self.claim or "").lower()
        if any(term in claim for term in prohibited_certainty):
            raise ValueError("formulation evidence claims must avoid validated/guaranteed efficacy or safety language")
        return self


class CompatibilityAssessment(_SafeBaseModel):
    candidate_id: str = Field(..., min_length=1)
    formulation_context_id: str = Field(..., min_length=1)
    solubility_fit: str = "unknown"
    aggregation_risk_in_context: str = "unknown"
    salt_serum_protease_risk: str = "unknown"
    surface_adsorption_risk: str = "unknown"
    release_fit: str = "unknown"
    toxicity_context_risk: str = "unknown"
    evidence_refs: List[str] = Field(default_factory=list)
    uncertainty: str = "high"
    recommendation_level: RecommendationLevel = RecommendationLevel.HIGH_UNCERTAINTY
    rationale_summary: str = "Formulation fit is evidence-based/heuristic only; wetlab formulation review required."


class FormulationDecisionMemo(_SafeBaseModel):
    goal: str = "Formulation-aware AMP review"
    formulation_options_considered: List[str] = Field(default_factory=list)
    evidence_considered: List[str] = Field(default_factory=list)
    compatibility_summary: List[CompatibilityAssessment] = Field(default_factory=list)
    uncertainty_ledger: List[str] = Field(default_factory=list)
    wetlab_review_questions: List[str] = Field(default_factory=list)
    non_operational_boundaries: List[str] = Field(
        default_factory=lambda: [
            "High-level formulation review only.",
            "No executable formulation instructions, processing details, organism-handling details, or clinical recommendations.",
            "Reported literature contexts are evidence summaries, not protocol recommendations.",
        ]
    )
