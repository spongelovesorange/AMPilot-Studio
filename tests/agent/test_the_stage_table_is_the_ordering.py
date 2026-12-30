"""The stage table and the tool guards must not disagree about when a stage may proceed.

This is the shape every defect in this area has had. A rule gets written once, in the guard
of the tool that tripped over it, and the table that the rest of the orchestrator reads goes
on saying something looser. Then two parts of the software answer the same question
differently and a run falls into the gap between them.

The live one: _REQUIRES said formulation needed only characterization, while
review_formulation refused it without a shortlist. The delivery check reads the table, found
formulation reachable, and told the turn to produce it -- ten turns in a row, each one
recorded, while the tool that makes it would have refused. The turn could satisfy neither
and said 接下来是「制剂方案」 again instead. The researcher reported 流程非常混乱不清晰.

So these tests are not about formulation. They are about the two readings staying joined:
whenever a shipped gate would refuse a stage's work, the stage must not be the one the
orchestrator names as available.
"""
from runtime.studio_store import StudioStore
from studio.pipeline import (STAGES, _REQUIRES, _reachable,
                             a_batch_exists_and_nobody_has_chosen, stage_status)

BATCH = [{"candidate_id": "AMP-06a911-001", "sequence": "KLTGAGKGIPKVASALK"},
         {"candidate_id": "AMP-06a911-002", "sequence": "SLFSDVKKKLADAAKKSAPG"}]


def a_characterised_batch(tmp_path):
    """Generated and evaluated, nobody has chosen from it."""
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批用于烧伤创面的抗菌肽", "request-id", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "generation", "Candidate generation", "2 candidates",
                    {"candidates": BATCH})
    store.save_item(thread, task["id"], "evaluation", "Candidate evaluation", "2 candidates",
                    {"summary": BATCH, "candidates": BATCH})
    return store, thread, task["id"]


def reachable(store, thread):
    snapshot = store.snapshot(thread)
    events = store.events(thread)
    return _reachable({row["key"]: row for row in stage_status(snapshot, events)})


def test_the_stage_named_as_available_is_never_one_its_gate_would_refuse(tmp_path):
    """The invariant that broke, asked of a real store.

    Not asserted as "the answer is shortlist" -- _reachable returns the earliest open stage,
    and in a thread this bare the framing stages are still open, which is correct. What must
    hold is the joining: it may not name a stage whose own tool would refuse the work.
    """
    store, thread, task = a_characterised_batch(tmp_path)
    assert a_batch_exists_and_nobody_has_chosen(store.snapshot(thread)) is True
    nxt = reachable(store, thread)
    assert nxt is not None
    assert nxt.key not in {"formulation", "production"}, (
        "the orchestrator named a stage whose own tool would refuse the work")


def test_with_the_earlier_stages_closed_it_names_the_shortlist(tmp_path):
    """The table in isolation: characterised, nothing chosen, and the move that is actually
    available is the choice -- which is what the turn should put to the researcher."""
    done = {"scenario", "precedent", "constraints", "generation", "characterization",
            "screening", "environment"}
    status = {stage.key: {"key": stage.key, "done": stage.key in done} for stage in STAGES}
    assert _reachable(status).key == "shortlist"

    # And once it is theirs, the next thing available is the formulation.
    status["shortlist"]["done"] = True
    assert _reachable(status).key == "formulation"


def test_once_they_have_chosen_the_table_lets_those_stages_through(tmp_path):
    """The other direction: the table must not hold a stage shut after its gate has opened."""
    store, thread, task = a_characterised_batch(tmp_path)
    store.record_decision(thread, "先做哪几条", "就用 AMP-06a911-001 继续", "chose-one",
                          store.snapshot(thread)["thread"]["revision"])
    assert a_batch_exists_and_nobody_has_chosen(store.snapshot(thread)) is False
    status = {row["key"]: row for row in stage_status(store.snapshot(thread), store.events(thread))}
    assert status["shortlist"]["done"]
    for key in ("formulation", "production"):
        assert all(status[need]["done"] for need in _REQUIRES[key]), (
            f"{key} is still held shut although its gate has opened")


def test_every_stage_that_makes_something_declares_what_it_waits_for():
    """A stage that produces an artifact and has no row gets no preconditions, so the
    orchestrator will name it the moment the run starts. The failure is a row nobody wrote."""
    for stage in STAGES:
        if not stage.produced_by:
            continue
        assert stage.key in _REQUIRES, f"{stage.key} produces something and declares no preconditions"


def test_a_stage_that_makes_something_waits_for_whatever_its_tools_wait_for():
    """The tools that close formulation and production both hold for the researcher's
    shortlist. The table has to say so, or the orchestrator will keep naming them early."""
    for key in ("formulation", "production"):
        assert "shortlist" in _REQUIRES[key], (
            f"{key} is produced by tools that wait for the shortlist, and the table does not")


def test_the_table_carries_the_ordering_and_the_tools_keep_their_own_thresholds(tmp_path):
    """Not every guard is drift, and collapsing them all into the table would be a loss.

    Both of these stages wait for the shortlist, which is why the table says so. But they do
    not agree on what counts as one, and the difference is deliberate: a formulation review
    accepts a disposition written into a report, because the work happened and the stage is
    genuinely done; a synthesis order does not, because 'a disposition you wrote is a
    proposal, not a choice' and this one spends the researcher's money.

    So the rule is: ordering belongs in the table, thresholds belong to the tool. This pins
    the difference so a later tidy-up does not harmonise it away.
    """
    from studio.input_needs import researcher_chose_candidates
    store, thread, task = a_characterised_batch(tmp_path)

    # A shortlist the agent wrote into a report, with no decision from the researcher.
    store.save_artifact(thread, "Report", "纳入比较 AMP-06a911-001", task_id=task)
    snapshot = store.snapshot(thread)

    assert a_batch_exists_and_nobody_has_chosen(snapshot) is False, (
        "the formulation gate counts a disposition written into a report")
    assert not researcher_chose_candidates(snapshot), (
        "the order form must not count one: a disposition you wrote is a proposal")


def test_the_next_step_does_not_skip_a_stage_it_depends_on(tmp_path):
    """下一步 had its own ordering and never read the preconditions table.

    A researcher opened with 希望走大肠杆菌重组表达. That names the route in the first sentence,
    which releases the production stage, and the released-step rule then promoted it to the
    front -- so 下一步 read 生产路线 with 候选收窄 still open and nothing chosen, which is the
    stage production itself waits for. A decision stated in the opening message is a
    constraint, not progress.

    Asserted as the relationship rather than as one answer: whatever is named as next, its own
    preconditions must already be met.
    """
    from studio.next_step import next_step
    from studio.pipeline import _REQUIRES

    store, thread, task = a_characterised_batch(tmp_path)
    store.submit(thread, "希望走大肠杆菌重组表达而不是化学合成", "the-route", [])
    snapshot = store.snapshot(thread)
    rows = stage_status(snapshot, store.events(thread))
    done = {row["key"] for row in rows if row.get("done")}

    step = next_step(snapshot, rows, chinese=True) or {}
    assert step.get("key"), "the run should still have something to do"
    unmet = [need for need in _REQUIRES.get(step["key"], ()) if need not in done]
    assert not unmet, f"next step {step['key']} waits for {unmet}, which is not done"
    assert step["key"] != "production"


def test_a_struck_through_stage_does_not_name_things_that_exist(tmp_path):
    """The bar is only worth what its words are worth.

    The handoff segment read 没有候选、评估或已定的路线 to a run with sixteen candidates and a
    saved evaluation on screen. Two of the three things it named as absent were visible to the
    researcher, on the same page. The rule behind it is sound -- nothing has been CHOSEN yet,
    so there is nothing to hand over -- but it said the batch was missing, which is the one
    thing that was not.
    """
    store, thread, task = a_characterised_batch(tmp_path)
    # Out of scope needs an approved brief, which is what the live run had: candidates,
    # evaluation and a formulation, and no document asked for.
    snapshot = store.snapshot(thread)
    snapshot = {**snapshot, "questions": [{"id": "q", "status": "answered", "response": "16 条",
                                           "payload": {"design_brief": {"deliverables": [
                                               "candidates", "evaluation", "formulation"]}}}]}
    rows = {row["key"]: row for row in stage_status(snapshot, store.events(thread))}
    handoff = rows["handoff"]
    assert handoff.get("applicable") is False, (
        "the handoff should still be out of scope while nothing has been chosen")
    note = handoff.get("not_applicable_because") or ""
    assert note
    assert "没有候选" not in note, "it told a researcher their candidates do not exist"
