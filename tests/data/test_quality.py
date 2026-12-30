from __future__ import annotations

import json
import sqlite3
from amp.data_quality.amp_audit import audit_amp_database
from amp.data_quality.release_manifest import write_data_release
from amp.data_quality.schemas import DataQualityIssue, DataQualitySeverity, DataReleaseFile
from amp.data_quality.validators import (
    contains_sop_like_text,
    validate_claim_card,
    validate_formulation_evidence_card,
)
from pathlib import Path


def test_quality_issue_serializes_schema_contract():
    issue = DataQualityIssue(
        issue_id="dq_test",
        severity=DataQualitySeverity.WARNING,
        dataset="knowledge",
        message="ClaimCard needs human review",
    )
    payload = issue.as_dict()
    assert payload["severity"] == "warning"
    assert payload["dataset"] == "knowledge"
    assert payload["created_at"]


def test_release_file_has_checksum_fields():
    item = DataReleaseFile(path="/tmp/example.json", sha256="a" * 64, bytes=10, source_stage="quality_report")
    assert item.as_dict()["source_stage"] == "quality_report"


def test_evidence_without_source_and_sop_like_formulation_fail():
    issues = validate_formulation_evidence_card(
        {
            "evidence_id": "bad",
            "claim": "Prepare a formulation with exact temperature and time.",
            "source_name": "",
            "source_url": "",
            "limitation": "",
            "use_in_decision": "",
        }
    )
    assert any(item.severity == "blocker" for item in issues)
    assert any("SOP-like" in item.message for item in issues)


def test_claim_without_limitation_fails():
    issues = validate_claim_card(
        {
            "claim_id": "c1",
            "claim_text": "A source-backed caveat.",
            "source_name": "fixture",
            "source_url": "https://example.test",
            "citation": "Fixture",
            "limitations": [],
        }
    )
    assert any(item.severity == "blocker" and "limitation" in item.message for item in issues)


def test_sop_detector_does_not_false_positive_on_ratio_substrings():
    text = "Literature metadata discusses preparation, characterization, and regeneration as citation context only."
    assert not contains_sop_like_text(text)
    assert contains_sop_like_text("Use exact ratio and exact time.")


def _make_db(path: Path) -> None:
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE amp_records (
            internal_id TEXT PRIMARY KEY,
            sequence_hash TEXT,
            canonical_sequence TEXT,
            display_sequence TEXT,
            name TEXT,
            length INTEGER,
            source_organism TEXT,
            source_databases TEXT,
            activity_labels TEXT,
            target_contexts TEXT,
            net_charge REAL,
            hydrophobicity REAL,
            kr_fraction REAL,
            cys_count INTEGER,
            has_bioactivity_data INTEGER DEFAULT 0,
            has_toxicity_data INTEGER DEFAULT 0,
            has_stability_data INTEGER DEFAULT 0,
            has_structure INTEGER DEFAULT 0,
            updated_at TEXT,
            record_json TEXT NOT NULL
        );
        CREATE TABLE source_attributions (
            internal_id TEXT,
            source_id TEXT,
            source_record_id TEXT,
            attribution_json TEXT NOT NULL
        );
        CREATE TABLE bioactivities (bioactivity_id TEXT PRIMARY KEY, record_json TEXT NOT NULL);
        CREATE TABLE toxicities (toxicity_id TEXT PRIMARY KEY, record_json TEXT NOT NULL);
        CREATE TABLE stabilities (stability_id TEXT PRIMARY KEY, record_json TEXT NOT NULL);
        CREATE TABLE evidence_cards (evidence_id TEXT PRIMARY KEY, record_json TEXT NOT NULL);
        """
    )
    rows = [
        ("a1", "hash1", "ACD", "AmpX", {"normalized_sequence": "ACD", "modifications": ["amidated"], "literature_refs": ["r1"]}),
        ("a2", "hash1", "ACD", "AmpX", {"normalized_sequence": "ACD", "modifications": [], "literature_refs": []}),
        ("a3", "hash2", "ACE", "AmpX", {"normalized_sequence": "ACE", "modifications": [], "literature_refs": []}),
    ]
    for internal_id, seq_hash, seq, name, payload in rows:
        conn.execute(
            "INSERT INTO amp_records (internal_id, sequence_hash, canonical_sequence, name, record_json) VALUES (?, ?, ?, ?, ?)",
            (internal_id, seq_hash, seq, name, json.dumps(payload)),
        )
        conn.execute(
            "INSERT INTO source_attributions VALUES (?, ?, ?, ?)",
            (
                internal_id,
                "fixture",
                "SRC1" if internal_id != "a3" else "SRC2",
                json.dumps({"source_url": "https://example.test", "license": "fixture", "retrieved_at": "2026-01-01T00:00:00Z"}),
            ),
        )
    conn.commit()
    conn.close()


def test_amp_audit_detects_duplicate_variant_signals(tmp_path):
    db = tmp_path / "amp.sqlite"
    _make_db(db)
    report = audit_amp_database(db)
    assert report["total_records"] == 3
    assert report["unique_sequences"] == 2
    assert report["duplicate_clusters"]["same_sequence_hash_different_modifications"]
    assert report["duplicate_clusters"]["same_amp_name_different_sequences"]


def _write(path: Path, text: str = "{}") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _seed_runtime(root: Path, readiness_score: float) -> dict[str, Path]:
    report = {
        "readiness_score": readiness_score,
        "hard_failures": [],
        "warnings": [],
    }
    files = {
        "amp_db": _write(root / "amp_data/indexes/amp_datahub.sqlite", "sqlite-fixture"),
        "knowledge": _write(root / "knowledge/literature_metadata_manifest.json"),
        "formulation": _write(root / "formulation/formulation_evidence.json", "[]"),
        "quality": _write(root / "data_preparation/reports/data_readiness_report.json", json.dumps(report)),
    }
    for rel in [
        "data_preparation/manifest.json",
        "knowledge/literature_records.jsonl",
        "knowledge/claim_cards.jsonl",
        "knowledge/knowledge_answerability_report.json",
        "formulation/formulation_coverage_matrix.json",
        "data_preparation/reports/amp_source_coverage.json",
        "data_preparation/reports/source_registry_audit.json",
        "data_preparation/reports/literature_audit.json",
        "data_preparation/reports/formulation_audit.json",
        "data_preparation/reports/amp_duplicate_clusters.json",
        "data_preparation/reports/amp_conflicts.json",
    ]:
        _write(root / rel)
    return files


def test_release_manifest_writes_checksums_and_blocks_low_readiness(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path))
    files = _seed_runtime(tmp_path, 0.8)
    result = write_data_release(
        release_name="fixture-v1",
        amp_db=files["amp_db"],
        knowledge_manifest=files["knowledge"],
        formulation_evidence=files["formulation"],
        quality_report=files["quality"],
    )
    assert result["release_allowed"] is True
    assert Path(result["checksums_path"]).exists()

    low_files = _seed_runtime(tmp_path, 0.2)
    blocked = write_data_release(
        release_name="fixture-blocked",
        amp_db=low_files["amp_db"],
        knowledge_manifest=low_files["knowledge"],
        formulation_evidence=low_files["formulation"],
        quality_report=low_files["quality"],
    )
    assert blocked["release_allowed"] is False
    allowed = write_data_release(
        release_name="fixture-low-allowed",
        amp_db=low_files["amp_db"],
        knowledge_manifest=low_files["knowledge"],
        formulation_evidence=low_files["formulation"],
        quality_report=low_files["quality"],
        allow_low_readiness=True,
    )
    assert allowed["release_allowed"] is True
