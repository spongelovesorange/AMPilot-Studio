from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from amp_select.evidence import build_pipeline_evidence_bundle, validate_evidence_bundle
from amp_select.pipeline import run_pipeline


class EvidenceManifestTestCase(unittest.TestCase):
    def test_evidence_records_are_id_only_and_valid(self) -> None:
        df = pd.DataFrame(
            {
                "seq_id": ["SEQ_001"],
                "target_task": ["metadata-only"],
                "activity_score": [0.6],
                "safety_score": [0.7],
                "stability_score": [0.5],
                "developability_score": [0.55],
                "nearest_identity": [0.2],
                "novelty_adjusted_score": [0.8],
                "red_flag_codes": [""],
                "selection_status": ["Selected"],
                "selected_for_budget": [1],
                "recommended_bucket": ["Balanced"],
                "decision_reason_codes": ["PASS_ACTIVITY_SUPPORT"],
                "selection_reason_codes": ["SELECT_BALANCED_PORTFOLIO"],
                "hemolysis_risk": [0.2],
                "toxicity_risk": [0.2],
                "protease_vulnerability": [0.2],
                "solubility_proxy": [0.7],
                "aggregation_proxy": [0.2],
                "nearest_apd_hit": [""],
                "nearest_dbaasp_hit": [""],
            }
        )
        bundle = build_pipeline_evidence_bundle(
            df,
            input_path="toy_input.csv",
            config_path=None,
            reference_path=None,
        )
        validate_evidence_bundle(bundle.records)
        payload = bundle.to_dict()
        self.assertFalse(payload["raw_sequence_exposed"])
        self.assertGreater(payload["record_count"], 0)
        self.assertNotIn("ACDE", json.dumps(payload))

    def test_pipeline_writes_audit_artifacts(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        input_path = project_root / "examples" / "input_sequences.csv"

        with tempfile.TemporaryDirectory() as tmp_dir:
            outputs = run_pipeline(input_path=input_path, output_dir=tmp_dir, selection_budget_override=2)
            self.assertTrue(Path(outputs["evidence_bundle"]).exists())
            self.assertTrue(Path(outputs["run_manifest"]).exists())
            manifest = json.loads(Path(outputs["run_manifest"]).read_text(encoding="utf-8"))
            evidence = json.loads(Path(outputs["evidence_bundle"]).read_text(encoding="utf-8"))
            self.assertEqual(manifest["task_scope"], "existing_candidate_pool_triage_only")
            self.assertIn("master_table", manifest["outputs"])
            self.assertEqual(evidence["summary"]["candidate_count"], len(pd.read_csv(input_path)))


if __name__ == "__main__":
    unittest.main()
