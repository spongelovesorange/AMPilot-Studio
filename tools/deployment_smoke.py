"""Fail-closed capability checks; no proxy result counts as neural inference.

Run from the installed application environment. Each requested capability must pass.
No .env is loaded and no external LLM request is made by this command.
"""
import argparse
import json
import os
from pathlib import Path
import platform
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'backend'))


def workspace():
    from runtime.studio_store import StudioStore
    with tempfile.TemporaryDirectory() as d:
        store = StudioStore(Path(d) / 'studio.sqlite')
        thread = store.create_thread()
        assert store.snapshot(thread['id'])
    return {'sqlite_write_read': True}


def predictors():
    from amp.tools.model_cards import load_predictor_model_cards
    from amp.tools.predictors import _trained_prediction
    from amp.tools.sequence_utils import calculate_sequence_metrics
    cards = load_predictor_model_cards()
    metrics = calculate_sequence_metrics('GIGAVLKVLTTGLPALISWIKRKRQQ')
    expected = {x['path'] for x in json.loads((ROOT / 'ops/assets.json').read_text())['groups']['models']['files']}
    results = {}
    seen = set()
    for name, card in cards.items():
        if card.get('model_artifact') in expected:
            seen.add(card['model_artifact'])
            result = _trained_prediction(name, card, metrics)
            results[name] = result
            if not result or result.get('value') is None:
                raise RuntimeError('Trained model failed: ' + name)
    if seen != expected or len(expected) != 10:
        raise RuntimeError('Expected at least ten trained endpoint artifacts')
    return {'models': results, 'scope': 'Execution only; not biological validation'}


def esm2():
    from amp.tools.esm_fallback import generate_esm2_fallback
    rows = generate_esm2_fallback(['KLAKLLKLAKLL'], [12, 12], 1)
    if not rows or any(r.get('model_status') != 'local_esm2_enabled' for r in rows):
        raise RuntimeError('ESM-2 did not return a local neural result (proxy rejected)')
    return {'records': rows}


def tcsrf():
    from amp.tools.tc_srf_attr_generator import generate_with_tc_srf
    from amp.tools.sequence_constraints import ConstraintSet
    constraints = ConstraintSet.from_data({'length': [12, 18], 'counts': {'cysteine': [0, 0]}})
    with tempfile.TemporaryDirectory() as d:
        result = generate_with_tc_srf(condition={'cys_bin': 'none', 'charge_bin': 'high_positive'},
                                    n_samples=1, seed=0, guidance_scale=4,
                                    output_root=Path(d), constraints=constraints)
        if not result.get('ok') or not result.get('records'):
            raise RuntimeError('TC-SRF returned no valid neural record: ' + json.dumps(result.get('diagnostics', {}), default=str))
        records = result['records']
        # The adapter already checks every emitted sequence using an independent checker.
        return {'records': records, 'seed': 0, 'constraints': constraints.to_data()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--require', nargs='+', choices=['workspace', 'predictors', 'esm2', 'tcsrf'], default=['workspace'])
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    report = {'schema': 'ampilot-deployment-smoke-v1', 'python': platform.python_version(),
              'platform': platform.platform(), 'checks': {},
              'agent': 'not tested: requires a separate provider/tool-call acceptance test'}
    for name in a.require:
        started = time.monotonic()
        try:
            report['checks'][name] = {'status': 'passed', 'result': globals()[name]()}
        except Exception as exc:
            report['checks'][name] = {'status': 'failed', 'error_type': type(exc).__name__, 'error': str(exc)}
        report['checks'][name]['seconds'] = round(time.monotonic() - started, 3)
        print(name, report['checks'][name]['status'], flush=True)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with a.output.open('x') as f:
        os.chmod(a.output, 0o600)
        json.dump(report, f, indent=2, default=str)
        f.write('\n')
    return int(any(v['status'] != 'passed' for v in report['checks'].values()))


if __name__ == '__main__':
    raise SystemExit(main())
