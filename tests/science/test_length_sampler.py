"""Inference statistics must preserve original per-record length sampling."""
import copy
from collections import Counter
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
MODEL = ROOT / 'models/tc_srf_amp/prot_flow'
COUNTS = MODEL / 'data/peptides_pretrain/train.lengths.json'
SAMPLER = MODEL / 'flow_matching_utils/length_sampler.py'

# TC-SRF-AMP's source lives outside this repository -- models/ carries a .gitkeep and
# nothing else, because a push carrying the model exceeds iGEM's 11 MiB pack limit. So
# this file is present on a machine that has fetched it and absent everywhere else.
#
# The skip has to happen at collection, not in setUp: reading the sampler at import time
# raised FileNotFoundError while pytest was still collecting, and one collection error
# aborts the entire run. The first pipeline that ever reached a runner died that way with
# 1482 tests never attempted -- the .gitlab-ci.yml promises the opposite, that what needs
# a model skips and names the command that would get it.
pytest = __import__('pytest')
if not (SAMPLER.exists() and COUNTS.exists()):
    raise pytest.skip(
        "TC-SRF-AMP's source is not in this repository. Fetch it with "
        "`python ops/fetch_assets.py models`, or clone it from "
        "gitlab.igem.org/2026/software/xjtlu-software/tc-srf-amp into models/tc_srf_amp.",
        allow_module_level=True)

# Load only the sampler; the unit tests need neither torch nor model weights.
spec = importlib.util.spec_from_file_location('isolated_length_sampler', SAMPLER)
module = importlib.util.module_from_spec(spec)
preprocessing = types.ModuleType('utils.preprocessing')
def unexpected_fasta_read(*args):
    raise AssertionError('Inference attempted a FASTA fallback')
preprocessing.load_fasta_file = unexpected_fasta_read
with patch.dict(sys.modules, {'utils.preprocessing': preprocessing}):
    spec.loader.exec_module(module)
LengthSampler = module.LengthSampler


class LengthStatisticsTest(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(COUNTS.read_text())

    def make(self, data, maximum=48, expected=None):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'lengths.json'
            p.write_text(json.dumps(data))
            return LengthSampler('/missing/train.fasta', maximum, counts_path=p, expected_sha256=expected)

    def test_actual_distribution_and_same_numpy_sampling_match_original_algorithm(self):
        raw = np.repeat([length for length, _ in self.data['length_counts']], [count for _, count in self.data['length_counts']])
        for maximum in (1, 48, 49, 50, 80):
            with self.subTest(max_len=maximum):
                freq = Counter(np.clip(raw, a_min=1, a_max=maximum))
                original = np.array([freq.get(i, 0) for i in range(maximum + 1)])
                original = original / np.sum(original)
                sampler = self.make(self.data, maximum)
                np.testing.assert_array_equal(sampler.distrib, original)
                state = np.random.get_state()
                try:
                    np.random.seed(42)
                    expected = np.argmax(np.random.multinomial(1, original, size=(10000)), axis=1)
                    np.random.seed(42)
                    np.testing.assert_array_equal(sampler.sample(10000), expected)
                finally:
                    np.random.set_state(state)
        sampler = self.make(self.data)
        self.assertEqual(sampler.distrib[48], (107411 + 123966 + 139513) / 2003080)
        self.assertEqual(len(sampler.distrib), 49)
        self.assertAlmostEqual(float(sampler.distrib.sum()), 1.0)

    def test_zero_length_is_clipped_to_one_and_weight_is_retained(self):
        self.data['length_counts'] = [[0, 3], [1, 2], [49, 7], [50, 11]]
        self.data['total_records'] = 23
        sampler = self.make(self.data)
        self.assertEqual(sampler.distrib[1], 5/23)
        self.assertEqual(sampler.distrib[48], 18/23)

    def test_provenance_and_integrity_pin(self):
        digest = hashlib.sha256(COUNTS.read_bytes()).hexdigest()
        sampler = LengthSampler('/missing/train.fasta', 48, counts_path=COUNTS, expected_sha256=digest)
        self.assertEqual(sampler.provenance['file'], str(COUNTS.resolve()))
        self.assertEqual(sampler.provenance['file_sha256'], digest)
        self.assertEqual(sampler.provenance['source']['sha256'], self.data['source']['sha256'])
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            self.make(self.data, expected='0'*64)

    def test_missing_or_malformed_statistics_fail_without_fasta_fallback(self):
        with self.assertRaisesRegex(ValueError, 'Cannot read'):
            LengthSampler('/missing/train.fasta', 48, counts_path='/missing/statistics.json')
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp)/'bad.json'; p.write_text('{broken')
            with self.assertRaisesRegex(ValueError, 'Invalid inference'):
                LengthSampler('/missing/train.fasta', 48, counts_path=p)

    def test_schema_and_frequencies_fail_closed(self):
        edits = [
            ('format', 'unknown'), ('length_unit', 'tokens'), ('counts_are', 'clipped'),
            ('source', {}), ('source', {'sha256':'bad','relative_path':'train.fasta'}),
            ('length_counts', []), ('length_counts', [[11, 1, 2]]),
            ('length_counts', [[-1, 1]]), ('length_counts', [[True, 1]]),
            ('length_counts', [[11.0, 1]]), ('length_counts', [[11, 0]]),
            ('length_counts', [[11, -1]]), ('length_counts', [[11, True]]),
            ('length_counts', [[11, 1.5]]), ('length_counts', [[11, 1], [11, 1]]),
            ('total_records', 1), ('total_records', 0), ('total_records', True),
            ('total_records', 2**63),
        ]
        for key, value in edits:
            with self.subTest(key=key, value=value):
                data = copy.deepcopy(self.data); data[key] = value
                with self.assertRaises(ValueError): self.make(data)


if __name__ == '__main__':
    unittest.main()
