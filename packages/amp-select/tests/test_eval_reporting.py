from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from amp_select.eval.rag_eval import evaluate_evidence_bundle
from amp_select.eval.replay_benchmark import run_replay_benchmark
from amp_select.pipeline import run_pipeline


class EvalReportingTestCase(unittest.TestCase):
    def test_rag_eval_reports_missing_provenance_without_sequences(self) -> None:
        metrics = evaluate_evidence_bundle(
            {
                "records": [
                    {
                        "evidence_id": "SEQ_001:provenance:001",
                        "seq_id": "SEQ_001",
                        "claim_type": "provenance",
                        "claim": "Candidate SEQ_001 was provided in the input candidate table.",
                        "source_name": "user_upload",
                        "source_url": "local://input",
                        "source_license": "user_provided",
                        "retrieval_date": "2026-05-10",
                        "evidence_strength": "direct",
                        "supports_or_contradicts": "neutral",
                        "used_by_score": False,
                        "raw_sequence_exposed": False,
                    },
                    {
                        "evidence_id": "SEQ_001:safety:002",
                        "seq_id": "SEQ_001",
                        "claim_type": "safety",
                        "claim": "Candidate SEQ_001 has a risk flag requiring review.",
                        "source_name": "",
                        "source_url": "",
                        "source_license": "",
                        "retrieval_date": "",
                        "evidence_strength": "conflicting",
                        "supports_or_contradicts": "contradicts",
                        "used_by_score": True,
                        "raw_sequence_exposed": False,
                    },
                ]
            },
            expected_candidate_ids=["SEQ_001"],
        )
        self.assertEqual(metrics["candidate_count"], 1)
        self.assertEqual(metrics["expected_candidate_coverage"], 1.0)
        self.assertGreater(metrics["license_missing_rate"], 0)
        self.assertGreater(metrics["unsupported_claim_rate"], 0)
        self.assertFalse(metrics["raw_sequence_exposed"])

    def test_pipeline_writes_id_only_human_review_packet(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        input_path = project_root / "examples" / "input_sequences.csv"

        with tempfile.TemporaryDirectory() as tmp_dir:
            outputs = run_pipeline(input_path=input_path, output_dir=tmp_dir, selection_budget_override=2)
            packet_json = Path(outputs["human_review_packet_json"])
            packet_md = Path(outputs["human_review_packet_md"])
            packet = json.loads(packet_json.read_text(encoding="utf-8"))
            text = packet_md.read_text(encoding="utf-8")

            self.assertTrue(packet_json.exists())
            self.assertTrue(packet_md.exists())
            self.assertFalse(packet["raw_sequence_exposed"])
            self.assertNotIn("sequence", json.dumps(packet["selected_candidates"]))
            self.assertIn("selected_count", packet["pi_summary"])
            self.assertIn("Evidence citation coverage", text)

    def test_replay_benchmark_writes_id_only_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "toy_input.csv"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=["seq_id", "sequence", "target_task", "known_useful", "known_high_risk"],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "seq_id": "SEQ_001",
                        "sequence": "ACDEFGHIKLMN",
                        "target_task": "metadata-only",
                        "known_useful": 1,
                        "known_high_risk": 0,
                    }
                )
                writer.writerow(
                    {
                        "seq_id": "SEQ_002",
                        "sequence": "KLMNPQRSTVWY",
                        "target_task": "metadata-only",
                        "known_useful": 0,
                        "known_high_risk": 0,
                    }
                )
                writer.writerow(
                    {
                        "seq_id": "SEQ_003",
                        "sequence": "GHIKLMNPQRST",
                        "target_task": "metadata-only",
                        "known_useful": 0,
                        "known_high_risk": 1,
                    }
                )

            outputs = run_replay_benchmark(
                input_path=input_path,
                output_dir=Path(tmp_dir) / "replay",
                budget=1,
                positive_label_column="known_useful",
                high_risk_label_column="known_high_risk",
                seed=7,
            )
            metrics = json.loads(Path(outputs["replay_metrics"]).read_text(encoding="utf-8"))
            summary = Path(outputs["replay_summary"]).read_text(encoding="utf-8")

            self.assertFalse(metrics["raw_sequence_exposed"])
            self.assertIn("amp_select_metrics", metrics)
            self.assertIn("selected_useful_hit_rate", metrics["amp_select_metrics"])
            self.assertIn("selected_high_risk_admission_rate", metrics["amp_select_metrics"])
            self.assertEqual(len(metrics["baselines"]), 3)
            self.assertNotIn("ACDEFGHIKLMN", json.dumps(metrics))
            self.assertNotIn("ACDEFGHIKLMN", summary)
            self.assertTrue(Path(outputs["pipeline_output_dir"]).exists())


if __name__ == "__main__":
    unittest.main()
