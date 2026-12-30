from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

from amp.tools.database_search import load_local_amp_records

from .deduplication import internal_id_for_sequence, variant_group_id
from .normalization import computed_features, infer_peptide_type, infer_structure_type, normalize_sequence, parse_listish, stable_hash
from .provenance import attribution_from_row, source_id_from_database
from .repository import AMPDataRepository
from .schemas import AMPRecord, BioactivityRecord, EvidenceCard, IngestionRun, SourceAttribution, ToxicityRecord, utc_now_iso


def _first_nonempty(row: dict[str, Any], *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value not in (None, ""):
            return str(value).strip()
    return ""


def normalize_amp_row(row: dict[str, Any], *, source_id: str | None = None) -> tuple[AMPRecord | None, dict[str, list[Any]], list[str]]:
    warnings: list[str] = []
    seq_info = normalize_sequence(_first_nonempty(row, "sequence", "canonical_sequence", "peptide_sequence"))
    canonical = seq_info["canonical_sequence"]
    if not canonical:
        return None, {}, ["missing_standard_canonical_sequence"]
    modifications = parse_listish(row.get("modifications") or row.get("modification") or "")
    structure_type = infer_structure_type(modifications, seq_info, row)
    record_seed = {
        "modifications": modifications,
        "n_terminal_modification": row.get("n_terminal_modification", ""),
        "c_terminal_modification": row.get("c_terminal_modification", ""),
        "structure_type": structure_type,
        "annotated_display_sequence": (
            seq_info["display_sequence"]
            if "modified_or_annotated_display_sequence" in seq_info.get("curation_flags", [])
            else ""
        ),
    }
    internal_id = str(row.get("internal_id") or internal_id_for_sequence(canonical, record_seed))
    source_database = _first_nonempty(row, "source_database", "source_name", "source")
    sid = source_id or source_id_from_database(source_database)
    target_contexts = parse_listish(row.get("target_contexts") or row.get("target") or row.get("activity") or "")
    activity_labels = parse_listish(row.get("activity_labels") or row.get("activity") or row.get("claim") or "")
    features = computed_features(canonical)
    features["variant_group_id"] = variant_group_id(canonical)
    curation_flags = list(seq_info.get("curation_flags") or [])
    if seq_info.get("unusual_residues"):
        warnings.append("unusual_residues_preserved_as_display_sequence")
    record = AMPRecord(
        internal_id=internal_id,
        canonical_sequence=canonical,
        display_sequence=seq_info["display_sequence"] or canonical,
        normalized_sequence=seq_info["normalized_sequence"],
        sequence_hash=seq_info["sequence_hash"],
        length=int(row.get("sequence_length") or len(canonical)),
        name=_first_nonempty(row, "name", "peptide_name") or internal_id,
        aliases=parse_listish(row.get("aliases") or row.get("alias") or ""),
        source_organism=_first_nonempty(row, "source_organism", "organism"),
        peptide_type=infer_peptide_type(row),
        structure_type=structure_type,
        modifications=modifications,
        n_terminal_modification=_first_nonempty(row, "n_terminal_modification"),
        c_terminal_modification=_first_nonempty(row, "c_terminal_modification"),
        unusual_residues=list(seq_info.get("unusual_residues") or []),
        activity_labels=activity_labels[:12],
        target_contexts=target_contexts[:12],
        computed_features=features,
        curation_flags=curation_flags,
    )
    attribution = attribution_from_row(row, source_id=sid)
    record.source_links = [attribution]
    evidence_id = str(row.get("evidence_id") or f"{sid}:{attribution.source_record_id or stable_hash(row)[:12]}")
    record.evidence_refs = [evidence_id]
    bioactivities: list[BioactivityRecord] = []
    if row.get("activity") or row.get("target"):
        bioactivities.append(
            BioactivityRecord(
                bioactivity_id=f"BIOACT-{stable_hash([internal_id, evidence_id, row.get('activity'), row.get('target')])[:18]}",
                amp_internal_id=internal_id,
                endpoint=str(row.get("endpoint") or "activity_label"),
                value=str(row.get("value") or ""),
                unit=str(row.get("unit") or ""),
                target_organism=_first_nonempty(row, "target", "target_organism"),
                assay_type=_first_nonempty(row, "assay_type"),
                condition_summary=_first_nonempty(row, "condition_summary", "assay_condition"),
                source_reference=evidence_id,
                evidence_level=str(row.get("evidence_grade") or "E2"),
                notes=str(row.get("activity") or row.get("claim") or "")[:1000],
            )
        )
    toxicities: list[ToxicityRecord] = []
    if row.get("toxicity") or row.get("hemolysis") or row.get("cytotoxicity"):
        toxicities.append(
            ToxicityRecord(
                toxicity_id=f"TOX-{stable_hash([internal_id, evidence_id, row.get('toxicity'), row.get('hemolysis')])[:18]}",
                amp_internal_id=internal_id,
                endpoint="hemolysis" if row.get("hemolysis") else "cytotoxicity" if row.get("cytotoxicity") else "other",
                value=str(row.get("toxicity") or row.get("hemolysis") or row.get("cytotoxicity") or ""),
                source_reference=evidence_id,
                evidence_level=str(row.get("evidence_grade") or "E2"),
                notes=str(row.get("toxicity") or "")[:1000],
            )
        )
    evidence_cards = [
        EvidenceCard(
            evidence_id=evidence_id,
            claim=str(row.get("claim") or row.get("activity") or f"{record.name} database metadata record.")[:1200],
            source_type="database",
            refs=[evidence_id],
            related_amp_ids=[internal_id],
            evidence_level=str(row.get("evidence_grade") or "E2"),
            assay_context={
                "target": row.get("target", ""),
                "endpoint": row.get("endpoint", "activity_label"),
                "unit": row.get("unit", ""),
                "condition_summary": row.get("condition_summary", ""),
            },
            limitation="Database evidence is condition-bound and should not be treated as direct validation for generated candidates.",
            use_in_decision="Use for novelty, family context, and assay-context-aware evidence lookup.",
        )
    ]
    related = {
        "source_attributions": [attribution],
        "bioactivities": bioactivities,
        "toxicities": toxicities,
        "stabilities": [],
        "structures": [],
        "evidence_cards": evidence_cards,
    }
    return record, related, warnings


class AMPDataIngestionService:
    def __init__(self, repository: AMPDataRepository | None = None):
        self.repository = repository or AMPDataRepository()

    def ingest_rows(self, rows: list[dict[str, Any]], *, source_id: str, dry_run: bool = False, max_records: int | None = None) -> IngestionRun:
        run = IngestionRun(run_id=f"INGEST-{uuid.uuid4().hex[:12]}", source_id=source_id)
        seen = rows[: max_records or len(rows)]
        run.records_seen = len(seen)
        bulk_payloads: list[tuple[AMPRecord, dict[str, list[Any]]]] = []
        for row in seen:
            try:
                row_source_id = None if source_id == "local_repository" else source_id
                record, related, warnings = normalize_amp_row(row, source_id=row_source_id)
                run.warnings.extend(warnings)
                if not record:
                    run.records_skipped += 1
                    continue
                if not dry_run:
                    bulk_payloads.append((record, related))
                run.records_imported += 1
            except Exception as exc:
                run.records_skipped += 1
                run.errors.append(str(exc)[:500])
        if bulk_payloads:
            self.repository.upsert_many(bulk_payloads)
        run.status = "dry_run" if dry_run else "completed"
        run.finished_at = utc_now_iso()
        if not dry_run:
            self.repository.save_ingestion_run(run)
        return run

    def ingest_local_repository(self, *, dry_run: bool = False, max_records: int | None = None) -> IngestionRun:
        rows = load_local_amp_records()
        return self.ingest_rows(rows, source_id="local_repository", dry_run=dry_run, max_records=max_records)

    def ingest_fixture(self, path: str | Path, *, source_id: str = "manual_import", dry_run: bool = False, max_records: int | None = None) -> IngestionRun:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = list(payload.values()) if isinstance(payload, dict) else payload
        if not isinstance(rows, list):
            rows = []
        return self.ingest_rows([row for row in rows if isinstance(row, dict)], source_id=source_id, dry_run=dry_run, max_records=max_records)
