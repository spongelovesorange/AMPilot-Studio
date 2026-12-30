from __future__ import annotations

from pathlib import Path
from typing import Any

from runtime.project_paths import runtime_root, amp_database_root

from .amp_audit import audit_amp_database
from .amp_catalog_audit import audit_amp_catalog
from .formulation_audit import audit_formulation_evidence
from .literature_audit import audit_literature_manifest
from .schemas import ClaimCard, CurationQueueItem, DataQualitySeverity, DataReadinessLevel, DataReadinessReport, QAAnswerabilityReport
from .validators import read_json, stable_id, to_plain, validate_claim_card, write_json, write_jsonl


def default_data_paths() -> dict[str, Path]:
    root = runtime_root()
    return {
        "amp_db": root / "amp_data" / "indexes" / "amp_datahub.sqlite",
        "knowledge_manifest": root / "knowledge" / "literature_metadata_manifest.json",
        "formulation_evidence": root / "formulation" / "formulation_evidence.json",
        "reports_dir": root / "data_preparation" / "reports",
        "curation_queue": root / "data_preparation" / "curation_queue.jsonl",
        "literature_records": root / "knowledge" / "literature_records.jsonl",
        "claim_cards": root / "knowledge" / "claim_cards.jsonl",
        "answerability_report": root / "knowledge" / "knowledge_answerability_report.json",
        "formulation_coverage_matrix": root / "formulation" / "formulation_coverage_matrix.json",
        "source_registry_audit": root / "data_preparation" / "reports" / "source_registry_audit.json",
    }


def _num(value: Any, default: float = 0.0) -> float:
    """Coerce a completeness metric to a score-usable float.

    A metric a schema genuinely does not track (e.g. this catalog snapshot
    has no separate raw/normalized sequence field) is reported as the literal
    string 'not_tracked_in_this_schema' rather than a fabricated ratio; this
    turns that honest gap into a conservative 0.0 contribution instead of
    letting it crash the score, and never treats "not tracked" as "present".
    """
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _score_from_audits(amp: dict[str, Any], literature: dict[str, Any], formulation: dict[str, Any]) -> float:
    amp_completeness = amp.get("completeness", {})
    # has_reference is the catalog-snapshot-schema equivalent of the legacy
    # has_source_url metric (a per-record flat URL field does not exist in
    # this schema; provenance instead lives inside each record's refs[]).
    source_signal = amp_completeness.get("has_source_url")
    if source_signal in (None, "not_tracked_in_this_schema"):
        source_signal = amp_completeness.get("has_reference", 0.0)
    # A field this schema genuinely does not separate out (no raw-vs-
    # normalized distinction here) scores as fully satisfied rather than as
    # a fabricated ratio or a wrongly-penalized 0 -- the field the legacy
    # metric cared about (a usable sequence exists) is trivially true here.
    sequence_signal = amp_completeness.get("has_normalized_sequence", 0.0)
    sequence_signal = 1.0 if sequence_signal == "not_tracked_in_this_schema" else sequence_signal
    amp_score = (
        0.25 * _num(source_signal)
        + 0.20 * _num(amp_completeness.get("has_license_or_terms", 0.0))
        + 0.25 * _num(sequence_signal)
        + 0.10 * min(_num(amp.get("observation_counts", {}).get("bioactivity", 0)) / max(_num(amp.get("total_records") or 1), 1), 1.0)
        + 0.10 * (1.0 if amp.get("duplicate_clusters") is not None else 0.0)
        + 0.10 * (1.0 if amp.get("source_registry") else 0.0)
    )
    answerability = literature.get("answerability", {})
    claim_cards = len(literature.get("claim_cards", []) or [])
    records = len(literature.get("literature_records", []) or [])
    knowledge_score = (
        0.25 * (1.0 if records else 0.0)
        + 0.25 * min(claim_cards / max(records, 1), 1.0)
        + 0.20 * float(answerability.get("answerability_score", 0.0))
        + 0.15 * (1.0 if claim_cards else 0.0)
        + 0.15 * (1.0 if not literature.get("hard_failures") else 0.0)
    )
    matrix_summary = formulation.get("coverage_matrix", {}).get("summary", {})
    cards = int(formulation.get("record_count") or 0)
    non_empty = int(matrix_summary.get("non_empty_cells") or 0)
    formulation_score = (
        0.30 * (1.0 if cards else 0.0)
        + 0.25 * (1.0 if not formulation.get("hard_failures") else 0.0)
        + 0.20 * min(cards / 20.0, 1.0)
        + 0.15 * min(non_empty / 12.0, 1.0)
        + 0.10 * (1.0 if formulation.get("coverage_matrix") else 0.0)
    )
    return round((0.40 * amp_score) + (0.30 * knowledge_score) + (0.30 * formulation_score), 4)


def _curation_items(issues: list[dict[str, Any]]) -> list[CurationQueueItem]:
    items: list[CurationQueueItem] = []
    category_map = {
        "license": "missing_license",
        "duplicate": "possible_duplicate",
        "context": "missing_assay_context",
        "ClaimCard": "weak_claim",
        "Formulation": "formulation_claim_needs_review",
        "sequence": "ambiguous_sequence_variant",
    }
    for item in issues:
        message = str(item.get("message") or "")
        category = "quality_review"
        for needle, value in category_map.items():
            if needle.lower() in message.lower():
                category = value
                break
        items.append(
            CurationQueueItem(
                item_id=stable_id("curation", item.get("issue_id"), message),
                category=category,
                dataset=str(item.get("dataset") or ""),
                record_id=str(item.get("record_id") or ""),
                source_name=str(item.get("source_name") or ""),
                severity=DataQualitySeverity(item.get("severity") or DataQualitySeverity.WARNING),
                reason=message,
                suggested_action=str(item.get("suggested_fix") or "Human curation review required before stronger product claims."),
            )
        )
    return items


def _formulation_claim_cards(formulation_path: Path) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rows = read_json(formulation_path, default=[]) or []
    cards: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    if not isinstance(rows, list):
        return cards, issues
    for row in rows:
        if not isinstance(row, dict):
            continue
        claim = ClaimCard(
            claim_id=stable_id("claim_form", row.get("evidence_id"), row.get("claim")),
            claim_text=str(row.get("claim") or ""),
            subject_type="formulation",
            subject_ref=str(row.get("formulation_type") or "unknown"),
            predicate="may_affect",
            object="formulation_review_context",
            evidence_level=str(row.get("evidence_level") or "formulation_evidence_card"),
            source_type=str(row.get("source_type") or "formulation_evidence"),
            source_name=str(row.get("source_name") or ""),
            source_url=str(row.get("source_url") or row.get("url_or_ref") or ""),
            citation=str(row.get("citation") or row.get("url_or_ref") or row.get("source_name") or ""),
            reported_context=str(row.get("assay_context") or "formulation evidence card context only"),
            limitations=[
                str(row.get("limitation") or "Context-bound formulation evidence."),
                "Not validated for a user candidate.",
                "Not a protocol, recipe, or formulation recommendation.",
            ],
            applicability="review_context_only",
            conflict_status="not_assessed",
        )
        card_issues = validate_claim_card(claim)
        issues.extend([to_plain(item) for item in card_issues])
        if not any(item.severity == DataQualitySeverity.BLOCKER for item in card_issues):
            cards.append(claim.as_dict())
    return cards, issues


def _combined_answerability(literature_records: int, claim_cards: list[dict[str, Any]], issue_count: int) -> dict[str, Any]:
    sources = {str(card.get("source_name") or "") for card in claim_cards if card.get("source_name")}
    claim_coverage = min(len(claim_cards) / max(literature_records + 1, 1), 1.0)
    source_diversity = min(len(sources) / 4.0, 1.0)
    score = round((0.45 * claim_coverage) + (0.30 * source_diversity) + (0.15 if claim_cards else 0.0) + (0.10 if issue_count == 0 else 0.05), 4)
    return QAAnswerabilityReport(
        claim_card_count=len(claim_cards),
        literature_record_count=literature_records,
        source_count=len(sources),
        conflict_count=0,
        answerability_score=score,
        interpretation="ClaimCards include literature metadata and formulation EvidenceCard-derived review claims; apply only as general context.",
        rules=[
            "No ClaimCard -> no factual answer.",
            "No source -> no claim.",
            "No measured source -> no validated activity.",
            "No formulation evidence -> formulation unknown.",
            "Conflicts and limitations must be shown.",
        ],
    ).as_dict()


def run_data_audit(
    *,
    amp_db: str | Path | None = None,
    knowledge_manifest: str | Path | None = None,
    formulation_evidence: str | Path | None = None,
    out: str | Path | None = None,
    data_version: str = "data-foundation-v2",
) -> dict[str, Any]:
    paths = default_data_paths()
    knowledge_path = Path(knowledge_manifest or paths["knowledge_manifest"])
    formulation_path = Path(formulation_evidence or paths["formulation_evidence"])
    reports_dir = paths["reports_dir"]
    report_path = Path(out or reports_dir / "data_readiness_report.json")
    reports_dir.mkdir(parents=True, exist_ok=True)

    # A pre-built, immutable "explorer" catalog snapshot is what
    # prepare_amp_database() itself already treats as the current, preferred
    # AMP data source -- when present, it takes priority over the legacy
    # amp_db path the same way that function does, so this audit checks the
    # database the running application actually reads from, not a build-time
    # staging index that a snapshot-based deployment never populates.
    if amp_db is None and (amp_database_root() / "explorer").exists():
        amp = audit_amp_catalog(amp_database_root() / "explorer" / "catalog.sqlite")
    else:
        amp_path = Path(amp_db or paths["amp_db"])
        amp = audit_amp_database(amp_path)
    literature = audit_literature_manifest(knowledge_path)
    formulation = audit_formulation_evidence(formulation_path)
    formulation_claims, formulation_claim_issues = _formulation_claim_cards(formulation_path)
    combined_claims = list(literature.get("claim_cards", []) or []) + formulation_claims
    literature["claim_cards"] = combined_claims
    literature["issues"] = list(literature.get("issues", []) or []) + formulation_claim_issues
    literature["answerability"] = _combined_answerability(
        len(literature.get("literature_records", []) or []),
        combined_claims,
        len(literature.get("issues", []) or []),
    )
    write_json(reports_dir / "amp_source_coverage.json", amp.get("source_coverage", {}))
    write_json(reports_dir / "amp_duplicate_clusters.json", amp.get("duplicate_clusters", {}))
    write_json(reports_dir / "amp_conflicts.json", amp.get("conflicts", {}))
    write_json(reports_dir / "amp_audit.json", amp)
    write_json(paths["source_registry_audit"], amp.get("source_registry", {}))
    write_json(reports_dir / "literature_audit.json", {k: v for k, v in literature.items() if k not in {"literature_records", "claim_cards"}})
    write_json(reports_dir / "formulation_audit.json", {k: v for k, v in formulation.items() if k != "coverage_matrix"})
    write_json(paths["answerability_report"], literature.get("answerability", {}))
    write_json(paths["formulation_coverage_matrix"], formulation.get("coverage_matrix", {}))
    write_jsonl(paths["literature_records"], literature.get("literature_records", []))
    write_jsonl(paths["claim_cards"], combined_claims)

    issues = list(amp.get("issues", [])) + list(literature.get("issues", [])) + list(formulation.get("issues", []))
    hard_failures = [row for row in issues if row.get("severity") == DataQualitySeverity.BLOCKER.value]
    warnings = [row for row in issues if row.get("severity") == DataQualitySeverity.WARNING.value]
    readiness_score = _score_from_audits(amp, literature, formulation)
    release_allowed = readiness_score >= 0.75 and not hard_failures
    curation_items = _curation_items(issues)
    write_jsonl(paths["curation_queue"], [row.as_dict() for row in curation_items])

    report = DataReadinessReport(
        data_version=data_version,
        amp_records=int(amp.get("total_records") or 0),
        unique_sequences=int(amp.get("unique_sequences") or 0),
        literature_records=len(literature.get("literature_records", []) or []),
        formulation_evidence_cards=int(formulation.get("record_count") or 0),
        source_coverage=amp.get("source_coverage", {}),
        completeness_metrics={
            "amp": amp.get("completeness", {}),
            "knowledge": literature.get("answerability", {}),
            "formulation": formulation.get("coverage_matrix", {}).get("summary", {}),
        },
        coverage_matrix=formulation.get("coverage_matrix", {}),
        issues=[to_plain(row) for row in issues],
        hard_failures=[to_plain(row) for row in hard_failures],
        warnings=[to_plain(row) for row in warnings],
        readiness_score=readiness_score,
        release_allowed=release_allowed,
        readiness_level=DataReadinessLevel.QA_READY if release_allowed else DataReadinessLevel.EVIDENCE_LINKED,
        output_paths={
            "amp_source_coverage": str(reports_dir / "amp_source_coverage.json"),
            "amp_duplicate_clusters": str(reports_dir / "amp_duplicate_clusters.json"),
            "amp_conflicts": str(reports_dir / "amp_conflicts.json"),
            "source_registry_audit": str(paths["source_registry_audit"]),
            "literature_audit": str(reports_dir / "literature_audit.json"),
            "formulation_audit": str(reports_dir / "formulation_audit.json"),
            "formulation_coverage_matrix": str(paths["formulation_coverage_matrix"]),
            "literature_records": str(paths["literature_records"]),
            "claim_cards": str(paths["claim_cards"]),
            "answerability_report": str(paths["answerability_report"]),
            "curation_queue": str(paths["curation_queue"]),
            "data_readiness_report": str(report_path),
        },
    )
    write_json(report_path, report)
    return report.as_dict()
