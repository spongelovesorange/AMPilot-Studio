"""A receipt must not turn duplicate or unmatched replays into paired evidence."""
import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location('receipt_summary', ROOT / 'tools/summarize_methodology_receipts.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def rows():
    return [{'study': study, 'seed': seed, 'variant': variant, 'score': score}
            for study in ('a', 'b') for seed in (1, 2)
            for variant, score in [('new', 3.), ('control', 1.)]]


def test_paired_receipt_aggregates_seeds_before_component_resampling():
    result = module.paired(rows(), 'new', 'control', 'score', {'a': 'joint', 'b': 'joint'}, 'variant')
    assert result['paired_replays'] == 4
    assert result['studies'] == 2 and result['components'] == 1
    assert result['mean'] == 2 and result['component_ci95'] == [2, 2]


@pytest.mark.parametrize('bad_rows', [lambda r: r + [r[0]], lambda r: r[:-1]])
def test_invalid_pairing_is_rejected(bad_rows):
    with pytest.raises(ValueError):
        module.paired(bad_rows(rows()), 'new', 'control', 'score', {'a': 'joint', 'b': 'joint'}, 'variant')


def test_unavailable_metrics_are_missing_not_zero():
    assert module.finite_json({'metric': float('nan'), 'nested': [float('inf'), 0.]}) == {
        'metric': None, 'nested': [None, 0.]}
