from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from amp.tools.external_model_adapters import (
    _parse_macrel_outputs,
    discover_external_model_adapters,
    run_external_model_adapters,
)


class ExternalModelAdapterTestCase(unittest.TestCase):
    def test_discovery_reports_configurable_models_without_raw_sequences(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch("amp.tools.external_model_adapters.MODEL_BIN_ROOT", Path(tmp)), patch("amp.tools.external_model_adapters.shutil.which", return_value=None):
            manifest = discover_external_model_adapters()

        self.assertEqual(manifest["schema"], "external_model_adapter_manifest_v1")
        model_ids = {row["model_id"] for row in manifest["adapters"]}
        self.assertIn("macrel", model_ids)
        self.assertIn("peptidebert", model_ids)
        self.assertIn("toxinpred3", model_ids)
        self.assertIn("amplify", model_ids)
        self.assertIn("ampir", model_ids)
        self.assertFalse(manifest["online_model_calls_enabled"])
        self.assertFalse(manifest["raw_sequences_written_to_manifest"])
        dumped = json.dumps(manifest)
        self.assertNotIn("KKLLKKLL", dumped)

    def test_run_returns_manifest_when_no_external_commands_are_installed(self) -> None:
        candidates = [{"candidate_id": "SEQ_001", "sequence": "KKLLKKLL"}]
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {}, clear=True), patch("amp.tools.external_model_adapters.MODEL_BIN_ROOT", Path(tmp)), patch("amp.tools.external_model_adapters.shutil.which", return_value=None):
            result = run_external_model_adapters(candidates)

        self.assertEqual(result["schema"], "external_model_adapter_run_v1")
        self.assertEqual(result["outputs"], [])
        self.assertEqual(result["manifest"]["summary"]["output_count"], 0)
        dumped = json.dumps(result)
        self.assertNotIn("KKLLKKLL", dumped)


    def test_macrel_gzip_parser_maps_access_column(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            path = out / "macrel.out.prediction.gz"
            import gzip

            path.write_bytes(gzip.compress(
                b"# Prediction from macrel\nAccess\tSequence\tAMP_family\tis_AMP\tAMP_probability\tHemolytic\tHemolytic_probability\nSEQ_001\tKKLLKKLL\tCLP\tFalse\t-0.208\tNonHemo\t-0.010\n"
            ))
            rows = _parse_macrel_outputs(out, {"SEQ_001": "SEQ_001"})

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["candidate_id"], "SEQ_001")
        self.assertEqual(rows[0]["value"]["classification"], "False")
        self.assertEqual(rows[0]["value"]["hemolysis_label"], "NonHemo")
