import json
import threading
import time
import pytest

from studio.reasoning import reasoning_effort, request_parameters, usage_receipt
from studio.agent import CompatibleEngine
from test_runtime import Stream, event, provider, run


def test_highest_supported_effort_has_room_for_reasoning_and_reply(monkeypatch):
    monkeypatch.delenv('AMPILOT_OUTPUT_LIMIT_PARAMETER', raising=False)
    config = {'model': 'gpt-5.4-mini', 'base_url': 'https://provider.invalid/v1', 'limited': True, 'reasoning_effort':'xhigh'}
    assert request_parameters(config) == {'reasoning_effort': 'xhigh', 'max_completion_tokens': 32768}
    assert request_parameters(config, review=True)['max_completion_tokens'] == 12288
    assert request_parameters(config, review=True)['reasoning_effort'] == 'medium'
    assert reasoning_effort({**config, 'model': 'gpt-5.4-mini-2026-03-17'}) == 'xhigh'


def test_deep_report_wait_is_bounded_and_explicit_override_still_wins(monkeypatch):
    monkeypatch.delenv('AMPILOT_MODEL_FIRST_RESPONSE_TIMEOUT_SEC', raising=False)
    config={'model':'gpt-5.4-mini','reasoning_effort':'xhigh'}
    assert CompatibleEngine._timeouts(config)=={'first':300,'idle':120,'total':480,'hedge':90.0}
    assert CompatibleEngine._timeouts({**config,'first_response_timeout':30})['first']==30
    assert request_parameters({**config,'base_url':'https://provider.invalid','reasoning_effort':'high'})['max_completion_tokens']==24576


def test_review_deadline_has_room_for_a_large_bundled_report_and_stays_bounded(monkeypatch):
    """Regression: a 180s ceiling twice-failed a real, large, otherwise-passing
    report review (candidates + formulation + experiment plan bundled into one
    save) as 'temporarily unavailable' rather than letting it finish.

    That room is still there, but it now follows the draft rather than applying to
    everything. Measured over 67 production reviews, one of 59 completed ones needed
    more than 180s, while five timeouts burned the full 300s to return nothing --
    which a short chat answer should not have to sit through.
    """
    from studio.claim_review import _review_timeout
    monkeypatch.delenv('AMPILOT_REVIEW_TIMEOUT_SEC', raising=False)
    reasoning={'model':'gpt-5.4-mini','reasoning_effort':'high'}
    no_reasoning={'model':'gpt-5.4-mini','reasoning_effort':'none'}
    bundled=40000   # A candidates + formulation + experiment plan save.
    assert _review_timeout(reasoning,bundled)==170
    assert _review_timeout(reasoning,400)==110
    assert _review_timeout(reasoning)==110
    # A bundled save is large whoever reads it. This line read ==60 and was the only
    # path where draft_chars was ignored: a review of this report on claude-sonnet-5-5,
    # which carries no reasoning effort, timed out at 60.0s five times in one run and
    # each time published the document with its evidence check recorded as not run.
    assert _review_timeout(no_reasoning,bundled)==170
    # The short deadline is still there for what it was for: a short answer, from a
    # model that does not stop to think, should not sit through a long hang.
    assert _review_timeout(no_reasoning,400)==60
    assert _review_timeout(no_reasoning)==60
    # An explicit setting still wins over the size rule, in both directions.
    assert _review_timeout({**reasoning,'review_timeout':450},400)==450
    assert _review_timeout({**reasoning,'review_timeout':90},bundled)==90
    monkeypatch.setenv('AMPILOT_REVIEW_TIMEOUT_SEC','450')
    assert _review_timeout(reasoning)==450
    assert _review_timeout({**reasoning,'review_timeout':10000})==600


@pytest.mark.parametrize('model', ['gpt-4.1-mini', 'gemini-2.5-flash', 'test-model', 'gpt-5-mini'])
def test_other_models_do_not_receive_untested_reasoning_parameters(model):
    assert request_parameters({'model': model, 'base_url': 'https://provider.invalid'}) == {}


def test_working_claude_route_has_room_for_complete_structured_deliverables(monkeypatch):
    monkeypatch.delenv('AMPILOT_OUTPUT_LIMIT_PARAMETER', raising=False)
    config = {'model': 'claude-sonnet-5-5', 'base_url': 'https://provider.invalid', 'limited': True}
    assert request_parameters(config) == {'max_tokens': 16384}
    assert request_parameters(config, review=True) == {'max_tokens': 16384}


@pytest.mark.parametrize('model', ['gpt-6.1-sol', 'gemini-4-argon', 'qwen3.7-plus', 'deepseek-v4-pro', 'glm-5.3', 'grok-4.7'])
def test_verified_report_routes_have_guest_headroom_without_reasoning_parameters(monkeypatch, model):
    monkeypatch.delenv('AMPILOT_OUTPUT_LIMIT_PARAMETER', raising=False)
    config = {'model': model, 'base_url': 'https://provider.invalid', 'limited': True}
    assert request_parameters(config) == {'max_tokens': 16384}
    # Endpoint aliases use the same model budget. Unknown routes keep their cap.
    assert request_parameters({**config, 'model': model + '@backup'}) == {'max_tokens': 16384}
    assert request_parameters({**config, 'model': 'untested-model'}) == {'max_tokens': 4096}
    assert request_parameters({**config, 'limited': False}) == {}
    monkeypatch.setenv('AMPILOT_OUTPUT_LIMIT_PARAMETER', 'max_completion_tokens')
    assert request_parameters(config) == {'max_completion_tokens': 16384}


def test_effort_is_configurable_and_invalid_values_fail_explicitly():
    config = {'model': 'gpt-5.4-mini', 'base_url': 'https://provider.invalid'}
    assert request_parameters({**config, 'reasoning_effort': 'high'})['reasoning_effort'] == 'high'
    assert request_parameters({**config, 'reasoning_effort': 'default'}) == {}
    with pytest.raises(ValueError):
        request_parameters({**config, 'reasoning_effort': 'ultra'})


def test_usage_does_not_invent_tokens_or_keep_provider_text():
    assert usage_receipt(None) == {'usage_reported': False}
    assert usage_receipt({'prompt_tokens': 10, 'completion_tokens_details': {'reasoning_tokens': 6}, 'private': 'secret'}) == {'usage_reported': True, 'prompt_tokens': 10, 'reasoning_tokens': 6}


def test_stream_sends_effort_and_records_usage_after_empty_choices(monkeypatch):
    usage = {'prompt_tokens': 20, 'completion_tokens': 30, 'completion_tokens_details': {'reasoning_tokens': 24}}
    stream = Stream([(0, event({'content': 'Checked.'})), (0, ('data: '+json.dumps({'choices': [], 'usage': usage, 'model': 'gpt-5.4-mini-2026-03-17'})+'\n\n').encode())])
    requests = provider(monkeypatch, [stream]); progress = []
    output = run(CompatibleEngine(), {'model': 'gpt-5.4-mini'}, progress=progress)
    assert output[-1] == ('Checked.', True)
    assert requests[0]['reasoning_effort'] == 'high'
    assert requests[0]['stream_options'] == {'include_usage': True}
    receipt = next(data for kind, data in progress if kind == 'engine.usage')
    assert receipt['reasoning_tokens'] == 24
    assert receipt['requested_reasoning_effort'] == 'high'


def test_token_truncation_cannot_be_marked_complete(monkeypatch):
    chunk = ('data: '+json.dumps({'choices': [{'delta': {'content': 'Incomplete'}, 'finish_reason': 'length'}]})+'\n\n').encode()
    provider(monkeypatch, [Stream([(0, chunk)])]); answers = []
    with pytest.raises(RuntimeError, match='exhausted'):
        run(CompatibleEngine(), answers=answers)
    assert not any(done for _, done in answers)


def test_review_stream_remains_private_and_records_actual_usage(monkeypatch):
    from studio.claim_review import review_claims
    usage = {'completion_tokens_details': {'reasoning_tokens': 15}}
    chunks = [(0,event({'content':'{"findings":'},terminal=False)), (0,event({'content':'[]}'})), (0,('data: '+json.dumps({'choices':[], 'usage':usage})+'\n\n').encode())]
    requests = provider(monkeypatch, [Stream(chunks)])
    result = review_claims({'draft':'Bounded statement.'}, {'model':'gpt-5.4-mini', 'base_url':'https://provider.invalid', 'api_key':'fixture'})
    assert result['status']=='pass'
    assert result['usage']['reasoning_tokens']==15
    assert requests[0]['reasoning_effort']=='medium'  # the review runs one step below the turn
    # The receipt keeps the two apart: what the review asked for, and what the
    # research turn is running at. The review is deliberately one step below.
    assert result['requested_reasoning_effort']=='medium' and result['research_reasoning_effort']=='high'
    assert requests[0]['max_completion_tokens']==12288
    assert 'tools' not in requests[0]


class _StopsOnceStreaming(Stream):
    """Clears the active flag from inside the stream, not from a wall clock.

    The previous version of the test below armed `threading.Timer(.05, alive.clear)` and
    assumed the 50 ms would elapse while the response was open. It need not: `review_claims`
    checks `_active` BEFORE it builds a request, so if the flag is already clear when the
    call is entered -- which a loaded runner can easily arrange, and which this file's own CI
    job did -- no request is made, no stream is opened, and `stream.closed` is still False
    while the status is correctly `unavailable`. Mapped by sweeping the cancellation delay:
    every delay from 1 ms to 250 ms closed the stream in 0.202 s, and only delay 0 left it
    open, in 0.001 s. One point, and a loaded scheduler can hit it.

    Clearing the flag from the stream's own first iteration removes the clock from the test:
    the flag cannot go clear before the response is open, because opening the response is
    what clears it.
    """

    def __init__(self, chunks, stop):
        super().__init__(chunks)
        self._stop = stop

    async def __aiter__(self):
        self._stop()
        async for chunk in super().__aiter__():
            yield chunk


def test_stopping_research_mid_stream_closes_the_silent_review_io(monkeypatch):
    """Research stopped WHILE the private reviewer is streaming must not leak the response."""
    from studio.claim_review import review_claims
    alive=threading.Event();alive.set()
    stream=_StopsOnceStreaming([(5,event({'content':'{"findings":[]}'}))],alive.clear)
    requests=provider(monkeypatch,[stream]);started=time.monotonic()
    result=review_claims({'draft':'Draft'}, {'model':'gpt-5.4-mini','base_url':'https://provider.invalid','api_key':'fixture','_active':alive.is_set})
    elapsed=time.monotonic()-started
    assert requests, "the reviewer never opened a stream, so this is not the mid-stream case"
    assert result['status']=='unavailable'
    assert stream.closed, "a cancelled review left its response stream open"
    assert elapsed<1, f"cancellation took {elapsed:.3f}s; the supervisor polls every 0.2s"


def test_research_already_stopped_opens_no_review_stream_at_all(monkeypatch):
    """And the cheaper case, which is the one the old test hit by accident.

    When research is already stopped, the right behaviour is not "open a stream and close
    it" but "do not spend the request". That is what the code does, and the old assertion
    read it as a leak because it only ever asked whether the stream was closed.
    """
    from studio.claim_review import review_claims
    stream=Stream([(5,event({'content':'{"findings":[]}'}))])
    requests=provider(monkeypatch,[stream]);started=time.monotonic()
    result=review_claims({'draft':'Draft'}, {'model':'gpt-5.4-mini','base_url':'https://provider.invalid','api_key':'fixture','_active':lambda:False})
    elapsed=time.monotonic()-started
    assert result['status']=='unavailable'
    assert requests==[], "a review request was sent for research that had already stopped"
    assert not stream.closed, "nothing opened this stream, so nothing should have closed it"
    assert elapsed<.5, f"an already-stopped review took {elapsed:.3f}s to decline"


@pytest.mark.parametrize('review_status',['pass','transient_outage'])
def test_real_runner_can_review_and_save_from_compatible_engine_event_loop(tmp_path, monkeypatch, review_status):
    from runtime.studio_store import StudioStore
    from studio.agent import StudioRunner
    import studio.agent as agent_module
    store=StudioStore(tmp_path/'qa.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Save a bounded research note.','qa-save',[])
    content='Exploratory calculations are not experiments. '*18
    call={'tool_calls':[{'index':0,'id':'save-note','function':{'name':'create_document','arguments':json.dumps({'title':'Bounded review','content':content})}}]}
    reply='The reviewed note is saved.'
    review_payload='{"findings":[]}' if review_status=='pass' else '{"findings":"invalid"}'
    streams=[Stream([(0,event(call))]),Stream([(0,event({'content':review_payload}))]),Stream([(0,event({'content':reply}))])]
    if review_status=='transient_outage':streams.insert(2,Stream([(0,event({'content':'{"findings":[]}'}))]))
    requests=provider(monkeypatch,streams)
    monkeypatch.setattr(agent_module,'model_config',lambda:{'model':'gpt-5.4-mini','allowed_models':['gpt-5.4-mini'],'base_url':'https://provider.invalid/v1','api_key':'fixture'})
    StudioRunner(store).run(thread,task['id'],'compatible')
    result=store.snapshot(thread)
    assert result['tasks'][-1]['status']=='completed'
    assert len(result['artifacts'])==1 and content in result['artifacts'][0]['content']
    if review_status=='transient_outage':
        # A reviewer that returns no verdict is re-asked about the same draft. The
        # retry differs only in reasoning effort: timeouts spend the whole window on
        # hidden reasoning and return nothing, so repeating the identical expensive
        # call mostly buys a second timeout. No rewrite, no new research.
        assert requests[1]['messages']==requests[2]['messages']
        assert requests[1]['reasoning_effort']=='medium' and requests[2]['reasoning_effort']=='low'
        assert {k:v for k,v in requests[1].items() if k!='reasoning_effort'}=={k:v for k,v in requests[2].items() if k!='reasoning_effort'}
    events=store.events(thread,0,500)
    assert any(e['kind']=='quality.review' and e['data']['status']=='pass' for e in events)
    assert sum(e['kind']=='answer.updated' for e in events)==1
    assert len(requests)==(3 if review_status=='pass' else 4) and 'tools' not in requests[1]
    assert all(s.closed for s in streams)


def test_short_report_and_structured_handoff_cannot_bypass_review():
    from studio.claim_review import requires_claim_review, review_draft, review_context
    args={'sections':[{'heading':'Summary','content':'See handoff.'}],
          'handoff':{'candidate_ids':['AMP-abcdef-001'],'molecular_form':'Candidate is safe.'},
          'candidate_dispositions':[{'candidate_id':'AMP-abcdef-001','reason':'Proven active.'}]}
    assert requires_claim_review('assemble_research_report',args)
    assert not requires_claim_review('create_document',{'content':'Ordinary short note.'})
    assert 'Candidate is safe.' in review_draft(args) and 'Proven active.' in review_draft(args)
    class Store:
        def snapshot(self,tid):
            return {'research_items':[],'attachments':[],'sources':[],'messages':[]}
    context=review_context(Store(),'fixture','assemble_research_report',args)
    assert 'Candidate is safe.' in context['draft'] and 'Proven active.' in context['draft']


def test_repeated_review_outage_stops_without_a_model_retry_loop(tmp_path,monkeypatch):
    from runtime.studio_store import StudioStore
    from studio.agent import StudioRunner
    import studio.agent as module
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id']
    task,_=store.submit(tid,'Save the research note.','bounded-review-outage',[])
    call={'tool_calls':[{'index':0,'id':'save','function':{'name':'create_document','arguments':json.dumps({'title':'Note','content':'Bounded scientific claim. '*30})}}]}
    streams=[Stream([(0,event(call))]),Stream([(0,event({'content':'{"findings":"invalid"}'}))]),Stream([(0,event({'content':'{"findings":"invalid"}'}))])]
    requests=provider(monkeypatch,streams)
    monkeypatch.setattr(module,'model_config',lambda:{'model':'gpt-5.4-mini','allowed_models':['gpt-5.4-mini'],'base_url':'https://provider.invalid/v1','api_key':'fixture'})
    StudioRunner(store).run(tid,task['id'],'compatible')
    snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status']=='failed' and snapshot['artifacts']==[]
    assert len(requests)==3 and all(s.closed for s in streams)
    # Still exactly one re-ask on the same draft, then stop: bounded, never a loop.
    assert requests[1]['messages']==requests[2]['messages']
    assert requests[1]['reasoning_effort']=='medium' and requests[2]['reasoning_effort']=='low'
    assert len([e for e in store.events(tid,0,500) if e['kind']=='quality.review'])==2
    assert len([e for e in store.events(tid,0,500) if e['kind']=='quality.review_retry'])==1


def test_compact_review_preserves_endpoint_values_outside_generic_value(monkeypatch):
    from studio.claim_review import review_context
    import studio.research as research
    monkeypatch.setattr(research,'normalize_evaluation_display',lambda p, measurements=None: p)
    payload={'summary':[{'candidate_id':'AMP-abcdef-001','qualified_model_count':0}],
             'candidates':[{'candidate_id':'AMP-abcdef-001','predictions':[{'value':0.25,'ic50_uM':186.6,'not_measured':True,'supports_efficacy_or_safety_ranking':False,'model_card':{'repeated':'metadata'}}]}]}
    class Store:
        def snapshot(self,tid):return {'research_items':[{'id':'eval','kind':'evaluation'}],'attachments':[],'sources':[],'messages':[]}
        def item(self,tid,item):return {'payload':payload}
    c=review_context(Store(),'fixture','assemble_research_report',{'handoff':{'candidate_ids':['AMP-abcdef-001']}})
    p=c['evaluation_evidence'][0]['predictions'][0]['predictions'][0]
    assert p['ic50_uM']==186.6 and p['value']==.25 and p['not_measured']
    assert p['supports_efficacy_or_safety_ranking'] is False and 'model_card' not in p
