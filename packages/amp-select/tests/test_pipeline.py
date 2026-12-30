from __future__ import annotations

import tempfile
import unittest
import json
from pathlib import Path

import pandas as pd

from amp_select.pipeline import run_pipeline


class PipelineTestCase(unittest.TestCase):
    def test_pipeline_generates_master_and_cards(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        input_path = project_root / "examples" / "input_sequences.csv"
        reference_path = project_root / "examples" / "reference_amp_library.csv"

        with tempfile.TemporaryDirectory() as tmp_dir:
            outputs = run_pipeline(
                input_path=input_path,
                output_dir=tmp_dir,
                reference_path=reference_path,
            )

            master = pd.read_csv(outputs["master_table"])
            cards = pd.read_csv(outputs["candidate_cards"])
            cluster_summary = pd.read_csv(outputs["cluster_summary"])
            backups = pd.read_csv(outputs["backup_candidates"])
            human_review_packet = json.loads(Path(outputs["human_review_packet_json"]).read_text(encoding="utf-8"))
            evidence_bundle = json.loads(Path(outputs["evidence_bundle"]).read_text(encoding="utf-8"))
            run_manifest = json.loads(Path(outputs["run_manifest"]).read_text(encoding="utf-8"))

            self.assertIn("activity_score", master.columns)
            self.assertIn("recommended_bucket", master.columns)
            self.assertIn("evidence_grade", master.columns)
            self.assertIn("human_review_required", master.columns)
            self.assertIn("selection_status", master.columns)
            self.assertIn("why_not_selected", master.columns)
            self.assertIn("cluster_role", master.columns)
            self.assertTrue((master["tier"] == "Tier 0").any())
            self.assertTrue(len(cards) > 0)
            self.assertNotIn("sequence", cards.columns)
            self.assertNotIn("sequence", backups.columns)
            self.assertIn("evidence_grade", cards.columns)
            self.assertIn("human_review_required", cards.columns)
            self.assertIn("confidence_band", cards.columns)
            self.assertIn("replacement_if_removed", cards.columns)
            self.assertIn("cluster_summary_note", cluster_summary.columns)
            self.assertIn("promotion_trigger", backups.columns)
            self.assertTrue({"Balanced", "Safety-First", "Novelty-First", "Diversity-Representative"} & set(cards["recommended_bucket"]))
            self.assertFalse(evidence_bundle["raw_sequence_exposed"])
            self.assertGreater(evidence_bundle["record_count"], 0)
            self.assertFalse(human_review_packet["raw_sequence_exposed"])
            self.assertIn("portfolio_metrics", json.loads(Path(outputs["batch_summary"]).read_text(encoding="utf-8")))
            self.assertIn("candidate_cards", run_manifest["outputs"])
            self.assertIn("human_review_packet_json", run_manifest["outputs"])
            self.assertFalse(run_manifest["safety"]["raw_sequence_allowed_in_candidate_cards"])


if __name__ == "__main__":
    unittest.main()
