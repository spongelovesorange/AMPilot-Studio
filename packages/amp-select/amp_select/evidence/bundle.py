from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from .schema import EvidenceRecord
from .source_registry import INTERNAL_PIPELINE_SOURCE, REFERENCE_LIBRARY_SOURCE, USER_UPLOAD_SOURCE, SourceInfo
from .validators import validate_evidence_bundle


def _today_iso() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return default
    if pd.isna(parsed):
        return default
    return parsed


def _codes(value: Any) -> list[str]:
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return []
    return [part.strip() for part in str(value).split(";") if part.strip()]


def _record(
    *,
    seq_id: str,
    idx: int,
    claim_type: str,
    claim: str,
    source: SourceInfo,
    strength: str,
    polarity: str,
    used_by_score: bool,
    retrieval_date: str,
    metadata: dict[str, Any] | None = None,
    accession: str = "",
    context: str = "",
    organism: str = "",
    assay: str = "",
    endpoint: str = "",
    normalized_value: float | None = None,
    normalized_unit: str = "",
    confidence: str = "medium",
    conflict_notes: str = "",
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=f"{seq_id}:{claim_type}:{idx:03d}",
        seq_id=seq_id,
        claim_type=claim_type,  # type: ignore[arg-type]
        claim=claim,
        source_name=source.source_name,
        source_url=source.source_url,
        source_accession=accession or source.source_accession,
        source_license=source.source_license,
        retrieval_date=retrieval_date,
        evidence_strength=strength,  # type: ignore[arg-type]
        supports_or_contradicts=polarity,  # type: ignore[arg-type]
        used_by_score=used_by_score,
        raw_sequence_exposed=False,
        context=context,
        organism=organism,
        assay=assay,
        endpoint=endpoint,
        normalized_value=normalized_value,
        normalized_unit=normalized_unit,
        confidence=confidence,
        conflict_notes=conflict_notes,
        metadata=metadata or {},
    )


@dataclass
class EvidenceBundle:
    records: list[EvidenceRecord]
    generated_at: str
    schema_version: str = "1.0"

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "generated_at": self.generated_at,
            "record_count": len(self.records),
            "raw_sequence_exposed": False,
            "records": [record.to_dict() for record in self.records],
            "summary": self.summary(),
        }

    def summary(self) -> dict[str, Any]:
        by_claim = Counter(record.claim_type for record in self.records)
        by_source = Counter(record.source_name for record in self.records)
        by_strength = Counter(record.evidence_strength for record in self.records)
        seq_ids = {record.seq_id for record in self.records}
        missing_license = sum(1 for record in self.records if record.source_license in {"", "unknown", "not_provided"})
        conflicting = sum(1 for record in self.records if record.evidence_strength == "conflicting")
        return {
            "candidate_count": len(seq_ids),
            "record_count": len(self.records),
            "records_by_claim_type": dict(sorted(by_claim.items())),
            "records_by_source": dict(sorted(by_source.items())),
            "records_by_strength": dict(sorted(by_strength.items())),
            "license_missing_rate": round(missing_license / max(len(self.records), 1), 4),
            "evidence_conflict_rate": round(conflicting / max(len(self.records), 1), 4),
        }

    def per_candidate_summary(self) -> dict[str, dict[str, Any]]:
        grouped: dict[str, list[EvidenceRecord]] = defaultdict(list)
        for record in self.records:
            grouped[record.seq_id].append(record)
        summaries: dict[str, dict[str, Any]] = {}
        for seq_id, records in grouped.items():
            strengths = Counter(record.evidence_strength for record in records)
            conflicts = strengths.get("conflicting", 0)
            direct_or_indirect = strengths.get("direct", 0) + strengths.get("indirect", 0)
            if conflicts:
                grade = "conflicting"
            elif direct_or_indirect >= 5:
                grade = "moderate"
            elif direct_or_indirect >= 3:
                grade = "limited"
            else:
                grade = "weak"
            summaries[seq_id] = {
                "evidence_record_count": len(records),
                "evidence_grade": grade,
                "evidence_conflict_count": conflicts,
            }
        return summaries

    def write_json(self, path: str | Path) -> Path:
        import json

        validate_evidence_bundle(self.records)
        output_path = Path(path)
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        return output_path


def build_pipeline_evidence_bundle(
    df: pd.DataFrame,
    *,
    input_path: str | Path,
    config_path: str | Path | None,
    reference_path: str | Path | None,
) -> EvidenceBundle:
    retrieval_date = _today_iso()
    records: list[EvidenceRecord] = []

    input_source = SourceInfo(
        source_name=USER_UPLOAD_SOURCE.source_name,
        source_url=str(Path(input_path).resolve()),
        source_license=USER_UPLOAD_SOURCE.source_license,
    )
    config_source = SourceInfo(
        source_name=INTERNAL_PIPELINE_SOURCE.source_name,
        source_url=str(Path(config_path).resolve()) if config_path else INTERNAL_PIPELINE_SOURCE.source_url,
        source_license=INTERNAL_PIPELINE_SOURCE.source_license,
    )
    reference_source = SourceInfo(
        source_name=REFERENCE_LIBRARY_SOURCE.source_name,
        source_url=str(Path(reference_path).resolve()) if reference_path else "local://no_reference_library",
        source_license=REFERENCE_LIBRARY_SOURCE.source_license,
    )

    for _, row in df.iterrows():
        seq_id = str(row.get("seq_id", "")).strip()
        if not seq_id:
            continue
        idx = 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="provenance",
                claim=f"Candidate {seq_id} was provided in the input candidate table.",
                source=input_source,
                strength="direct",
                polarity="neutral",
                used_by_score=False,
                retrieval_date=retrieval_date,
                metadata={"target_task": str(row.get("target_task", "") or "")},
                context=str(row.get("target_task", "") or "candidate_pool"),
                confidence="high",
            )
        )
        idx += 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="activity",
                claim=f"Candidate {seq_id} has an internal activity support score of {_safe_float(row.get('activity_score')):.4f}.",
                source=config_source,
                strength="indirect",
                polarity="supports" if _safe_float(row.get("activity_score")) >= 0.5 else "neutral",
                used_by_score=True,
                retrieval_date=retrieval_date,
                metadata={"activity_subtype": str(row.get("activity_subtype", "") or "")},
                context=str(row.get("target_task", "") or ""),
                assay="internal_activity_proxy",
                endpoint="activity_score",
                normalized_value=_safe_float(row.get("activity_score")),
                normalized_unit="0_to_1",
                confidence="medium",
            )
        )
        idx += 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="safety",
                claim=f"Candidate {seq_id} has an internal safety score of {_safe_float(row.get('safety_score')):.4f}.",
                source=config_source,
                strength="indirect",
                polarity="supports" if _safe_float(row.get("safety_score")) >= 0.55 else "contradicts",
                used_by_score=True,
                retrieval_date=retrieval_date,
                metadata={
                    "hemolysis_risk": _safe_float(row.get("hemolysis_risk")),
                    "toxicity_risk": _safe_float(row.get("toxicity_risk")),
                },
                context=str(row.get("target_task", "") or ""),
                assay="internal_safety_proxy",
                endpoint="safety_score",
                normalized_value=_safe_float(row.get("safety_score")),
                normalized_unit="0_to_1",
                confidence="medium",
            )
        )
        idx += 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="stability",
                claim=f"Candidate {seq_id} has an internal stability score of {_safe_float(row.get('stability_score')):.4f}.",
                source=config_source,
                strength="indirect",
                polarity="supports" if _safe_float(row.get("stability_score")) >= 0.45 else "neutral",
                used_by_score=True,
                retrieval_date=retrieval_date,
                metadata={"protease_vulnerability": _safe_float(row.get("protease_vulnerability"))},
                context=str(row.get("target_task", "") or ""),
                assay="internal_stability_proxy",
                endpoint="stability_score",
                normalized_value=_safe_float(row.get("stability_score")),
                normalized_unit="0_to_1",
                confidence="medium",
            )
        )
        idx += 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="developability",
                claim=f"Candidate {seq_id} has an internal developability score of {_safe_float(row.get('developability_score')):.4f}.",
                source=config_source,
                strength="indirect",
                polarity="supports" if _safe_float(row.get("developability_score")) >= 0.45 else "neutral",
                used_by_score=True,
                retrieval_date=retrieval_date,
                metadata={
                    "solubility_proxy": _safe_float(row.get("solubility_proxy")),
                    "aggregation_proxy": _safe_float(row.get("aggregation_proxy")),
                },
                context=str(row.get("target_task", "") or ""),
                assay="internal_developability_proxy",
                endpoint="developability_score",
                normalized_value=_safe_float(row.get("developability_score")),
                normalized_unit="0_to_1",
                confidence="medium",
            )
        )
        idx += 1
        novelty_accessions = [
            str(row.get("nearest_apd_hit", "") or "").strip(),
            str(row.get("nearest_dbaasp_hit", "") or "").strip(),
        ]
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="novelty",
                claim=f"Candidate {seq_id} has nearest-reference identity {_safe_float(row.get('nearest_identity')):.4f}.",
                source=reference_source,
                strength="indirect" if reference_path else "weak",
                polarity="supports" if _safe_float(row.get("nearest_identity")) < 0.98 else "contradicts",
                used_by_score=True,
                retrieval_date=retrieval_date,
                accession=",".join([value for value in novelty_accessions if value]),
                metadata={"novelty_adjusted_score": _safe_float(row.get("novelty_adjusted_score"))},
                context="reference_similarity",
                assay="near_duplicate_detection",
                endpoint="nearest_identity",
                normalized_value=_safe_float(row.get("nearest_identity")),
                normalized_unit="identity_fraction",
                confidence="medium" if reference_path else "low",
            )
        )
        idx += 1
        flags = _codes(row.get("red_flag_codes"))
        if flags:
            records.append(
                _record(
                    seq_id=seq_id,
                    idx=idx,
                    claim_type="risk",
                    claim=f"Candidate {seq_id} has risk flags requiring review.",
                    source=config_source,
                    strength="conflicting",
                    polarity="contradicts",
                    used_by_score=False,
                    retrieval_date=retrieval_date,
                    metadata={"red_flag_codes": flags},
                    context=str(row.get("target_task", "") or ""),
                    assay="risk_classifier",
                    endpoint="red_flag_codes",
                    confidence="high",
                    conflict_notes="Risk flags require human review before wet-lab allocation.",
                )
            )
            idx += 1
        records.append(
            _record(
                seq_id=seq_id,
                idx=idx,
                claim_type="selection",
                claim=f"Candidate {seq_id} selection status is {row.get('selection_status', 'unknown')}.",
                source=config_source,
                strength="direct",
                polarity="supports" if int(row.get("selected_for_budget", 0) or 0) == 1 else "neutral",
                used_by_score=False,
                retrieval_date=retrieval_date,
                metadata={
                    "recommended_bucket": str(row.get("recommended_bucket", "") or ""),
                    "decision_reason_codes": _codes(row.get("decision_reason_codes")),
                    "selection_reason_codes": _codes(row.get("selection_reason_codes")),
                },
                context="portfolio_allocation",
                assay="pareto_diversity_selection",
                endpoint="selected_for_budget",
                normalized_value=float(int(row.get("selected_for_budget", 0) or 0)),
                normalized_unit="binary",
                confidence="medium",
            )
        )

    bundle = EvidenceBundle(
        records=records,
        generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
    )
    validate_evidence_bundle(bundle.records)
    return bundle
