"""A replay is evidence only if the policy could not read the answers.

The guard is the type, not a convention. `oracle.Candidate` is what a policy chooses from and
it has no value on it, no bound and no channel -- there is no field to peek at. The readings
sit in a private dictionary that only `reveal` opens, and `reveal` charges the budget and
writes a ledger entry.

What a pass establishes: the candidate type carries nothing it would be cheating to see, the
budget is spent rather than advisory, asking twice is free and recorded as a repeat, and the
declared evaluation target maps a censored reading to the ceiling instead of inventing a value
for it.
"""
from __future__ import annotations

import dataclasses
import math

import pytest

from amp.measure.observations import EXACT, LEFT, RIGHT, Observation
from amp.measure.oracle import (BudgetExhausted, Candidate, Oracle, planning_bounds,
                                truncated_truth)


def reading(identifier: str, *, sequence: str = "GIGKFLHSAKKF", channel: str = EXACT,
            value: float | None = 8.0, low: float | None = None, high: float | None = None,
            organism: str = "Escherichia coli", strain: str = "ATCC 25922") -> Observation:
    return Observation(
        observation_id=identifier, peptide_id=f"P-{identifier}", sequence=sequence,
        endpoint="mic", channel=channel, value_um=value,
        low_um=value if channel == EXACT else low, high_um=value if channel == EXACT else high,
        organism=organism, strain=strain, organism_class="gram_negative",
        organism_group="bacteria", gram="-", reported_value="8", reported_unit="uM",
        converted=False, molecular_form_complete=True, source_context="detail",
        source_databases=("DBAASP",), study_key="PMID:1")


def test_the_candidate_a_policy_sees_carries_no_answer():
    fields = {field.name for field in dataclasses.fields(Candidate)}
    forbidden = {"value_um", "low_um", "high_um", "channel", "percent", "value", "bound",
                 "reported_value", "log2_bounds"}
    assert not fields & forbidden, f"a policy can read {sorted(fields & forbidden)}"
    assert fields == {"observation_id", "sequence", "organism", "strain", "target_key",
                      "organism_class", "planning_bound_log2", "cost"}


def test_the_budget_is_spent_and_not_advisory():
    rows = [reading(f"r{index}") for index in range(5)]
    oracle = Oracle.seal(rows, budget=2)
    assert len(oracle.candidates()) == 5
    assert oracle.remaining == 2
    oracle.reveal("r0", policy="test")
    oracle.reveal("r1", policy="test")
    assert oracle.remaining == 0
    with pytest.raises(BudgetExhausted):
        oracle.reveal("r2", policy="test")
    assert len(oracle.candidates()) == 3
    with pytest.raises(KeyError):
        oracle.reveal("nothing-like-this")


def test_asking_twice_is_free_and_is_recorded_as_a_repeat():
    """Reading a recorded number again is not a new experiment."""
    oracle = Oracle.seal([reading("r0"), reading("r1")], budget=2)
    first = oracle.reveal("r0", policy="p")
    again = oracle.reveal("r0", policy="p")
    assert first is again
    assert oracle.spent == 1
    ledger = oracle.ledger()
    assert ledger["reveals"] == 1
    assert ledger["repeat_requests"] == 1
    assert ledger["sealed_readings"] == 2
    assert [entry["repeat"] for entry in ledger["entries"]] == [False, True]
    assert ledger["entries"][0]["policy"] == "p"


def test_the_ledger_counts_what_was_opened_by_channel():
    rows = [reading("a"), reading("b", channel=RIGHT, value=None, low=64.0),
            reading("c", channel=LEFT, value=None, high=0.5)]
    oracle = Oracle.seal(rows, budget=3)
    for identifier in ("a", "b", "c"):
        oracle.reveal(identifier)
    assert oracle.ledger()["revealed_by_channel"] == {"exact": 1, "left": 1, "right": 1}
    assert len(oracle.revealed()) == 3


def test_the_planning_bound_is_known_before_the_reading():
    """It comes from other studies' readings, so it cannot encode the answer."""
    rows = [reading(f"r{index}", channel=RIGHT, value=None, low=64.0) for index in range(3)]
    rows += [reading(f"e{index}", value=4.0) for index in range(30)]
    bounds = planning_bounds(rows)
    assert bounds["Escherichia coli"] == pytest.approx(math.log2(64.0))
    oracle = Oracle.seal(rows, budget=1, planning_bounds=bounds)
    assert oracle.planning_bound(rows[0]) == pytest.approx(6.0)
    # Nothing known about an organism: an infinite bound, which makes the censoring factor 1.
    other = reading("x", organism="Nothing seen before", strain="")
    assert oracle.planning_bound(other) in (math.inf, bounds.get("", math.inf))


def test_a_censored_reading_maps_to_the_ceiling_and_not_to_a_number():
    """The declared evaluation target, which is identifiable from the record."""
    ceiling = 6.0          # 64 uM
    rows = [reading("a", value=8.0),                                   # 3.0 log2
            reading("b", channel=RIGHT, value=None, low=64.0),         # -> the ceiling
            reading("c", value=256.0),                                 # above it -> ceiling
            reading("d", channel=LEFT, value=None, high=0.5)]          # -1.0 log2
    truth = truncated_truth(rows, ceiling)
    key = (rows[0].sequence, rows[0].target_key)
    # Every reading here is on the same peptide and target, so they average after truncation.
    assert key in truth
    assert truth[key] == pytest.approx((3.0 + 6.0 + 6.0 - 1.0) / 4)
    # The ceiling is a ceiling: nothing in the declared target is above it.
    assert all(value <= ceiling + 1e-9 for value in truth.values())
