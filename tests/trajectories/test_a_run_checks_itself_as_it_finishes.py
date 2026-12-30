"""The invariants are what the server asks of itself, not only what a test suite asserts.

Five committed traces make an invariant a thing that was true once. The scan that found the
pattern -- ten runs where formulation ran before anyone chose a shortlist, six where a
production route reached a deliverable nobody was asked about -- was a throwaway script over
a database, and nothing would have run it again.

So every turn checks its own run as it ends, with the same reduction and the same predicates
the suite uses, and records what it broke. It records; it does not refuse: each of these has
a repair already, and what was missing was that nobody counted them.
"""
import ast
import pathlib

from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.trajectory import check, record_of

ROOT = pathlib.Path(__file__).resolve().parents[2]


def a_run_that_built_a_formulation_nobody_asked_for(tmp_path):
    store = StudioStore(tmp_path / "live.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽。", "client-abcdefgh", [])
    store.start(task["id"])
    # A batch, because that is what makes a whole-batch review wrong. Without one the review
    # is of the use environment -- which carriers this application calls for -- and the tool
    # that ships allows exactly that, with or without a shortlist.
    store.emit(thread, task["id"], "research.updated", {"kind": "generation"})
    store.emit(thread, task["id"], "tool.started",
               {"name": "review_formulation", "arguments": {"application_context": "hydrogel"}})
    store.emit(thread, task["id"], "research.milestone", {"kind": "formulation"})
    store.finish(thread, task["id"])
    return store, thread, task["id"]


def test_the_run_is_checked_and_what_it_broke_is_recorded(tmp_path):
    store, thread, task = a_run_that_built_a_formulation_nobody_asked_for(tmp_path)
    assert list(check(record_of(store, thread))) == ["formulation_before_anyone_chose"]

    StudioRunner(store)._what_this_run_broke(thread, task)
    recorded = [event for event in store.events(thread, limit=200)
                if event["kind"] == "trajectory.violation"]
    assert [event["data"]["invariant"] for event in recorded] == ["formulation_before_anyone_chose"]
    assert recorded[0]["data"]["findings"], "a violation with nothing to read is not evidence"


def test_a_run_that_breaks_nothing_records_nothing(tmp_path):
    store = StudioStore(tmp_path / "quiet.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "查一下文献。", "client-abcdefgh", [])
    store.start(task["id"])
    store.emit(thread, task["id"], "tool.started", {"name": "search_evidence", "arguments": {}})
    store.finish(thread, task["id"])

    StudioRunner(store)._what_this_run_broke(thread, task["id"])
    assert [e for e in store.events(thread, limit=200) if e["kind"] == "trajectory.violation"] == []


def _a_whole_batch_review(tmp_path, name, *batch):
    store = StudioStore(tmp_path / (name + ".sqlite"))
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽。", "client-abcdefgh", [])
    store.start(task["id"])
    for event, kind in batch:
        store.emit(thread, task["id"], event, {"kind": kind})
    store.emit(thread, task["id"], "tool.started",
               {"name": "review_formulation", "arguments": {"application_context": "hydrogel"}})
    store.finish(thread, task["id"])
    return check(record_of(store, thread))


def test_a_formulation_review_with_no_batch_behind_it_is_allowed(tmp_path):
    """The use-environment review: which carriers this application calls for. It needs no
    peptide, the use-environment stage reads from it, and the tool that ships runs it with or
    without a shortlist -- so a run that does only this breaks nothing. Dropping the batch
    requirement here would report every one of them."""
    assert list(_a_whole_batch_review(tmp_path, "no-batch")) == []


def test_either_signal_that_a_batch_was_saved_counts(tmp_path):
    """A batch raises the milestone `candidate_batch` and saves a `generation` research item.
    Different paths emit them, so a run carrying only one is still a run with a batch; looking
    for a milestone named after the stage found neither."""
    for batch in (("research.milestone", "candidate_batch"), ("research.updated", "generation")):
        assert list(_a_whole_batch_review(tmp_path, batch[1], batch)) == \
            ["formulation_before_anyone_chose"], f"{batch} was not read as a batch"


def test_a_call_a_gate_refused_is_not_counted_as_work_the_run_did(tmp_path):
    """The guard working, reported as the guard failing. One run had this review refused four
    times for naming candidates the researcher had not chosen, and the audit read the four
    attempts as four violations."""
    store = StudioStore(tmp_path / "refused.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽。", "client-abcdefgh", [])
    store.start(task["id"])
    store.emit(thread, task["id"], "research.updated", {"kind": "generation"})
    store.emit(thread, task["id"], "tool.started",
               {"name": "review_formulation", "arguments": {"application_context": "hydrogel"}})
    store.emit(thread, task["id"], "tool.failed",
               {"name": "review_formulation", "error": "waits for the shortlist"})
    store.finish(thread, task["id"])
    assert list(check(record_of(store, thread))) == []


def test_a_committed_trace_is_the_same_reduction_the_live_check_reads(tmp_path):
    """The exporter assembled its own record once, and when the reduction gained a field every
    committed trace was missing it -- the invariant that read it then found nothing on runs
    where the researcher had chosen. One definition, so a trace cannot drift from the check."""
    import tools.export_trajectory as exporter

    store = StudioStore(tmp_path / "exported.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "设计一批抗菌肽。", "client-abcdefgh", [])
    store.start(task["id"])
    store.emit(thread, task["id"], "research.updated", {"kind": "generation"})
    store.finish(thread, task["id"])

    written = exporter.export(store, thread, "a-name", "confirmed", "a line", ())
    for field, value in record_of(store, thread).items():
        assert written[field] == value, f"the exported trace dropped or changed {field}"


def test_it_is_written_after_the_turn_has_already_ended(tmp_path):
    """emit() refuses once the task has stopped, which is right for progress and wrong for a
    finding about a turn that is over. The first version used emit and wrote nothing at all."""
    store, thread, task = a_run_that_built_a_formulation_nobody_asked_for(tmp_path)
    assert store.emit(thread, task, "tool.started", {"name": "x"}) is False
    assert store.record_after_the_turn(thread, task, "trajectory.violation", {"invariant": "x"}) is True


def test_a_broken_check_never_costs_the_turn(tmp_path, monkeypatch):
    """It runs in the finally of a turn that has already ended, including one that failed. A
    researcher's work is not lost because a check about it raised."""
    from studio import trajectory

    store, thread, task = a_run_that_built_a_formulation_nobody_asked_for(tmp_path)
    monkeypatch.setattr(trajectory, "check", lambda record: 1 / 0)
    StudioRunner(store)._what_this_run_broke(thread, task)      # must not raise


def test_the_turn_loop_runs_it_on_every_exit():
    """Parsed, not grepped. It belongs in the finally, which is the one place every exit --
    finished, waiting, cancelled, failed -- passes through."""
    loop = ast.parse((ROOT / "backend" / "studio" / "agent.py").read_text())
    run = next(node for node in ast.walk(loop)
               if isinstance(node, ast.FunctionDef) and node.name == "_run_turn")
    finallys = [node for node in ast.walk(run) if isinstance(node, ast.Try) and node.finalbody]
    called = [node for block in finallys for node in ast.walk(ast.Module(body=block.finalbody, type_ignores=[]))
              if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
              and node.func.attr == "_what_this_run_broke"]
    assert called, "the trajectory check is not in the turn's finally, so an exit path skips it"
