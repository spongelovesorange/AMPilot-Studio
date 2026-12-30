import hashlib
import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools


def workspace(tmp_path):
    store=StudioStore(tmp_path/'isolated.sqlite')
    tid=store.create_thread()['id'];task,_=store.submit(tid,'Generate and evaluate 100 local candidates.','request',[]);store.start(task['id'])
    return store,tid,task['id']


def test_intake_stops_repeated_questions_and_third_preference(tmp_path):
    store,tid,task=workspace(tmp_path)
    for n in range(2):
        q=store.ask_question(tid,task,f'Preference {n}?','Why',[{'label':'No preference','description':'Keep open'}],question_kind='clarification')
        t,_=store.submit(tid,'No preference',f'reply-{n}',[],q['id']);task=t['id'];store.start(task)
    tools=StudioTools(store,tid,task)
    with pytest.raises(ValueError,match='already asked'):
        tools.ask_researcher('Preference 0?','Why',[])
    with pytest.raises(ValueError,match='two clarifications'):
        tools.ask_researcher('Another parameter?','Why',[])
    # A real shortlist choice remains possible; intake limits do not choose science for the user.
    q=tools.ask_researcher('Keep one or two evaluated candidates?','Tradeoff',
                           [{'label':'Keep one','description':'Narrow to the strongest.'},
                            {'label':'Keep two','description':'Carry a backup through synthesis.'}],
                           question_kind='decision', recommendation='I would start from the first option and tighten it once results land.')
    assert q['awaiting_user']


@pytest.mark.parametrize('count',[50,100])
def test_large_batch_is_bounded_traceable_and_not_silently_capped(tmp_path,monkeypatch,count):
    from studio import candidates
    from amp.tools import tc_srf_attr_generator
    from amp.generation import generator,sanity
    store,tid,task=workspace(tmp_path)
    checkpoint=tmp_path/'trained.pth';checkpoint.write_bytes(b'TEST WEIGHTS - mock, not a model')
    script=tmp_path/'runner.py';script.write_text('# test fixture')
    monkeypatch.setattr(tc_srf_attr_generator,'tc_srf_configured',lambda:{'enabled':True,'checkpoint':str(checkpoint),'script':str(script)})
    monkeypatch.setattr(candidates,'runtime_root',lambda:tmp_path)
    calls=[]
    def generate(state):
        n=state['design_space']['num_candidates_per_route']['tc_srf_attr_generator'];calls.append(n)
        # Bounded per chunk, so a 100-candidate ask is still traceable work rather
        # than one opaque call. The cap rose from 16 to 64 because measured cost is
        # about 3s per chunk plus 0.6s per sequence: fewer, larger chunks cost less.
        assert n<=64 and state['design_space']['strict_primary_generator'] is True
        start=sum(calls[:-1]);alphabet='ACDEFGHIKLMNPQRSTVWY'
        state['candidate_sequences']=[{'sequence':'AAAAAA'+alphabet[i//20]+alphabet[i%20],'source':'fixture-trained'} for i in range(start,start+n)]
        state['generator_diagnostics']={'tc_srf_attr_generator':{'status':'ok','length_sampling':{'max_len':48,'source':{'sha256':'fixture-fasta'}}}}
    monkeypatch.setattr(generator,'candidate_generator_node',generate)
    monkeypatch.setattr(sanity,'candidate_sanity_filter_node',lambda state:None)
    result=candidates.prepare_candidates(store,tid,task,count=count,min_length=5,max_length=48,research_context='Fixture')
    assert result['count']==count and sum(calls)==count
    manifest=result['manifest'];assert manifest['model_provenance']['checkpoint']['sha256']==hashlib.sha256(checkpoint.read_bytes()).hexdigest()
    assert len(manifest['attempts'])==len(calls)
    assert manifest['generator_run']['length_sampling']['max_len']==48
    assert len(store.attachment(tid,result['attachment_id'])['payload']['rows'])==count


def test_authenticated_entry_accepts_100_without_removing_science_queue(tmp_path,monkeypatch):
    store,tid,task=workspace(tmp_path);store.limited=True
    tools=StudioTools(store,tid,task)
    monkeypatch.setattr(tools,'prepare_candidates',lambda **kw:{'accepted_count':kw['count']})
    result=tools.call('prepare_candidates',{'count':100,'min_length':5,'max_length':48,'research_context':'Fixture'})
    assert result['accepted_count']==100


def test_candidate_choice_requires_reading_current_evaluation(tmp_path,monkeypatch):
    store,tid,task=workspace(tmp_path);tools=StudioTools(store,tid,task)
    item=store.save_item(tid,task,'evaluation','Review','Saved',{'summary':[{'candidate_id':'AMP-test-001'}]})
    options=[{'label':'Keep AMP-test-001','description':'Carry it into synthesis.'},
             {'label':'Drop it','description':'Wait for a stronger batch.'}]
    with pytest.raises(ValueError,match='Before asking for a candidate selection'):
        tools.ask_researcher('Keep AMP-test-001?','Review',options,question_kind='decision', recommendation='I would start from the first option and tighten it once results land.')
    monkeypatch.setattr(tools,'read_research_item',lambda **kw:{'version':item['version'],'candidates':[{'candidate_id':'AMP-test-001'}]})
    tools.call('read_research_item',{'item_id':item['id'],'section':'comparison'})
    # And a card put after work exists owes the line that gets published above it.
    with pytest.raises(ValueError,match='needs decision_context'):
        tools.ask_researcher('Keep AMP-test-001?','Review',options,question_kind='decision', recommendation='I would start from the first option and tighten it once results land.')
    assert tools.ask_researcher('Keep AMP-test-001?','Review',options,question_kind='decision',
        decision_context='Read the saved comparison: one candidate, no measured evidence attached.',
        recommendation='I would start from the first option and tighten it once results land.')['awaiting_user']


def test_declared_report_cannot_be_completed_with_prose_or_plan_checkbox(tmp_path):
    from studio.agent import missing_declared_outputs
    store,tid,task=workspace(tmp_path);tools=StudioTools(store,tid,task)
    tools.update_research_plan('Report',[],[],[{'title':'Report','status':'completed'}],required_outputs=['illustrated_report'])
    assert missing_declared_outputs(store.snapshot(tid))==['illustrated_report']
    with pytest.raises(ValueError,match='assemble_research_report'):
        tools.create_document('Report','Generic prose')
    result=tools.assemble_research_report(title='Report',sections=[{'heading':'Scope','content':'Known facts and unresolved choices.'}])
    assert result['document_link'].startswith('document:')
    assert missing_declared_outputs(store.snapshot(tid))==[]
    # A narrower subsequent request must not inherit the previous delivery contract.
    follow,_=store.submit(tid,'Save a short note','next',[]);store.start(follow['id'])
    other=StudioTools(store,tid,follow['id']);other.update_research_plan('Note',[],[],[])
    assert other.create_document('Note','A narrower current request.')['id']


def test_plan_can_reference_retrieved_sources_without_losing_delivery_contract(tmp_path):
    store,tid,task=workspace(tmp_path);tools=StudioTools(store,tid,task)
    store.save_sources(tid,[{"id":"s_123456789abc","title":"Actual retrieved source","collection":"literature"}],task)
    tools.update_research_plan('Report',[],[],[{'title':'Read evidence','status':'completed','result_ids':['s_123456789abc']}],required_outputs=['formulation','illustrated_report'])
    assert store.snapshot(tid)['plan']['required_outputs']==['formulation','illustrated_report']


def test_resume_refreshes_delivery_contract_and_recovers_without_user_question(tmp_path):
    from studio.agent import StudioRunner
    store,tid,old=workspace(tmp_path)
    store.save_item(tid,old,'plan','Old','Old',{'objective':'Design','work_items':[]})
    store.finish(tid,old)
    task,_=store.submit(tid,'Finish the complete report','finish',[])
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            first=invoke('create_document',{'title':'Report','content':'Prose alone'})
            assert 'Refresh update_research_plan' in first['error']
            invoke('update_research_plan',{'objective':'Report','constraints':[],'open_questions':[], 'work_items':[{'title':'Save complete report','status':'in_progress'}], 'required_outputs':['illustrated_report']})
            second=invoke('create_document',{'title':'Report','content':'Prose alone'})
            assert 'assemble_research_report' in second['error']
            final=invoke('assemble_research_report',{'title':'Report','sections':[{'heading':'Limits','content':'A saved discussion draft.'}]})
            invoke('update_research_plan',{'objective':'Report','work_items':[{'title':'Save complete report','status':'completed','result_ids':[final['artifact_id']]}]})
            answer('Saved '+final['document_link'],True)
    StudioRunner(store,engine_factory=Engine).run(tid,task['id'])
    snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status']=='completed'
    assert not snapshot['questions'] and len(snapshot['artifacts'])==1
