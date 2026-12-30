"""A reviewer that never answered must not take the turn with it.

Thirty-eight turns failed in this deployment. Twelve of them died on the claim reviewer, and
the traceable ones read `status: unavailable, failure_kind: ReadTimeout, elapsed_seconds:
300.1` -- the work was finished and the check timed out. One had answered which of two
candidates to synthesise first; the researcher got a red failure and nothing else.

A check that cannot run is not a scientific rejection, and the two were treated the same. The
rule that matters -- nothing is presented as checked -- is kept by saying the opposite, in
the answer and at the top of the document, and recording the delivery as review_required.
This is the trade the report path already made for a draft that could not be made to pass.

Only a check that never answered takes this path. A malformed or over-long review means the
reviewer did respond and produced something nobody can read, which says something about the
draft rather than about the network, and still withholds.
"""
import pytest

from studio.claim_review import (_the_check_never_answered, check_could_not_run_section,
                                 checked_answer, why_the_check_could_not_run)

TIMED_OUT = {"status": "unavailable", "failure_reason": "transport",
             "failure_kind": "ReadTimeout", "elapsed_seconds": 300.1, "findings": []}


def scripted(monkeypatch, results):
    from studio import claim_review
    sequence = iter(results)
    monkeypatch.setattr(claim_review, "review_claims", lambda *args: next(sequence))


def test_a_transport_failure_is_a_check_that_never_answered():
    assert _the_check_never_answered(TIMED_OUT) is True


@pytest.mark.parametrize("review", [
    {"status": "unavailable", "failure_reason": "invalid_review_schema"},
    {"status": "unavailable", "failure_reason": "output_limit"},
    {"status": "unavailable", "failure_reason": "invalid_finding_schema"},
    # Our own per-turn ceiling. Retrying is the right answer to it, not publishing.
    {"status": "unavailable", "findings": ["The per-turn model request budget was reached."]},
    {"status": "revise", "findings": []},
    {"status": "pass", "findings": []},
    # A verdict that arrived is a verdict, whatever else the record carries alongside it.
    {"status": "revise", "failure_reason": "transport", "findings": [{"kind": "x"}]},
])
def test_everything_else_is_not(review):
    assert _the_check_never_answered(review) is False


def test_the_note_says_it_did_not_fail_the_check_but_that_none_was_run():
    """The distinction the researcher needs. 'Did not pass' and 'was never checked' call for
    different things from them, and the old failure message conflated them."""
    english = why_the_check_could_not_run(TIMED_OUT, chinese=False)
    assert "has not been through the pre-publication evidence check" in english
    assert "did not fail the check" in english
    assert "ReadTimeout" in english and "300" in english
    assert "unverified" in english

    chinese = why_the_check_could_not_run(TIMED_OUT, chinese=True)
    assert "不是没通过" in chinese and "核查没能跑起来" in chinese
    assert "待核实" in chinese


def test_the_note_still_reads_when_the_failure_says_nothing_about_itself():
    bare = why_the_check_could_not_run({"status": "unavailable", "failure_reason": "transport"},
                                       chinese=False)
    assert "could not run" in bare and "()" not in bare


def test_a_document_section_carries_the_same_thing_under_a_heading():
    section = check_could_not_run_section(TIMED_OUT, chinese=True)
    assert set(section) == {"heading", "content"}
    assert "未经核查" in section["heading"]
    assert "核查没能跑起来" in section["content"]


def test_the_answer_is_published_with_the_check_recorded_as_not_run(monkeypatch):
    scripted(monkeypatch, [TIMED_OUT, TIMED_OUT])
    events = []
    answer = checked_answer({"draft": "Candidate 018 is the one to make first. " * 20},
                            {"model": "m", "base_url": "https://x.invalid/v1", "api_key": "k"},
                            lambda kind, data: events.append(kind))
    assert "Candidate 018 is the one to make first." in answer
    assert "the check could not run" in answer
    assert "quality.review_unavailable" in events, "the event record has to say what happened"


def test_a_review_that_answered_unusably_still_withholds(monkeypatch):
    scripted(monkeypatch, [{"status": "unavailable", "failure_reason": "invalid_review_schema",
                            "failure_kind": "ValueError", "findings": []}] * 2)
    with pytest.raises(RuntimeError, match="could not finish"):
        checked_answer({"draft": "A proposal. " * 30},
                       {"model": "m", "base_url": "https://x.invalid/v1", "api_key": "k"},
                       lambda kind, data: None)


def test_the_report_is_saved_carrying_the_section_rather_than_withheld(tmp_path, monkeypatch):
    """The same trade on the document path, which is where two of this deployment's failures
    happened. Driven through the runner, because the decision lives in the delivery loop and
    a unit test of the note would not have noticed it being reverted."""
    import json as _json

    from runtime.studio_store import StudioStore
    from studio import claim_review as review_module
    from studio.agent import StudioRunner
    from test_report_recovery import configured, response, tool

    store = StudioStore(tmp_path / "unavailable.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "保存这份讨论稿。", "check-never-ran", [])
    args = {"title": "讨论稿", "sections": [{"heading": "范围", "content": "比较方案，暂未完成实验验证。"}]}

    monkeypatch.setattr(review_module, "review_claims", lambda *rest: dict(TIMED_OUT))
    monkeypatch.setattr(review_module, "retry_unavailable_review",
                        lambda review, *rest: dict(TIMED_OUT))
    configured(monkeypatch, [tool("assemble_research_report", args),
                             response("讨论稿已保存，核查这一轮没能跑起来。")])
    StudioRunner(store).run(thread, task["id"], "compatible")

    snapshot = store.snapshot(thread)
    assert len(snapshot["artifacts"]) == 1, "the draft was withheld instead of saved"
    document = snapshot["artifacts"][0]["content"]
    assert "核查没能跑起来" in document
    assert "比较方案" in document, "the draft itself is still there"
    delivery = next(d for d in reversed(snapshot["deliveries"]) if d.get("artifact_id"))
    assert delivery["status"] == "review_required", (
        "saved, but never as checked -- the receipt the researcher reads is chosen off this "
        "status, and `saved` is the wording for a document that passed")
    assert any(e["kind"] == "quality.review_unavailable" for e in store.events(thread, 0, 200))
