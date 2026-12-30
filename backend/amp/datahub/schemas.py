from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any, Literal


def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def to_plain_dict(value: Any) -> Any:
    if is_dataclass(value):
        return {k: to_plain_dict(v) for k, v in asdict(value).items()}
    if isinstance(value, dict):
        return {str(k): to_plain_dict(v) for k, v in value.items()}
    if isinstance(value, list):
        return [to_plain_dict(v) for v in value]
    if isinstance(value, tuple):
        return [to_plain_dict(v) for v in value]
    return value


@dataclass
class SourceAttribution:
    source_id: str
    source_record_id: str = ""
    source_url: str = ""
    source_version: str = ""
    retrieved_at: str = field(default_factory=utc_now_iso)
    raw_record_hash: str = ""
    license: str = "terms_unknown"
    field_paths: dict[str, str] = field(default_factory=dict)
    confidence: float = 0.75


@dataclass
class LiteratureReference:
    ref_id: str
    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: str = ""
    journal: str = ""
    doi: str = ""
    pmid: str = ""
    pmcid: str = ""
    abstract: str = ""
    source_api: str = ""
    open_access: bool = False
    license: str = "metadata_only"
    citation_text: str = ""
    retrieved_at: str = field(default_factory=utc_now_iso)


@dataclass
class BioactivityRecord:
    bioactivity_id: str
    amp_internal_id: str
    endpoint: str = "activity_label"
    value: str = ""
    unit: str = ""
    normalized_value: float | None = None
    normalized_unit: str = ""
    target_organism: str = ""
    strain: str = ""
    gram_status: str = "unknown"
    assay_type: str = ""
    condition_summary: str = ""
    medium: str = ""
    salt_context: str = ""
    temperature_context: str = ""
    source_reference: str = ""
    evidence_level: str = "E2"
    notes: str = ""


@dataclass
class ToxicityRecord:
    toxicity_id: str
    amp_internal_id: str
    endpoint: str = "other"
    value: str = ""
    unit: str = ""
    normalized_value: float | None = None
    normalized_unit: str = ""
    cell_type_or_species: str = ""
    assay_type: str = ""
    condition_summary: str = ""
    source_reference: str = ""
    evidence_level: str = "E2"
    notes: str = ""


@dataclass
class StabilityRecord:
    stability_id: str
    amp_internal_id: str
    endpoint: str = "other"
    value: str = ""
    unit: str = ""
    condition_summary: str = ""
    source_reference: str = ""
    evidence_level: str = "E2"


@dataclass
class StructureRecord:
    structure_id: str
    amp_internal_id: str
    pdb_id: str = ""
    predicted_structure_id: str = ""
    secondary_structure: str = ""
    structure_source: str = ""
    confidence: float = 0.0
    notes: str = ""


@dataclass
class EvidenceCard:
    evidence_id: str
    claim: str
    source_type: Literal["database", "literature", "predictor", "wetlab", "user_note"] = "database"
    refs: list[str] = field(default_factory=list)
    related_amp_ids: list[str] = field(default_factory=list)
    related_candidate_ids: list[str] = field(default_factory=list)
    evidence_level: str = "E2"
    assay_context: dict[str, Any] = field(default_factory=dict)
    limitation: str = ""
    use_in_decision: str = ""


@dataclass
class AMPRecord:
    internal_id: str
    canonical_sequence: str
    display_sequence: str = ""
    normalized_sequence: str = ""
    sequence_hash: str = ""
    length: int = 0
    name: str = ""
    aliases: list[str] = field(default_factory=list)
    source_organism: str = ""
    taxonomy: dict[str, Any] = field(default_factory=dict)
    molecule_type: str = "peptide"
    peptide_type: Literal["natural", "synthetic", "predicted", "patent", "clinical", "unknown"] = "unknown"
    structure_type: Literal["linear", "cyclic", "disulfide", "stapled", "modified", "multimer", "unknown"] = "unknown"
    modifications: list[str] = field(default_factory=list)
    n_terminal_modification: str = ""
    c_terminal_modification: str = ""
    unusual_residues: list[str] = field(default_factory=list)
    activity_labels: list[str] = field(default_factory=list)
    target_contexts: list[str] = field(default_factory=list)
    source_links: list[SourceAttribution] = field(default_factory=list)
    literature_refs: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    computed_features: dict[str, Any] = field(default_factory=dict)
    curation_flags: list[str] = field(default_factory=list)
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)


@dataclass
class IngestionRun:
    run_id: str
    source_id: str
    started_at: str = field(default_factory=utc_now_iso)
    finished_at: str = ""
    status: str = "running"
    records_seen: int = 0
    records_imported: int = 0
    records_updated: int = 0
    records_skipped: int = 0
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    manifest_path: str = ""


@dataclass
class SourceRegistryEntry:
    source_id: str
    name: str
    source_type: Literal["database", "literature_api", "local_file", "manual_import"] = "database"
    acquisition_type: Literal["official_download", "official_api", "manual_import", "allowed_scrape"] = "official_download"
    license: str = "terms_unknown"
    terms_checked: bool = False
    base_url_or_citation: str = ""
    rate_limit: str = ""
    last_ingested_at: str = ""
    record_count: int = 0
    status: str = "not_ingested"
    notes: str = ""
    enabled: bool = True

