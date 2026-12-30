"""Formulation opens once there is a candidate to formulate, not once a route is settled.

A live run shortlisted three candidates, picked one, designed an expression construct, and
proposed jumping to the handoff document -- because the stage was struck out for the whole
stretch between choosing a candidate and choosing how to make it. The formulation only
happened because the researcher stopped and asked 我们制剂方案是不是没做.

What form something takes does not wait on how it is produced.
"""
from studio.pipeline import stage_status

BRIEF_WITHOUT_FORMULATION = [{"kind": "design_brief", "status": "answered", "payload": {
    "design_brief": {"deliverables": ["candidates", "evaluation"]}}}]

BASE = {"plan": {"objective": "针对大肠杆菌的抗菌肽"},
        "sources": [{"id": "s"}], "artifacts": [], "deliveries": [],
        "messages": [{"role": "user", "text": "帮我设计一条针对大肠杆菌的抗菌肽"}],
        "questions": BRIEF_WITHOUT_FORMULATION}


CHOSEN = [{"candidate_id": "AMP-528cec-008", "status": "selected", "note": "主候选"}]


def formulation(items, chosen=()):
    snapshot = {**BASE, "research_items": list(items), "candidate_dispositions": list(chosen)}
    rows = {row["key"]: row for row in stage_status(snapshot, [])}
    return rows["formulation"]


def test_before_a_shortlist_there_is_nothing_to_formulate():
    row = formulation([{"kind": "generation"}, {"kind": "evaluation"}])
    assert row["applicable"] is False
    assert "这一轮" in row["not_applicable_because"]


def test_choosing_candidates_opens_it_without_waiting_for_a_route():
    row = formulation([{"kind": "generation"}, {"kind": "evaluation"}], CHOSEN)
    assert row["applicable"] is True, row["not_applicable_because"]
    assert row["done"] is False


def test_it_stays_open_once_a_construct_settles_the_route_too():
    row = formulation([{"kind": "generation"}, {"kind": "evaluation"},
                       {"kind": "construct"}], CHOSEN)
    assert row["applicable"] is True, row["not_applicable_because"]
