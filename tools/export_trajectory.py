"""Turn one recorded run into a committed regression test.

Twenty-two rounds of manual testing produced no automated artifact, and the same defects
came back: formulation ran at the screening step in thirteen threads, a production route
reached a handoff nobody had been asked about in sixteen, and each was reported, fixed
against one call site, and reported again. What was missing is the loop the agent-evaluation
practice describes -- a production failure becomes a trace, the trace becomes a test case,
the test case joins a golden set, and the golden set gates the next change. That loop only
happens if promoting a trace is one command, so this is the command.

    python tools/export_trajectory.py <thread_id> <name> --verdict confirmed
    python tools/export_trajectory.py <thread_id> <name> --verdict failing \
        --violates formulation_before_anyone_chose

A confirmed trace is one a person looked at and said was right; it must satisfy every
invariant. A failing trace is one a person looked at and said was wrong; it must violate
the ones named and nothing else. Both are needed. Without the failing traces an invariant
that returns nothing for every input passes the whole suite.

What is written down is structure, not prose. Tool names, the argument fields the guards
read, milestone kinds, question ids and statuses, and the order they happened in. Every
other string becomes its length: these threads are researchers' unpublished designs, the
guards do not read the words, and a fixture that carries them could not be committed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# The reduction and the invariants both live with the guards they test, so the fixture this
# writes is the same shape the turn loop checks itself against.
from studio.trajectory import IDENTIFIER, prose_in, record_of, steps  # noqa: E402

def export(store, thread_id, name, verdict, why, violates):
    # The record itself comes from record_of, which is what tools/check_trajectories.py reads
    # from a live store. This used to assemble its own, and the two came apart the moment the
    # reduction gained a field: every committed trace was missing it, so the invariant that
    # read it found nothing on runs where the researcher had chosen. One definition of what a
    # trace is; this adds only the provenance a file needs and the verdict a person gave.
    record = record_of(store, thread_id)
    if not record.get("steps"):
        raise SystemExit(f"{thread_id}: nothing recorded, so there is no trajectory to keep.")
    return {
        "name": name,
        "verdict": verdict,
        "why": why,
        "violates": sorted(violates),
        # The thread is not named. Provenance without pointing at a researcher's own project;
        # a digest is enough to find it again in a store that still has it.
        "source": {"thread_sha256": hashlib.sha256(thread_id.encode()).hexdigest()[:16],
                   "steps": len(record["steps"])},
        **record,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("thread_id")
    parser.add_argument("name", help="file name, kebab-case, saying what this run is a case of")
    parser.add_argument("--verdict", required=True, choices=("confirmed", "failing"))
    parser.add_argument("--why", default="", help="one line: what a person confirmed about it")
    parser.add_argument("--violates", nargs="*", default=(),
                        help="invariant names a failing trace must break")
    parser.add_argument("--store", default="", help="path to a studio.sqlite (default: the runtime's)")
    parser.add_argument("--out", default=str(ROOT / "tests" / "trajectories" / "traces"))
    arguments_ = parser.parse_args()

    if arguments_.verdict == "failing" and not arguments_.violates:
        raise SystemExit("A failing trace has to say what it violates, or it proves nothing.")
    if arguments_.verdict == "confirmed" and arguments_.violates:
        raise SystemExit("A confirmed trace violates nothing. Drop --violates or change the verdict.")

    from runtime.project_paths import runtime_root
    from runtime.studio_store import StudioStore
    store = StudioStore(Path(arguments_.store) if arguments_.store
                        else runtime_root() / "studio.sqlite")

    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", arguments_.name):
        raise SystemExit("The name is a file name: lower case, digits and hyphens.")
    record = export(store, arguments_.thread_id, arguments_.name,
                    arguments_.verdict, arguments_.why, arguments_.violates)
    leaked = prose_in(record)
    if leaked:
        raise SystemExit("This would write " + str(len(leaked)) + " string(s) that are not "
                         "identifiers into a committed fixture, the first being " + repr(leaked[0][:60])
                         + ". These threads are researchers' unpublished designs. Add the field to "
                         "STRUCTURAL only if a guard reads it, and only if its values are enums.")
    target = Path(arguments_.out) / (arguments_.name + ".json")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=False) + "\n")
    print(f"{target.relative_to(ROOT)}: {len(record['steps'])} steps, "
          f"{len(record['questions'])} question(s), verdict {record['verdict']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
