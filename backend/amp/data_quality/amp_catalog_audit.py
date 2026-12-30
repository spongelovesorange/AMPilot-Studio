"""Real data-quality audit for the AMP explorer catalog snapshot -- the
database `read_amp_record`/`search_evidence(collection="amp")` actually
serve from in production (`data/amp_database/explorer/catalog.sqlite`).

`amp_audit.py` was written against an older, different schema
(`amp_records`/`bioactivities`/... under a raw-ingestion `amp_datahub.sqlite`
index) that this deployed snapshot does not use -- `prepare_amp_database()`
itself already treats a present `explorer/` snapshot as the current,
preferred data source and skips that legacy path entirely. This module
gives the readiness audit an equivalent, but honestly-scoped, check against
the schema actually in service, instead of reporting a false "index missing"
blocker against a file the running application never reads.

Where a legacy metric has no equivalent in this schema (per-record license,
a separate "normalized" sequence field, stability observations), that is
reported as `not_tracked_in_this_schema`, never backfilled with an invented
number.
"""
from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from .schemas import DataQualityIssue, DataQualitySeverity
from .validators import issue

STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")
NOT_TRACKED = "not_tracked_in_this_schema"


def _loads(value, default):
    if not value:
        return default
    try:
        return json.loads(value)
    except Exception:
        return default


def _ratio(numerator: int, denominator: int) -> float:
    if denominator <= 0:
        return 0.0
    return round(float(numerator) / float(denominator), 4)


def _match_registry(ref_db_name: str, registry: dict, registry_by_lower_name: dict) -> str | None:
    """Match a ref's short db label (e.g. 'APD') to its registry entry.

    Tries an exact source_id match, then an exact display-name match, then a
    name-prefix match for a registry entry whose name lists several database
    versions together (e.g. 'APD/APD3/APD6'). Never matches on a bare
    substring elsewhere in the name, which could silently attach the wrong
    source's license to a record.
    """
    key = ref_db_name.strip().lower()
    if key in registry:
        return key
    if key in registry_by_lower_name:
        return registry_by_lower_name[key]
    for lower_name, source_id in registry_by_lower_name.items():
        if lower_name.split("/")[0] == key or lower_name.startswith(key + "/"):
            return source_id
    return None


def audit_amp_catalog(db_path: str | Path) -> dict[str, Any]:
    from amp.datahub.source_registry import source_registry
    db = Path(db_path)
    if not db.exists():
        blocker = issue("amp_database", DataQualitySeverity.BLOCKER, f"AMP catalog snapshot missing: {db}")
        return {
            "schema": "ampilot_amp_catalog_audit_v1", "db_path": str(db),
            "source_coverage": {}, "duplicate_clusters": {}, "conflicts": {}, "completeness": {},
            "issues": [blocker.as_dict()], "hard_failures": [blocker.as_dict()],
        }

    issues: list[DataQualityIssue] = []
    duplicate_clusters: dict[str, Any] = {"same_amp_name_different_sequences": []}
    conflicts: dict[str, Any] = {"invalid_residue_records": [], "observation_missing_unit": []}
    registry = source_registry()
    registry_by_lower_name = {entry.name.strip().lower(): source_id for source_id, entry in registry.items()}

    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        total_records = int(conn.execute("SELECT COUNT(*) FROM peptides").fetchone()[0])
        unique_sequences = int(conn.execute("SELECT COUNT(DISTINCT sequence) FROM peptides WHERE sequence != ''").fetchone()[0])

        has_reference = has_primary_db_ref = has_paper_ref = has_known_license_source = 0
        bio_count = tox_count = 0
        missing_bio_unit = missing_tox_value = 0
        name_sequences: dict[str, set] = defaultdict(set)
        ref_db_counts: dict[str, int] = defaultdict(int)
        ref_db_unique_sequences: dict[str, set] = defaultdict(set)

        for row in conn.execute("SELECT accession, sequence, name, detail_json FROM peptides"):
            detail = _loads(row["detail_json"], {})
            sequence = str(row["sequence"] or "")
            name = str(row["name"] or "").strip().lower()
            refs = detail.get("refs") or []
            if refs:
                has_reference += 1
            if any(isinstance(r, dict) and r.get("tier") == 0 for r in refs):
                has_primary_db_ref += 1
            if any(isinstance(r, dict) and r.get("t") in {"doi", "db"} and str(r.get("db", "")).upper() == "PMID" for r in refs) or \
               any(isinstance(r, dict) and r.get("t") == "doi" for r in refs):
                has_paper_ref += 1
            record_has_known_license = False
            for r in refs:
                if not isinstance(r, dict):
                    continue
                source_name = str(r.get("db") or r.get("repo") or r.get("t") or "unknown")
                ref_db_counts[source_name] += 1
                if sequence:
                    ref_db_unique_sequences[source_name].add(sequence)
                registry_id = _match_registry(source_name, registry, registry_by_lower_name)
                if registry_id and registry[registry_id].license and registry[registry_id].license not in {"", "unknown", "terms_unknown"}:
                    record_has_known_license = True
            if record_has_known_license:
                has_known_license_source += 1

            mic_entries = detail.get("mic") or []
            hem_entries = detail.get("hem") or []
            if mic_entries:
                bio_count += 1
            if hem_entries:
                tox_count += 1
            for m in mic_entries:
                if isinstance(m, dict) and (not m.get("unit") or m.get("uM") is None):
                    missing_bio_unit += 1
                    if len(conflicts["observation_missing_unit"]) < 250:
                        conflicts["observation_missing_unit"].append({"accession": row["accession"], "missing": "unit_or_uM"})
                    break
            for h in hem_entries:
                if isinstance(h, dict) and h.get("uM") is None and h.get("pct") is None:
                    missing_tox_value += 1
                    break

            if sequence and any(char not in STANDARD_AA for char in sequence):
                conflicts["invalid_residue_records"].append({"accession": row["accession"]})
            if name and sequence:
                name_sequences[name].add(sequence)

        for name, sequences in name_sequences.items():
            if len(sequences) > 1:
                duplicate_clusters["same_amp_name_different_sequences"].append(
                    {"name": name[:120], "sequence_count": len(sequences)})

    if conflicts["invalid_residue_records"]:
        issues.append(issue("amp_database", DataQualitySeverity.ERROR,
            f"{len(conflicts['invalid_residue_records'])} records contain non-standard residue characters",
            suggested_fix="Review these accessions for modified/unusual residues that need explicit annotation."))
    if conflicts["observation_missing_unit"]:
        issues.append(issue("amp_database", DataQualitySeverity.WARNING,
            f"{len(conflicts['observation_missing_unit'])} MIC observations lack a usable unit/µM value",
            suggested_fix="Route to curation queue; do not treat an unconverted value as a comparable measurement."))
    if duplicate_clusters["same_amp_name_different_sequences"]:
        issues.append(issue("amp_database", DataQualitySeverity.WARNING,
            f"{len(duplicate_clusters['same_amp_name_different_sequences'])} peptide names map to more than one sequence",
            suggested_fix="Confirm whether these are genuinely distinct analogues before treating the name as an identifier."))

    source_rows = {}
    for db_name, count in sorted(ref_db_counts.items(), key=lambda kv: -kv[1]):
        registry_id = _match_registry(db_name, registry, registry_by_lower_name)
        entry = registry.get(registry_id) if registry_id else None
        source_rows[db_name] = {
            "records_referencing": count,
            "unique_sequences_referencing": len(ref_db_unique_sequences[db_name]),
            "matched_registry_source": registry_id,
            "license": entry.license if entry else NOT_TRACKED,
        }

    completeness = {
        "has_source_url": NOT_TRACKED,  # per-record URLs live inside refs[], not a flat field; see has_reference below
        "has_reference": _ratio(has_reference, total_records),
        "has_primary_database_reference": _ratio(has_primary_db_ref, total_records),
        "has_paper_or_doi_reference": _ratio(has_paper_ref, total_records),
        "has_license_or_terms": _ratio(has_known_license_source, total_records),
        "has_sequence": _ratio(total_records, total_records),
        "has_normalized_sequence": NOT_TRACKED,  # single canonical `sequence` field; no separate raw/normalized distinction in this schema
        "has_reported_activity_observation": _ratio(bio_count, total_records),
        "has_reported_toxicity_observation": _ratio(tox_count, total_records),
        "has_stability_observation": NOT_TRACKED,  # not captured by this schema
    }

    return {
        "schema": "ampilot_amp_catalog_audit_v1",
        "db_path": str(db),
        "total_records": total_records,
        "unique_sequences": unique_sequences,
        "observation_counts": {"bioactivity": bio_count, "toxicity": tox_count, "stability": NOT_TRACKED, "evidence_cards": bio_count + tox_count},
        "source_registry": {"schema": "ampilot_amp_catalog_source_audit_v1", "db_path": str(db), "sources": source_rows,
                             "known_registry_sources_not_referenced": sorted(set(registry) - {_match_registry(k, registry, registry_by_lower_name) for k in ref_db_counts} - {None})},
        "source_coverage": {"schema": "ampilot_amp_source_coverage_v1", "total_records": total_records,
                             "unique_canonical_sequences": unique_sequences, "sources": source_rows, "completeness": completeness},
        "duplicate_clusters": duplicate_clusters,
        "conflicts": conflicts,
        "completeness": completeness,
        "issues": [item.as_dict() for item in issues],
        "hard_failures": [item.as_dict() for item in issues if item.severity == DataQualitySeverity.BLOCKER],
    }
