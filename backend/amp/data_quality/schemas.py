from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


class _SafeModel(BaseModel):
    model_config = ConfigDict(use_enum_values=True, validate_assignment=True, extra="forbid")

    def as_dict(self) -> dict[str, Any]:
        if hasattr(self, "model_dump"):
            return self.model_dump(by_alias=True)
        return self.dict(by_alias=True)


class DataReadinessLevel(str, Enum):
    RAW = "raw"
    NORMALIZED = "normalized"
    EVIDENCE_LINKED = "evidence_linked"
    QA_READY = "qa_ready"
    PRODUCT_READY = "product_ready"


class DataQualitySeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    BLOCKER = "blocker"


class DataQualityIssue(_SafeModel):
    issue_id: str
    severity: DataQualitySeverity
    dataset: str
    record_id: Optional[str] = None
    source_name: Optional[str] = None
    message: str
    suggested_fix: Optional[str] = None
    created_at: str = Field(default_factory=utc_now)


class SourceSnapshotAudit(_SafeModel):
    snapshot_id: str
    source_name: str
    source_type: str = "database"
    source_url: str = ""
    adapter_name: str = ""
    adapter_version: str = "v1"
    retrieved_at: str = ""
    query: str = ""
    license_or_terms: str = ""
    redistribution_status: str = "terms_apply"
    rate_limit_policy: str = ""
    raw_record_count: int = 0
    unique_record_count: int = 0
    raw_sha256: str = ""
    local_path: str = ""
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class DatasetCompletenessMetrics(_SafeModel):
    has_source_url: float = 0.0
    has_license_or_terms: float = 0.0
    has_sequence: float = 0.0
    has_normalized_sequence: float = 0.0
    has_modification_annotation: float = 0.0
    has_literature_ref: float = 0.0
    has_reported_activity_observation: float = 0.0
    has_reported_toxicity_observation: float = 0.0
    has_stability_observation: float = 0.0
    has_formulation_link: float = 0.0


class FormulationCoverageCell(_SafeModel):
    formulation_type: str
    concern_type: str
    evidence_card_count: int = 0
    source_count: int = 0
    review_count: int = 0
    primary_research_count: int = 0
    official_reference_count: int = 0
    direct_amp_relevance: str = "unknown"
    last_updated: str = ""
    coverage_status: str = "empty"


class FormulationCoverageMatrix(_SafeModel):
    schema_name: str = Field(default="ampilot_formulation_coverage_matrix_v1", alias="schema")
    generated_at: str = Field(default_factory=utc_now)
    formulation_types: list[str] = Field(default_factory=list)
    concern_types: list[str] = Field(default_factory=list)
    cells: list[FormulationCoverageCell] = Field(default_factory=list)
    summary: dict[str, Any] = Field(default_factory=dict)


class LiteratureRecord(_SafeModel):
    literature_id: str
    title: str = ""
    authors: list[str] = Field(default_factory=list)
    doi: str = ""
    pmid: str = ""
    pmcid: str = ""
    crossref_id: str = ""
    europe_pmc_id: str = ""
    year: str = ""
    journal: str = ""
    publication_type: str = ""
    first_publication_date: str = ""
    abstract: str = ""
    abstract_source: str = ""
    context_snippets: list[str] = Field(default_factory=list)
    context_source: str = ""
    citation: str = ""
    source_attributions: list[dict[str, Any]] = Field(default_factory=list)
    license: str = "metadata_only"
    is_open_access: bool = False
    has_full_text: bool = False
    has_pdf: bool = False
    enrichment_status: str = "metadata_only"
    enriched_at: str = ""
    retrieved_at: str = Field(default_factory=utc_now)
    provenance: str = "literature metadata normalization"


class ClaimCard(_SafeModel):
    claim_id: str
    claim_text: str
    subject_type: str
    subject_ref: str
    predicate: str
    object: str
    evidence_level: str = "literature_metadata_or_abstract"
    source_type: str = "literature"
    source_name: str = ""
    source_url: str = ""
    citation: str
    reported_context: str = ""
    limitations: list[str]
    applicability: str = "review_context_only"
    conflict_status: str = "not_assessed"
    do_not_generalize_flag: bool = True
    curation_status: str = "machine_extracted_pending_review"
    created_at: str = Field(default_factory=utc_now)


class QAAnswerabilityReport(_SafeModel):
    schema_name: str = Field(default="ampilot_knowledge_answerability_report_v1", alias="schema")
    generated_at: str = Field(default_factory=utc_now)
    claim_card_count: int = 0
    literature_record_count: int = 0
    source_count: int = 0
    conflict_count: int = 0
    answerability_score: float = 0.0
    interpretation: str = "No ClaimCard means no factual answer."
    rules: list[str] = Field(default_factory=list)


class CurationQueueItem(_SafeModel):
    item_id: str
    category: str
    dataset: str
    record_id: str = ""
    source_name: str = ""
    severity: DataQualitySeverity = DataQualitySeverity.WARNING
    reason: str
    suggested_action: str = ""
    created_at: str = Field(default_factory=utc_now)


class DataReleaseFile(_SafeModel):
    path: str
    sha256: str
    bytes: int
    created_at: str = Field(default_factory=utc_now)
    source_stage: str = "product_index"


class DataReleaseManifest(_SafeModel):
    schema_name: str = Field(default="ampilot_data_release_manifest_v1", alias="schema")
    release_name: str
    created_at: str = Field(default_factory=utc_now)
    readiness_score: float
    release_allowed: bool
    files: list[DataReleaseFile]
    hard_failures: list[DataQualityIssue] = Field(default_factory=list)
    warnings: list[DataQualityIssue] = Field(default_factory=list)
    policy: dict[str, Any] = Field(default_factory=dict)


class DataReadinessReport(_SafeModel):
    schema_name: str = Field(default="ampilot_data_readiness_report_v1", alias="schema")
    data_version: str
    generated_at: str = Field(default_factory=utc_now)
    amp_records: int
    unique_sequences: int
    literature_records: int
    formulation_evidence_cards: int
    source_coverage: dict[str, Any]
    completeness_metrics: dict[str, Any]
    coverage_matrix: dict[str, Any]
    issues: list[DataQualityIssue]
    hard_failures: list[DataQualityIssue]
    warnings: list[DataQualityIssue]
    readiness_score: float
    release_allowed: bool
    readiness_level: DataReadinessLevel = DataReadinessLevel.EVIDENCE_LINKED
    output_paths: dict[str, str] = Field(default_factory=dict)
