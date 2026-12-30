from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class ValidationRunnerTestCase(unittest.TestCase):
    def test_system_level_runner_creates_outputs(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        manifest_path = project_root / "benchmarks" / "manifests" / "system_level.yaml"

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "validation_run"
            subprocess.run(
                [
                    sys.executable,
                    "scripts/run_validation.py",
                    "--manifest",
                    str(manifest_path),
                    "--output",
                    str(output_dir),
                ],
                cwd=project_root,
                check=True,
            )

            self.assertTrue((output_dir / "summary.md").exists())
            self.assertTrue((output_dir / "metrics.json").exists())
            self.assertTrue((output_dir / "ablation_metrics.json").exists())
            self.assertTrue((output_dir / "predictions_main.csv").exists())
            self.assertTrue((output_dir / "predictions_baselines.csv").exists())
            self.assertTrue((output_dir / "predictions_ablations.csv").exists())
            self.assertTrue((output_dir / "resolved_config_full.yaml").exists())
            self.assertTrue((output_dir / "resolved_config_no_safety.yaml").exists())
            summary_text = (output_dir / "summary.md").read_text(encoding="utf-8")
            self.assertIn("Archetype Allocation Baseline", summary_text)
            self.assertIn("Archetype Selection Shift", summary_text)
            self.assertIn("Budget Fill Summary", summary_text)
            self.assertIn("Budget Protection Summary", summary_text)

    def test_amp_vs_nonamp_runner_creates_outputs(self) -> None:
        project_root = Path(__file__).resolve().parent.parent
        manifest_path = project_root / "benchmarks" / "manifests" / "amp_vs_nonamp.yaml"

        with tempfile.TemporaryDirectory() as tmp_dir:
            output_dir = Path(tmp_dir) / "validation_run"
            subprocess.run(
                [
                    sys.executable,
                    "scripts/run_validation.py",
                    "--manifest",
                    str(manifest_path),
                    "--output",
                    str(output_dir),
                ],
                cwd=project_root,
                check=True,
            )

            self.assertTrue((output_dir / "summary.md").exists())
            self.assertTrue((output_dir / "metrics.json").exists())
            self.assertTrue((output_dir / "predictions_main.csv").exists())


if __name__ == "__main__":
    unittest.main()
