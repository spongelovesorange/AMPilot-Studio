import asyncio
import json
import pytest
from runtime.studio_store import StudioStore, Conflict
from studio.tools import StudioTools, TOOL_SPECS
from studio.agent import CompatibleEngine, StudioRunner, context_messages, missing_declared_outputs


def workspace(tmp_path):
    store=StudioStore(tmp_path/'isolated.sqlite')
    tid=store.create_thread()['id'];task,_=store.submit(tid,'Compare existing work; no generation.','request',[]);store.start(task['id'])
    return store,tid,task['id'],StudioTools(store,tid,task['id'])


def test_reopen_reorder_and_branch_preserve_results_and_versions(tmp_path):
    store,tid,task,tools=workspace(tmp_path)
    doc=tools.create_document('Existing comparison','Saved evidence; not experimental validation.')
    args={'objective':'Compare existing candidates','work_items':[
        {'id':'compare','title':'Compare candidates','status':'completed','done_when':'Comparison saved','result_ids':[doc['id']]},
        {'id':'vector','title':'Expression route','status':'planned'},
        {'id':'form','title':'Compare formulations','status':'in_progress'}], 'required_outputs':[]}
    first=tools.call('update_research_plan',args)
    second=tools.call('update_research_plan',{'objective':'Compare existing candidates','item_id':first['id'],'version':first['version'],
        'focus':'Recheck the comparison after a new lab observation','change_reason':'Researcher changed the material context',
        'assumptions':['Carrier remains undecided'], 'work_items':[
            {'id':'form','title':'Compare formulations','status':'in_progress'},
            {'id':'compare','title':'Revisit candidates','status':'in_progress','note':'New observation; retain earlier comparison'},
            {'id':'vector','title':'Expression route','status':'deferred','note':'Chemical synthesis comparison does not need a plasmid'}]})
    assert [w['id'] for w in second['work_items']]==['form','compare','vector']
    assert second['work_items'][1]['result_ids']==[doc['id']]
    assert second['work_items'][1]['done_when']=='Comparison saved'
    assert len([w for w in second['work_items'] if w['status']=='in_progress'])==2
    assert store.item(tid,first['id'],first['version'])['payload']['work_items'][0]['status']=='completed'
    assert second['recent_changes'][0]['from']=='completed' and second['recent_changes'][0]['to']=='in_progress'
    assert not store.snapshot(tid)['decisions']


def test_noop_plan_does_not_create_versions_and_conflicts_still_fail(tmp_path):
    store,tid,task,tools=workspace(tmp_path)
    args={'objective':'Review','work_items':[{'title':'Read saved material','status':'planned'}]}
    first=tools.call('update_research_plan',args)
    second=tools.call('update_research_plan',args)
    assert second['unchanged'] and second['version']==first['version']
    tools.call('update_research_plan',{**args,'focus':'New focus'})
    with pytest.raises(Conflict):
        tools.call('update_research_plan',{**args,'focus':'New focus','item_id':first['id'],'version':first['version']})


def test_cross_research_and_duplicate_work_ids_rejected(tmp_path):
    store,tid,task,tools=workspace(tmp_path)
    with pytest.raises(ValueError,match='existing saved'):
        tools.call('update_research_plan',{'objective':'Review','work_items':[{'title':'Read','status':'completed','result_ids':['other-thread-doc']}]})
    with pytest.raises(ValueError,match='unique'):
        tools.call('update_research_plan',{'objective':'Review','work_items':[{'id':'x','title':'A','status':'planned'},{'id':'x','title':'B','status':'deferred'}]})


def test_narrow_question_does_not_inherit_old_delivery_obligations(tmp_path):
    store,tid,task,tools=workspace(tmp_path)
    tools.update_research_plan('Complete design',work_items=[],required_outputs=['generation','illustrated_report'])
    promised = store.snapshot(tid)['plan']['required_outputs']
    assert promised == ['illustrated_report']  # The opening explicitly excludes generation.
    store.finish(tid,task)
    follow,_=store.submit(tid,'What does synthesis mean? Do not generate.','narrow',[]);store.start(follow['id'])
    context=context_messages(store.snapshot(tid))[0]['content']
    assert '"missing_declared_outputs": []' in context
    assert store.snapshot(tid)['plan']['required_outputs'] == promised


def test_plan_can_be_revised_after_reading_evidence_without_a_mutation(monkeypatch):
    script=[('update_research_plan',{'objective':'Compare','work_items':[]}),('read_source',{'source_id':'s_fixture'}),
        ('update_research_plan',{'objective':'Reconsider after evidence','work_items':[]}), (None,{})]
    calls=[]
    async def complete(self,client,body,answer,progress,active,config):
        name,args=script[len(calls)];calls.append(name)
        assert 'update_research_plan' in {t['function']['name'] for t in body['tools']}
        if name is None:return 'Comparison complete',{}
        return '',{0:{'id':str(len(calls)),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}}
    monkeypatch.setattr(CompatibleEngine,'_completion',complete)
    asyncio.run(CompatibleEngine()._run([],TOOL_SPECS,lambda *a:{'saved':True},lambda *a:None,lambda *a:None,lambda:True,{'model':'fixture'}))
    assert calls==['update_research_plan','read_source','update_research_plan',None]


def test_repeated_unchanged_plan_stops_without_losing_saved_work(tmp_path):
    store,tid,task,tools=workspace(tmp_path);store.finish(tid,task)
    task,_=store.submit(tid,'Continue comparison','loop',[])
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            for _ in range(8):invoke('update_research_plan',{'objective':'Comparison','work_items':[]})
    StudioRunner(store,engine_factory=Engine).run(tid,task['id'])
    snap=store.snapshot(tid)
    assert snap['tasks'][-1]['status']=='failed'
    assert 'unchanged plan three times' in snap['tasks'][-1]['error']
    assert snap['plan']['objective']=='Comparison'
    assert next(i for i in snap['research_items'] if i['kind']=='plan')['version']==1


def test_standalone_map_can_complete_without_creating_report_or_selecting_route():
    snap={'plan':{'delivery_task_id':'t','required_outputs':['interactive_map']},'attachments':[{'id':'f'}],
        'map_views':[{'task_id':'t','attachment_id':'f'}]}
    assert missing_declared_outputs(snap)==[]
    snap['map_views'][0]['task_id']='older'
    assert missing_declared_outputs(snap)==['interactive_map']
    snap['map_views'][0]['task_id']='t';snap['attachments']=[]
    assert missing_declared_outputs(snap)==['interactive_map']


def test_ongoing_reopened_work_does_not_hold_narrow_answer_open(tmp_path):
    store,tid,task,tools=workspace(tmp_path);store.finish(tid,task)
    task,_=store.submit(tid,'Explain the change while leaving research open','scope',[])
    calls=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            calls.append(1)
            invoke('update_research_plan',{'objective':'Research continues','work_items':[
                {'title':'Revisit hypothesis','status':'in_progress','scope':'ongoing','done_when':'Later evidence resolves the hypothesis'},
                {'title':'Explain impact now','status':'completed','scope':'current_request','done_when':'Explain affected assumptions'}], 'required_outputs':[]})
            answer('The affected assumption is reopened; the earlier record remains.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task['id'])
    assert len(calls)==1
    snap=store.snapshot(tid)
    assert snap['tasks'][-1]['status']=='completed'
    assert snap['plan']['work_items'][0]['status']=='in_progress'
