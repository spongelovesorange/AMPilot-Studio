"""A whole model call that moved no work, twice in a row.

Measured over the production log: 69% of model responses emit exactly one tool, and
`update_research_plan` is 489 of those -- about one in four of every model call ever
made here. Ninety of them came straight after another response that had also done
nothing else, and one run reached sixteen consecutive plan updates. At the log's 7.9 s
median that is 93 minutes of wall clock, and a researcher watching a progress line.

Comparing payloads catches none of it: the plan content really does change each time.
What is wrong is the shape. The engine runs a response's tool calls together, so the
plan update is free when it travels with the tool that does the work -- and refusing it
here cannot strand that work, because one failing call does not cancel the others.
"""
from __future__ import annotations

import pytest

from studio.tools import the_previous_response_only_updated_the_plan

TASK = "task_1"


def activity(*events):
    return {"activity": [dict(e, task_id=e.get("task_id", TASK)) for e in events]}


def usage():
    return {"kind": "engine.usage"}


def tool(name):
    return {"kind": "tool.started", "data": {"name": name}}


def test_a_plan_update_after_a_plan_only_response_is_the_case():
    snapshot = activity(usage(), tool("update_research_plan"), usage())
    assert the_previous_response_only_updated_the_plan(snapshot, TASK)


def test_a_plan_update_after_real_work_is_fine():
    snapshot = activity(usage(), tool("prepare_candidates"), usage())
    assert not the_previous_response_only_updated_the_plan(snapshot, TASK)


def test_a_plan_update_batched_with_work_does_not_count_against_the_next_one():
    """The behaviour this is steering towards must not itself be penalised."""
    snapshot = activity(usage(), tool("update_research_plan"), tool("prepare_candidates"), usage())
    assert not the_previous_response_only_updated_the_plan(snapshot, TASK)


def test_the_first_plan_update_of_a_turn_is_never_refused():
    assert not the_previous_response_only_updated_the_plan(activity(usage()), TASK)
    assert not the_previous_response_only_updated_the_plan(activity(), TASK)


def test_a_truncated_activity_tail_is_not_mistaken_for_a_previous_response():
    """The snapshot keeps a window, so a turn's earlier responses can be off the end.

    Here the window begins mid-response: a plan update with no `engine.usage` before it.
    Counting that as "the previous response did nothing" would refuse the first plan
    update of every turn whose start has scrolled out of the window -- which is exactly
    the update that is worth making.
    """
    snapshot = activity(tool("update_research_plan"), usage())
    assert not the_previous_response_only_updated_the_plan(snapshot, TASK)


def test_another_task_in_the_same_thread_is_not_this_turn():
    snapshot = activity(usage(), dict(tool("update_research_plan"), task_id="task_2"), usage())
    assert not the_previous_response_only_updated_the_plan(snapshot, TASK)


def test_the_tool_itself_refuses_and_says_what_to_do_instead(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / "plan.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一条创面用抗菌肽。", "plan-client", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])

    def only_the_plan(snapshot, task_id):
        return True

    import studio.tools as module
    original = module.the_previous_response_only_updated_the_plan
    module.the_previous_response_only_updated_the_plan = only_the_plan
    try:
        with pytest.raises(ValueError) as raised:
            tools.update_research_plan(objective="再想一想")
    finally:
        module.the_previous_response_only_updated_the_plan = original
    said = str(raised.value)
    assert "did nothing but update this plan" in said
    assert "SAME response" in said, "the refusal has to name the cheaper shape"
    assert "ask_researcher" in said, "and the way out when the work genuinely cannot start"
