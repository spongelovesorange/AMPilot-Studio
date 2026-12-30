import pytest
from runtime.studio_store import StudioStore, Conflict
from studio.agent import StudioRunner
from studio.report_recovery import report_recovery, protected_recovery_tools


def fixture(tmp_path):
    s=StudioStore(tmp_path/'qa.sqlite');tid=s.create_thread()['id'];task,_=s.submit(tid,'Make a proposal','original',[]);s.start(task['id'])
    g=s.save_item(tid,task['id'],'generation','Original batch','Saved',{'generation':{'returned_count':15}})
    e=s.save_item(tid,task['id'],'evaluation','Original evaluation','Saved',{'summary':[],'candidates':[]})
    args={'title':'Original draft','sections':[{'heading':'Scope','content':'This remains a proposal.'}],'evaluation_id':e['id']}
    s.emit(tid,task['id'],'report.draft',{'name':'assemble_research_report','arguments':args})
    s.finish(tid,task['id'],'failed','Review failed')
    return s,tid,task,g,e


def test_cancelled_retry_follows_durable_chain_to_actual_draft(tmp_path):
    s,tid,old,g,e=fixture(tmp_path)
    retry,_=s.retry(tid,old['id'],'retry-one');s.start(retry['id']);s.finish(tid,retry['id'],'cancelled','Stopped during QA')
    resumed,_=s.retry(tid,retry['id'],'resume-two')
    recovery=report_recovery(s,tid,resumed['id'],s.snapshot(tid))
    assert recovery['task_id']==old['id'] and recovery['explicit_retry']
    assert recovery['arguments']['evaluation_id']==e['id']
    assert protected_recovery_tools(recovery)=={'prepare_candidates','evaluate_candidates'}
    with pytest.raises(Conflict):s.retry(tid,old['id'],'stale-retry')


def test_guard_blocks_duplicate_science_even_if_provider_ignores_tool_list(tmp_path):
    s,tid,old,g,e=fixture(tmp_path);retry,_=s.retry(tid,old['id'],'retry')
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            names={x['name'] for x in specs};assert 'prepare_candidates' not in names and 'evaluate_candidates' not in names
            assert 'read_research_item' in names and 'search_evidence' in names
            result=invoke('prepare_candidates',{'count':16,'min_length':5,'max_length':48,'research_context':'Repeat'})
            assert 'retry of an unfinished report' in result['error']
            assert result['draft_to_reuse']['evaluation_id']==e['id']
            answer('The existing report can be recovered without new generation.',True)
    StudioRunner(s,engine_factory=Engine).run(tid,retry['id'])
    items=s.snapshot(tid)['research_items'];assert {i['id'] for i in items}=={g['id'],e['id']}
    assert all(i['version']==1 for i in items)


def test_new_user_direction_retains_generation_freedom(tmp_path):
    s,tid,old,g,e=fixture(tmp_path)
    fresh,_=s.submit(tid,'Change the constraints and generate another batch.','new-direction',[])
    recovery=report_recovery(s,tid,fresh['id'],s.snapshot(tid))
    assert recovery and not recovery['explicit_retry'] and protected_recovery_tools(recovery)==set()
    # A saved or completed response ends the recovery chain.
    s.start(fresh['id']);s.finish(tid,fresh['id'],'completed')
    next_task,_=s.submit(tid,'A narrow question.','next',[])
    assert report_recovery(s,tid,next_task['id'],s.snapshot(tid)) is None


def test_recovery_cannot_follow_foreign_task(tmp_path):
    s,tid,old,g,e=fixture(tmp_path);other=s.create_thread()['id'];task,_=s.submit(other,'Unrelated','other',[])
    s.emit(other,task['id'],'task.queued',{'resumes_task_id':old['id']})
    assert report_recovery(s,other,task['id'],s.snapshot(other)) is None
