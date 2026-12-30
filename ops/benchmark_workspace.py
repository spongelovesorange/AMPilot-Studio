"""Reproducible synthetic workspace microbenchmark, never a production SLA.

Always creates a temporary database. Reports successful operations, errors,
wall time and nearest-rank P95; failed operations remain in the denominator.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import platform
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
from runtime.studio_store import StudioStore


def measure(operation, count, workers):
    def one(i):
        start = time.perf_counter()
        try:
            operation(i)
            error = None
        except Exception as exc:
            error = type(exc).__name__
        return {'elapsed_ms':(time.perf_counter()-start)*1000,'error':error}
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        observations = list(pool.map(one, range(count)))
    elapsed = time.perf_counter()-start
    ordered = sorted(o['elapsed_ms'] for o in observations)
    successes = sum(o['error'] is None for o in observations)
    return {'attempts':count,'completed':successes,'errors':count-successes,
            'workers':workers,'wall_seconds':elapsed,'successful_ops_per_second':successes/elapsed,
            'p95_all_attempts_ms':ordered[math.ceil(.95*count)-1], 'observations':observations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--operations',type=int,default=400)
    parser.add_argument('--workers',type=int,default=8)
    args=parser.parse_args()
    if args.operations < 1 or not 1 <= args.workers <= 64: parser.error('Positive operation count and 1–64 workers required')
    with TemporaryDirectory(prefix='ampilot-benchmark-') as temp:
        store=StudioStore(Path(temp)/'studio.sqlite')
        for i in range(100): store.create_thread(f'Synthetic research {i}')
        with store.connect() as db:
            pragmas={k:db.execute('PRAGMA '+k).fetchone()[0] for k in ['journal_mode','synchronous','busy_timeout']}
        report={'kind':'synthetic local microbenchmark','timestamp_utc':datetime.now(timezone.utc).isoformat(),
                'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'platform':platform.system(),
                'machine':platform.machine(),'initial_threads':100,'pragmas':pragmas,
                'read':measure(lambda _:store.list_threads(),args.operations,args.workers),
                'write':measure(lambda i:store.create_thread(f'Synthetic write {i}'),args.operations,args.workers),
                'scope':'Sequential read phase and write phase; real StudioStore calls on temporary synthetic data. Not mixed production traffic, a model benchmark, a concurrency-user count or HA evidence.'}
        print(json.dumps(report,indent=2))

if __name__=='__main__': main()
