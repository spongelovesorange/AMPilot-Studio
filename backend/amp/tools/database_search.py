"""Local AMP knowledge-base search utilities.

The first AMP Studio milestone uses repository-local APD/DRAMP/DBAASP JSON
exports. This module keeps the HTTP API and LangGraph evidence node on the same
normalization path.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .evidence_schema import normalize_evidence_record, public_evidence_record
from amp.ingestion.ingest_dbamp import ingest_dbamp_records
from runtime.project_paths import amp_database_root


_CACHE: dict[str, list[dict[str, Any]]] = {"records": []}
_TOKEN_RE = re.compile(r"[A-Za-z0-9_.-]+|[\u4e00-\u9fff]+")


def _read_json_rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        payload = list(payload.values())
    if not isinstance(payload, list):
        return []
    return [row for row in payload if isinstance(row, dict)]


def _sequence_length(sequence: str) -> int:
    return len(re.sub(r"[^A-Za-z]", "", str(sequence or "")))


def _canonical_sequence(sequence: str) -> str:
    return re.sub(r"[^A-Z]", "", str(sequence or "").upper())


def _identity_percent(query: str, subject: str) -> float:
    query = _canonical_sequence(query)
    subject = _canonical_sequence(subject)
    if not query or not subject:
        return 0.0
    matches = sum(1 for a, b in zip(query, subject) if a == b)
    return round(matches / max(len(query), len(subject)) * 100.0, 3)


def _first_text(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        for item in value:
            text = _first_text(item)
            if text:
                return text
    if isinstance(value, dict):
        for item in value.values():
            text = _first_text(item)
            if text:
                return text
    return ""


def _clip(value: Any, max_chars: int = 420) -> str:
    text = str(value or "").strip()
    if len(text) <= max_chars:
        return text
    return text[: max_chars - 1] + "..."


def _apd_targets(row: dict[str, Any]) -> str:
    targets = []
    for item in row.get("bacteria_data", []) or []:
        if not isinstance(item, dict):
            continue
        label = " ".join(str(item.get(k) or "").strip() for k in ("bacterium", "strain") if item.get(k))
        value = item.get("value")
        unit = item.get("unit")
        if label:
            targets.append(f"{label} ({value} {unit})" if value not in (None, "") else label)
        if len(targets) >= 5:
            break
    return "; ".join(targets)


def _dbaasp_sequence(row: dict[str, Any]) -> str:
    top_level = str(row.get("sequence") or "").strip()
    if top_level:
        return top_level
    for chain in row.get("chains", []) or []:
        if isinstance(chain, dict) and chain.get("sequence"):
            return str(chain.get("sequence") or "").strip()
    for monomer in row.get("monomers", []) or []:
        if isinstance(monomer, dict) and monomer.get("sequence"):
            return str(monomer.get("sequence") or "").strip()
    return ""


def _dbaasp_activity(row: dict[str, Any]) -> str:
    parts = []
    for activity in row.get("activities", []) or []:
        if not isinstance(activity, dict):
            continue
        species = str(activity.get("species") or "").strip()
        measure = str(activity.get("measure") or "").strip()
        concentration = str(activity.get("concentration") or "").strip()
        unit = str(activity.get("unit") or "").strip()
        if species or measure:
            parts.append(" ".join(x for x in [species, measure, concentration, unit] if x))
        if len(parts) >= 5:
            break
    return "; ".join(parts)


def _normalize_apd(row: dict[str, Any]) -> dict[str, Any]:
    sequence = str(row.get("sequence") or "").strip().upper()
    source_id = str(row.get("apd_id") or row.get("id") or "").strip()
    target = _apd_targets(row)
    citation = _first_text(row.get("references", []))
    return {
        "source_database": "APD6",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"APD6:{source_id}" if source_id else "",
        "name": _clip(row.get("name", "APD peptide"), 220),
        "sequence": sequence,
        "sequence_length": _sequence_length(sequence),
        "target": _clip(target, 520),
        "claim": _clip(row.get("additional_info") or target or "APD6 peptide record.", 520),
        "citation": _clip(citation, 520),
        "url": str(row.get("url") or "").strip(),
        "activity": target,
        "toxicity": "",
        "evidence_grade": "E2",
    }


def _normalize_dramp(row: dict[str, Any]) -> dict[str, Any]:
    sequence = str(row.get("sequence") or "").strip().upper()
    source_id = str(row.get("dramp_id") or row.get("id") or "").strip()
    citation = str(row.get("pubmed_id") or "").strip()
    if citation and citation.isdigit():
        citation = f"PubMed:{citation}"
    return {
        "source_database": "DRAMP",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"DRAMP:{source_id}" if source_id else "",
        "name": _clip(row.get("name", "DRAMP peptide"), 220),
        "sequence": sequence,
        "sequence_length": int(row.get("length") or _sequence_length(sequence) or 0),
        "target": _clip(row.get("target_organism", ""), 520),
        "claim": _clip(row.get("activity") or row.get("target_organism") or "DRAMP peptide record.", 520),
        "citation": _clip(citation, 260),
        "url": "",
        "activity": _clip(row.get("activity", ""), 520),
        "toxicity": _clip(row.get("cytotoxicity", ""), 420),
        "evidence_grade": "E2",
    }


def _normalize_dbaasp(row: dict[str, Any]) -> dict[str, Any]:
    sequence = _dbaasp_sequence(row).upper()
    source_id = str(row.get("dbaasp_id") or row.get("id") or "").strip()
    activity = _dbaasp_activity(row)
    pmids = [str(x) for x in row.get("pubmed_ids", []) or [] if x]
    return {
        "source_database": "DBAASP",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"DBAASP:{source_id}" if source_id else "",
        "name": _clip(row.get("name", "DBAASP peptide"), 220),
        "sequence": sequence,
        "sequence_length": int(row.get("length") or _sequence_length(sequence) or 0),
        "target": _clip(activity, 520),
        "claim": _clip(activity or "DBAASP peptide assay record.", 520),
        "citation": _clip("PubMed:" + ",".join(pmids), 260) if pmids else "",
        "url": "",
        "activity": _clip(activity, 520),
        "toxicity": "",
        "evidence_grade": "E2",
        "structure_ids": row.get("pdb_ids", []) or [],
    }


def load_local_amp_records() -> list[dict[str, Any]]:
    if _CACHE["records"]:
        return _CACHE["records"]

    base = amp_database_root() / "json"
    records: list[dict[str, Any]] = []
    records.extend(_normalize_apd(row) for row in _read_json_rows(base / "apd_data.json"))
    records.extend(_normalize_dramp(row) for row in _read_json_rows(base / "dramp_integrated_clean.json"))
    records.extend(_normalize_dbaasp(row) for row in _read_json_rows(base / "dbaasp_cleaned_details.json"))
    records.extend(ingest_dbamp_records())
    _CACHE["records"] = [row for row in records if row.get("evidence_id")]
    return _CACHE["records"]


def _tokens(query: str) -> list[str]:
    return [token.lower() for token in _TOKEN_RE.findall(str(query or "")) if len(token.strip()) >= 2]


def _score_record(record: dict[str, Any], tokens: list[str]) -> float:
    if not tokens:
        return 1.0
    name = str(record.get("name", "")).lower()
    source_id = str(record.get("source_id", "")).lower()
    target = str(record.get("target", "")).lower()
    activity = str(record.get("activity", "")).lower()
    claim = str(record.get("claim", "")).lower()
    citation = str(record.get("citation", "")).lower()
    text = " ".join([name, source_id, target, activity, claim, citation])
    score = 0.0
    for token in tokens:
        if token == source_id or token in source_id:
            score += 8.0
        if token in name:
            score += 4.0
        if token in target or token in activity:
            score += 3.0
        if token in claim:
            score += 1.5
        if token in citation:
            score += 1.0
        if token in text:
            score += 0.25
    return score


def public_amp_record(record: dict[str, Any], include_sequence: bool = False) -> dict[str, Any]:
    sequence = str(record.get("sequence") or "").strip()
    public = normalize_evidence_record({
        "evidence_id": record.get("evidence_id", ""),
        "source_type": record.get("source_type", "database"),
        "source_database": record.get("source_database", ""),
        "source_name": record.get("source_database", ""),
        "source_id": record.get("source_id", ""),
        "name": record.get("name", ""),
        "target": record.get("target", ""),
        "claim": record.get("claim", ""),
        "citation": record.get("citation", ""),
        "url": record.get("url", ""),
        "evidence_grade": record.get("evidence_grade", "E2"),
        "license": record.get("license", "database_terms_unknown"),
        "retrieved_at": record.get("retrieved_at", "local_repository_snapshot"),
        "provenance": record.get("provenance", f"{record.get('source_database', 'local')} local JSON normalized record"),
        "sequence_available": bool(sequence),
        "sequence_length": record.get("sequence_length") or _sequence_length(sequence),
        "activity": record.get("activity", ""),
        "toxicity": record.get("toxicity", ""),
        "structure_ids": record.get("structure_ids", []),
    }, default_provenance="local AMP database search")
    if "score" in record:
        public["score"] = record.get("score")
    if include_sequence:
        public["sequence"] = sequence
    return public if include_sequence else public_evidence_record(public)


def search_local_amp_kb(
    query: str,
    limit: int = 20,
    sources: list[str] | None = None,
    include_sequences: bool = False,
) -> list[dict[str, Any]]:
    tokens = _tokens(query)
    wanted = {str(src).strip().lower() for src in sources or [] if str(src).strip()}
    scored: list[tuple[float, dict[str, Any]]] = []
    for record in load_local_amp_records():
        if wanted and str(record.get("source_database", "")).lower() not in wanted:
            continue
        score = _score_record(record, tokens)
        if score <= 0:
            continue
        row = dict(record)
        row["score"] = round(score, 4)
        scored.append((score, row))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [public_amp_record(row, include_sequence=include_sequences) for _, row in scored[: max(1, min(int(limit or 20), 100))]]


def search_by_sequence(sequence: str, limit: int = 10, include_sequences: bool = False) -> list[dict[str, Any]]:
    """Return exact/nearest local AMP database records for a short peptide.

    The function can use raw database sequences internally for matching, but
    follows the same public-record policy as text search unless
    ``include_sequences`` is explicitly requested by an export/internal caller.
    """
    query = _canonical_sequence(sequence)
    if not query:
        return []
    rows: list[tuple[float, dict[str, Any]]] = []
    q_len = max(len(query), 1)
    for record in load_local_amp_records():
        subject = _canonical_sequence(record.get("sequence", ""))
        if not subject:
            continue
        identity = 100.0 if subject == query else _identity_percent(query, subject)
        coverage = round(min(len(query), len(subject)) / q_len * 100.0, 3)
        row = dict(record)
        row["nearest_identity"] = identity
        row["coverage_percent"] = coverage
        row["exact_match"] = subject == query
        row["near_match"] = identity >= 80.0 and coverage >= 70.0
        row["score"] = round(identity + (25.0 if row["exact_match"] else 0.0), 4)
        rows.append((row["score"], row))
    rows.sort(key=lambda item: item[0], reverse=True)
    max_rows = max(1, min(int(limit or 10), 100))
    return [public_amp_record(row, include_sequence=include_sequences) | {
        "nearest_identity": row.get("nearest_identity", 0.0),
        "coverage_percent": row.get("coverage_percent", 0.0),
        "exact_match": row.get("exact_match", False),
        "near_match": row.get("near_match", False),
    } for _, row in rows[:max_rows]]


def find_local_evidence(evidence_id: str, include_sequence: bool = False) -> dict[str, Any] | None:
    needle = str(evidence_id or "").strip().lower()
    if not needle:
        return None
    for record in load_local_amp_records():
        if str(record.get("evidence_id", "")).lower() == needle:
            return public_amp_record(record, include_sequence=include_sequence)
    return None
