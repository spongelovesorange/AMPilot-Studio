"""Synthetic notes only. No network or domain computation is needed."""
import json

import httpx
import pytest

from runtime.studio_store import StudioStore
from studio import agent, claim_review
from studio.agent import CompatibleEngine, StudioRunner, _ResponseBudgetExceeded
from studio.turn_budget import TurnLimit, MAX_INPUT_BYTES, MAX_REQUESTED_OUTPUT, reserve_request
from test_response_budget_recovery import tool, truncated
from test_runtime import CONFIG, Stream, event, provider, run

MODELS = ("claude-sonnet-5-5", "gpt-6.1-sol")


def reply(delta):
    return Stream([(0, event(delta))])


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("partial", [
    {"content": "unfinished"},
    tool("create_document", '{"content":"unfinished'),
    tool("create_document", '{"content":"complete-looking"}'),
    {},
])
def test_reply_limit_is_recoverable_without_effort_controls(monkeypatch, model, partial):
    ops, progress = [], []
    requests = provider(monkeypatch, [
        reply(tool("read_document", '{"artifact_id":"memo"}')),
        truncated(partial), reply({"content": "Here is the complete summary."})])
    def invoke(name, args):
        ops.append(name)
        return {"id":"memo","version":4,"content":"Already written."}
    answers = run(CompatibleEngine(), {"model":model,"reasoning_effort":"default"},
                  invoke=invoke, progress=progress)
    assert answers[-1] == ("Here is the complete summary.", True)
    assert ops == ["read_document"]
    assert [r["max_tokens"] for r in requests] == [16384, 16384, 24576]
    assert {r["model"] for r in requests} == {model}
    assert all("reasoning_effort" not in r and "stream_options" not in r for r in requests)
    last = json.dumps(requests[-1]["messages"])
    assert "Already written." in last and "complete-looking" not in last and "unfinished" not in last
    assert [d["reason"] for k,d in progress if k == "engine.recovery"] == ["output_limit"]
    assert [d["physical_request"] for k,d in progress if k == "engine.request"] == [1, 2, 3]


@pytest.mark.parametrize("model", MODELS)
def test_selected_source_survives_recovery_and_two_lengths_stop(monkeypatch, model):
    spec = model + "@source_b"
    received = []
    client = httpx.AsyncClient
    def handle(request):
        received.append((request.url.host, json.loads(request.content)))
        return httpx.Response(200, stream=truncated({"content":"discard"}))
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:client(transport=httpx.MockTransport(handle),**kw))
    cfg={**CONFIG, "model":spec, "endpoints":{"source_b":{"base_url":"https://named.invalid/v1","api_key":"test"}},
         "allowed_models":[spec,"other"]}
    answers=[]
    with pytest.raises(_ResponseBudgetExceeded):
        run(CompatibleEngine(),cfg,answers=answers)
    assert [(h,b["model"],b["max_tokens"]) for h,b in received] == [
        ("named.invalid",model,16384),("named.invalid",model,24576)]
    assert not any(done for _,done in answers)


@pytest.mark.parametrize("model", MODELS)
def test_private_review_has_no_nested_retry_and_cannot_pass_on_length(monkeypatch, model):
    cfg = {**CONFIG, "model":model,"_bounded_turn":True}
    requests=provider(monkeypatch,[truncated({"content":'{"findings":[]}'}),truncated({})])
    ctx={"draft":"A reading club memo."}
    review=claim_review.review_claims(ctx,cfg)
    result=claim_review.retry_unavailable_review(review,ctx,cfg)
    assert result["status"]=="unavailable" and result["failure_reason"]=="output_limit"
    assert [r["max_tokens"] for r in requests] == [16384,24576]
    assert cfg["model_requests"]==2


@pytest.mark.parametrize("model", MODELS)
@pytest.mark.parametrize("restarted", [False, True])
def test_real_runner_resumes_only_the_unsent_answer(monkeypatch,tmp_path,model,restarted):
    store=StudioStore(tmp_path/"memo.sqlite")
    tid=store.create_thread()["id"]
    user="Save this reading club memo, then confirm."
    original,_=store.submit(tid,user,"task-first",[],model=model,reasoning_effort="default")
    monkeypatch.setattr(agent,"model_config",lambda:{**CONFIG,"engine":"compatible","allowed_models":list(MODELS),"model":MODELS[0]})
    args=json.dumps({"title":"Reading club","content":"The room is still undecided."})
    write=tool("create_document",args)
    requests=provider(monkeypatch,[reply(write),truncated({"content":"private partial"}),
        truncated({"content":"also private"}),reply(write),reply({"content":"The reading club memo is available."})])
    StudioRunner(store).run(tid,original["id"])
    first=store.snapshot(tid)
    assert first["tasks"][-1]["status"]=="failed"
    assert len(first["artifacts"])==1 and len(first["messages"])==1
    parent=original["id"]
    if restarted:
        queued,_=store.retry(tid,parent,"during-restart")
        parent=queued["id"]
        store=StudioStore(store.path)
        store.recover()
    task,_=store.retry(tid,parent,"user-retry")
    StudioRunner(store).run(tid,task["id"])
    snap=store.snapshot(tid)
    assert snap["tasks"][-1]["status"]=="completed",snap["tasks"][-1]["error"]
    assert [m["text"] for m in snap["messages"]]==[user,"The reading club memo is available."]
    assert len(snap["artifacts"])==1 and snap["artifacts"][0]["version"]==1
    assert len(store.events(tid,kind="tool.reused"))==1
    assert len(store.events(tid,kind="artifact.updated"))==1
    assert {r["model"] for r in requests}=={model}
    assert len(requests)==5
    assert all("private partial" not in json.dumps(r) for r in requests)


@pytest.mark.parametrize("existing,reason", [
    ({"_turn_deadline": -1},"turn_deadline"), ({"model_requests":32},"physical_calls"),
    ({"_request_bytes":MAX_INPUT_BYTES},"input_bytes"),
    ({"_requested_output":MAX_REQUESTED_OUTPUT},"output_allowance")])
def test_admission_limits_are_checked_before_charging(monkeypatch,existing,reason):
    monkeypatch.setattr("runtime.access.accounts",lambda:pytest.fail("reserved an inadmissible call"))
    with pytest.raises(TurnLimit) as exc:
        reserve_request({**existing,"limited":True},{"messages":[],"max_tokens":16384})
    assert exc.value.reason==reason


@pytest.mark.parametrize("model",MODELS)
def test_recovery_cannot_hedge_or_retry_a_stall(monkeypatch,model):
    requests=provider(monkeypatch,[truncated({}),Stream([(2,event({"content":"late"}))])])
    with pytest.raises(httpx.ReadTimeout):
        run(CompatibleEngine(),{"model":model,"first_response_timeout":.05,"hedge_after":.02})
    assert len(requests)==2


@pytest.mark.parametrize("status,code,expected",[(400,"context_length_exceeded","context limit"),
    (400,"unknown_option","model parameters"),(413,"unknown","request size"),(503,"unknown","HTTP 503")])
def test_context_and_transport_are_not_output_failures(monkeypatch,status,code,expected):
    client=httpx.AsyncClient
    calls=[]
    def handle(request):
        calls.append(1)
        return httpx.Response(status,json={"error":{"code":code,"message":"private body"}})
    monkeypatch.setattr(httpx,"AsyncClient",lambda **kw:client(transport=httpx.MockTransport(handle),**kw))
    with pytest.raises(RuntimeError,match=expected) as exc:
        run(CompatibleEngine(),{"model":MODELS[0]})
    assert "private body" not in str(exc.value) and len(calls)==1


def test_pressure_relief_keeps_current_page_and_pointers():
    chat=[{"role":"user","content":"Summarize the two club ledgers."}]
    for index in range(2):
        ident=str(index)
        chat.append({"role":"assistant","tool_calls":[{"id":ident,"function":{"name":"read_document"}}]})
        chat.append({"role":"tool","tool_call_id":ident,"content":json.dumps(
            {"id":"memo"+ident,"version":index+1,"content":"z"*125000})})
    initial,_=CompatibleEngine._outgoing_context(chat)
    reduced,stats=CompatibleEngine._outgoing_context(chat,recovery=True)
    assert initial==chat and reduced[-1]==chat[-1] and reduced[0]==chat[0]
    assert stats["saved_characters"]>120000 and json.loads(reduced[2]["content"])["id"]=="memo0"


def test_startup_failure_leaves_task_retryable(monkeypatch, tmp_path):
    store = StudioStore(tmp_path / "memo.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "Save my reading club memo.", "startup", [], model=MODELS[0])
    def broken_setup():
        raise RuntimeError("private diagnostic")
    monkeypatch.setattr(agent, "model_config", broken_setup)
    with pytest.raises(RuntimeError):
        StudioRunner(store).run(tid, task["id"])
    failed = store.snapshot(tid)["tasks"][-1]
    assert failed["status"] == "failed" and "private" not in failed["error"]
    assert store.retry(tid, task["id"], "after-setup")[1]
