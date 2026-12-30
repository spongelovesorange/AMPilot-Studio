"""Three places where the software computed an honest number and the prose undid it.

All from one run: a request for a 5-residue peptide with broad Gram-negative activity, no
toxicity and oral delivery. Nothing was fabricated -- the shortfall was quantified, no model
qualified, and the answer said the models' R2 was too low to rank on. What went wrong was the
narration each time, so each fix works on saved state rather than on the wording.
"""
import sys, pathlib

from studio.candidates import _shortfall_note, LOW_ACCEPTANCE_RATE
from studio.screening import gate_restates_a_generation_constraint


def _live_shortfall(**over):
    summary = {"total": 208, "chunk_count": 4,
               "flag_counts": {"length_outside_sanity_range": 190, "extreme_charge_proxy": 56}}
    args = {"requested": 16, "returned": 8, "summary": summary,
            "stopped_early": "generation_time_budget", "length_range": [5, 5]}
    args.update(over)
    return _shortfall_note(args["requested"], args["returned"], args["summary"],
                           args["stopped_early"], args["length_range"])


def test_a_three_percent_acceptance_rate_is_read_as_a_feasibility_signal():
    """The live answer called 190/208 rejections "窄长度窗" and never mentioned the clock."""
    note = _live_shortfall()
    assert note["acceptance_rate"] < LOW_ACCEPTANCE_RATE
    reading = note["feasibility_reading"]
    # The three numbers that were computed and then dropped.
    assert "190" in reading["reading"] and "208" in reading["reading"]
    assert "time budget" in reading["reading"]
    assert reading["rejected_on_length"] == 190
    assert "narrow length window" in reading["required_next_action"]


def test_an_ordinary_shortfall_is_not_escalated():
    """Most short batches really are sampling: 14 of 16 back at a 70 % rate is not a verdict."""
    note = _live_shortfall(returned=14, stopped_early=None, length_range=[12, 20],
                           summary={"total": 20, "chunk_count": 1,
                                    "flag_counts": {"length_outside_sanity_range": 6}})
    assert "feasibility_reading" not in note
    # A full batch has no shortfall note at all.
    assert _live_shortfall(returned=16) is None


def test_a_gate_that_cannot_fail_is_not_reported_as_a_pass():
    """Screening 5-mers against min_length 5 produced "通过长度门槛：8/8" on the one batch
    whose length was the entire problem."""
    rows = [{"length": 5}] * 8
    found = gate_restates_a_generation_constraint({"min_length": 5, "max_length": 5}, [5, 5], rows)
    assert found["criteria"] == ["min_length", "max_length"] or set(found["criteria"]) == {"min_length", "max_length"}
    assert found["basis"] == "generation_request"
    assert "Do not report a pass count" in found["required_next_action"]


def test_a_gate_that_can_actually_fail_is_left_alone():
    rows = [{"length": 5}] * 8
    # Asking for 12 residues from a batch of 5-mers is a real, failing check.
    assert gate_restates_a_generation_constraint({"min_length": 12}, [5, 5], rows) is None
    # A gate on something the generator is not conditioned on is never tautological.
    assert gate_restates_a_generation_constraint({"min_selectivity_index": 2}, [5, 5], rows) is None


def test_without_a_generation_record_the_batch_itself_settles_it():
    """An uploaded file has no requested_length_range, and the observed spread still decides."""
    rows = [{"length": 12}, {"length": 20}]
    assert gate_restates_a_generation_constraint({"min_length": 10, "max_length": 25}, None, rows)
    assert gate_restates_a_generation_constraint({"min_length": 15}, None, rows) is None
    # Nothing to compare against at all stays silent rather than guessing.
    assert gate_restates_a_generation_constraint({"min_length": 5}, None, []) is None


def test_a_brief_that_names_unconditionable_requirements_says_so_above_the_options(tmp_path):
    """The live card's brief and its prose disagreed, and the prose won.

    post_generation_checks said Gram-negative orientation, non-toxicity and oral compatibility
    "cannot be conditioned reliably in generation"; decision_context told the researcher the
    only thing still open was the batch size. Appended unconditionally, because the reassuring
    sentence can be written a hundred ways and the brief states the fact once.
    """
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "5 个氨基酸，对所有革兰阴性菌有效，无毒，能口服", "request", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    question = tools.ask_researcher(
        "第一批你想先做 16 条，还是先缩到 8 条？", "这会决定首轮探索覆盖面。",
        [{"label": "16 条", "description": "默认的小探索批次，覆盖面更广。"},
         {"label": "8 条", "description": "更小更快的一轮。"}],
        decision_context="你已经把 5 aa、革兰阴性偏向、低毒和可口服都定成硬约束了。现在还缺的只有首轮批量大小。",
        question_kind="decision",
        recommendation="如果你只是想先看可行空间，我建议 16 条。",
        design_brief={"batch_size": 16, "length_range": [5, 5],
                      "generator_constraints": "Length 5 aa; cationic / amphipathic space.",
                      "post_generation_checks": "革兰阴性倾向、对人细胞无毒、口服稳定性都只能事后筛，"
                                                "生成时无法可靠施加。",
                      "deliverables": ["candidates", "evaluation"]})
    shown = str(question)
    assert "这一步没有定下来的部分" in shown
    assert "选哪个批量都不会让这些变成已经满足" in shown


def test_a_brief_without_post_generation_checks_is_left_alone(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "12–20 aa 抗菌肽，先来一批看看", "request", [])
    store.start(task["id"])
    tools = StudioTools(store, thread, task["id"])
    question = tools.ask_researcher(
        "第一批做 16 条还是 8 条？", "决定覆盖面。",
        [{"label": "16 条", "description": "覆盖面更广。"}, {"label": "8 条", "description": "更快。"}],
        decision_context="长度窗已经定好，剩下的是批量。", question_kind="decision",
        recommendation="我建议 16 条。",
        design_brief={"batch_size": 16, "length_range": [12, 20],
                      "generator_constraints": "12–20 aa, cationic.",
                      "post_generation_checks": "", "deliverables": ["candidates", "evaluation"]})
    assert "这一步没有定下来的部分" not in str(question)
