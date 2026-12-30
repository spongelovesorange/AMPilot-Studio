"""The scope of a round is the brief they answered, and reading it has three cases.

我说更保守下一批直接就全部完成了，上面的进度条也都读满了. And 制剂又在计算评估这一步莫名跑出来了,
twice: the brief promised candidates and evaluation with formulation for a later round, the
researcher approved exactly that, and the same turn built the formulation.

Built here rather than from a committed trace, because two of the three branches have no
recorded run yet -- the deliverables checkboxes are newer than this database, and the prose
briefs are older than the vocabulary.
"""
import pytest

from studio.trajectory import check, work_beyond_the_round_they_approved


def run(proposed, later=None, approved=None, produced=("generation", "evaluation")):
    """One answered brief, then the turn it released, which saved `produced`."""
    brief = {"id": "q1", "status": "answered", "brief_proposed": list(proposed),
             "brief_later": list(later or []), "brief_approved": approved}
    steps = [{"seq": 1, "event": "question.created", "question": "q1", "task": "task_a"},
             {"seq": 2, "event": "task.started", "task": "task_b"}]
    steps += [{"seq": 3 + n, "event": "research.updated", "kind": kind, "task": "task_b"}
              for n, kind in enumerate(produced)]
    return {"questions": [brief], "steps": steps, "messages": []}


def test_a_deliverable_marked_for_a_later_round_is_not_this_round():
    """The exact report. formulation was in the brief and marked later; the turn built it."""
    findings = work_beyond_the_round_they_approved(
        run(["candidates", "evaluation", "formulation"], later=["formulation"],
            produced=["generation", "evaluation", "formulation"]))
    assert len(findings) == 1
    assert "formulation" in findings[0]
    assert "evaluation, generation" in findings[0], "it says what the round did cover"


def test_doing_what_the_brief_promised_is_not_a_finding():
    assert work_beyond_the_round_they_approved(
        run(["candidates", "evaluation"], produced=["generation", "evaluation"])) == []


def test_what_they_left_checked_is_the_scope_when_they_edited_it():
    """The checkboxes on the brief card. Unchecking formulation makes it out of scope even
    though the brief proposed it, and checking something back in makes it in scope."""
    dropped = run(["candidates", "evaluation", "formulation"],
                  approved=["candidates", "evaluation"],
                  produced=["generation", "evaluation", "formulation"])
    assert "formulation" in work_beyond_the_round_they_approved(dropped)[0]

    kept = run(["candidates", "evaluation", "formulation"], later=["formulation"],
               approved=["candidates", "evaluation", "formulation"],
               produced=["generation", "evaluation", "formulation"])
    assert work_beyond_the_round_they_approved(kept) == []


def test_unchecking_everything_is_an_answer_and_means_it():
    """An explicitly emptied list is not the same as never having been asked."""
    findings = work_beyond_the_round_they_approved(
        run(["candidates", "evaluation"], approved=[], produced=["generation"]))
    assert findings and "nothing" in findings[0]


def test_a_brief_written_in_prose_carries_no_scope_to_check():
    """The older briefs look like 一批候选 + 本地综合评估 + 供学生继续筛选的首选项. Reading that
    as an empty scope made every output of the run look like work nobody asked for -- two of
    the three runs this first flagged were exactly that, and both were fine."""
    assert work_beyond_the_round_they_approved(
        run(["一批候选 + 本地综合评估 + 供学生继续筛选的首选项"],
            produced=["generation", "evaluation", "illustrated_report"])) == []


def test_a_brief_still_waiting_constrains_nothing():
    pending = run(["candidates"], produced=["generation", "formulation"])
    pending["questions"][0]["status"] = "pending"
    assert work_beyond_the_round_they_approved(pending) == []


def test_work_in_a_later_turn_is_a_later_round():
    """The brief is about the round it released. A turn the researcher started afterwards is
    a new request, and holding it to an earlier brief would refuse them their own follow-up."""
    later = run(["candidates", "evaluation"], produced=["generation", "evaluation"])
    later["steps"].append({"seq": 20, "event": "task.started", "task": "task_c"})
    later["steps"].append({"seq": 21, "event": "research.updated", "kind": "formulation", "task": "task_c"})
    assert work_beyond_the_round_they_approved(later) == []


def test_the_plan_and_its_figures_are_not_deliverables_anyone_approved():
    assert work_beyond_the_round_they_approved(
        run(["candidates"], produced=["generation", "plan", "figure"])) == []


@pytest.mark.parametrize("record", [{}, {"questions": [], "steps": []}])
def test_a_run_with_no_brief_breaks_nothing(record):
    assert work_beyond_the_round_they_approved(record) == []
    assert "work_beyond_the_round_they_approved" not in check(record)
