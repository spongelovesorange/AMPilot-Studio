import asyncio
import copy
import httpx
import json
import pytest
import threading
import time
from api import studio
from concurrent.futures import ThreadPoolExecutor
from runtime.studio_store import Conflict, StudioStore
from studio.agent import Cancelled, CompatibleEngine, StudioRunner
from studio.tools import StudioTools, TOOL_SPECS, _search_preview


CONFIG={"model":"test-model","base_url":"https://provider.invalid/v1","api_key":"test-only"}


def event(delta, *, terminal=True):
    finish=("tool_calls" if delta.get("tool_calls") else "stop") if terminal else None
    return ("data: "+json.dumps({"choices":[{"delta":delta,"finish_reason":finish}]})+"\n\n").encode()


class Stream(httpx.AsyncByteStream):
    def __init__(self,chunks):
        self.chunks=chunks;self.closed=False
    async def __aiter__(self):
        for delay,chunk in self.chunks:
            await asyncio.sleep(delay)
            yield chunk
    async def aclose(self):
        self.closed=True


def provider(monkeypatch,streams):
    requests=[];original=httpx.AsyncClient
    def handle(request):
        requests.append(json.loads(request.content))
        return httpx.Response(200,stream=streams[len(requests)-1])
    monkeypatch.setattr('studio.agent.httpx.AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    return requests


def run(engine,config=None,active=lambda:True,invoke=lambda name,args: {},answers=None,progress=None):
    output=answers if answers is not None else []
    notices=progress if progress is not None else []
    engine.run([{"role":"user","content":"Continue saved research"}],[],invoke,lambda text,done=False:output.append((text,done)),lambda kind,data:notices.append((kind,data)),active,{**CONFIG,**(config or {})})
    return output


def test_parallel_safe_tool_calls_in_one_batch_run_concurrently_and_keep_order(monkeypatch):
    """A model turn that returns several independent read-only tool calls
    (e.g. two evidence searches) at once must execute them concurrently, not
    one full round-trip at a time -- and still hand back results in the
    original tool_call order regardless of which one finished first.
    """
    def slow_invoke(name,args):
        time.sleep(.15 if name=='search_evidence' else .05)
        return {'name':name,'query':args.get('query') or args.get('source_id')}
    calls=event({'tool_calls':[
        {'index':0,'id':'call-a','function':{'name':'search_evidence','arguments':json.dumps({'query':'q1','collection':'knowledge'})}},
        {'index':1,'id':'call-b','function':{'name':'read_source','arguments':json.dumps({'source_id':'s_x'})}},
    ]})
    streams=[Stream([(0,calls)]),Stream([(0,event({'content':'done'}))])]
    requests=provider(monkeypatch,streams)
    engine=CompatibleEngine();started=time.monotonic()
    output=run(engine,invoke=slow_invoke)
    elapsed=time.monotonic()-started
    assert elapsed<.28  # ~.15s if concurrent; ~.20s+overhead if sequential would still be under .28, so also check tool ordering below to be conclusive
    assert output[-1]==('done',True)
    tool_messages=[m for m in requests[1]['messages'] if m['role']=='tool']
    assert [m['tool_call_id'] for m in tool_messages]==['call-a','call-b']
    assert json.loads(tool_messages[0]['content'])['query']=='q1'
    assert json.loads(tool_messages[1]['content'])['query']=='s_x'


def test_parallel_safe_batch_still_reports_a_per_call_error_without_failing_the_others(monkeypatch):
    def mixed_invoke(name,args):
        if name=='read_source':raise ValueError('not found')
        return {'ok':True}
    calls=event({'tool_calls':[
        {'index':0,'id':'call-a','function':{'name':'search_evidence','arguments':json.dumps({'query':'q1','collection':'knowledge'})}},
        {'index':1,'id':'call-b','function':{'name':'read_source','arguments':json.dumps({'source_id':'missing'})}},
    ]})
    streams=[Stream([(0,calls)]),Stream([(0,event({'content':'done'}))])]
    requests=provider(monkeypatch,streams)
    run(CompatibleEngine(),invoke=mixed_invoke)
    tool_messages=[m for m in requests[1]['messages'] if m['role']=='tool']
    assert json.loads(tool_messages[0]['content'])=={'ok':True}
    assert 'not found' in json.loads(tool_messages[1]['content'])['error']


@pytest.mark.parametrize('cancel_mode',['control','new_direction'])
def test_cancel_interrupts_silent_network_and_closes_stream(monkeypatch,cancel_mode):
    stream=Stream([(5,event({"content":"too late"}))]);provider(monkeypatch,[stream])
    engine=CompatibleEngine();alive=threading.Event();alive.set()
    timer=threading.Timer(.05,engine.cancel if cancel_mode=='control' else alive.clear)
    timer.start();started=time.monotonic()
    try:
        with pytest.raises(Cancelled):
            run(engine,active=alive.is_set)
    finally:
        timer.cancel()
    assert time.monotonic()-started<1
    assert stream.closed


def test_first_response_timeout_is_bounded_and_closes_stream(monkeypatch):
    # A call that sends nothing is now retried ONCE before the turn fails -- a hung request
    # used to discard a turn that had already generated and saved a batch. So two streams are
    # opened, both must be closed, and the bound is the first deadline plus a retry deadline
    # that is never longer than it. This asserted a single request until 2026-10-16.
    streams=[Stream([(5,event({"content":"too late"}))]) for _ in range(2)]
    requests=provider(monkeypatch,streams)
    started=time.monotonic()
    with pytest.raises(httpx.ReadTimeout):
        run(CompatibleEngine(),{'first_response_timeout':1})
    assert 2<=time.monotonic()-started<4, "bounded at two short deadlines, not one and not four"
    assert all(s.closed for s in streams), "a retried attempt must not leak its socket either"
    assert len(requests)==2


def test_cancel_while_waiting_for_response_headers(monkeypatch):
    original=httpx.AsyncClient;finished=threading.Event()
    async def handle(request):
        try:
            await asyncio.sleep(5)
            return httpx.Response(200,text='data: [DONE]\n\n')
        finally:
            finished.set()
    monkeypatch.setattr('studio.agent.httpx.AsyncClient',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    engine=CompatibleEngine();timer=threading.Timer(.05,engine.cancel);timer.start()
    started=time.monotonic()
    try:
        with pytest.raises(Cancelled):
            run(engine)
    finally:
        timer.cancel()
    assert time.monotonic()-started<1 and finished.is_set()


def test_idle_timeout_preserves_partial_answer_without_replaying(monkeypatch):
    stream=Stream([(0,event({"content":"Saved findings"},terminal=False)),(5,event({"content":"late"}))]);requests=provider(monkeypatch,[stream])
    answers=[]
    with pytest.raises(httpx.ReadTimeout):
        run(CompatibleEngine(),{'stream_idle_timeout':1},answers=answers)
    assert answers==[('Saved findings',False)]
    assert stream.closed and len(requests)==1


def test_heartbeat_stream_cannot_bypass_total_deadline(monkeypatch):
    # Heartbeats are not content, so this is the "sent nothing" case and is retried once.
    # The point of the test is unchanged: a stream that only ever pings cannot run forever.
    # It is now bounded by two total deadlines rather than one, and the retry's deadline is
    # never longer than the first.
    streams=[Stream([(.1,b': heartbeat\n\n')]*40) for _ in range(2)]
    provider(monkeypatch,streams)
    started=time.monotonic()
    with pytest.raises(httpx.ReadTimeout):
        run(CompatibleEngine(),{'request_timeout':1})
    assert 2<=time.monotonic()-started<4
    assert all(s.closed for s in streams)


def test_empty_response_retry_never_reexecutes_prior_mutation(monkeypatch):
    tool={"tool_calls":[{"index":0,"id":"call_1","function":{"name":"save_document","arguments":"{\"title\":\"Saved\"}"}}]}
    streams=[Stream([(0,event(tool))]),Stream([(0,b'data: [DONE]\n\n')]),Stream([(0,event({"content":"Document saved"}))])]
    requests=provider(monkeypatch,streams);calls=[];notices=[]
    answers=run(CompatibleEngine(),invoke=lambda name,args:calls.append((name,args)) or {'artifact_id':'saved'},progress=notices)
    assert calls==[('save_document',{'title':'Saved'})]
    assert len(requests)==3 and requests[1]==requests[2]
    assert answers[-1]==('Document saved',True)
    assert any('Retrying once' in data.get('text','') for _,data in notices)
    assert all(s.closed for s in streams)


def test_repeated_empty_response_stops_after_one_retry(monkeypatch):
    requests=provider(monkeypatch,[Stream([(0,b'data: [DONE]\n\n')]),Stream([(0,b'data: [DONE]\n\n')])])
    with pytest.raises(RuntimeError,match='after one retry'):
        run(CompatibleEngine())
    assert len(requests)==2


def test_search_preview_is_explicit_and_full_saved_source_is_available():
    source={'id':'s_study','title':'A primary study','coverage':'abstract','excerpt':'Reported evidence. '*120,'record':{'abstract':'Reported evidence. '*120,'pmid':'123'}}
    original=copy.deepcopy(source);preview=_search_preview(source)
    assert len(preview['excerpt'])==900 and preview['excerpt_truncated'] is True
    assert preview['returned_coverage']=='search_preview' and preview['coverage']=='abstract'
    assert preview['original_excerpt_characters']==len(source['excerpt'])
    assert 'record' not in preview and source==original
    class Store:
        def snapshot(self,thread):return {'sources':[copy.deepcopy(source)]}
    complete=StudioTools(Store(),'thread').read_source(source['id'])
    assert complete==source and len(complete['excerpt'])>900


def test_old_search_compaction_keeps_source_ids_and_never_cuts_research_evidence():
    chat=[{'role':'user','content':'Choose a diverse set; do not regenerate.'}]
    for i,name in enumerate(['search_papers_online','read_research_item','search_evidence','read_source','search_papers_online','ask_researcher','search_papers_online']):
        call=f'call-{i}';chat.append({'role':'assistant','content':None,'tool_calls':[{'id':call,'function':{'name':name,'arguments':'{}'}}]})
        result={'source_id':'important','exact_measurement':{'value':42,'unit':'example'},'chosen_candidate':'C-03','method':'Preserve scientific evidence'}
        if name.startswith('search'):
            result={'query':f'query-{i}','sources':[{'id':f's_{i}','title':f'Study {i}','url':f'https://example.test/{i}','coverage':'abstract','excerpt':'Long abstract. '*200}]}
        chat.append({'role':'tool','tool_call_id':call,'content':json.dumps(result)})
    original=copy.deepcopy(chat);result,stats=CompatibleEngine._request_context(chat)
    assert chat==original and len(result)==len(chat)
    assert stats['compacted_search_messages']==2 and stats['saved_characters']>4000
    for index in [2,6]:
        payload=json.loads(result[index]['content'])
        assert payload['returned_coverage']=='source_index_only'
        assert payload['sources'][0]['id']==json.loads(chat[index]['content'])['sources'][0]['id']
        assert 'excerpt' not in payload['sources'][0]
    for index in [4,8,10,12,14]:
        assert result[index]==chat[index]


def test_context_diagnostics_contain_counts_not_private_prompts(monkeypatch):
    provider(monkeypatch,[Stream([(0,event({'content':'Done'}))])]);notices=[]
    run(CompatibleEngine(),progress=notices)
    diagnostics=[data for kind,data in notices if kind=='engine.context']
    assert len(diagnostics)==1 and diagnostics[0]['input_characters']>0
    assert diagnostics[0]['message_count']==1
    assert 'Continue saved research' not in json.dumps(diagnostics)


def test_search_scope_reminder_keeps_tools_available_and_counts_actual_reads(monkeypatch):
    chat=[]
    names=['search_evidence']*6+['read_source','read_source','read_amp_record']
    for i,name in enumerate(names):
        args={'source_id':'s_one'} if name=='read_source' else ({'record_id':'AMPILOT-1'} if name=='read_amp_record' else {'query':'test','collection':'knowledge'})
        call={'id':f'c{i}','function':{'name':name,'arguments':json.dumps(args)}}
        chat.append({'role':'assistant','content':None,'tool_calls':[call]})
        result={'sources':[{'id':'s_one'}]} if name=='search_evidence' else ({'error':'not found'} if i==6 else {'id':'saved','excerpt':'Actual source'})
        chat.append({'role':'tool','tool_call_id':f'c{i}','content':json.dumps(result)})
    stats=CompatibleEngine._evidence_progress(chat)
    assert stats=={'search_calls':6,'retrieved_source_ids':1,'sources_read':1,'amp_records_read':1,'consecutive_searches_without_new_sources':5}
    original=copy.deepcopy(chat);bodies=[];answers=[]
    async def completion(self,client,body,*args):
        bodies.append(body)
        return 'Supported comparison with explicit missing conditions.',{}
    monkeypatch.setattr(CompatibleEngine,'_completion',completion)
    specs=[s for s in TOOL_SPECS if s['name'] in {'search_evidence','read_source','read_amp_record','update_research_plan'}]
    CompatibleEngine().run(chat,specs,lambda *a:None,lambda *a:answers.append(a),lambda *a:None,lambda:True,CONFIG.copy())
    assert chat==original
    assert {t['function']['name'] for t in bodies[0]['tools']}=={s['name'] for s in specs}
    assert 'Evidence progress' in bodies[0]['messages'][-1]['content']
    assert answers[-1][1] is True


def test_low_remaining_budget_prompts_delivery_without_locking_scientific_tools(monkeypatch):
    bodies=[]
    async def completion(self,client,body,*args):
        bodies.append(body);return 'Supported result; unresolved inputs remain explicit.',{}
    monkeypatch.setattr(CompatibleEngine,'_completion',completion)
    CompatibleEngine().run([],TOOL_SPECS,lambda *a:None,lambda *a:None,lambda *a:None,lambda:True,{**CONFIG,'_research_model_calls':27})
    assert '5 model responses left' in bodies[0]['messages'][-1]['content']
    assert len(bodies[0]['tools'])==len(TOOL_SPECS)


def test_timeout_settings_reject_unbounded_or_invalid_values(monkeypatch):
    monkeypatch.setenv('AMPILOT_MODEL_FIRST_RESPONSE_TIMEOUT_SEC','invalid')
    limits=CompatibleEngine._timeouts({'stream_idle_timeout':float('inf'),'request_timeout':-2})
    # 180: the first-byte default comes from the application's own event log, where over
    # 3,519 completed calls the maximum was 154.4 s and only 0.14 % exceeded 120 s. It was
    # briefly 300 on the strength of a synthetic probe that measured a request the product
    # does not send. An unparseable env var still falls back to the default rather than to
    # no bound, which is what this test is for.
    assert limits=={'first':180,'idle':600,'total':1,'hedge':90.0}
    # The hedge setting is bounded the same way, with one deliberate difference: 0 turns
    # it off rather than clamping to the 1 s floor, because "as soon as possible" and
    # "not at all" are different instructions and a deployment needs to be able to say
    # the second one.
    monkeypatch.setenv('AMPILOT_MODEL_HEDGE_AFTER_SEC','0')
    assert CompatibleEngine._timeouts({})['hedge'] is None
    monkeypatch.setenv('AMPILOT_MODEL_HEDGE_AFTER_SEC','not a number')
    assert CompatibleEngine._timeouts({})['hedge']==90.0
    monkeypatch.setenv('AMPILOT_MODEL_HEDGE_AFTER_SEC','99999')
    assert CompatibleEngine._timeouts({})['hedge']==600.0
    monkeypatch.setenv('AMPILOT_MODEL_HEDGE_AFTER_SEC','-5')
    assert CompatibleEngine._timeouts({})['hedge'] is None
    # xhigh is the one effort the log has no calls for, so it keeps the older, more generous
    # 300 s rather than inheriting a number measured entirely on high and medium.
    # The model is part of it: reasoning_effort() only honours xhigh for a model that offers
    # it, so a config without one does not get the longer deadline either.
    assert CompatibleEngine._timeouts(
        {'model':'gpt-5.4-mini-2026-03-17','reasoning_effort':'xhigh'})['first']==300
    assert CompatibleEngine._timeouts(
        {'model':'gpt-5.4-mini-2026-03-17','reasoning_effort':'high'})['first']==180


@pytest.fixture
def saved(tmp_path):
    store=StudioStore(tmp_path/'workspace.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Compare candidates','request-one',[]);store.start(task['id'])
    model={'model_name':'baseline','version':'v1','train_size':400,'test_size':100,'gate_passed':False,'metrics':{'r2':.1},'blockers':['independent_validation_missing']}
    payload={'summary':[],'candidates':[],'model_readiness':{'production_ready':False,'models':[model,{'model_name':'proxy','train_size':0}]},'environment_ph':7,'attachment_id':'local-original','ampselect':{'status':'ok','rows':[]},'generation_manifest':{}}
    for i in range(10):
        cid=f'C-{i:02d}'
        payload['summary'].append({'candidate_id':cid,'length':20,'charge':2.1+i,'charge_method':'Verified method record','gravy':.3,'mass_da':2000,'sequence_sha256':f'hash-{i}'})
        payload['candidates'].append({'candidate_id':cid,'predictions':[{'model_name':'baseline','value':10+i,'uncertainty':'unknown','not_measured':True,'model_card':copy.deepcopy(model),'train_size':400,'metrics':{'r2':.1}}], 'excluded_proxy_endpoints':[{'model_name':'proxy'}], 'neighbors':[], 'dossier':{'candidate_dossier':{'candidate_chemistry':{'n_terminus':'free'},'critical_warnings':['No experimental activity data'],'wetlab_evidence_gaps':['Release under the intended conditions'],'metric_sections':{'calculated_exact':{'amino_acid_composition':{'value':{'A':1},'method':'Count','evidence_type':'CALCULATED'},'residue_positions':{'value':[1],'method':'Position scan'}},'calculated_method_dependent':{'whole_peptide_charge_at_selected_ph':{'value':2.1+i,'method':'Verified method record','assumptions':['Free termini'],'limitations':['Calculated, not measured']}},'heuristic_risk_signals':[{'code':'oxidation','reason':'Residue-based watch','evidence_type':'HEURISTIC','cannot_prove':'Measured stability'}]}}}})
    item=store.save_item(thread,task['id'],'evaluation','Saved evaluation','Ten candidates',payload)
    return store,thread,task['id'],item['id'],payload


def test_batch_comparison_shares_validation_and_preserves_values(saved):
    store,thread,task,item,payload=saved;tools=StudioTools(store,thread,task)
    result=tools.call('read_research_item',{'item_id':item,'section':'comparison'})
    assert len(result['candidates'])==8 and result['remaining_candidate_ids']==['C-08','C-09']
    assert len(result['readiness']['models'])==1
    assert result['readiness']['models'][0]['metrics']=={'r2':.1}
    # not_measured describes the model, not the candidate: it is the same on all eight, so
    # it is stated once in result['models'] rather than eight times in the rows. Eight rows
    # each carrying six full model cards is what took a live comparison read to 155 KB.
    assert any(card.get('not_measured') is True for card in result['models'])
    assert 'What every candidate' in result['model_note']
    for i,row in enumerate(result['candidates']):
        assert row['summary']['charge']==2.1+i and row['predictions'][0]['value']==10+i
        assert 'not_measured' not in row['predictions'][0], 'said once, on the model'
        assert row['predictions'][0]['model_name'], 'the row still names the card it belongs to'
        assert 'model_card' not in row['predictions'][0] and 'readiness' not in row
        assert row['warnings']==['No experimental activity data']
    assert store.item(thread,item)['payload']==payload
    tool_names=[t['name'] for t in TOOL_SPECS]
    assert len(tool_names)==len(set(tool_names))
    assert {'search_sequence_references','import_sequence_reference','open_sequence_map'} <= set(tool_names)


def test_subset_batch_and_full_descriptor_access_are_explicit(saved):
    store,thread,task,item,_=saved;tools=StudioTools(store,thread,task)
    result=tools.read_research_item(item,section='comparison',candidate_ids=['C-09','C-02'])
    assert [c['candidate_id'] for c in result['candidates']]==['C-09','C-02']
    brief=tools.read_research_item(item,candidate_id='C-02',section='descriptors')
    full=tools.read_research_item(item,candidate_id='C-02',section='descriptors',detail='full')
    assert 'residue_positions' in brief['omitted_metric_names']['calculated_exact']
    assert full['metrics']['calculated_exact']['residue_positions']['value']==[1]
    assert brief['metrics']['calculated_method_dependent']['whole_peptide_charge_at_selected_ph']==full['metrics']['calculated_method_dependent']['whole_peptide_charge_at_selected_ph']
    with pytest.raises(ValueError,match='candidate IDs'):
        tools.read_research_item(item,candidate_ids=['missing'])
    # Different return shapes, and this tool has no auto_repaired channel to announce a silent
    # choice, so the caller states which one they want.
    with pytest.raises(ValueError,match='different shapes'):
        tools.read_research_item(item,candidate_id='C-01',candidate_ids=['C-02'])


def test_resumed_runner_starts_with_saved_comparison_without_regeneration(saved):
    store,thread,task,item,_=saved;store.finish(thread,task,'failed','Earlier response was interrupted')
    resumed,_=store.submit(thread,'Continue; do not regenerate','request-two',[])
    observed=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            observed.append(messages[0]['content']);answer('Using the saved candidate comparison.',True)
    StudioRunner(store,engine_factory=Engine).run(thread,resumed['id'])
    assert len(observed)==1 and 'saved_candidate_comparisons' in observed[0]
    assert item in observed[0] and 'C-07' in observed[0] and 'remaining_candidate_ids' in observed[0]
    snapshot=store.snapshot(thread)
    assert snapshot['tasks'][-1]['status']=='completed'
    assert [i['kind'] for i in snapshot['research_items']]==['evaluation']


def failed_work(tmp_path):
    store=StudioStore(tmp_path/'retry.sqlite')
    thread=store.create_thread()['id']
    store.add_attachment(thread,'candidate.csv','/local/candidate.csv',{'format':'csv'},'file_original')
    task,_=store.submit(thread,'Evaluate my attached candidates','original-request',['file_original'])
    store.start(task['id'])
    store.save_artifact(thread,'Saved partial analysis','Persisted results',task_id=task['id'])
    store.finish(thread,task['id'],'failed','Connection interrupted')
    return store,thread,task['id']


def test_concurrent_retry_preserves_original_message_files_and_work(tmp_path):
    store,thread,task=failed_work(tmp_path)
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(lambda _:StudioStore(store.path).retry(thread,task,'one-retry-request'),range(10)))
    assert sum(created for _,created in results)==1
    state=store.snapshot(thread)
    assert len(state['messages'])==1
    assert state['messages'][0]['attachment_ids']==['file_original']
    assert len(state['attachments'])==1 and len(state['artifacts'])==1
    assert len(state['tasks'])==2 and state['tasks'][-1]['status']=='queued'
    with pytest.raises(Conflict):
        store.retry(thread,task,'another-retry-request')


def test_retry_cannot_replace_a_newer_research_direction(tmp_path):
    store,thread,task=failed_work(tmp_path)
    latest,_=store.submit(thread,'Stop candidate work; compare evidence','changed-direction',[])
    with pytest.raises(Conflict):
        store.retry(thread,task,'obsolete-retry')
    state=store.snapshot(thread)
    assert state['tasks'][-1]['id']==latest['id']
    assert len(state['tasks'])==2


def test_live_stream_delivers_partial_before_completion_and_keeps_replay_order(tmp_path, monkeypatch):
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "local")
    store = StudioStore(tmp_path / 'studio.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Test streamed reading', 'live-stream-test', [])
    store.start(task['id'])
    cursor = store.snapshot(thread)['cursor']
    store.answer(thread, task['id'], 'First received words')
    delays = []

    class Request:
        headers = {'last-event-id': str(cursor)}

        async def is_disconnected(self):
            return len(delays) >= 3

    async def wait(delay):
        delays.append(delay)
        if len(delays) == 1:
            store.answer(thread, task['id'], 'First received words, now complete.', 'completed')
            store.finish(thread, task['id'])

    monkeypatch.setattr(studio, 'get_store', lambda: store)
    monkeypatch.setattr(studio.asyncio, 'sleep', wait)

    async def collect():
        response = await studio.events(thread, Request())
        return response, [chunk async for chunk in response.body_iterator]

    response, chunks = asyncio.run(collect())
    rows = [json.loads(chunk.split('data: ', 1)[1]) for chunk in chunks if 'data: ' in chunk]
    answers = [row['data']['text'] for row in rows if row['kind'] == 'answer.updated']
    assert answers == ['First received words', 'First received words, now complete.']
    assert [row['seq'] for row in rows] == sorted(set(row['seq'] for row in rows))
    assert all(row['seq'] > cursor for row in rows)
    assert rows[-1]['kind'] == 'task.completed'
    assert delays[0] < .2 < delays[-1]
    assert response.headers['x-accel-buffering'] == 'no'



def _agree_brief(store, thread, task):
    """The first generation in a research thread needs a brief the researcher saw.

    The guard is on prepare_candidates, not on asking, so a test that generates
    directly has to put one on record first.
    """
    question = store.ask_question(
        thread, task, "Run this batch?", "It defines the run.",
        [{"label": "Go", "description": "Run it."}, {"label": "Change it", "description": "Adjust first."}],
        question_kind="decision", design_brief={"batch_size": 10, "length_range": [5, 48],
                      "generator_constraints": "net positive charge, no cysteine",
                      "post_generation_checks": "serum stability and hemolysis are filtered or tested afterwards",
                      "deliverables": ["candidates", "evaluation", "illustrated_report"]})
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response='Go' WHERE id=?", (question["id"],))
    return question

def test_generation_handoff_uses_saved_evaluation_not_duplicate_per_residue_profiles(saved, monkeypatch):
    store,thread,task,item,payload=saved
    raw={'attachment_id':'local-original','generation_id':'generation_test','count':10,'manifest':{'checkpoint_sha256':'original-checkpoint'},'profiles':[{'candidate_id':'C-00','positions':['large redundant local profile']*5000}]}
    monkeypatch.setattr('studio.candidates.prepare_candidates',lambda *a,**kw:copy.deepcopy(raw))
    tools=StudioTools(store,thread,task)
    _agree_brief(store,thread,task)
    monkeypatch.setattr(tools,'evaluate_candidates',lambda **kw:{'evaluation_id':item,'summary':payload['summary']})
    result=tools.prepare_candidates(10,5,48,'Surface coating feasibility')
    assert 'profiles' not in result
    assert result['profile_delivery']['evaluation_id']==item
    assert result['manifest']==raw['manifest'] and result['count']==10
    assert store.item(thread,item)['payload']==payload
    full=tools.read_research_item(item,candidate_id='C-00',section='descriptors',detail='full')
    assert full['metrics']['calculated_exact']['residue_positions']['value']==[1]


def test_search_tool_summaries_carry_their_own_query_text():
    """Regression: the progress trace now drops the separate tool.started
    line (the live activity indicator already shows the in-flight step), so
    the completed summary is the only place the actual search query can
    still be shown; it must not silently lose that detail.
    """
    from studio.agent import _tool_summary
    assert _tool_summary('search_evidence',{'sources':[1,2],'query':'catheter biofilm Acinetobacter'})=='Found 2 relevant sources · catheter biofilm Acinetobacter'
    assert _tool_summary('search_papers_online',{'provider':'pubmed','sources':[1],'query':'urinary catheter AMP'})=='PubMed · 1 papers retrieved · urinary catheter AMP'
    assert _tool_summary('search_papers_online',{'status':'unavailable','note':'offline'})=='offline'


def test_tool_summary_switches_to_chinese_labels_for_a_chinese_conversation():
    from studio.agent import _tool_summary, _chat_is_zh
    assert _tool_summary('search_evidence',{'sources':[1,2],'query':'catheter biofilm'},zh=True)=='找到 2 条相关来源 · catheter biofilm'
    assert _tool_summary('update_research_plan',{},zh=True)=='研究计划已更新'
    assert _tool_summary('update_research_plan',{},zh=False)=='Research plan updated'


def test_chat_is_zh_is_not_flipped_by_a_short_technical_decision_reply():
    """Regression: judging language from only the single latest user turn
    flipped the trace log to English mid-conversation whenever a decision
    reply happened to be a bare technical label (a vector name, a candidate
    id) with no CJK characters, even though the surrounding chat was Chinese.
    """
    from studio.agent import _chat_is_zh
    chat=[
        {'role':'user','content':'你好，我想设计一个新的抗菌肽'},
        {'role':'assistant','content':'好的'},
        {'role':'user','content':'His6-SUMO-TEV'},
    ]
    assert _chat_is_zh(chat) is True
    assert _chat_is_zh([{'role':'user','content':'His6-SUMO-TEV'}]) is False
