#!/usr/bin/env python3
"""Where a research turn's wall clock actually goes, from the event log rather than a probe.

    python tools/measure_turn_latency.py                      # the live runtime
    python tools/measure_turn_latency.py --runtime .amp_runtime_dev --days 30
    python tools/measure_turn_latency.py --json latency.json

Every deadline and retry policy in `backend/studio/agent.py` is a number about this
distribution, so the distribution should be measurable rather than remembered. It is read
from `events`: each `engine.request` is paired with the `engine.usage` that answers it, and a
request with no usage is a call that never came back -- which is the case the policy exists
for and the one a synthetic probe cannot see, because a probe decides its own ceiling.

USE THIS RATHER THAN A PROBE. Measuring by hand against the relay with a synthetic prompt
gave a median of 49.6 s on the same afternoon the application's own log said 18.2 s. The
probe had no prompt-cache history and a fixed 26,000-character prompt, so it measured a
request the product never actually sends. The log measures the requests it does send.

What it reports and why each one is here:

  * per-call seconds: median, p75, p90, p95, max. The retry and hedging thresholds are
    percentiles of this, so they are printed as percentiles.
  * calls that never answered, as a share. A deadline cannot be chosen without it: if the
    tail is "slow" the answer is to wait longer, and if it is "never" the answer is to ask
    someone else.
  * the same split by prompt-cache fraction. This was expected to be the main driver and is
    NOT: over 3,519 historical calls the median was 10.8 s on a cache hit and 12.7 s on a
    miss. The line is kept because the hypothesis was reasonable and the measurement is the
    only reason it is not still being chased.
  * by day, because the relay's capacity moves. Late September ran at a median near 11 s
    with p90 near 30 s; one hour on 2026-10-16 produced no answer at all on most calls.
  * by model, because the fallback introduced in that week makes a turn able to use more
    than one.
  * the spread WITHIN a reasoning-token band, which is the one that decides whether sending
    a duplicate request would help. See below.

WHY THIS ENGINE HEDGES, AND WHY THIS NOTE ONCE SAID IT SHOULD NOT.

The standard remedy for a heavy latency tail is a hedged request: once a call has been
waiting longer than the 95th percentile for its class, send a second one and take whichever
answers first (Dean and Barroso, "The Tail at Scale", CACM 56(2), 2013 -- their BigTable
example cuts a p99.9 of 1,800 ms to 74 ms for about 2 % more requests). The prerequisite
comes from Gardner, Harchol-Balter, Scheller-Wolf and Van Houdt ("A Better Model for Job
Redundancy: Decoupling Server Slowdown and Job Size", IEEE/ACM Transactions on Networking
25(6), 2017): separate a job's intrinsic size X from server-side slowdown S, and redundancy
pays only where S dominates. A duplicate escapes a slow *server*; it cannot escape work that
genuinely takes that long.

This file previously concluded that S does not dominate here, from this table:

    reasoning tokens      n     p50      p90   p90/p50
    exactly 0           460   5.1 s    8.7 s      1.7x
    400-600             836   8.4 s   12.5 s      1.5x
    900-1100            280  10.7 s   15.1 s      1.4x
    1900-2100           150  16.6 s   22.3 s      1.3x
    3000-4100           260  25.2 s   34.6 s      1.4x
    4100-8000           261  36.8 s   57.4 s      1.6x

Within a band 1.5x, across bands 7.7x: the wait is the thinking. That table is still
correct and the conclusion drawn from it was still wrong, because every number in it is
computed over calls that ANSWERED. The calls the policy exists for are not in it. They
cannot be: a call that never returns has no latency to bucket, so the one population that
decides the question had been excluded from the measurement by construction.

Measured separately, over 1,892 calls to 2026-10-16: 1,861 answered, median 11.7 s, p95
48.0 s, p99 90.5 s, maximum 167.4 s. Thirty-one produced no byte at all. They are not that
distribution's tail -- they are a different event, and `--stalls` shows which:

  * For 21 of the 31, another call STARTED AND FINISHED COMPLETELY while they hung, as many
    as 13 of them, at an 8.9 s median. The relay was serving its other traffic in seconds
    with that one request stuck.
  * They arrive in clusters across unrelated tasks -- seven distinct tasks inside seventeen
    minutes on 2026-10-06, six of them within ninety seconds.
  * One failing turn on 2026-10-16 made four successful calls (18.8 s, 17.3 s, 3.7 s,
    62.3 s) and then hung twice in a row, 180 s each, and was reported to the researcher as
    a connection timeout after 511 s with a saved plan, sixteen candidates and a full
    evaluation already on disk.

Unbounded S on an individual request while the server answers everyone else in seconds is
precisely the condition the 2017 paper names. So `_completion` hedges at 60 s, just above
the measured p95, costing about one call in twenty; and the escalation after that asks a
different model FAMILY, because a fallback from `gpt-5.4-mini` to `gpt-5.4-mini-2026-03-17`
is one model, one relay and one queue.

The lesson worth keeping is not the policy but the error: the old note named a trigger for
revisiting itself ("if the within-band column approaches the across-band one") and that
trigger never fired, because it was a condition on the population already being measured.
Re-run `--stalls` as well as the table
"""
from __future__ import annotations

import argparse
import datetime
import json
import sqlite3
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "amp")]


def percentile(values: list[float], share: float) -> float:
    if not values:
        return float("nan")
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(share * (len(ordered) - 1))))]


def calls(database: Path, days: int) -> list[dict]:
    """Every model request, paired to its own answer by attempt id.

    This paired by TASK until 2026-10-17, with the note "a second request for a task
    that already had one unanswered is the first one giving up". That was true while
    requests were strictly serial and it stopped being true the moment `_completion`
    learned to hedge: the second request is now usually the hedge, running ALONGSIDE the
    first. Pairing by task then scores the primary as never-answered at the instant the
    hedge starts, and credits the primary's answer to the hedge -- so it inflates the
    stall count and reports a rescued call as a fast one.

    Fixing the engine broke the instrument that measures it, and the instrument went on
    producing numbers. Requests now carry `attempt_id` and every attempt ends in a
    recorded `engine.attempt` outcome -- answered, superseded, deadline or cancelled --
    which is the difference between a request that failed and one that was cancelled
    because its sibling won. `outcome` is kept on each row so a caller can tell them
    apart rather than inferring from a missing answer.

    Older events have no attempt_id. Those fall back to the task pairing, and the row is
    marked `legacy` so a summary can say how much of it predates the ids rather than
    mixing the two silently.
    """
    connection = sqlite3.connect(f"file:{database}?mode=ro", uri=True, timeout=15)
    try:
        rows = list(connection.execute(
            "select kind, created, data, task_id from events "
            "where kind in ('engine.request','engine.usage','engine.attempt') order by seq"))
    finally:
        connection.close()
    cutoff = (datetime.datetime.now(datetime.timezone.utc)
              - datetime.timedelta(days=days))

    out: list[dict] = []
    open_attempts: dict[str, dict] = {}
    legacy_pending: dict[str, tuple] = {}

    def emit(row):
        if row["when"] >= cutoff:
            out.append(row)

    for kind, created, data, task in rows:
        when = datetime.datetime.fromisoformat(created)
        try:
            payload = json.loads(data) if data else {}
        except ValueError:
            payload = {}
        attempt = payload.get("attempt_id")

        if kind == "engine.request":
            if attempt:
                open_attempts[attempt] = {"when": when, "model": payload.get("model"),
                                          "label": payload.get("attempt")}
                continue
            # Pre-attempt-id log: the old serial pairing, marked as such.
            if task in legacy_pending:
                before, model = legacy_pending[task]
                emit({"seconds": None, "when": before, "model": model, "prompt": 0,
                      "cached": 0, "outcome": "unknown", "legacy": True})
            legacy_pending[task] = (when, payload.get("model"))

        elif kind == "engine.usage":
            if attempt and attempt in open_attempts:
                opened = open_attempts.pop(attempt)
                emit({"seconds": (when - opened["when"]).total_seconds(),
                      "when": opened["when"], "attempt": opened["label"],
                      "model": payload.get("returned_model") or opened["model"],
                      "prompt": payload.get("prompt_tokens") or 0,
                      "cached": payload.get("cached_tokens") or 0,
                      "reasoning": payload.get("reasoning_tokens") or 0,
                      "outcome": "answered", "legacy": False})
            elif not attempt and task in legacy_pending:
                opened, model = legacy_pending.pop(task)
                emit({"seconds": (when - opened).total_seconds(), "when": opened,
                      "model": payload.get("returned_model") or model,
                      "prompt": payload.get("prompt_tokens") or 0,
                      "cached": payload.get("cached_tokens") or 0,
                      "reasoning": payload.get("reasoning_tokens") or 0,
                      "outcome": "answered", "legacy": True})

        elif kind == "engine.attempt":
            # The terminal state of an attempt that did not answer. `answered` already
            # left through engine.usage; recording it twice would double-count it.
            outcome = payload.get("outcome")
            if outcome == "answered":
                # Already emitted by engine.usage, which carries the timing. Popping it
                # here as well would drop the answer if the two ever arrive the other way
                # round, so this leaves the attempt open rather than consuming it.
                continue
            opened = open_attempts.pop(attempt, None)
            if opened is None:
                continue
            emit({"seconds": None, "when": opened["when"], "attempt": opened["label"],
                  "model": opened["model"], "prompt": 0, "cached": 0,
                  "outcome": outcome, "legacy": False})

    for attempt, opened in open_attempts.items():
        emit({"seconds": None, "when": opened["when"], "attempt": opened["label"],
              "model": opened["model"], "prompt": 0, "cached": 0,
              "outcome": "open", "legacy": False})
    for task, (opened, model) in legacy_pending.items():
        emit({"seconds": None, "when": opened, "model": model, "prompt": 0, "cached": 0,
              "outcome": "unknown", "legacy": True})
    out.sort(key=lambda row: row["when"])
    return out


def stalls(everything: list[dict], assumed_deadline: float) -> list[dict]:
    """For every request that never answered, what the relay was doing meanwhile.

    This is the measurement that decides hedging, and the one an earlier note in this
    file left out. A request with no answer has no latency, so it is invisible to every
    percentile above; the question it raises is not "how slow" but "was the SERVER slow,
    or only this request". Other requests finishing normally inside the stalled one's own
    lifetime answer that directly -- and a second request can only help in the second
    case.

    An attempt that was SUPERSEDED or CANCELLED is excluded: it did not fail, it lost a
    race its sibling won, and counting it here would report every working hedge as a
    stall. Only `deadline`, `open` and the legacy `unknown` rows are stalls.

    A stalled request's lifetime is not recorded, so it is taken as `assumed_deadline`
    seconds from its start -- the first-byte bound that ended it.
    """
    answered = [c for c in everything if c["seconds"] is not None]
    out = []
    quiet = [c for c in everything
             if c["seconds"] is None and c.get("outcome") not in ("superseded", "cancelled")]
    for call in sorted(quiet, key=lambda c: c["when"]):
        finish = call["when"] + datetime.timedelta(seconds=assumed_deadline)
        inside = sorted(
            other["seconds"] for other in answered
            if other["when"] >= call["when"]
            and other["when"] + datetime.timedelta(seconds=other["seconds"]) <= finish)
        out.append({"when": call["when"], "model": call["model"], "concurrent": len(inside),
                    "outcome": call.get("outcome", "unknown"),
                    "median": statistics.median(inside) if inside else None,
                    "fastest": min(inside) if inside else None})
    return out


def spread(answered: list[float]) -> dict:
    return {"n": len(answered),
            "median": round(statistics.median(answered), 1) if answered else None,
            "p75": round(percentile(answered, .75), 1) if answered else None,
            "p90": round(percentile(answered, .90), 1) if answered else None,
            "p95": round(percentile(answered, .95), 1) if answered else None,
            "max": round(max(answered), 1) if answered else None}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--runtime", default="", help="runtime root (default: the configured one)")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--json", dest="json_path", default="")
    parser.add_argument("--stalls", action="store_true",
                        help="list every call that never answered, and what else the relay "
                             "answered while it hung")
    parser.add_argument("--assumed-deadline", type=float, default=180.0,
                        help="how long a stalled call is taken to have waited (default: the "
                             "180 s first-byte bound that ends it)")
    args = parser.parse_args()

    if args.runtime:
        database = Path(args.runtime) / "studio.sqlite"
    else:
        from runtime.project_paths import runtime_root
        database = Path(runtime_root()) / "studio.sqlite"
    if not database.exists():
        print(f"no event log at {database}")
        return 0

    everything = calls(database, args.days)
    if not everything:
        print(f"no model calls in the last {args.days} days of {database}")
        return 0
    answered = [c["seconds"] for c in everything if c["seconds"] is not None]
    # A cancelled attempt is its sibling winning the race, which is the policy WORKING.
    # Counting it beside a deadline would report every successful hedge as a failure.
    superseded = [c for c in everything if c.get("outcome") in ("superseded", "cancelled")]
    silent = [c for c in everything
              if c["seconds"] is None and c.get("outcome") not in ("superseded", "cancelled")]
    legacy = [c for c in everything if c.get("legacy")]
    overall = spread(answered)

    print(f"model requests in the last {args.days} days of {database.parent.name}: "
          f"{len(everything):,}")
    print(f"  answered           {len(answered):,}")
    print(f"  never answered     {len(silent):,}  ({len(silent)/len(everything):.1%})   "
          f"<- the case a deadline cannot see from a probe")
    print(f"  lost a hedge race  {len(superseded):,}   <- cancelled because the other "
          f"attempt answered; not a failure")
    if legacy:
        print(f"  of which {len(legacy):,} predate attempt ids and are paired by task. "
              f"That pairing cannot\n  separate a hedge from a retry, so treat their "
              f"stall count as an upper bound.")
    print(f"\n  seconds to the answer: median {overall['median']}  p75 {overall['p75']}  "
          f"p90 {overall['p90']}  p95 {overall['p95']}  max {overall['max']}")

    hit = [c["seconds"] for c in everything
           if c["seconds"] is not None and c["prompt"] and c["cached"] / c["prompt"] > .3]
    miss = [c["seconds"] for c in everything
            if c["seconds"] is not None and c["prompt"] and c["cached"] / c["prompt"] <= .3]
    if hit and miss:
        print("\n  by prompt cache -- expected to be the main driver and it is not:")
        print(f"    hit  n={len(hit):5,}  median {statistics.median(hit):6.1f}s")
        print(f"    miss n={len(miss):5,}  median {statistics.median(miss):6.1f}s")

    by_day: dict[str, list] = {}
    for call in everything:
        by_day.setdefault(call["when"].date().isoformat(), []).append(call)
    print(f"\n  {'day':<12}{'calls':>7}{'silent':>8}{'median':>9}{'p90':>8}{'max':>8}")
    for day in sorted(by_day)[-14:]:
        group = by_day[day]
        ok = [c["seconds"] for c in group if c["seconds"] is not None]
        quiet = sum(1 for c in group if c["seconds"] is None)
        if not ok:
            print(f"  {day:<12}{len(group):>7}{quiet:>8}{'--':>9}{'--':>8}{'--':>8}")
            continue
        print(f"  {day:<12}{len(group):>7}{quiet:>8}{statistics.median(ok):>9.1f}"
              f"{percentile(ok, .90):>8.1f}{max(ok):>8.1f}")

    # The hedging question, printed rather than left in the docstring: within a band the
    # job is roughly fixed, so what is left is the server, and that is all a duplicate
    # request could escape. See the note at the top of this file for the decision it drove.
    bands = [(0, 0, "exactly 0"), (400, 600, "400-600"), (900, 1100, "900-1100"),
             (1900, 2100, "1900-2100"), (3000, 4100, "3000-4100"), (4100, 8000, "4100-8000")]
    with_tokens = [(c["seconds"], c.get("reasoning") or 0) for c in everything
                   if c["seconds"] is not None]
    shown = []
    for low, high, label in bands:
        inside = sorted(s for s, r in with_tokens if low <= r <= high)
        if len(inside) < 20:
            continue
        p50 = percentile(inside, .50)
        shown.append((label, len(inside), p50, percentile(inside, .90)))
    if shown:
        print("\n  within a reasoning-token band -- what a duplicate request could escape:")
        print(f"  {'reasoning tokens':<18}{'n':>7}{'p50':>8}{'p90':>8}{'p90/p50':>9}")
        for label, n, p50, p90 in shown:
            print(f"  {label:<18}{n:>7}{p50:>8.1f}{p90:>8.1f}{p90/max(p50,.001):>8.1f}x")
        ratios = sorted(p90 / max(p50, .001) for _, _, p50, p90 in shown)
        spread_within = ratios[len(ratios) // 2]
        medians = [p50 for _, _, p50, _ in shown]
        spread_across = max(medians) / max(min(medians), .001)
        print(f"  within a band {spread_within:.1f}x   across bands {spread_across:.1f}x")
        print("  Across >> within means a duplicate cannot outrun the THINKING. It is not\n"
              "  the reason the engine hedges: see the stall table, where the duplicate\n"
              "  outruns a stuck connection instead. Both tables are needed.")

    by_model: dict[str, list] = {}
    for call in everything:
        by_model.setdefault(str(call["model"] or "unknown"), []).append(call)
    if len(by_model) > 1:
        print(f"\n  {'model':<22}{'calls':>7}{'silent':>8}{'median':>9}{'p90':>8}")
        for model, group in sorted(by_model.items(), key=lambda kv: -len(kv[1])):
            ok = [c["seconds"] for c in group if c["seconds"] is not None]
            quiet = sum(1 for c in group if c["seconds"] is None)
            median = f"{statistics.median(ok):.1f}" if ok else "--"
            p90 = f"{percentile(ok, .90):.1f}" if ok else "--"
            print(f"  {model:<22}{len(group):>7}{quiet:>8}{median:>9}{p90:>8}")

    stalled = stalls(everything, args.assumed_deadline)
    if stalled:
        served = [s for s in stalled if s["concurrent"]]
        print(f"\n  calls that never answered: {len(stalled)} of {len(everything)} "
              f"({len(stalled) / len(everything) * 100:.1f}%)")
        print(f"  of those, {len(served)} had another call start AND finish entirely while "
              f"they hung,")
        print("  which is the relay serving its other traffic with this one request stuck --")
        print("  the condition a second request escapes and a longer deadline does not.")
        if args.stalls:
            print(f"\n  {'stalled at':<21}{'model':<24}{'concurrent':>11}{'median':>8}{'fastest':>9}")
            for row in stalled:
                when = row["when"].strftime("%Y-%m-%d %H:%M:%S")
                median = f"{row['median']:.1f}" if row["median"] is not None else "--"
                fastest = f"{row['fastest']:.1f}" if row["fastest"] is not None else "--"
                print(f"  {when:<21}{str(row['model'] or 'unknown'):<24}"
                      f"{row['concurrent']:>11}{median:>8}{fastest:>9}")
            print("\n  A zero in `concurrent` is not evidence the relay was down: it also "
                  "happens\n  when nothing else was being asked of it at that moment.")

    print("\n  A deadline or a hedge delay is a percentile of the column above, so quote the "
          "percentile\n  and the day it was measured on rather than the number alone -- these "
          "move.")
    if args.json_path:
        Path(args.json_path).write_text(json.dumps(
            {"overall": overall, "never_answered": len(silent), "total": len(everything)},
            indent=1), encoding="utf-8")
        print(f"  wrote {args.json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
