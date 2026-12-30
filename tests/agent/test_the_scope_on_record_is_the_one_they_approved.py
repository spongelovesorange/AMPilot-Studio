"""required_outputs may not exceed the deliverables the researcher approved.

Reported six times, in these words: 制剂方案也不知道放在哪儿了 就放在生成的那一步了 /
制剂又在计算评估这一步莫名跑出来了 / 还是在生成筛选这一步出来制剂了啊 / 我说更保守下一批
直接就全部完成了 / 这一次又磨人了化学合成最后几步直接一步到位了. Every one of them is the
same shape, and three live threads show it exactly:

    更保守的低溶血下一批      -> generation, evaluation, formulation, figure, DOCUMENT
    先做可释放/持续释放水凝胶  -> formulation, figure, DOCUMENT
    水凝胶为主                -> formulation, figure, DOCUMENT

One short answer, a formulation review and a finished handoff document in the same turn,
so the researcher never saw the formulation before it was written into a deliverable.

The cause is not the model being eager. In all three the researcher had approved a design
brief whose deliverables were candidates, evaluation, formulation -- and no report -- while
the plan's required_outputs, which the model writes, read generation, evaluation,
formulation, illustrated_report. The completion review then held the turn to the model's
own list. Two lists, and the one that won was not the researcher's.

update_research_plan already compared them, in one direction: it adds back a deliverable
the plan dropped. Adding one nobody approved went straight through. This is the other
direction, and it is deliberately a demotion rather than a refusal -- an unapproved output
stops being required work, and stays available to anyone who asks for it.

I had answered this five times with a new per-tool gate each time. PolicyGuide's argument
for why that keeps failing is the reason this one is written here instead: checking each
action independently cannot capture what emerges from a sequence, so the constraint has to
sit on the trajectory. required_outputs IS the trajectory's own declared scope, and it was
the one thing nobody was checking against the researcher.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools


BRIEF = {"batch_size": 16, "length_range": [16, 24],
         "generator_constraints": "偏阳离子、适度疏水、无 Cys",
         "post_generation_checks": "低溶血与耐盐只能生成后筛或做实验",
         "deliverables": ["candidates", "evaluation", "formulation"]}


def approved(tmp_path, deliverables=None):
    """A thread where the researcher has answered a brief, as all three live ones had."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽", "request-id", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    question = tools.ask_researcher(
        "这个首轮 brief 可以直接开始吗？", "它决定这一轮生成什么、之后交付什么。",
        [{"label": "按这个 brief 开始", "description": "16 条，16–24 aa。"},
         {"label": "把批量改小", "description": "先跑 8 条。"}],
        recommendation="按这个 brief 开始：16 条足够看清分布。",
        question_kind="decision", design_brief={**BRIEF, **({"deliverables": deliverables} if deliverables else {})})
    follow, _ = store.submit(thread, "按这个 brief 开始", "answer", [], question["id"])
    store.start(follow["id"])
    return store, thread, StudioTools(store, thread, follow["id"])


def plan_with(tools, outputs):
    return tools.update_research_plan("为烧伤创面设计抗菌肽候选", work_items=[],
                                      required_outputs=outputs)


def saved_outputs(store, thread):
    return (store.snapshot(thread)["plan"] or {}).get("required_outputs")


def test_a_report_nobody_approved_is_not_required_work(tmp_path):
    """The incident, in its own numbers."""
    store, thread, tools = approved(tmp_path)
    plan_with(tools, ["generation", "evaluation", "formulation", "illustrated_report"])
    assert saved_outputs(store, thread) == ["evaluation", "formulation", "generation"]


def test_it_says_what_it_removed_and_what_to_do_about_it(tmp_path):
    store, thread, tools = approved(tmp_path)
    result = plan_with(tools, ["generation", "evaluation", "formulation", "illustrated_report"])
    said = " ".join(result.get("plan_repairs") or []) + " " + str(result)
    assert "illustrated_report" in said
    assert "ask_researcher" in said, 'the way back in is to put the scope to them, not to guess'


def test_what_they_did_approve_is_still_required(tmp_path):
    """The rule this one is the other half of: a dropped deliverable comes back."""
    store, thread, tools = approved(tmp_path)
    plan_with(tools, ["generation"])
    assert saved_outputs(store, thread) == ["evaluation", "formulation", "generation"]


def test_a_report_they_did_approve_stays_required(tmp_path):
    store, thread, tools = approved(tmp_path, ["candidates", "evaluation", "illustrated_report"])
    plan_with(tools, ["generation", "evaluation", "illustrated_report"])
    assert "illustrated_report" in saved_outputs(store, thread)


def test_an_experiment_plan_approves_the_report_that_carries_it(tmp_path):
    """experiment_plan is delivered inside illustrated_report rather than as its own output,
    so approving one approves the other -- the mapping already says so."""
    store, thread, tools = approved(tmp_path, ["candidates", "experiment_plan"])
    plan_with(tools, ["generation", "illustrated_report"])
    assert "illustrated_report" in saved_outputs(store, thread)


def test_with_no_approved_brief_nothing_is_capped(tmp_path):
    """A thread that never put a brief to the researcher has no approved scope to read, and
    inventing one would be worse than the gap."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "帮我看看这条肽", "request-id", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    plan_with(tools, ["illustrated_report"])
    assert saved_outputs(store, thread) == ["illustrated_report"]
