"""Data-quality audit for the AMP explorer catalog snapshot -- the schema
`read_amp_record`/`search_evidence(collection="amp")` actually serve from in
production. Regression coverage for two real bugs found while building this:
the legacy audit pointed at a database path/schema the running app never
reads (always a false 'index missing' blocker), and an early version of this
replacement divided a completeness ratio by the wrong denominator, producing
an unbounded readiness score above 1.0.
"""
from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from amp.data_quality.amp_catalog_audit import audit_amp_catalog, _match_registry
from amp.data_quality.report_writer import run_data_audit, _score_from_audits, _num


def _build_catalog(path: Path, rows: list[dict]):
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
    conn.execute("CREATE TABLE peptides(id INTEGER PRIMARY KEY,accession TEXT UNIQUE,sequence TEXT UNIQUE,length INTEGER,wet INTEGER,mw REAL,charge REAL,gravy REAL,nmic INTEGER,min_mic REAL,min_org TEXT,norg INTEGER,hc50 REAL,ti REAL,name TEXT,mask INTEGER,generated INTEGER,computational INTEGER,search_text TEXT,row_json TEXT,detail_json TEXT)")
    conn.execute("CREATE TABLE targets(peptide_id INTEGER, organism TEXT)")
    for i, row in enumerate(rows):
        conn.execute(
            "INSERT INTO peptides (accession, sequence, name, detail_json) VALUES (?,?,?,?)",
            (row.get("accession", f"ACC-{i}"), row["sequence"], row.get("name", ""), json.dumps(row.get("detail", {}))),
        )
    conn.commit(); conn.close()


def _fixture(tmp_path):
    rows = [
        {"accession": "A1", "sequence": "GIGKFLKKAKKFGKAFVKILKK", "name": "candidate-x",
         "detail": {"refs": [{"t": "db", "tier": 0, "db": "DBAASP", "id": "1"}],
                    "mic": [{"org": "E. coli", "uM": 12.0, "unit": "µM"}], "hem": [{"pct": 3.0}]}},
        {"accession": "A2", "sequence": "KWKLFKKIEKVGQNIRDGIIKAG", "name": "candidate-y",
         "detail": {"refs": [{"t": "doi", "label": "doi:10.1/x"}], "mic": [{"org": "S. aureus", "raw": "10"}]}},  # missing unit/uM
        {"accession": "A3", "sequence": "AAAXAAAAAAAAAAAAAAAAAAA", "name": "candidate-x",  # invalid residue + duplicate name with different sequence
         "detail": {"refs": []}},
        {"accession": "A4", "sequence": "MSDSEVNQEAKPEVKPEVKPETH", "name": "candidate-z",
         "detail": {"refs": [{"t": "db", "tier": 0, "db": "APD"}]}},  # tests registry name-prefix match (APD/APD3/APD6)
    ]
    path = tmp_path / "catalog.sqlite"
    _build_catalog(path, rows)
    return path


def test_catalog_audit_computes_real_ratios_from_actual_rows(tmp_path):
    result = audit_amp_catalog(_fixture(tmp_path))
    assert result["total_records"] == 4
    assert result["unique_sequences"] == 4
    completeness = result["completeness"]
    assert completeness["has_reference"] == 0.75          # 3 of 4 have any refs
    assert completeness["has_primary_database_reference"] == 0.5   # A1, A4
    assert completeness["has_paper_or_doi_reference"] == 0.25      # A2
    assert completeness["has_normalized_sequence"] == "not_tracked_in_this_schema"
    assert completeness["has_stability_observation"] == "not_tracked_in_this_schema"
    # DBAASP and APD are both registered with a known license; A1 and A4 count.
    assert completeness["has_license_or_terms"] == 0.5


def test_catalog_audit_flags_invalid_residues_missing_units_and_duplicate_names(tmp_path):
    result = audit_amp_catalog(_fixture(tmp_path))
    assert [r["accession"] for r in result["conflicts"]["invalid_residue_records"]] == ["A3"]
    assert [r["accession"] for r in result["conflicts"]["observation_missing_unit"]] == ["A2"]
    clusters = result["duplicate_clusters"]["same_amp_name_different_sequences"]
    assert clusters and clusters[0]["name"] == "candidate-x" and clusters[0]["sequence_count"] == 2
    messages = [i["message"] for i in result["issues"]]
    assert any("non-standard residue" in m for m in messages)
    assert any("lack a usable unit" in m for m in messages)
    assert any("map to more than one sequence" in m for m in messages)
    assert not result["hard_failures"]  # these are error/warning severity, not release blockers


def test_catalog_audit_missing_file_is_a_hard_failure_not_a_silent_zero():
    result = audit_amp_catalog("/nonexistent/catalog.sqlite")
    assert "total_records" not in result  # absent, never fabricated as a misleading 0
    assert result["hard_failures"] and "missing" in result["hard_failures"][0]["message"]


def test_source_registry_name_matching_is_precise_not_a_loose_substring():
    from amp.datahub.source_registry import source_registry
    registry = source_registry()
    by_name = {entry.name.strip().lower(): sid for sid, entry in registry.items()}
    match = lambda name: _match_registry(name, registry, by_name)
    assert match("DBAASP") == "dbaasp"          # exact display-name match
    assert match("APD") == "apd"                # prefix match against "APD/APD3/APD6"
    assert match("dramp") == "dramp"             # exact source_id match, case-insensitive
    assert match("Hemolytik") == "hemolytik" and match("Hemolytik2") == "hemolytik2"  # must not conflate the two
    assert match("YADAMP") == "yadamp"
    assert match("totally-unknown-source") is None
    assert match("A") is None  # a short, coincidental prefix must not false-match a longer name


def test_readiness_score_stays_bounded_after_the_wrong_denominator_fix(tmp_path):
    """Regression: has_license_or_terms was once computed as count/1 instead
    of count/total_records, which alone pushed the overall score past 1.0.
    """
    amp = audit_amp_catalog(_fixture(tmp_path))
    literature = {"claim_cards": [], "literature_records": [], "answerability": {}, "hard_failures": []}
    formulation = {"coverage_matrix": {"summary": {}}, "record_count": 0, "hard_failures": []}
    score = _score_from_audits(amp, literature, formulation)
    assert 0.0 <= score <= 1.0
    assert _num("not_tracked_in_this_schema", default=0.25) == 0.25
    assert _num(0.6) == 0.6


def test_run_data_audit_prefers_the_real_explorer_snapshot_when_present(tmp_path, monkeypatch):
    """report_writer must check the same snapshot prepare_amp_database()
    itself already prefers, not always fall back to the legacy ingestion
    index path -- otherwise every snapshot-based deployment gets a false
    'AMP SQLite index missing' blocker for a file the app never reads.
    """
    import amp.data_quality.report_writer as report_writer
    explorer_root = tmp_path / "amp_database"
    (explorer_root / "explorer").mkdir(parents=True)
    _build_catalog(explorer_root / "explorer" / "catalog.sqlite", [
        {"accession": "A1", "sequence": "GIGKFLKKAKKFGKAFVKILKK", "name": "x",
         "detail": {"refs": [{"t": "db", "tier": 0, "db": "DBAASP"}], "mic": [{"uM": 1.0, "unit": "µM"}]}},
    ])
    monkeypatch.setattr(report_writer, "amp_database_root", lambda: explorer_root)
    monkeypatch.setattr(report_writer, "runtime_root", lambda: tmp_path / "runtime")
    (tmp_path / "runtime" / "knowledge").mkdir(parents=True)
    (tmp_path / "runtime" / "knowledge" / "literature_metadata_manifest.json").write_text("[]")
    (tmp_path / "runtime" / "formulation").mkdir(parents=True)
    (tmp_path / "runtime" / "formulation" / "formulation_evidence.json").write_text("[]")
    report = run_data_audit(out=tmp_path / "report.json")
    assert report["amp_records"] == 1
    saved = json.loads((tmp_path / "runtime" / "data_preparation" / "reports" / "amp_audit.json").read_text())
    assert saved["schema"] == "ampilot_amp_catalog_audit_v1"
    assert not any("index missing" in f.get("message", "") for f in report["hard_failures"])
