#!/usr/bin/env python3
"""Where a research turn's time goes, read from the events it already writes.

Every number here comes from engine.request/engine.usage/tool.failed rows that
the runner emits anyway, so this adds no instrumentation and can be run against
any deployment. It exists because the first attempt to make turns faster aimed
at context size, and the measurement said context is not what costs the time:
elapsed correlates +0.95 with generated tokens and +0.21 with input tokens.

  .venv/bin/python ops/turn_latency_report.py --since 2026-09-24
"""
from __future__ import annotations

import argparse
import collections
import glob
import json
import sqlite3
from pathlib import Path

from runtime.project_paths import runtime_root


def _databases() -> list[Path]:
    root = runtime_root()
    return [p for p in [root / "studio.sqlite", *map(Path, glob.glob(str(root / "users" / "*" / "studio.sqlite")))] if p.exists()]


def _percentile(values: list[float], q: float) -> float:
    return values[min(len(values) - 1, int(len(values) * q))] if values else 0.0


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--since", default="", help="ISO date, e.g. 2026-09-24. Default: everything.")
    since = parser.parse_args().since
    clause = " AND created>=?" if since else ""
    args = (since,) if since else ()

    calls, rejects, tasks, started = [], collections.Counter(), 0, 0
    for path in _databases():
        db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        db.row_factory = sqlite3.Row
        for row in db.execute(f"SELECT data FROM events WHERE kind='engine.usage'{clause}", args):
            calls.append(json.loads(row["data"]))
        for row in db.execute(f"SELECT data FROM events WHERE kind='tool.failed'{clause}", args):
            rejects[json.loads(row["data"]).get("name", "?")] += 1
        started += db.execute(f"SELECT COUNT(*) FROM events WHERE kind='tool.started'{clause}", args).fetchone()[0]
        tasks += db.execute(f"SELECT COUNT(*) FROM tasks WHERE 1=1{clause}", args).fetchone()[0]
        db.close()

    elapsed = sorted(c.get("elapsed_seconds") or 0 for c in calls)
    reasoning = sorted(c.get("reasoning_tokens") or 0 for c in calls)
    cached = sum(c.get("cached_tokens") or 0 for c in calls)
    prompt = sum(c.get("prompt_tokens") or 0 for c in calls)
    completion = sum(c.get("completion_tokens") or 0 for c in calls)
    refused = sum(rejects.values())

    print(f"since {since or 'the beginning'} -- {tasks} tasks, {len(calls)} model calls, {started} tool calls")
    if elapsed:
        print(f"  model call      median {_percentile(elapsed,.5):.1f}s   p90 {_percentile(elapsed,.9):.1f}s")
        print(f"  reasoning       median {_percentile(reasoning,.5):,.0f} tok"
              f"   {(sum(reasoning)/completion if completion else 0):.0%} of everything generated")
        print(f"  prompt cache    {(cached/prompt if prompt else 0):.0%} hit")
    print(f"  tool rejections {refused} ({(refused/started if started else 0):.0%} of tool calls)"
          f"  ~{refused*_percentile(elapsed,.5)/max(1,tasks):.0f}s wasted per task")
    for name, n in rejects.most_common(8):
        print(f"      {n:>4}  {name}")


if __name__ == "__main__":
    main()
