"""A plan id the model composed instead of read is repaired, not refused.

Reproduced by driving the interface on 2026-12-23. On the FIRST turn after the researcher
answered, the model sent

    update_research_plan(item_id="plan_milk_amp", version=1, ...)

for a thread holding no research items at all -- a readable slug of its own making, not an
id this store ever issued. `StudioStore.require` answered with a bare

    'Record not found'

which names neither the id, nor what ids are, nor what to do. The turn paid a full
round-trip (18.3 s, 29,533 prompt tokens) to learn it, the plan was never written, and the
run sat at 0 of 12 stages across two turns while the model asked another question instead.

Nothing here is ambiguous enough to spend a round-trip on: an id the thread does not hold
cannot mean "update that one". It means the first plan, or the plan that is on file.
"""
from __future__ import annotations

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools


OBJECTIVE = ("Develop an exploratory antimicrobial-peptide design and complete bench-handoff "
             "packet for post-pasteurisation addition to whole milk stored at 4 °C.")


def tools(tmp_path, prompt="I want to design an antimicrobial peptide for food spoilage bacteria."):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, prompt, "request-id", [])
    store.start(task["id"])
    return StudioTools(store, thread, task["id"])


def test_the_live_call_saves_the_first_plan_instead_of_failing(tmp_path):
    kit = tools(tmp_path)
    saved = kit.update_research_plan(objective=OBJECTIVE, item_id="plan_milk_amp", version=1)

    assert saved["kind"] == "plan" and saved["id"] != "plan_milk_amp", (
        "the plan is written, under the id the store issues")
    assert kit.store.snapshot(kit.thread_id)["plan"]["objective"] == OBJECTIVE

    repairs = " ".join(saved.get("auto_repaired") or [])
    assert "plan_milk_amp" in repairs, "the repair names the id that missed"
    assert "issued by the store" in repairs, (
        "and says what ids are, so the next call does not compose another one")


def test_the_plan_on_file_is_what_an_invented_id_updates(tmp_path):
    """A second call with a different invention must not fork a second plan."""
    kit = tools(tmp_path)
    first = kit.update_research_plan(objective=OBJECTIVE)
    again = kit.update_research_plan(objective=OBJECTIVE + " Revised.", item_id="plan_v2", version=7)

    assert again["id"] == first["id"], "one plan per research, whatever id the model names"
    plans = [r for r in kit.store.snapshot(kit.thread_id)["research_items"] if r["kind"] == "plan"]
    assert len(plans) == 1, f"a second plan would split the run's record in two: {plans}"
    assert first["id"] in " ".join(again.get("auto_repaired") or []), (
        "the repair names the real id, which is the thing the model needs next")


def test_an_id_that_names_another_kind_is_refused_for_that_reason(tmp_path):
    """The repair covers ids that name nothing. Writing a plan over saved work is worse
    than a round-trip, so that mistake keeps its refusal -- but gets the true reason.

    The store answered it with "This material changed. Read <id> at current version 1
    before updating", and the version was never wrong: the kind was. A model that does as
    that says re-reads the item, calls again with the same version, and is told the same
    thing forever.
    """
    kit = tools(tmp_path)
    other = kit.store.save_item(kit.thread_id, kit.task_id, "evaluation", "Batch 1", "body", {}, None, None)

    with pytest.raises(ValueError) as refused:
        kit.update_research_plan(objective=OBJECTIVE, item_id=other["id"], version=other["version"])
    said = str(refused.value)
    assert "evaluation" in said and "not" in said, "it names what the id actually is"
    assert "version is not the problem" in said, "and closes the loop the old message opened"
    assert "Record not found" not in said

    kept = kit.store.item(kit.thread_id, other["id"])
    assert kept["kind"] == "evaluation", "and the saved work is still there"
