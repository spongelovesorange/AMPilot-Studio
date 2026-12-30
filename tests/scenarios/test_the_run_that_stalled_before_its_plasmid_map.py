"""先走012这条 直接走E coli, and the software did not know a candidate had been chosen.

One live run, four symptoms, one cause. The researcher answered six questions, named the
candidate they wanted in their own words, and got a generation and an evaluation: no
construct, no plasmid map, no document at all. They reported it as 流程还是不清晰、上面的进度条
还是跳着走、搞到最后选项没了、质粒图也没跑出来.

  * `先走` was not in the vocabulary that decides whether a message picks a candidate, so
    researcher_chose_candidates returned nothing.
  * The shortlist stage therefore stayed open -- it only counted dispositions the model had
    written -- and the progress bar kept a hole where their decision was.
  * design_expression_insert refuses without a chosen candidate, so the map was never built.
  * The production stage had completed, out of order, from the route card they answered.
    That drove the frontier past four open stages and 下一步 read 交接文档: write up work that
    had not been done.
"""
import pytest

from studio.input_needs import CHOOSING, researcher_chose_candidates
from studio.next_step import next_step
from studio.pipeline import STAGES, stage_status

BATCH = ["AMP-c093c0-%03d" % n for n in range(1, 17)]


def said(*messages):
    """A batch on the record and the researcher's own words about it."""
    return {"messages": [{"role": "user", "text": text} for text in messages],
            "research_items": [{"kind": "evaluation", "candidate_ids": list(BATCH)}]}


def test_the_message_that_picked_a_candidate_now_picks_one():
    assert researcher_chose_candidates(said("先走012这条 直接走E coli")) == {"AMP-c093c0-012"}


@pytest.mark.parametrize("message", ["就走这条 012", "直接走 012", "上012", "押012试试",
                                     "保留012", "go ahead with 012", "start with 012"])
def test_the_other_ways_people_commit_to_one(message):
    assert researcher_chose_candidates(said(message)) == {"AMP-c093c0-012"}


@pytest.mark.parametrize("message", ["012 走表达行不行？", "005 为什么这么弱？",
                                     "012 和 015 有什么区别", "上次012怎么样", "这批走向怎么样"])
def test_asking_about_a_candidate_is_not_choosing_it(message):
    """The rule the vocabulary serves is unchanged: a bare mention is not a choice."""
    assert researcher_chose_candidates(said(message)) == set()
    assert not CHOOSING.search(message) or not researcher_chose_candidates(said(message))


def test_their_own_pick_closes_the_shortlist_step():
    """A shortlist is a decision, and the person who made it is the one whose record should
    close the step. It used to wait for a disposition the model had to write."""
    rows = {row["key"]: row for row in stage_status(said("先走012这条"))}
    assert rows["shortlist"]["done"]
    assert "你已选定" in rows["shortlist"]["evidence_zh"]


def stages(done, not_applicable=()):
    return [{"key": s.key, "name_zh": s.name_zh, "name_en": s.name_en,
             "gives_zh": s.gives_zh, "gives_en": s.gives_en,
             "done": s.key in done, "applicable": s.key not in not_applicable,
             "not_applicable_because": "", "evidence": "", "needed_for_handoff": s.needed_for_handoff}
            for s in STAGES]


# What that run held when 下一步 read 交接文档: a route chosen, and four stages still open.
THE_RUN = {"scenario", "precedent", "constraints", "generation", "characterization",
           "screening", "shortlist", "production"}


def test_the_handoff_does_not_jump_the_queue():
    """交接文档 was offered with 使用环境 and 制剂方案 empty behind it. The handoff is the end,
    not a step to take while the work is unfinished.

    制剂方案 is what it names now, not 使用环境. Both were open then and both still are; the
    difference is that 使用环境 is no longer offered as work, because nothing closes it on its
    own -- it is recorded when the formulation review reads the matrix. Offering it was its own
    stall: a later English run answered its way to 7 of 12 and then sat there being asked more
    questions, because the step it was given named no act. 制剂方案 owns review_formulation,
    and closing it closes 使用环境 with it.
    """
    step = next_step({}, stages(THE_RUN), chinese=True)
    assert step["key"] == "formulation"
    assert not step.get("is_a_gap_behind_the_work"), "it is not a gap; it is the work"


def test_a_gap_a_phase_behind_is_still_a_gap():
    """The rule that was there first. A run that reached a construct with no literature
    search behind it has a real gap at 先例调研, and going back to it is not what follows a
    construct -- so the phase is what decides, not the index."""
    reached_a_construct = {"scenario", "constraints", "generation", "characterization",
                           "screening", "shortlist", "environment", "production", "assay_conditions"}
    step = next_step({}, stages(reached_a_construct), chinese=True)
    assert step["key"] != "precedent"
    assert step["key"] == "formulation", "the open stage in the phase the work has reached"


def test_the_construct_is_no_longer_refused_for_a_choice_they_made(tmp_path):
    """The map that never came. design_expression_insert asks the same question the shortlist
    stage does, so unblocking one unblocks the other."""
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools

    store = StudioStore(tmp_path / "chose.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批候选。", "client-abcdefgh", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "evaluation", "Batch", "",
                    {"summary": [{"candidate_id": cid} for cid in BATCH],
                     "candidates": [{"candidate_id": cid} for cid in BATCH]})
    store.submit(thread, "先走012这条 直接走E coli", "client-ijklmnop", [])

    tools = StudioTools(store, thread, task["id"])
    tools._needs_the_researchers_choice(["AMP-c093c0-012"], "An expression construct")
