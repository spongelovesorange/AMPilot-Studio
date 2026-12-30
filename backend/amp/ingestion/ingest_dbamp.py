from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from runtime.project_paths import amp_database_root, repo_root

DATABASE_ROOT = amp_database_root()
REPO_ROOT = repo_root()
AMP_DATA_DIR = Path(__file__).resolve().parents[1] / "data"
DBAMP_CANDIDATE_DIRS = [
    DATABASE_ROOT / "dbAMP",
    DATABASE_ROOT / "DBAMP",
    DATABASE_ROOT / "json",
    AMP_DATA_DIR / "raw" / "dbamp",
    AMP_DATA_DIR / "processed" / "dbamp",
]
SUPPORTED_SUFFIXES = {".json", ".jsonl", ".csv", ".tsv", ".fasta", ".fa", ".faa"}


def _canonical_sequence(value: Any) -> str:
    return re.sub(r"[^A-Z]", "", str(value or "").upper())


def _source_files() -> list[Path]:
    files: list[Path] = []
    seen_keys: set[tuple[int, int] | str] = set()
    for directory in DBAMP_CANDIDATE_DIRS:
        if not directory.exists():
            continue
        for path in directory.rglob("*"):
            if not path.is_file():
                continue
            if path.name.startswith("._") or path.name == ".DS_Store" or "__MACOSX" in path.parts:
                continue
            if path.suffix.lower() not in SUPPORTED_SUFFIXES or "dbamp" not in path.name.lower():
                continue
            try:
                stat = path.stat()
                key: tuple[int, int] | str = (stat.st_dev, stat.st_ino)
            except OSError:
                key = str(path.resolve()).lower()
            if key in seen_keys:
                continue
            seen_keys.add(key)
            files.append(path)
    rich_metadata_present = any(path.name.lower() == "dbamp3_pepinfo.json" for path in files)
    if rich_metadata_present:
        files = [
            path
            for path in files
            if path.suffix.lower() not in {".fasta", ".fa", ".faa"} or path.name.lower() != "dbamp3.fasta"
        ]
    return sorted(files)


def _read_json(path: Path) -> list[dict[str, Any]]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(payload, dict):
        for key in ("records", "data", "peptides", "entries"):
            if isinstance(payload.get(key), list):
                payload = payload[key]
                break
        else:
            payload = list(payload.values())
    return [row for row in payload if isinstance(row, dict)] if isinstance(payload, list) else []


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    rows = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            row = json.loads(line)
        except Exception:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def _read_table(path: Path) -> list[dict[str, Any]]:
    delimiter = "\t" if path.suffix.lower() == ".tsv" else ","
    with path.open("r", encoding="utf-8", errors="ignore", newline="") as handle:
        return [dict(row) for row in csv.DictReader(handle, delimiter=delimiter)]


def _read_fasta(path: Path) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    header = ""
    seq_parts: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header or seq_parts:
                rows.append({"header": header, "sequence": "".join(seq_parts)})
            header = line[1:].strip()
            seq_parts = []
        else:
            seq_parts.append(line)
    if header or seq_parts:
        rows.append({"header": header, "sequence": "".join(seq_parts)})
    return rows


def _read_rows(path: Path) -> list[dict[str, Any]]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return _read_json(path)
    if suffix == ".jsonl":
        return _read_jsonl(path)
    if suffix in {".csv", ".tsv"}:
        return _read_table(path)
    if suffix in {".fasta", ".fa", ".faa"}:
        return _read_fasta(path)
    return []


def _first(row: dict[str, Any], keys: list[str]) -> str:
    lowered = {str(k).lower(): v for k, v in row.items()}
    for key in keys:
        if key in row and str(row.get(key) or "").strip():
            return str(row.get(key) or "").strip()
        if key.lower() in lowered and str(lowered[key.lower()] or "").strip():
            return str(lowered[key.lower()] or "").strip()
    return ""


def normalize_dbamp_row(row: dict[str, Any], source_path: Path | None = None) -> dict[str, Any] | None:
    sequence = _canonical_sequence(_first(row, ["sequence", "seq", "peptide_sequence", "aa_sequence"]))
    if not sequence:
        return None
    source_id = _first(row, ["dbamp_id", "id", "entry", "accession", "header"]) or f"dbAMP:{hash(sequence) & 0xfffffff:x}"
    target = _first(row, ["target_organism", "target", "targets", "microorganism", "organism"])
    function = _first(row, ["functional_category", "function", "activity", "activity_type", "description"])
    pdb = _first(row, ["pdb", "pdb_id", "pdb_ids"])
    uniprot = _first(row, ["uniprot", "uniprot_id", "uniprot_accession"])
    source_organism = _first(row, ["source_organism", "source", "organism"])
    structure = _first(row, ["structure_annotation", "structure", "secondary_structure", "esmfold", "contact_map"])
    if pdb and not structure:
        structure = f"PDB:{pdb}"
    interaction = _first(row, ["interaction", "amp_target_interaction", "target_interaction", "docking"])
    url = _first(row, ["url", "link"]) or f"https://ycclab.cuhk.edu.cn/dbAMP/search.php?id={source_id}"
    evidence_grade = "E4" if source_id.upper().startswith("DBAMP_G") else "E2"
    claim_bits = [bit for bit in [function, f"targets: {target}" if target else "", "dbAMP 3.0 peptide metadata record"] if bit]
    return {
        "source_database": "dbAMP",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"dbAMP:{source_id}",
        "name": _first(row, ["name", "peptide_name", "header"]) or "dbAMP peptide",
        "sequence": sequence,
        "sequence_length": len(sequence),
        "source_organism": source_organism,
        "uniprot": uniprot,
        "pdb": pdb,
        "target": target,
        "target_contexts": target,
        "activity_labels": function or ("antimicrobial target metadata" if target else ""),
        "claim": "; ".join(claim_bits[:2]),
        "citation": _first(row, ["reference", "citation", "pmid", "doi"]),
        "url": url,
        "activity": function,
        "toxicity": _first(row, ["hemolysis", "toxicity", "cytotoxicity"]),
        "structure_annotation": structure,
        "interaction": interaction,
        "contact_map": _first(row, ["contact_map", "contactmap"]),
        "evidence_grade": evidence_grade,
        "license": _first(row, ["license"]) or "dbAMP_terms_unknown",
        "retrieved_at": _first(row, ["retrieved_at"]) or "local_dbamp_3_0_2024_snapshot",
        "provenance": f"dbAMP local file: {source_path.name if source_path else 'unknown'}",
    }


def ingest_dbamp_records(limit: int | None = None) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for path in _source_files():
        for row in _read_rows(path):
            normalized = normalize_dbamp_row(row, path)
            if normalized:
                records.append(normalized)
            if limit and len(records) >= limit:
                return records
    return records


def audit_dbamp_import() -> dict[str, Any]:
    files = _source_files()
    records = ingest_dbamp_records()
    if not files:
        return {
            "source": "dbAMP",
            "status": "absent",
            "records": 0,
            "files": [],
            "reason": "No dbAMP JSON/CSV/TSV/FASTA files found in configured local data paths.",
            "required_fields": ["sequence", "functional_category", "target_organism", "interaction", "structure_annotation"],
        }
    seqs = [row.get("sequence", "") for row in records if row.get("sequence")]
    duplicate_rows = sum(count - 1 for count in Counter(seqs).values() if count > 1)
    field_coverage = {
        field: round(sum(1 for row in records if str(row.get(field) or "").strip()) / max(len(records), 1), 4)
        for field in ["target", "activity", "toxicity", "structure_annotation", "interaction", "contact_map", "citation"]
    }
    return {
        "source": "dbAMP",
        "status": "loaded" if records else "files_found_no_records",
        "records": len(records),
        "files": [str(path.relative_to(REPO_ROOT)) for path in files],
        "sequence_records": len(seqs),
        "duplicate_sequence_rows": duplicate_rows,
        "duplicate_rate": round(duplicate_rows / max(len(seqs), 1), 4),
        "field_coverage": field_coverage,
    }


def ingest_dbamp_preview(limit: int = 20) -> dict[str, Any]:
    return {"audit": audit_dbamp_import(), "records": ingest_dbamp_records(limit=limit)}
