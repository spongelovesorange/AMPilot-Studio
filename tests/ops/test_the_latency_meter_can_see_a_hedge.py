"""Adding hedging to the engine broke the tool that measures it, silently.

`calls()` paired a request to its answer by task_id, on the rule that "a second request
for a task that already had one unanswered is the first one giving up". True while
requests were strictly serial. The moment `_completion` could run a hedge alongside the
primary it became false in both directions at once: the primary is scored as
never-answered at the instant the hedge starts, and the primary's own answer is then
credited to the hedge as a fast call.

So the fix to the engine made its instrument overstate stalls and understate latency,
and the instrument went on printing numbers either way. Requests now carry an
`attempt_id` and every attempt ends in a recorded outcome.
"""
from __future__ import annotations

import datetime
import importlib.util
import json
import sqlite3
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def meter():
    """Load the tool without letting it rearrange sys.path for everything after it.

    `measure_turn_latency.py` prepends `backend` and `backend/amp` at import, which is
    right when it runs as a script and poisonous inside a suite: `backend/amp/tools/` is
    a package, so it shadows the repository's own `tools/` and every later
    `import tools.export_trajectory` fails. This test did exactly that to the trajectory
    suite before the save/restore below.
    """
    import sys

    saved = list(sys.path)
    try:
        spec = importlib.util.spec_from_file_location(
            "measure_turn_latency", ROOT / "tools" / "measure_turn_latency.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path[:] = saved


def log(tmp_path, events):
    database = tmp_path / "studio.sqlite"
    con = sqlite3.connect(database)
    con.execute("create table events (seq integer primary key, thread_id text, task_id text, "
                "kind text, data text, created text)")
    base = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(hours=1)
    for index, (offset, task, kind, payload) in enumerate(events):
        con.execute("insert into events values (?,?,?,?,?,?)",
                    (index, "t", task, kind, json.dumps(payload),
                     (base + datetime.timedelta(seconds=offset)).isoformat()))
    con.commit(); con.close()
    return database


def test_a_hedge_that_loses_is_not_counted_as_a_stall(tmp_path):
    """Primary at 0 s, hedge at 90 s, primary answers at 100 s. One answer, no failure."""
    database = log(tmp_path, [
        (0,   "task_1", "engine.request", {"attempt": "primary", "attempt_id": "a1", "model": "m"}),
        (90,  "task_1", "engine.request", {"attempt": "hedge",   "attempt_id": "a2", "model": "m"}),
        (100, "task_1", "engine.usage",   {"attempt": "primary", "attempt_id": "a1",
                                           "prompt_tokens": 10, "cached_tokens": 0}),
        (100, "task_1", "engine.attempt", {"attempt_id": "a2", "attempt": "hedge",
                                           "outcome": "cancelled", "model": "m"}),
    ])
    rows = meter().calls(database, days=7)
    answered = [r for r in rows if r["seconds"] is not None]
    stalls = [r for r in rows if r["seconds"] is None
              and r.get("outcome") not in ("superseded", "cancelled")]
    assert len(answered) == 1, "the primary answered exactly once"
    assert answered[0]["seconds"] == pytest.approx(100.0), (
        "the answer belongs to the request that produced it, not to the hedge that "
        "started ten seconds before it -- the task pairing scored this as 10 s")
    assert stalls == [], "a cancelled hedge is the policy working, not a failure"


def test_a_hedge_that_wins_credits_the_hedge_and_not_the_primary(tmp_path):
    database = log(tmp_path, [
        (0,   "task_1", "engine.request", {"attempt": "primary", "attempt_id": "a1", "model": "m"}),
        (90,  "task_1", "engine.request", {"attempt": "hedge",   "attempt_id": "a2", "model": "m"}),
        (102, "task_1", "engine.usage",   {"attempt": "hedge", "attempt_id": "a2",
                                           "prompt_tokens": 10, "cached_tokens": 0}),
        (102, "task_1", "engine.attempt", {"attempt_id": "a1", "attempt": "primary",
                                           "outcome": "superseded", "model": "m"}),
    ])
    rows = meter().calls(database, days=7)
    answered = [r for r in rows if r["seconds"] is not None]
    assert len(answered) == 1
    assert answered[0]["attempt"] == "hedge"
    assert answered[0]["seconds"] == pytest.approx(12.0), (
        "the hedge started at 90 s and answered at 102 s")


def test_a_real_stall_is_still_counted(tmp_path):
    """Both attempts hit the deadline. This is the failure the policy exists for."""
    database = log(tmp_path, [
        (0,   "task_1", "engine.request", {"attempt": "primary", "attempt_id": "a1", "model": "m"}),
        (90,  "task_1", "engine.request", {"attempt": "hedge",   "attempt_id": "a2", "model": "m"}),
        (180, "task_1", "engine.attempt", {"attempt_id": "a1", "outcome": "deadline", "model": "m"}),
        (180, "task_1", "engine.attempt", {"attempt_id": "a2", "outcome": "deadline", "model": "m"}),
    ])
    rows = meter().calls(database, days=7)
    stalls = [r for r in rows if r.get("outcome") == "deadline"]
    assert len(stalls) == 2, "both attempts failed and both are on the record"
    assert all(r["seconds"] is None for r in stalls)


def test_a_log_without_attempt_ids_still_parses_and_is_marked(tmp_path):
    """Every event in the production log predates the ids; it must not simply vanish."""
    database = log(tmp_path, [
        (0,  "task_1", "engine.request", {"model": "m"}),
        (12, "task_1", "engine.usage",   {"prompt_tokens": 10, "cached_tokens": 0}),
    ])
    rows = meter().calls(database, days=7)
    assert len(rows) == 1 and rows[0]["seconds"] == pytest.approx(12.0)
    assert rows[0]["legacy"] is True, (
        "the old pairing cannot separate a hedge from a retry, and a summary has to be "
        "able to say so rather than mixing the two")


def test_the_two_pairings_do_not_contaminate_each_other(tmp_path):
    database = log(tmp_path, [
        (0,  "task_1", "engine.request", {"model": "m"}),
        (12, "task_1", "engine.usage",   {"prompt_tokens": 10, "cached_tokens": 0}),
        (20, "task_1", "engine.request", {"attempt": "primary", "attempt_id": "a1", "model": "m"}),
        (33, "task_1", "engine.usage",   {"attempt": "primary", "attempt_id": "a1",
                                          "prompt_tokens": 10, "cached_tokens": 0}),
    ])
    rows = meter().calls(database, days=7)
    assert [r["legacy"] for r in rows] == [True, False]
    assert [round(r["seconds"]) for r in rows] == [12, 13]


def test_an_answered_attempt_event_before_its_usage_does_not_lose_the_answer(tmp_path):
    """The engine emits usage first today. A tool that only works in that order is one
    ordering change away from silently dropping every answered call."""
    database = log(tmp_path, [
        (0,  "task_1", "engine.request", {"attempt": "primary", "attempt_id": "a1", "model": "m"}),
        (14, "task_1", "engine.attempt", {"attempt_id": "a1", "outcome": "answered", "model": "m"}),
        (14, "task_1", "engine.usage",   {"attempt": "primary", "attempt_id": "a1",
                                          "prompt_tokens": 10, "cached_tokens": 0}),
    ])
    rows = meter().calls(database, days=7)
    assert len(rows) == 1 and rows[0]["seconds"] == pytest.approx(14.0)
    assert rows[0]["outcome"] == "answered"

