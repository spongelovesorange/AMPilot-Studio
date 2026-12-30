"""Check every recorded run in a store against what has to be true of a whole run.

The scan that found the pattern: over 68 threads, formulation ran before anyone had chosen
a shortlist in ten of them, a production route reached a deliverable nobody was asked about
in six, a document went out with a declared output never produced in two, and four crossed
the whole pipeline between one answer and the next. That scan was a throwaway script. This
is the same scan, kept.

    python tools/check_trajectories.py                    # the live runtime's store
    python tools/check_trajectories.py --store path.sqlite
    python tools/check_trajectories.py --since 2026-09-01

Every turn now checks itself as it finishes and records a trajectory.violation event, so
this is for two things the live check cannot do: reading a store that predates it, and
counting -- one violation in a thread is a note, ten of the same kind across a deployment is
a design problem, and the second is what changes what gets built next.

It exits 0 whatever it finds. A violation is evidence, not a build failure; the suite in
tests/trajectories is what gates a change.
"""
from __future__ import annotations

import argparse
import collections
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--store", default="", help="a studio.sqlite (default: the runtime's)")
    parser.add_argument("--since", default="", help="only threads whose last task started on or after this date")
    parser.add_argument("--quiet", action="store_true", help="counts only, no per-thread lines")
    arguments = parser.parse_args()

    import sqlite3

    from runtime.project_paths import runtime_root
    from runtime.studio_store import StudioStore
    from studio.trajectory import INVARIANTS, check, record_of

    path = Path(arguments.store) if arguments.store else runtime_root() / "studio.sqlite"
    if not path.exists():
        raise SystemExit(f"{path}: no store there.")
    store = StudioStore(path)

    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
        rows = db.execute(
            "SELECT thread_id, MAX(created) FROM tasks GROUP BY thread_id ORDER BY 2").fetchall()
    threads = [thread for thread, last in rows if not arguments.since or (last or "") >= arguments.since]

    tally: collections.Counter = collections.Counter()
    checked = clean = 0
    for thread in threads:
        try:
            record = record_of(store, thread)
        except Exception:                       # a trashed thread is not a run to check
            continue
        checked += 1
        broken = check(record)
        if not broken:
            clean += 1
            continue
        tally.update(broken.keys())
        if not arguments.quiet:
            print(f"{thread}  {len(record['steps']):4} steps")
            for name, findings in broken.items():
                print(f"    {name}: {findings[0]}")

    print(f"\n{checked} run(s) checked, {clean} clean, {checked - clean} with something to look at.")
    for name in INVARIANTS:
        print(f"  {tally.get(name, 0):4}  {name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
