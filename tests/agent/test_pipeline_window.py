"""A finished stage must not un-finish because the conversation got longer.

A researcher watched the progress line sit at 6/11 while work was being done, through
four more turns that produced a production route and a testing-condition manual. The
stage list was computed from the 400 most recent events of any kind, and that thread had
551: its testing-conditions milestone had already dropped off the back. Stage completion
is a property of the whole research, and the window quietly made it a property of how
much had happened lately -- so a completed stage could go backwards, invisibly.
"""
from __future__ import annotations

import json

import pytest

from studio.pipeline import STAGE_EVENT_KINDS, STAGES, stage_status


def milestone(kind):
    return {"kind": "research.milestone", "data": json.dumps({"kind": kind})}


def tool(name):
    return {"kind": "tool.completed", "data": json.dumps({"name": name})}


def noise(count):
    """Events of a kind that marks nothing -- the traffic a long turn generates."""
    return [{"kind": "engine.request", "data": "{}"} for _ in range(count)]


SNAPSHOT = {"research_items": [{"kind": "evaluation"}, {"kind": "generation"}],
            "plan": {"objective": "耐药鲍曼不动杆菌首轮设计"},
            "artifacts": [{"id": "artifact_1"}], "sources": [], "deliveries": []}


def done_keys(events):
    return {row["key"] for row in stage_status(SNAPSHOT, events) if row.get("done")}


def test_a_milestone_still_counts_after_hundreds_of_later_events():
    early = [milestone("assay_conditions")]
    assert "assay_conditions" in done_keys(early)
    # The same research, four turns later. Nothing was undone; only more happened.
    assert "assay_conditions" in done_keys(early + noise(600))


def test_the_kinds_the_store_selects_on_cover_every_stage_marker():
    """If a stage reads an event kind the store does not fetch, it can never complete."""
    for events in ([milestone("assay_conditions")], [tool("inspect_production_options")],
                   [{"kind": "screening.checked", "data": "{}"}]):
        assert events[0]["kind"] in STAGE_EVENT_KINDS


def test_the_order_specification_is_a_production_route():
    """Producing what to order is choosing chemical synthesis and saying what to order."""
    assert "production" not in done_keys([])
    assert "production" in done_keys([tool("synthesis_order_form")])


def test_a_stage_that_never_happened_stays_unfinished():
    assert "screening" not in done_keys(noise(600))
    assert "formulation" not in done_keys(noise(600))


def test_every_finished_stage_says_what_finished_it():
    rows = stage_status(SNAPSHOT, [milestone("assay_conditions"), tool("synthesis_order_form")])
    assert {row["key"] for row in rows} == {stage.key for stage in STAGES}
    for row in rows:
        if row.get("done"):
            assert str(row.get("evidence") or row.get("reason") or "").strip()
