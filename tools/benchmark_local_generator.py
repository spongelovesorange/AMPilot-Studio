#!/usr/bin/env python3
"""Mac CPU generator request benchmark, including subprocess startup and asset loading.

Uses installed assets offline. This is not an Agent/browser or biological-quality benchmark.
Each request starts a new process; OS file caches are not flushed. Retains failed requests.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import signal
import statistics
import subprocess
import time


def sha(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda: f.read(8 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def rss_tree(pid):
    rows = subprocess.check_output(['/bin/ps', '-axo', 'pid=,ppid=,rss='], text=True)
    entries = [tuple(map(int, row.split())) for row in rows.splitlines() if row.strip()]
    members = {pid}
    while True:
        new = members | {p for p, parent, rss in entries if parent in members}
        if new == members:
            break
        members = new
    return sum(rss * 1024 for p, parent, rss in entries if p in members)


def percentile(values, q):
    values = sorted(values)
    pos = (len(values) - 1) * q
    lo = int(pos)
    hi = min(lo + 1, len(values) - 1)
    return values[lo] + (values[hi] - values[lo]) * (pos - lo)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--workdir', type=Path, required=True)
    p.add_argument('--python', required=True)
    p.add_argument('--checkpoint', type=Path, required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--repeats', type=int, default=20)
    p.add_argument('--batches', type=int, nargs='+', default=[1, 4])
    p.add_argument('--service-pid', type=int, default=0)
    a = p.parse_args()
    if a.repeats < 1 or min(a.batches) < 1:
        p.error('Positive repeats and batch sizes required')
    a.output = a.output.resolve()
    a.output.mkdir(parents=True, exist_ok=False)
    env = dict(os.environ, HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1',
               PYTHONHASHSEED='0', OMP_NUM_THREADS='1', MKL_NUM_THREADS='1',
               OPENBLAS_NUM_THREADS='1', VECLIB_MAXIMUM_THREADS='1')
    prompt = 'Generate a short highly cationic antimicrobial peptide rich in lysine and arginine with no cysteine.'
    metadata = {'started_utc': datetime.now(timezone.utc).isoformat(),
                'scope': 'Installed strict generator subprocess, CPU, offline assets; no hard-constraint decoder, browser, Agent or external provider in this workload.',
                'startup': 'New process for every request; imports, model/encoder loading and output serialization included. OS file caches not flushed. One excluded warmup per batch size. Not boot-cold or resident-model latency.',
                'percentile_method': 'Linear interpolation at (n-1)*q; descriptive sample quantiles, not a production tail guarantee.',
                'memory_scope': 'time -l maximum RSS for generator; 0.2-second sampled sum of generator process-tree RSS and optional server process-tree RSS. Shared pages can be double-counted. Browser and other desktop processes excluded; not total workbench memory.',
                'platform': platform.platform(), 'machine': platform.machine(),
                'cpu': subprocess.check_output(['/usr/sbin/sysctl','-n','machdep.cpu.brand_string'],text=True).strip(),
                'physical_memory_bytes': int(subprocess.check_output(['/usr/sbin/sysctl','-n','hw.memsize'],text=True)),
                'prompt': prompt, 'guidance_scale':4, 'repeats': a.repeats, 'batches':a.batches,
                'checkpoint_sha256':sha(a.checkpoint), 'benchmark_sha256':sha(__file__),
                'source_sha256':{str(x.relative_to(a.workdir)):sha(x) for x in sorted(a.workdir.rglob('*.py')) if '.cache' not in x.parts and '__pycache__' not in x.parts},
                'library_path_override':env.get('DYLD_LIBRARY_PATH',''),
                'thread_environment':{k:env[k] for k in ['OMP_NUM_THREADS','MKL_NUM_THREADS','OPENBLAS_NUM_THREADS','VECLIB_MAXIMUM_THREADS']}}
    (a.output/'protocol.json').write_text(json.dumps(metadata,indent=2)+'\n')
    rows=[]
    for batch in a.batches:
        for index in range(-1,a.repeats):
            run=a.output/f'b{batch}-r{index+1:02d}'
            run.mkdir()
            command=['/usr/bin/time','-l','/usr/bin/env',
                     'DYLD_LIBRARY_PATH='+env.get('DYLD_LIBRARY_PATH',''),a.python,'-B','scripts/run_strict_nl_prompt_benchmark.py',
                     '--ckpt',str(a.checkpoint),'--output-dir',str(run/'outputs'),
                     '--num',str(batch),'--seed',str(max(index,0)), '--guidance-scale','4',
                     '--prompt',f'performance={prompt}','--cpu']
            started=time.perf_counter(); samples=[]
            with (run/'stdout.log').open('w') as out, (run/'stderr.log').open('w') as err:
                child=subprocess.Popen(command,cwd=a.workdir,env=env,stdout=out,stderr=err,start_new_session=True)
                while child.poll() is None:
                    gen=rss_tree(child.pid)
                    server=rss_tree(a.service_pid) if a.service_pid else 0
                    samples.append({'elapsed_s':time.perf_counter()-started,'generator_tree_rss_bytes':gen,'server_tree_rss_bytes':server})
                    if time.perf_counter()-started>180:
                        os.killpg(child.pid,signal.SIGTERM)
                        child.wait(timeout=20)
                        break
                    time.sleep(.2)
                code=child.wait()
            wall=time.perf_counter()-started
            peak=re.search(r'(\d+)\s+maximum resident set size',(run/'stderr.log').read_text())
            output=run/'outputs/combined.json'; summary=run/'outputs/summary.json'
            records=json.loads(output.read_text()) if output.exists() else []
            summaries=json.loads(summary.read_text()) if summary.exists() else []
            modes=[s.get('load_mode') for s in summaries]
            row={'batch':batch,'index':index,'warmup':index<0,'seed':max(index,0),'wall_s':wall,'exit_code':code,
                 'returned':len(records),'load_modes':modes,'valid':code==0 and len(records)==batch and modes==['ema'],
                 'max_rss_bytes':int(peak[1]) if peak else None,
                 'sampled_combined_peak_rss_bytes':max((r['generator_tree_rss_bytes']+r['server_tree_rss_bytes'] for r in samples),default=0),
                 'output_sha256':sha(output) if output.exists() else None}
            (run/'memory.json').write_text(json.dumps(samples)+'\n')
            rows.append(row)
            (a.output/'requests.json').write_text(json.dumps(rows,indent=2)+'\n')
            print(json.dumps(row),flush=True)
            if not row['valid']:
                raise SystemExit('Incomplete request retained; inspect output before continuing.')
    result=[]
    for batch in a.batches:
        selected=[r for r in rows if r['batch']==batch and not r['warmup']]
        vals=[r['wall_s'] for r in selected]
        result.append({'batch':batch,'n':len(vals),'p50_s':statistics.median(vals),'p95_s':percentile(vals,.95),
                       'min_s':min(vals),'max_s':max(vals),'sequences_per_second':sum(r['returned'] for r in selected)/sum(vals),
                       'max_generator_rss_bytes':max(r['max_rss_bytes'] for r in selected),
                       'max_sampled_server_plus_generator_rss_bytes':max(r['sampled_combined_peak_rss_bytes'] for r in selected)})
    (a.output/'summary.json').write_text(json.dumps(result,indent=2)+'\n')


if __name__=='__main__':
    main()
