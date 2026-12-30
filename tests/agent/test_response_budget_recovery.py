import json

import pytest

from studio.agent import CompatibleEngine, Cancelled
from test_runtime import Stream, event, provider, run


MODEL = {"model":"gpt-5.4-mini-2026-03-17", "reasoning_effort":"high"}


def truncated(delta):
    return Stream([(0, ("data: " + json.dumps({"choices":[{"delta":delta,"finish_reason":"length"}]}) + "\n\n").encode())])


def tool(name, args):
    return {"tool_calls":[{"index":0,"id":"call_fixture","function":{"name":name,"arguments":args}}]}


def test_truncated_reply_recovers_once_with_room_for_reasoning_and_answer(monkeypatch):
    requests=provider(monkeypatch,[truncated({"content":"Incomplete private draft"}),Stream([(0,event({"content":"Complete answer from saved results."}))])])
    notices=[]
    answers=run(CompatibleEngine(),MODEL,progress=notices)
    assert answers[-1] == ("Complete answer from saved results.", True)
    assert not any(done and "Incomplete" in text for text,done in answers)
    assert requests[0]["max_completion_tokens"] == 24576
    assert requests[1]["max_completion_tokens"] == 32768
    assert requests[1]["reasoning_effort"] == "medium"
    assert "Incomplete private draft" not in json.dumps(requests[1]["messages"])
    assert any("reply limit" in data.get("text","") for _,data in notices)


def test_saved_calls_are_not_replayed_and_partial_tool_arguments_never_execute(monkeypatch):
    requests=provider(monkeypatch,[
        Stream([(0,event(tool("read_source",'{"source_id":"saved"}')))]),
        truncated(tool("save_document",'{"title":"Draft","content":"partial')),
        Stream([(0,event(tool("save_document",'{"title":"Report","content":"Complete supported result."}')))]),
        Stream([(0,event({"content":"Saved the complete report."}))]),
    ])
    invoked=[]
    def invoke(name,args):
        invoked.append((name,args))
        return {"id":"saved-result","content":"Existing evidence"}
    answers=run(CompatibleEngine(),MODEL,invoke=invoke)
    assert [name for name,_ in invoked] == ["read_source","save_document"]
    assert invoked[-1][1]["content"] == "Complete supported result."
    assert any(m["role"] == "tool" and "Existing evidence" in m["content"] for m in requests[2]["messages"])
    assert requests[2]["reasoning_effort"] == "medium"
    assert requests[3]["reasoning_effort"] == "high"
    assert requests[3]["max_completion_tokens"] == 24576
    assert answers[-1][1] is True


def test_a_second_truncation_stops_without_publishing_partial_content(monkeypatch):
    requests=provider(monkeypatch,[truncated({"content":"First partial"}),truncated({"content":"Second partial"})])
    answers=[]
    with pytest.raises(RuntimeError,match="exhausted its response budget"):
        run(CompatibleEngine(),MODEL,answers=answers)
    assert len(requests) == 2
    assert not any(done for _,done in answers)


def test_recovery_is_bounded_across_the_entire_turn(monkeypatch):
    requests=provider(monkeypatch,[truncated({}),Stream([(0,event(tool("read_source",'{"source_id":"saved"}')))]),truncated({})])
    with pytest.raises(RuntimeError,match="exhausted its response budget"):
        run(CompatibleEngine(),MODEL)
    assert len(requests) == 3


def test_cancellation_after_truncation_does_not_start_recovery(monkeypatch):
    requests=provider(monkeypatch,[truncated({})])
    alive=[True]
    class Notices(list):
        def append(self, entry):
            super().append(entry)
            if entry[0] == "engine.usage":
                alive[0]=False
    with pytest.raises(Cancelled):
        run(CompatibleEngine(),MODEL,active=lambda:alive[0],progress=Notices())
    assert len(requests) == 1


def test_completion_review_continuation_does_not_reset_recovery_allowance(monkeypatch):
    requests=provider(monkeypatch,[truncated({}),Stream([(0,event({"content":"Recovered."}))]),truncated({})])
    config={"base_url":"https://provider.invalid/v1", "api_key":"test-only", **MODEL}
    engine=CompatibleEngine()
    args=([{"role":"user","content":"Continue"}],[],lambda *args:{},lambda *args:None,lambda *args:None,lambda:True,config)
    engine.run(*args)
    with pytest.raises(RuntimeError,match="exhausted its response budget"):
        engine.run(*args)
    assert len(requests) == 3
