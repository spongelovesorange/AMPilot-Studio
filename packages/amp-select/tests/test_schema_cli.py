from __future__ import annotations

import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

from amp_select.schema import SchemaValidationError, validate_input_table


class SchemaCliTestCase(unittest.TestCase):
    def test_input_schema_rejects_duplicate_candidate_ids(self) -> None:
        df = pd.DataFrame(
            {
                "seq_id": ["SEQ_001", "SEQ_001"],
                "sequence": ["OPAQUE_A", "OPAQUE_B"],
            }
        )
        with self.assertRaises(SchemaValidationError):
            validate_input_table(df)

    def test_cli_validate_reports_missing_required_columns(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "bad_input.csv"
            input_path.write_text("seq_id\nSEQ_001\n", encoding="utf-8")
            result = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "amp_select.cli",
                    "validate",
                    "--input",
                    str(input_path),
                ],
                cwd=project_root,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 2)
            self.assertIn("Validation error", result.stderr)

    def test_cli_run_writes_id_only_candidate_cards(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp_dir:
            input_path = Path(tmp_dir) / "toy_input.csv"
            with input_path.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.DictWriter(handle, fieldnames=["seq_id", "sequence", "target_task"])
                writer.writeheader()
                writer.writerow({"seq_id": "SEQ_001", "sequence": "ACDEFGHIK", "target_task": "metadata-only"})
                writer.writerow({"seq_id": "SEQ_002", "sequence": "LMNPQRSTV", "target_task": "metadata-only"})

            output_dir = Path(tmp_dir) / "outputs"
            subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "amp_select.cli",
                    "run",
                    "--input",
                    str(input_path),
                    "--output-dir",
                    str(output_dir),
                    "--budget",
                    "1",
                ],
                cwd=project_root,
                check=True,
                capture_output=True,
                text=True,
            )

            cards = pd.read_csv(output_dir / "wetlab_candidate_cards.csv")
            backups = pd.read_csv(output_dir / "top_backup_candidates.csv")
            self.assertNotIn("sequence", cards.columns)
            self.assertNotIn("sequence", backups.columns)
            self.assertTrue((output_dir / "sequence_level_master_table.csv").exists())
            self.assertTrue((output_dir / "human_review_packet.md").exists())


if __name__ == "__main__":
    unittest.main()
