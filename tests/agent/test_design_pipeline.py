"""A whole stage of the design can go missing with every action-local gate happy.

A researcher asked for an MPS compatibility screening plan. The turn searched,
read sources, generated, evaluated, screened and assembled a report -- and never
called the formulation review, the tool built for exactly that question. Nothing
objected, because every guard in this codebase watches one action: a declined
choice, a question asked in prose, an answer with no work behind it. None of them
can see a stage of the procedure simply not happen.

So the stages are tracked outside the model, completion is computed from what the
research holds rather than from what the model says it did, and a handoff saved
over a gap says so.
"""
import json

import pytest

from runtime.studio_store import StudioStore
from studio.pipeline import STAGES, gaps_behind_a_handoff, progress_line, stage_status


def milestone(kind):
    return {"kind": "research.milestone", "data": json.dumps({"kind": kind})}


def tool(name):
    return {"kind": "tool.completed", "data": json.dumps({"name": name})}


def snapshot(**parts):
    base = {"research_items": [], "plan": None, "sources": [], "artifacts": []}
    base.update(parts)
    return base


def by_key(status):
    return {row["key"]: row for row in status}


def test_a_stage_is_done_when_the_research_holds_its_output():
    status = by_key(stage_status(snapshot(
        plan={"objective": "设计镜片表面固定化短肽"},
        sources=[{"id": "s_1"}, {"id": "s_2"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
        artifacts=[{"id": "artifact_1", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}],
    ), [milestone("assay_conditions"), {"kind": "screening.checked", "data": "{}"}]))

    for key in ("scenario", "precedent", "constraints", "generation", "characterization",
                "screening", "shortlist", "formulation", "assay_conditions", "handoff"):
        assert status[key]["done"], key
        # And says what made it count, so "why is this ticked" has an answer.
        assert status[key]["evidence"], key
    assert not status["production"]["done"]
    assert status["production"]["evidence"] == ""


def test_an_empty_research_has_no_stage_done():
    status = stage_status(snapshot())
    assert not any(row["done"] for row in status)
    assert len(status) == len(STAGES) == 12


def test_the_missing_formulation_stage_is_named_when_a_handoff_is_saved():
    """The live failure, as a test."""
    note = gaps_behind_a_handoff(snapshot(
        plan={"objective": "x"}, sources=[{"id": "s_1"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}],
        artifacts=[{"id": "artifact_1"}],
    ), [milestone("assay_conditions")])

    assert note and "Formulation" in note
    # It says what the stage would have given, not just its name.
    assert "the dosage form and what it has to survive" in note
    # And it asks for one of two honest outcomes, never silence.
    assert "not needed for this request" in note and "say so" in note


def test_a_complete_pipeline_reports_nothing():
    note = gaps_behind_a_handoff(snapshot(
        plan={"objective": "x"}, sources=[{"id": "s_1"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"},
                        {"kind": "formulation"}, {"kind": "construct"}],
        artifacts=[{"id": "artifact_1", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}],
    ), [milestone("assay_conditions")])
    assert note is None


def test_it_reports_nothing_until_a_handoff_exists():
    """Mid-design, a stage that has not happened yet is not a gap."""
    assert gaps_behind_a_handoff(snapshot(
        plan={"objective": "x"},
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}],
    )) is None


def test_research_with_no_candidates_is_not_held_to_the_design_pipeline():
    """A literature answer or a standalone note has no design stages to be missing.

    Without this the gate fired on every thread that saved any document, which is
    both wrong and loud.
    """
    assert gaps_behind_a_handoff(snapshot(
        plan={"objective": "read about AMPs"}, sources=[{"id": "s_1"}],
        artifacts=[{"id": "artifact_1"}],
    )) is None


def test_an_optional_stage_does_not_make_a_handoff_incomplete():
    """Screening needs a stated requirement to screen against, and a production
    route can be undecided on purpose. Neither is an omission."""
    note = gaps_behind_a_handoff(snapshot(
        plan={"objective": "x"}, sources=[{"id": "s_1"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
        artifacts=[{"id": "artifact_1", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}],
    ), [milestone("assay_conditions")])
    assert note is None


def test_the_progress_line_reads_without_knowing_the_pipeline_exists():
    status = stage_status(snapshot(
        plan={"objective": "x"}, sources=[{"id": "s_1"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}]))
    line = progress_line(status, chinese=True)
    # Out of the stages that apply to this research, not out of twelve. The panel has
    # always divided this way -- ResearchOverview.vue renders finished/applicable.length --
    # and this sentence, the one published into chat, counted every stage including the
    # ones the same module had marked not applicable. The two disagreed about one research.
    assert "已完成 5/11 个阶段" in line
    assert "制剂方案" in line or "测试条件规范" in line
    # 11 on an empty thread too, because stage_status already marks screening not
    # applicable there and the panel has always counted it that way. The denominator
    # follows the research rather than the pipeline's full length.
    assert progress_line(stage_status(snapshot()), chinese=False).startswith("0 of 11")


def test_an_optional_stage_is_not_listed_as_missing():
    """A short linear peptide made by chemical synthesis never produces a
    construct, so its production stage stays grey -- correctly. Listing it as
    "still missing" reads as an omission when no expression work was needed."""
    nearly = snapshot(plan={"objective": "x"}, sources=[{"id": "s_1"}],
                      research_items=[{"kind": "generation"}, {"kind": "evaluation"},
                                      {"kind": "formulation"}],
                      artifacts=[{"id": "a", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}])
    line = progress_line(stage_status(nearly, [milestone("assay_conditions")]), chinese=True)
    assert "生产路线" not in line and "计算筛选" not in line
    assert "交接需要的都齐了" in line
    # Of the eleven that apply here; screening is out of scope on this thread and the
    # panel already leaves it out of its own count.
    assert "10/11" in line


def test_the_snapshot_carries_the_status_so_the_interface_can_show_it(tmp_path):
    store = StudioStore(tmp_path / "pipeline.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design peptides", "request", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "1 candidate",
                    {"summary": [{"candidate_id": "AMP-1"}]})
    pipeline = by_key(store.snapshot(thread)["pipeline"])
    assert pipeline["characterization"]["done"]
    assert not pipeline["formulation"]["done"]
    assert pipeline["formulation"]["gives_zh"]
    # The status reads the deliveries, so it has to be computed after them. Building
    # it first handed every stage an empty list, which is how a production route saved
    # in the handoff went on reading as undecided.
    store.emit(thread, task["id"], "document.delivery",
               {"key": "artifact_1", "status": "saved", "artifact_id": "artifact_1",
                "handoff_proposal": {"production_route": "chemical_synthesis"}})
    # The proposed route reaches the stage, which is what this test is about. It does not
    # close it: nothing has been produced to synthesise from yet.
    production = by_key(store.snapshot(thread)["pipeline"])["production"]
    assert "化学合成" in production["open_because_zh"]


def test_completion_never_reads_the_models_prose():
    """A stage counts on a saved output. A turn that says it reviewed the
    formulation, and saved nothing, has not done the stage."""
    claimed = snapshot(plan={"objective": "我已经完成了制剂评审和测试条件"},
                       research_items=[{"kind": "evaluation"}])
    status = by_key(stage_status(claimed))
    assert not status["formulation"]["done"]
    assert not status["assay_conditions"]["done"]


def test_a_shortlist_counts_only_when_it_is_written_down():
    """Screening is a filter; the shortlist is a decision.

    The literature treats selection as its own step -- "peptides that exhibit good
    activity are selected for further testing" -- and without it the formulation
    review's "least exposed of these three" ranks a set nobody chose on the record.
    """
    said = snapshot(plan={"objective": "我选了 003、014、002 往下走"},
                    research_items=[{"kind": "evaluation"}])
    assert not by_key(stage_status(said))["shortlist"]["done"]

    written = snapshot(research_items=[{"kind": "evaluation"}],
                       artifacts=[{"id": "a", "content": "| AMP-abcdef-003 | 纳入比较（报告提案） | 低刺激锚点 |"}])
    assert by_key(stage_status(written))["shortlist"]["done"]

    decided = snapshot(research_items=[{"kind": "evaluation"}],
                       decisions=[{"revoked": False, "payload": {"text": "推进 AMP-abcdef-003"}}])
    assert by_key(stage_status(decided))["shortlist"]["done"]

    # A direction is not a shortlist. The decision keeps the question it answered, and a
    # question about which way to take the NEXT batch carries every candidate ID in its
    # context -- so reading the whole payload turned 更保守的低溶血下一批, which names no
    # candidate at all, into a recorded narrowing. That turned this stage green and opened
    # the gate that holds a whole-batch formulation review until someone has chosen.
    a_direction = snapshot(
        research_items=[{"kind": "evaluation"}],
        decisions=[{"revoked": False, "title": "更保守的低溶血下一批",
                    "payload": {"action": "user_choice", "answer": "更保守的低溶血下一批",
                                "question": "下一轮你更想把设计往哪边收缩？",
                                "proposal_context": "本批 AMP-abcdef-002、AMP-abcdef-004、"
                                                    "AMP-abcdef-007 过了探索性门槛。"}}])
    assert not by_key(stage_status(a_direction))["shortlist"]["done"], \
        'the researcher chose a direction for the next batch, not candidates from this one'


def test_formulation_before_any_recorded_shortlist_is_called_out():
    note = gaps_behind_a_handoff(snapshot(
        plan={"objective": "x"}, sources=[{"id": "s_1"}],
        research_items=[{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
        artifacts=[{"id": "artifact_1"}],
    ), [milestone("assay_conditions")])
    assert note and "before any shortlist was recorded" in note
    assert "a set nobody chose on the record" in note


def with_candidates(**parts):
    base = dict(plan={"objective": "x"}, sources=[{"id": "s_1"}],
                research_items=[{"kind": "generation"}, {"kind": "evaluation"}], artifacts=[])
    base.update(parts)
    return snapshot(**base)


def test_a_turn_that_researched_and_stopped_is_told_what_is_reachable():
    """A live turn searched thirteen times, read seven sources, reached a judgement
    and ended on "what would change my mind" -- no question, no saved output. The
    researcher asked what they were supposed to say next."""
    from studio.pipeline import ended_without_a_next_step
    note = ended_without_a_next_step(with_candidates(), "结论：值得继续看，但还缺三组数据。",
                                     tools_used=["search_evidence", "read_source", "update_research_plan"])
    # Screening is optional and constraints are a byproduct, so the act to name
    # after characterisation is the shortlist.
    assert note and "Shortlist" in note
    assert "no saved result" in note and "on a card" in note


def test_a_turn_that_saved_something_is_left_alone():
    from studio.pipeline import ended_without_a_next_step
    for tool_name in ("review_formulation", "screen_candidates", "assemble_research_report"):
        assert ended_without_a_next_step(with_candidates(), "做完了。", tools_used=["search_evidence", tool_name]) is None


def test_a_turn_that_asked_the_researcher_is_left_alone():
    """Handing the next move over deliberately is not the same as dropping it."""
    from studio.pipeline import ended_without_a_next_step
    assert ended_without_a_next_step(with_candidates(), "先确认一件事。",
                                     tools_used=["search_evidence", "ask_researcher"]) is None


def test_a_literature_question_with_no_candidates_is_never_nagged():
    from studio.pipeline import ended_without_a_next_step
    assert ended_without_a_next_step(
        snapshot(plan={"objective": "read about AMPs"}, sources=[{"id": "s_1"}]),
        "这方面的文献是这样的。", tools_used=["search_evidence", "read_source"]) is None


def test_a_finished_design_is_not_nagged_either():
    from studio.pipeline import ended_without_a_next_step
    done = snapshot(plan={"objective": "x"}, sources=[{"id": "s_1"}],
                    research_items=[{"kind": "generation"}, {"kind": "evaluation"},
                                    {"kind": "formulation"}, {"kind": "construct"}],
                    artifacts=[{"id": "a", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}])
    assert ended_without_a_next_step(done, "都做完了。", tools_used=["read_source"],
                                     events=[milestone("assay_conditions")]) is None


def test_an_empty_answer_is_not_a_missing_next_step():
    from studio.pipeline import ended_without_a_next_step
    assert ended_without_a_next_step(with_candidates(), "   ", tools_used=[]) is None


def test_answering_from_saved_work_is_a_complete_turn():
    """A turn that researched nothing and answered from context is not stalling.

    Nagging it to advance the design would read intent out of the absence of a
    tool call -- and it broke a resume-after-interruption path that legitimately
    replies from the saved comparison.
    """
    from studio.pipeline import ended_without_a_next_step
    assert ended_without_a_next_step(with_candidates(), "016 的净电荷是 +0.63。", tools_used=[]) is None
    assert ended_without_a_next_step(with_candidates(), "用已保存的候选比较。",
                                     tools_used=["update_research_plan"]) is None


def test_a_plan_that_declared_it_would_generate_is_held_to_it():
    """Before any candidate exists, the declaration is the only structural signal
    that this is a design rather than a question."""
    from studio.pipeline import ended_without_a_next_step
    promised = snapshot(plan={"objective": "x", "required_outputs": ["generation", "evaluation"]},
                        sources=[{"id": "s_1"}])
    note = ended_without_a_next_step(promised, "先说说文献怎么讲。",
                                     tools_used=["search_evidence", "read_source"])
    # Design constraints come with the batch, so the act to ask for is the batch.
    assert note and "Sequences" in note, note


def test_an_exploratory_question_is_not_pushed_into_designing():
    """The opening turn of a new question has no structural difference from a
    stalled one, so this errs toward silence."""
    from studio.pipeline import ended_without_a_next_step
    asked = snapshot(plan={"objective": "看看 AMP 能不能用在敷料里"}, sources=[{"id": "s_1"}])
    assert ended_without_a_next_step(asked, "能用，但要选载体。",
                                     tools_used=["search_evidence", "read_source"]) is None


def test_the_proposed_route_reaches_the_stage_without_closing_it():
    """This test used to assert that the handoff's route closed the stage, because when it
    was written -- 2026-09-25 -- a construct or a route comparison was the only way to
    reach it, and a topical or eye-drop run was never going to produce either.

    synthesis_order_form landed three days later, on 2026-09-28, and gives chemical
    synthesis the artifact it had been missing: it has run 39 times since and completed 34.
    The premise expired and the assertion stayed, holding the stage closed on a sentence in
    a handoff. The route must still reach the panel -- that part was the point -- but what
    closes the stage is the order specification or the construct.
    """
    parts = dict(plan={"objective": "x"}, sources=[{"id": "s_1"}],
                 research_items=[{"kind": "generation"}, {"kind": "evaluation"}, {"kind": "formulation"}],
                 artifacts=[{"id": "a", "content": "| AMP-1 | 纳入比较（报告提案） | 理由 |"}])
    undecided = by_key(stage_status(snapshot(**parts, deliveries=[
        {"handoff_proposal": {"production_route": "undecided"}}]), [milestone("assay_conditions")]))
    assert not undecided["production"]["done"]
    decided = by_key(stage_status(snapshot(**parts, deliveries=[
        {"handoff_proposal": {"production_route": "chemical_synthesis"}}]), [milestone("assay_conditions")]))
    assert not decided["production"]["done"], "a proposal is not an order specification"
    assert "化学合成" in decided["production"]["open_because_zh"], 'in the researcher\'s words, not the enum\'s'
    assert "chemical_synthesis" not in decided["production"]["open_because_zh"]
    # A delivery with no handoff at all leaves it grey, as before.
    assert not by_key(stage_status(snapshot(**parts, deliveries=[{"status": "saved"}]),
                                   [milestone("assay_conditions")]))["production"]["done"]
