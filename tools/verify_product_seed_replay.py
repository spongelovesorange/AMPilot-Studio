"""Run the actual product wrapper twice per arm, retaining raw evidence (no mocks)."""
import argparse
import hashlib
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools.measure_constrained_generation_in_the_product import _one_arm, REQUESTS, ROOT
from runtime.studio_store import StudioStore
from studio import candidates
from amp.generation import generator


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output-dir', required=True)
    parser.add_argument('--count', type=int, default=2)
    parser.add_argument('--seed', type=int, default=0)
    args = parser.parse_args()
    work = Path(args.output_dir).resolve()
    work.mkdir(parents=True, exist_ok=False)
    candidates.runtime_root = lambda: work
    generator.runtime_root = lambda: work
    store = StudioStore(work/'runs.sqlite')
    runs = []
    for constrained in (True, False):
        pair = []
        for repeat in range(2):
            thread = store.create_thread()['id']
            result = _one_arm(store, thread, REQUESTS[0], count=args.count,
                              constrained=constrained, seed=args.seed)
            directory = Path(result['audit_directory'])
            result['raw_chunks'] = [[c.get('sequence') or c.get('sequence_canonical') for c in json.loads(p.read_text())['candidates']]
                                   for p in sorted(directory.glob('chunk-*-raw.json'))]
            result['repeat'] = repeat
            pair.append(result)
            print(result['arm'], repeat, result['status'], 'chunks', len(result['raw_chunks']), flush=True)
        equal = (pair[0]['raw_chunks'] == pair[1]['raw_chunks']
                 and pair[0].get('sequences') == pair[1].get('sequences')
                 and pair[0]['status'] == pair[1]['status'])
        runs.append({'arm': pair[0]['arm'], 'raw_and_accepted_sequences_equal': equal, 'runs': pair})
    source_paths = ['backend/studio/candidates.py', 'backend/studio/tools.py',
                    'backend/amp/generation/generator.py', 'backend/amp/generation/sanity.py',
                    'backend/amp/tools/tc_srf_attr_generator.py',
                    'tools/measure_constrained_generation_in_the_product.py', __file__]
    source = {str(Path(p).relative_to(ROOT) if Path(p).is_absolute() else p):
              hashlib.sha256((ROOT/p).read_bytes()).hexdigest() for p in source_paths}
    report = {'schema': 'product-seed-replay-v1', 'seed': args.seed, 'count': args.count,
              'scope': 'New local regression runs; not reconstruction of historical product aggregates.',
              'source_sha256': source, 'arms': runs}
    (work/'report.json').write_text(json.dumps(report, indent=2)+'\n')
    if not all(a['raw_and_accepted_sequences_equal'] and all(r['status'] == 'prepared' and any(r['raw_chunks']) for r in a['runs']) for a in runs):
        raise SystemExit('Replay differs or no raw chunk was recorded; see report.json')


if __name__ == '__main__':
    main()
