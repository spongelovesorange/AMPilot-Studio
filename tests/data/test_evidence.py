from __future__ import annotations

import json
import os
import random
import tempfile
import unittest
from unittest.mock import patch


from amp.ingestion.ingest_dbamp import audit_dbamp_import
from amp.tools.evidence_schema import audit_evidence_records, validate_evidence_record
from amp.tools.literature_mcp import extract_amp_claims, search_literature_all
from amp.tools.predictor_quality import evaluate_predictor_readiness
from amp.tools.predictor_training import collect_labelled_rows, train_predictor_baselines
from amp.tools.unit_normalization import assay_condition_match, normalize_concentration


class DataTrustAndLiteratureTestCase(unittest.TestCase):

    def test_unit_normalization_converts_ug_ml_to_um_and_marks_zone_uncomparable(self) -> None:
        converted = normalize_concentration("10", "ug/mL", molecular_weight_da=1000.0, assay_type="MIC")
        zone = normalize_concentration("12", "mm", assay_type="MIC")

        self.assertTrue(converted["comparable"])
        self.assertEqual(converted["normalized_value_uM"], 10.0)
        self.assertFalse(zone["comparable"])
        self.assertEqual(zone["reason"], "zone_of_inhibition_not_concentration")

    def test_assay_condition_match_marks_missing_or_mismatched_fields(self) -> None:
        result = assay_condition_match(
            {"target_species": "safe model", "assay_type": "MIC", "medium": "MHB"},
            {"target_species": "safe model", "assay_type": "MIC", "medium": "LB"},
        )
        self.assertFalse(result["comparable"])
        self.assertIn("medium", result["mismatched"])
        self.assertIn("target_strain", result["missing"])


    def test_evidence_schema_requires_provenance_contract(self) -> None:
        bad = validate_evidence_record({"source_name": "demo"})
        self.assertFalse(bad["valid"])
        self.assertIn("source_url", bad["missing_fields"])
        good = audit_evidence_records(
            [
                {
                    "evidence_id": "EVIDENCE_001",
                    "source_type": "paper",
                    "source_name": "demo",
                    "source_url": "https://example.test",
                    "license": "metadata-only",
                    "retrieved_at": "2026-05-16T00:00:00Z",
                    "provenance": "unit test",
                    "claim": "metadata claim",
                    "evidence_grade": "E5",
                }
            ]
        )
        self.assertTrue(good["quality_gate_passed"])

    def test_claim_extraction_is_fixed_json_schema(self) -> None:
        claims = extract_amp_claims(
            "The antimicrobial peptide record reported MIC 8 uM in a screening assay. Hemolysis was also discussed.",
            {"title": "Metadata-only test source", "pmid": "123", "year": "2026", "source_url": "https://pubmed.test/123"},
        )
        self.assertGreaterEqual(len(claims), 1)
        first = claims[0]
        for key in ["peptide_name", "target_species", "assay_type", "value", "unit", "condition", "claim", "source", "evidence_grade", "confidence", "source_url", "provenance"]:
            self.assertIn(key, first)
        self.assertEqual(first["source"]["pmid"], "123")

    def test_literature_all_dedupes_and_audits_claims(self) -> None:
        paper = {
            "source_name": "PubMed",
            "title": "demo AMP MIC paper",
            "pmid": "123",
            "year": "2026",
            "abstract": "An antimicrobial peptide metadata record reports MIC 4 uM against Escherichia coli.",
            "source_url": "https://pubmed.test/123",
            "license": "metadata-only",
            "retrieved_at": "2026-05-16T00:00:00Z",
            "provenance": "unit test",
        }
        with patch("amp.tools.literature_mcp.search_pubmed", return_value=[paper]):
            result = search_literature_all("AMP MIC metadata", max_results=3, sources=["pubmed"])
        self.assertEqual(result["schema"], "amp_literature_search_v1")
        self.assertEqual(len(result["papers"]), 1)
        self.assertGreaterEqual(len(result["claims"]), 1)
        self.assertTrue(result["audit"]["quality_gate_passed"])








    def test_dbamp_audit_reports_absent_or_loaded_state(self) -> None:
        audit = audit_dbamp_import()
        self.assertIn(audit["status"], {"absent", "loaded", "files_found_no_records"})
        self.assertEqual(audit["source"], "dbAMP")

    def test_predictor_training_baseline_uses_local_labels_without_raw_sequence_report(self) -> None:
        records = []
        rng = random.Random(174)
        for idx in range(12):
            records.append(
                {
                    "evidence_id": f"SRC_{idx:03d}",
                    "source_database": "DBAASP",
                    "sequence": "".join(rng.choices("ACDEFGHIKLMNPQRSTVWY", k=12 + idx)),
                    "activity": f"metadata MIC {idx + 1} uM",
                }
            )
        labelled = collect_labelled_rows("mic_regressor", records)
        self.assertGreaterEqual(len(labelled), 10)
        with tempfile.TemporaryDirectory() as tmpdir:
            report = train_predictor_baselines(records=records, output_dir=tmpdir, min_rows=6, max_rows_per_task=20)
        self.assertEqual(report["schema"], "amp_predictor_training_report_v1")
        self.assertFalse(report["raw_sequences_in_report"])
        self.assertTrue(any(row["task_key"] == "mic_regressor" and row["status"] == "trained" for row in report["tasks"]))


    def test_predictor_readiness_is_explicit_about_blockers(self) -> None:
        readiness = evaluate_predictor_readiness()
        self.assertEqual(readiness["schema"], "amp_predictor_readiness_v1")
        self.assertIn("blockers", readiness)
