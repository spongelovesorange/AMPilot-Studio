"""A narrow follow-up failed the whole turn for not re-saving a report nobody asked for.

A researcher asked one question -- 订粗品自己过柱子这条路到底行不行 -- and got a correct,
sourced answer. The plan carried the previous turn's required_outputs forward, including
illustrated_report, and the turn was marked failed: "promised outputs not saved:
illustrated_report". The answer was published and preserved, so what the gate bought was a
false alarm on their screen.

The cause was an asymmetry inside one list. generation and evaluation counted when the
research held one at all; illustrated_report counted only when a receipt existed for the
current task. Re-declaring the first two was harmless and re-declaring the third was fatal.
"""
from studio.agent import missing_declared_outputs

REPORT = {"delivery_kind": "illustrated_report", "status": "saved", "task_id": "task_earlier"}


def state(required, *, this_task="task_now", deliveries=(), items=(), said="订粗品自己过柱子行不行？"):
    return {"plan": {"delivery_task_id": this_task, "required_outputs": list(required)},
            "research_items": list(items), "deliveries": list(deliveries),
            "messages": [{"role": "user", "text": said}],
            "attachments": [], "map_views": []}


def test_a_report_already_delivered_in_this_thread_is_not_owed_again():
    """The narrow turn: nothing new was saved, so the report on file still covers the research."""
    assert missing_declared_outputs(state(
        ["evaluation", "generation", "illustrated_report"],
        deliveries=[REPORT],
        items=[{"kind": "generation", "task_id": "task_earlier"},
               {"kind": "evaluation", "task_id": "task_earlier"}])) == []


def test_a_turn_that_did_new_work_and_promised_a_report_still_owes_one():
    """The case the task scoping was there for: do the work, promise the report, narrate it.

    A report delivered before this turn cannot have covered analysis saved during it.
    """
    missing = missing_declared_outputs(state(
        ["illustrated_report"],
        deliveries=[REPORT],
        items=[{"kind": "evaluation", "task_id": "task_now"}]))
    assert missing == ["illustrated_report"]
    # And it is satisfied by a receipt from this turn.
    assert missing_declared_outputs(state(
        ["illustrated_report"],
        deliveries=[REPORT, {**REPORT, "task_id": "task_now"}],
        items=[{"kind": "evaluation", "task_id": "task_now"}])) == []


def test_a_first_report_is_still_owed():
    """No receipt anywhere is under-delivery however narrow the request."""
    assert missing_declared_outputs(state(["illustrated_report"])) == ["illustrated_report"]
    # A draft that never saved does not count as one.
    assert missing_declared_outputs(state(
        ["illustrated_report"],
        deliveries=[{**REPORT, "status": "draft"}])) == ["illustrated_report"]


def test_asking_for_the_write_up_still_owes_one():
    """Their own words, not the model's plan: an earlier report does not discharge 写成文档."""
    for said in ("帮我把这些写成一份交接文档", "给我出个报告", "write this up as a document"):
        assert missing_declared_outputs(state(
            ["illustrated_report"], deliveries=[REPORT], said=said)) == ["illustrated_report"], said


def test_the_other_outputs_are_unchanged():
    assert missing_declared_outputs(state(["generation"])) == ["generation"]
    assert missing_declared_outputs(state(
        ["generation"], items=[{"kind": "generation", "task_id": "task_earlier"}])) == []


def test_an_upstream_status_says_what_it_means_without_repeating_it():
    """A 400 on a 1,011,200-character request told the researcher to check their connection.

    The connection was fine: 807,724 of those characters were tool results and retrieved
    sources, so the limit it hit was the context. Upstream bodies can echo credentials or
    private research and are still never repeated -- what is said is what this end sent and
    what that status ordinarily means.
    """
    from studio.agent import _engine_http_error
    big = {"messages": [{"role": "user", "content": "x" * 900000}]}
    over = _engine_http_error(400, big)
    assert "900,047 characters" in over and "context limit rather than the connection" in over
    assert "Saved work is kept" in over
    # Each status points somewhere different, and none of them at the connection by default.
    assert "credentials" in _engine_http_error(401, big)
    forbidden = _engine_http_error(403, big)
    assert "selected model" in forbidden
    assert "refused the credentials" not in forbidden
    assert "out of quota" not in forbidden
    # NOT "rate-limiting this account": the relay returns 429 for upstream saturation on
    # one model ("上游模型 ... 负载已饱和") and the same key answered in 3.2 s twenty seconds
    # later. The old wording sent the researcher to check a quota that was fine.
    assert "no capacity for this model" in _engine_http_error(429, big)
    assert "account" not in _engine_http_error(429, big)
    assert "on its own side" in _engine_http_error(503, big)
    # Nothing from the upstream response appears, because it is never passed in.
    for status in (400, 401, 429, 503, 418):
        assert "Bearer" not in _engine_http_error(status, big)
