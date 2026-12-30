from __future__ import annotations

import json
import sqlite3
from collections import defaultdict
from pathlib import Path
from typing import Any

from .schemas import DataQualityIssue, DataQualitySeverity
from .source_audit import source_registry_audit
from .validators import issue


STANDARD_AA = set("ACDEFGHIKLMNPQRSTVWY")


def _loads(value: str | None, default: Any) -> Any:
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


def _count_rows(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def _covered_records(conn: sqlite3.Connection, table: str) -> int:
    assert table in {"bioactivities", "toxicities", "stabilities"}
    columns={row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    ident="amp_internal_id" if "amp_internal_id" in columns else "json_extract(record_json,'$.amp_internal_id')"
    return int(conn.execute(f"SELECT COUNT(DISTINCT {ident}) FROM {table} WHERE {ident} IN (SELECT internal_id FROM amp_records)").fetchone()[0])


def audit_amp_database(db_path: str | Path) -> dict[str, Any]:
    db = Path(db_path)
    if not db.exists():
        blocker = issue("amp_database", DataQualitySeverity.BLOCKER, f"AMP SQLite index missing: {db}")
        return {
            "schema": "ampilot_amp_database_audit_v1",
            "db_path": str(db),
            "source_coverage": {},
            "duplicate_clusters": {},
            "conflicts": {},
            "completeness": {},
            "issues": [blocker.as_dict()],
            "hard_failures": [blocker.as_dict()],
        }

    issues: list[DataQualityIssue] = []
    duplicate_clusters: dict[str, Any] = {
        "same_sequence_hash_different_modifications": [],
        "same_amp_name_different_sequences": [],
        "same_source_record_id_different_sequence_hash": [],
    }
    conflicts: dict[str, Any] = {
        "observation_missing_unit": [],
        "toxicity_missing_context": [],
        "invalid_residue_records": [],
    }

    with sqlite3.connect(db) as conn:
        conn.row_factory = sqlite3.Row
        total_records = _count_rows(conn, "amp_records")
        unique_sequences = int(conn.execute("SELECT COUNT(DISTINCT sequence_hash) FROM amp_records WHERE sequence_hash != ''").fetchone()[0])
        bio_count = _count_rows(conn, "bioactivities")
        tox_count = _count_rows(conn, "toxicities")
        stability_count = _count_rows(conn, "stabilities")
        evidence_count = _count_rows(conn, "evidence_cards")

        # Coverage denominators are peptide records, not observation or attribution rows.
        attributed_url = int(conn.execute("SELECT COUNT(DISTINCT internal_id) FROM source_attributions WHERE COALESCE(json_extract(attribution_json,'$.source_url'),'') != ''").fetchone()[0])
        attributed_license = int(conn.execute("SELECT COUNT(DISTINCT internal_id) FROM source_attributions WHERE LOWER(COALESCE(json_extract(attribution_json,'$.license'),'')) NOT IN ('','terms_unknown','database_terms_unknown','unknown')").fetchone()[0])
        bio_covered = _covered_records(conn,"bioactivities")
        tox_covered = _covered_records(conn,"toxicities")
        stability_covered = _covered_records(conn,"stabilities")

        source_rows = conn.execute(
            """
            SELECT source_id,
                   COUNT(DISTINCT internal_id) AS records,
                   COUNT(DISTINCT source_record_id) AS source_records,
                   COUNT(DISTINCT CASE WHEN COALESCE(json_extract(attribution_json,'$.source_url'),'') != '' THEN internal_id END) AS with_url,
                   COUNT(DISTINCT CASE WHEN LOWER(COALESCE(json_extract(attribution_json,'$.license'),'')) NOT IN ('','terms_unknown','database_terms_unknown','unknown') THEN internal_id END) AS with_license,
                   COUNT(DISTINCT CASE WHEN COALESCE(json_extract(attribution_json,'$.retrieved_at'),'') != '' THEN internal_id END) AS with_retrieved_at
            FROM source_attributions
            GROUP BY source_id
            """
        ).fetchall()
        source_coverage: dict[str, Any] = {
            "schema": "ampilot_amp_source_coverage_v1",
            "total_records": total_records,
            "unique_canonical_sequences": unique_sequences,
            "sources": {},
            "completeness": {},
        }
        for row in source_rows:
            source_id = str(row["source_id"] or "unknown")
            records = int(row["records"] or 0)
            source_coverage["sources"][source_id] = {
                "records": records,
                "source_records": int(row["source_records"] or 0),
                "unique_sequences": int(
                    conn.execute(
                        """
                        SELECT COUNT(DISTINCT ar.sequence_hash)
                        FROM source_attributions sa
                        JOIN amp_records ar ON ar.internal_id = sa.internal_id
                        WHERE sa.source_id = ? AND ar.sequence_hash != ''
                        """,
                        (source_id,),
                    ).fetchone()[0]
                ),
                "source_url_completeness": _ratio(int(row["with_url"] or 0), records),
                "license_completeness": _ratio(int(row["with_license"] or 0), records),
                "retrieved_at_completeness": _ratio(int(row["with_retrieved_at"] or 0), records),
            }

        sequence_rows = conn.execute(
            "SELECT internal_id, sequence_hash, canonical_sequence, name, record_json FROM amp_records"
        ).fetchall()
        has_sequence = 0
        has_normalized = 0
        has_mod = 0
        has_lit = 0
        same_hash_mods: dict[str, set[str]] = defaultdict(set)
        name_sequences: dict[str, set[str]] = defaultdict(set)
        for row in sequence_rows:
            payload = _loads(row["record_json"], {})
            seq_hash = str(row["sequence_hash"] or "")
            canonical = str(row["canonical_sequence"] or "")
            normalized = str(payload.get("normalized_sequence") or "")
            name = str(row["name"] or "").strip().lower()
            modifications = payload.get("modifications") or []
            mod_signature = "|".join(sorted(str(item) for item in modifications)) or "unmodified_or_unknown"
            if canonical:
                has_sequence += 1
            if normalized:
                has_normalized += 1
            if modifications or payload.get("n_terminal_modification") or payload.get("c_terminal_modification") or payload.get("unusual_residues"):
                has_mod += 1
            if payload.get("literature_refs"):
                has_lit += 1
            if seq_hash:
                same_hash_mods[seq_hash].add(mod_signature)
            if name and seq_hash:
                name_sequences[name].add(seq_hash)
            if canonical and any(char not in STANDARD_AA for char in canonical) and not payload.get("unusual_residues"):
                conflicts["invalid_residue_records"].append({"internal_id": row["internal_id"], "sequence_hash": seq_hash})
        for seq_hash, signatures in same_hash_mods.items():
            if len(signatures) > 1:
                duplicate_clusters["same_sequence_hash_different_modifications"].append(
                    {"sequence_hash": seq_hash, "modification_signature_count": len(signatures)}
                )
        for name, hashes in name_sequences.items():
            if len(hashes) > 1:
                duplicate_clusters["same_amp_name_different_sequences"].append(
                    {"name": name[:120], "sequence_hash_count": len(hashes)}
                )

        for row in conn.execute(
            """
            SELECT sa.source_id, sa.source_record_id, COUNT(DISTINCT ar.sequence_hash) AS n
            FROM source_attributions sa
            JOIN amp_records ar ON ar.internal_id = sa.internal_id
            WHERE sa.source_record_id != ''
            GROUP BY sa.source_id, sa.source_record_id
            HAVING n > 1
            LIMIT 250
            """
        ):
            duplicate_clusters["same_source_record_id_different_sequence_hash"].append(
                {"source_id": row["source_id"], "source_record_id": row["source_record_id"], "sequence_hash_count": int(row["n"])}
            )

        missing_bio_context = 0
        for row in conn.execute("SELECT bioactivity_id, record_json FROM bioactivities"):
            payload = _loads(row["record_json"], {})
            if not payload.get("unit") or not payload.get("target_organism"):
                missing_bio_context += 1
                if len(conflicts["observation_missing_unit"]) < 250:
                    conflicts["observation_missing_unit"].append({"bioactivity_id": row["bioactivity_id"], "missing": ["unit_or_target"]})
        missing_tox_context = 0
        for row in conn.execute("SELECT toxicity_id, record_json FROM toxicities"):
            payload = _loads(row["record_json"], {})
            if not payload.get("cell_type_or_species") and not payload.get("assay_type"):
                missing_tox_context += 1
                if len(conflicts["toxicity_missing_context"]) < 250:
                    conflicts["toxicity_missing_context"].append({"toxicity_id": row["toxicity_id"], "missing": ["cell_or_assay_context"]})

    if duplicate_clusters["same_source_record_id_different_sequence_hash"]:
        issues.append(
            issue(
                "amp_database",
                DataQualitySeverity.ERROR,
                "Duplicate source_record_id maps to different sequence hashes",
                suggested_fix="Review source adapter source_record_id extraction and variant handling.",
            )
        )
    if conflicts["invalid_residue_records"]:
        issues.append(
            issue(
                "amp_database",
                DataQualitySeverity.ERROR,
                "Records contain invalid residues without explicit unusual_residues annotation",
                suggested_fix="Preserve raw display sequence and annotate modified/unusual residues.",
            )
        )
    if missing_bio_context:
        issues.append(
            issue(
                "amp_database",
                DataQualitySeverity.WARNING,
                f"{missing_bio_context} source-reported bioactivity observations lack unit or target context",
                suggested_fix="Route to curation queue; do not treat reported activity as validated prediction.",
            )
        )
    if missing_tox_context:
        issues.append(
            issue(
                "amp_database",
                DataQualitySeverity.WARNING,
                f"{missing_tox_context} toxicity observations lack cell/model or assay context",
                suggested_fix="Route to curation queue before using toxicity evidence in dossiers.",
            )
        )

    source_coverage["completeness"] = {
        "has_source_url": _ratio(attributed_url, total_records),
        "has_license_or_terms": _ratio(attributed_license, total_records),
        "has_sequence": _ratio(has_sequence, total_records),
        "has_normalized_sequence": _ratio(has_normalized, total_records),
        "has_modification_annotation": _ratio(has_mod, total_records),
        "has_literature_ref": _ratio(has_lit, total_records),
        "has_reported_activity_observation": _ratio(bio_covered, total_records),
        "has_reported_toxicity_observation": _ratio(tox_covered, total_records),
        "has_stability_observation": _ratio(stability_covered, total_records),
        "has_formulation_link": 0.0,
    }

    return {
        "schema": "ampilot_amp_database_audit_v1",
        "db_path": str(db),
        "total_records": total_records,
        "unique_sequences": unique_sequences,
        "observation_counts": {
            "bioactivity": bio_count,
            "toxicity": tox_count,
            "stability": stability_count,
            "evidence_cards": evidence_count,
        },
        "source_registry": source_registry_audit(db),
        "source_coverage": source_coverage,
        "duplicate_clusters": duplicate_clusters,
        "conflicts": conflicts,
        "completeness": source_coverage["completeness"],
        "issues": [item.as_dict() for item in issues],
        "hard_failures": [item.as_dict() for item in issues if item.severity == DataQualitySeverity.BLOCKER],
    }
