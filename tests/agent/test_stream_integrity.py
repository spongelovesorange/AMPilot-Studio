"""No truncated stream, tool batch or private review can become a complete result."""
import json

import pytest

from studio.agent import CompatibleEngine, _ResponseBudgetExceeded
from studio.claim_review import review_claims
from studio.stream_integrity import StreamFailure
from test_a_stuck_call_is_raced_not_waited_out import FakeRelay, STALL, config, run as race, sse
from test_runtime import Stream, event, provider, run


MODELS = ("claude-sonnet-5-5", "gpt-6.1-sol")
DONE = b"data: [DONE]\n\n"
USAGE = b'data: {"choices":[],"usage":{"prompt_tokens":23,"completion_tokens":7}}\n\n'


def frames(*chunks):
    return Stream([(0, chunk) for chunk in chunks])


def write(index=0, arguments='{"text":"draft"}'):
    return {"index": index, "id": f"write-{index}", "function": {"name": "fixture_write", "arguments": arguments}}


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("trailer", [[], [DONE]])
def test_a_partial_answer_already_being_read_cannot_commit_or_be_repeated(monkeypatch, model, trailer):
    """Half a sentence is not an answer, and asking again would overwrite it mid-read.

    `answer(content)` publishes text as it streams, so by the time this stream breaks the
    researcher is already reading it. That is the one incomplete stream not worth repeating.
    """
    requests = provider(monkeypatch, [frames(event({"content": "partial text"}, terminal=False), USAGE, *trailer)])
    invoked, answers, progress = [], [], []
    with pytest.raises(StreamFailure, match="ended unexpectedly"):
        run(CompatibleEngine(), {"model": model}, invoke=lambda *args: invoked.append(args),
            answers=answers, progress=progress)
    assert len(requests) == 1 and invoked == [] and not any(done for _, done in answers)
    assert [d["outcome"] for k,d in progress if k == "engine.attempt"] == ["incomplete_stream"]
    receipt = next(d for k,d in progress if k == "engine.usage")
    assert receipt["completion_tokens"] == 7 and receipt["finish_reason"] is None
    assert "partial text" not in json.dumps(progress)


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("trailer", [[], [DONE]])
def test_a_truncated_tool_batch_is_discarded_and_the_request_repeated(monkeypatch, model, trailer):
    """Nothing was published and nothing ran, so the only thing this costs is the ask.

    Measured on a live English run: a request's stream stopped after 26 seconds with
    finish_reason null, and the turn ended -- 16 candidates generated, evaluated and saved,
    five stages closed, all of it handed back as a failure with a Retry button. The
    truncated batch must still never run; the request behind it is what gets repeated.
    """
    requests = provider(monkeypatch, [
        frames(event({"tool_calls": [write()]}, terminal=False), USAGE, *trailer),
        frames(event({"content": "Delivered after the retry"}), DONE)])
    invoked, answers, progress = [], [], []
    run(CompatibleEngine(), {"model": model}, invoke=lambda *args: invoked.append(args) or {},
        answers=answers, progress=progress)
    assert len(requests) == 2, "the broken stream is asked again, not handed back as a failed turn"
    assert invoked == [], "and its truncated call never ran -- that is what must not survive"
    assert [text for text, done in answers if done] == ["Delivered after the retry"]
    assert [d["outcome"] for k, d in progress if k == "engine.attempt"][0] == "incomplete_stream"
    receipt = next(d for k, d in progress if k == "engine.usage")
    assert receipt["completion_tokens"] == 7 and receipt["finish_reason"] is None, (
        "the usage the broken attempt already spent is still billed and still recorded")
    assert "draft" not in json.dumps(progress), "no partial tool argument is ever surfaced"


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("bad", [
    write(1, '{"text":"partial'), write(1, ''), write(1, '[]'), write(1, '{"x":NaN}'),
    write(1, '{"x":1,"x":2}'), {**write(1), "id": "write-0"}, write(2),
])
def test_malformed_later_call_prevents_the_entire_batch(monkeypatch, model, bad):
    provider(monkeypatch, [frames(event({"tool_calls": [write(), bad]}), DONE)])
    invoked = []
    with pytest.raises(StreamFailure):
        run(CompatibleEngine(), {"model": model}, invoke=lambda *args: invoked.append(args))
    assert invoked == []


@pytest.mark.parametrize("fault", [
    b'data: {"choices":[broken\n\n',
    b'data: {"choices":[{"delta":{},"finish_reason":"content_filter"}]}\n\n',
    b'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}]}\n\n',
    b'data: {"error":{"message":"upstream private payload"}}\n\n',
])
def test_bad_frame_cannot_be_skipped_and_stitched_into_an_answer(monkeypatch, fault):
    provider(monkeypatch, [frames(event({"content":"part"},terminal=False), fault, DONE)])
    answers, progress = [], []
    with pytest.raises(StreamFailure) as error:
        run(CompatibleEngine(), answers=answers, progress=progress)
    assert not any(done for _, done in answers)
    assert "upstream private payload" not in str(error.value) + json.dumps(progress)


@pytest.mark.parametrize("model", MODELS)
def test_fragmented_calls_and_usage_only_trailer_are_assembled_in_order(monkeypatch, model):
    first = {"tool_calls": [write(0, '{"text":'), write(1, '{"text":"b"}')]}
    last = {"tool_calls": [{"index":0, "function":{"arguments":'"a"}'}}]}
    requests = provider(monkeypatch, [
        frames(event(first, terminal=False), event(last), USAGE, DONE),
        frames(event({"content": "Done."}), DONE),
    ])
    invoked, progress = [], []
    def invoke(name, args):
        invoked.append((name, args["text"]))
        return {"saved": True}
    answers = run(CompatibleEngine(), {"model": model}, invoke=invoke, progress=progress)
    assert len(requests) == 2 and answers[-1] == ("Done.", True)
    assert invoked == [("fixture_write","a"), ("fixture_write","b")]
    assert next(d for k,d in progress if k == "engine.usage")["prompt_tokens"] == 23


@pytest.mark.parametrize("model", MODELS)
def test_winning_hedge_length_never_becomes_a_timeout(monkeypatch, model):
    # Shorten the race without changing any request, parser or supervisor logic.
    monkeypatch.setattr(CompatibleEngine, "_timeouts", staticmethod(lambda _config: {
        "first": 1, "idle": 1, "total": 2, "hedge": .01}))
    relay = FakeRelay([STALL], [sse("discard",finish="length"), USAGE.decode().strip()])
    notices = []
    with pytest.raises(_ResponseBudgetExceeded):
        race(relay, config(model=model, allow_model_fallback=False),
             progress=lambda kind,data: notices.append((kind,data)))
    outcomes = [(d["attempt"], d["outcome"]) for k,d in notices if k == "engine.attempt"]
    assert sorted(outcomes) == [("hedge", "output_limit"), ("primary", "cancelled")]
    assert next(d for k,d in notices if k == "engine.usage")["completion_tokens"] == 7


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("trailer,reason", [
    ([], "incomplete_stream"),
    ([b'data: invalid\n\n', DONE], "invalid_stream"),
    ([event({"tool_calls": [write()]}), DONE], "invalid_stream"),
])
def test_a_valid_looking_review_requires_a_complete_text_stream(monkeypatch, model, trailer, reason):
    provider(monkeypatch, [frames(event({"content":'{"findings":[]}'}, terminal=False), USAGE, *trailer)])
    result = review_claims({"draft":"A generic note."},
                           {"model":model, "base_url":"https://fixture.invalid", "api_key":"fixture"})
    assert result["status"] == "unavailable" and result["failure_reason"] == reason
    assert result["usage"]["completion_tokens"] == 7
