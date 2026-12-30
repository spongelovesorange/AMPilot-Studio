import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.agent import report_delivery_reply


# next_label was 下一步，请告诉我 / Next, please tell me until 2026-09-29. The receipt asked,
# and offered 暂不清楚也可以直接说“不确定” -- a defer that only the question card implements.
# It states the open item now; what this test is about, that the first researcher-owned
# item reaches the researcher and nothing else does, is unchanged.
@pytest.mark.parametrize('prompt,item,next_label',[('保存初稿','塑料基材（不确定可保留待定）','还有一项没定'),('Save the draft','The intended plastic substrate','One item in this draft is still open')])
def test_saved_handoff_carries_first_researcher_input_into_delivery(tmp_path,prompt,item,next_label):
    s=StudioStore(tmp_path/'qa.sqlite');tid=s.create_thread()['id'];task,_=s.submit(tid,prompt,'qa-request',[]);s.start(task['id'])
    doc=s.save_artifact(tid,'Draft','A bounded draft.',task_id=task['id'])
    review={'status':'review_packet','candidate_ids':[],'checks':[{'status':'open','owner':'software','finding':'Model unvalidated'}],
            'proposal':{'experiments':[],'open_items':[{'owner':'software','item':'Unknown model metric','next_action':'Audit'},
             {'owner':'researcher','item':item,'next_action':'Compare compatible options'},
             {'owner':'researcher','item':'A later choice','next_action':'Discuss later'}]}}
    StudioTools(s,tid,task['id'])._deliver_document('Draft',None,lambda:{'id':doc['id'],'handoff_review':review},delivery_kind='illustrated_report')
    snap=s.snapshot(tid);receipt=snap['deliveries'][-1]
    assert len(receipt['handoff_summary']['researcher_inputs'])==2
    reply=report_delivery_reply(snap,task['id'])
    assert item in reply and next_label in reply and 'A later choice' not in reply and 'Unknown model metric' not in reply
    assert 'document:'+doc['id'] in reply and s.snapshot(tid)['questions']==[] # No invented user choice or question record.
    # Stating it, not asking for it: see tests/agent/test_the_receipt_must_not_ask.py.
    assert '请告诉我' not in reply and 'please tell me' not in reply


def test_report_without_researcher_inputs_does_not_invent_a_question():
    snapshot={'messages':[{'role':'user','text':'Save.'}],'deliveries':[{'task_id':'t','delivery_kind':'illustrated_report','status':'saved','artifact_id':'a','handoff_summary':{}}], 'artifacts':[{'id':'a','title':'Draft'}]}
    assert 'One item in this draft is still open' not in report_delivery_reply(snapshot,'t')
