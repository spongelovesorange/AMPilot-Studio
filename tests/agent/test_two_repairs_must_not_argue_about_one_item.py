"""Four refusals, alternating, about the same word.

Measured on a live run with claude-haiku-5-5 on 2026-10-17. The researcher asked for a
formulation. Two auto-repairs in `ask_researcher` both have an opinion about that:

  A  the researcher named it and the brief left it out  -> add it back, and tell the
     model to say in the question which deliverables this round will not reach
  B  it cannot exist before a candidate is chosen       -> keep it in deliverables, show
     it as a later round, and tell the model not to say this run returns it

Separately each is right. Together, on one item, they read as a contradiction, and the
model oscillated: it dropped formulation, was told it had been added back, put it in,
was told not to promise it, dropped it again -- four round-trips, no question asked, and
the turn died on the consistency check having produced nothing.

Nothing was wrong with the model. A has nothing to ask for on an item B is already
deferring, so it no longer asks.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools

ASKED_FOR_A_FORMULATION = (
    "我要针对耐碳青霉烯鲍曼不动杆菌设计一批抗菌肽，用于中心静脉导管涂层。"
    "请生成候选、评估，并给出外用制剂方案。")
OPTIONS = [{"label": "12–20 aa", "description": "保留足够结构空间。"},
           {"label": "12–16 aa", "description": "更短、更易合成。"}]
BRIEF = {"batch_size": 16, "length_range": [12, 20],
         "generator_constraints": "强制 12–20 aa；偏向高净正电；低 cysteine。",
         "post_generation_checks": "MIC、hemolysis、耐盐都只能后筛，生成时给不了保证。"}


def workspace(tmp_path):
    store = StudioStore(tmp_path / "repair.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, ASKED_FOR_A_FORMULATION, "repair-client", [])
    store.start(task["id"])
    return StudioTools(store, thread, task["id"])


def notes(tools, deliverables):
    """The auto-repair text a brief with these deliverables produces."""
    try:
        asked = tools.ask_researcher(
            "首轮用哪个长度窗口？", "它决定候选能否容纳两亲面。", OPTIONS,
            decision_context="已检索相关文献，建议先用 12–20 aa。",
            recommendation="我建议先用 12–20 aa。",
            design_brief=dict(BRIEF, deliverables=deliverables))
    except ValueError as refusal:
        return str(refusal)
    return " ".join(asked.get("auto_repaired") or [])


def test_leaving_the_formulation_out_is_not_also_asked_about(tmp_path):
    """A has nothing left to ask once B defers the same item."""
    said = notes(workspace(tmp_path), ["candidates", "evaluation"])
    assert "cannot exist before a candidate is chosen" in said, "B still speaks"
    assert "so it was added back" not in said, (
        "A must not also ask the model to account for an item B has already deferred -- "
        "that pair is what the live run oscillated between")


def test_including_it_is_told_plainly_not_to_remove_it_again(tmp_path):
    said = notes(workspace(tmp_path), ["candidates", "evaluation", "formulation"])
    assert "cannot exist before a candidate is chosen" in said
    assert "removing them is not the fix" in said, (
        "the model read B as 'you should not have included it' and removed it; the note "
        "now says what to do on the next attempt")


def test_a_deliverable_the_researcher_named_is_still_restored(tmp_path):
    """Quietening the note must not quietly drop the deliverable."""
    tools = workspace(tmp_path)
    notes(tools, ["candidates", "evaluation"])
    snapshot = tools.store.snapshot(tools.thread_id)
    brief = next((q.get("payload", {}).get("design_brief") for q in snapshot.get("questions", [])
                  if (q.get("payload") or {}).get("design_brief")), None)
    if brief is not None:
        assert "formulation" in (brief.get("deliverables") or []), (
            "the researcher asked for it; it stays on the list they are reading")
        assert "formulation" in (brief.get("later_rounds") or []), "shown as a later round"
