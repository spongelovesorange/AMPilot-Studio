"""Every recorded run, checked against what has to be true of a whole run.

The suite is two assertions and they need each other. A run a person confirmed must break no
invariant -- that is what stops these from firing on ordinary work. A run a person confirmed
was wrong must break exactly the ones it was exported for -- that is what stops an invariant
from being a function that returns nothing for every input, which would pass a suite made
only of good runs and catch nothing.

The traces came out of sixty-eight real threads. Their prose is not here; see the README.
"""
import json
import pathlib

import pytest

from studio.trajectory import INVARIANTS, check

TRACES = pathlib.Path(__file__).parent / "traces"


def trajectories():
    return sorted(TRACES.glob("*.json"))


def load(path):
    return json.loads(path.read_text())


def named(paths):
    return [pytest.param(path, id=path.stem) for path in paths]


def test_there_are_traces_of_both_kinds():
    """A suite of only good runs proves nothing, and a suite of only bad ones proves less."""
    verdicts = {load(path)["verdict"] for path in trajectories()}
    assert verdicts == {"confirmed", "failing"}


@pytest.mark.parametrize("path", named(trajectories()))
def test_a_trace_says_what_it_is(path):
    record = load(path)
    assert record["verdict"] in ("confirmed", "failing")
    assert record["why"].strip(), "a trace with no line saying what a person checked is not evidence"
    assert record["steps"], "nothing was recorded"
    assert set(record["violates"]) <= set(INVARIANTS), \
        "names an invariant that does not exist: " + str(sorted(set(record["violates"]) - set(INVARIANTS)))
    assert (record["verdict"] == "failing") == bool(record["violates"])


@pytest.mark.parametrize("path", named(trajectories()))
def test_a_run_breaks_exactly_what_its_verdict_says(path):
    """Both directions at once. A confirmed run breaks nothing; a failing run breaks what it
    was exported for and nothing besides -- an extra finding is a false alarm on a real run
    and is the thing that makes people turn a suite off."""
    record = load(path)
    broken = check(record)
    assert sorted(broken) == sorted(record["violates"]), (
        "expected " + str(sorted(record["violates"])) + ", found " + json.dumps(broken, indent=1))


def test_every_invariant_is_held_up_by_a_run_that_breaks_it():
    """An invariant nothing exercises is a claim nobody has checked. Adding one means finding
    or recording the run it is about, which is the point: these come from what happened."""
    exercised = {name for path in trajectories() for name in load(path)["violates"]}
    assert exercised == set(INVARIANTS), \
        "no failing trace covers: " + str(sorted(set(INVARIANTS) - exercised))


@pytest.mark.parametrize("path", named(trajectories()))
def test_no_researchers_prose_is_committed(path):
    """The fixture holds structure. These threads are unpublished peptide designs, and a file
    of them could not be in this repository at all -- the exporter refuses to write one, and
    this refuses to let one sit here if the rule ever changes."""
    import re
    identifier = re.compile(r"[A-Za-z0-9_.:/#+-]{1,64}")
    record = load(path)
    record.pop("why")
    found = []

    def walk(value):
        if isinstance(value, str) and value and not identifier.fullmatch(value):
            found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(record)
    assert found == [], "prose in a committed trace: " + repr(found[:3])
