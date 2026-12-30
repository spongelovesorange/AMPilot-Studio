"""Regression trajectories from the live flow audit; no production data or model calls."""
import json
import pytest
from runtime.studio_store import StudioStore
from studio.agent import StudioRunner, context_messages
from studio.tools import StudioTools


def setup(tmp_path):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, 'Save the evidence comparison; keep the carrier undecided.', 'request', [])
    return store, thread, task['id']


def test_wrong_plan_id_recovers_new_document_without_reconfirming(tmp_path):
    store, thread, task = setup(tmp_path)
    runs = []
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(messages)
            if len(runs) == 1:
                plan = invoke('update_research_plan', {'objective':'Compare evidence', 'constraints':['Do not choose a carrier'], 'open_questions':[], 'work_items':[{'title':'Save draft','status':'completed'}]})
                result = invoke('save_document', {'title':'Evidence draft', 'content':'Limits remain open.', 'artifact_id':plan['id'], 'version':1})
                assert 'error' in result and 'create_document' in result['next_action']
                answer('The plan is complete, but the document is missing.', True)
            else:
                assert 'document_delivery_receipts' in messages[0]['content']
                result = invoke('create_document', {'title':'Evidence draft', 'content':'Carrier undecided; evidence comparison completed.'})
                answer(result['document_link'], True)
                invoke('update_research_plan', {'objective':'Compare evidence','work_items':[{'title':'Save draft','status':'completed','result_ids':[result['id']]}]})
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    state = store.snapshot(thread)
    assert len(runs) == 2 and len(state['artifacts']) == 1
    assert state['tasks'][0]['status'] == 'completed'
    assert state['deliveries'][0]['status'] == 'saved'
    assert not state['decisions'] and not state['questions']


def test_unrecovered_delivery_cannot_finish_by_marking_plan_complete(tmp_path):
    store, thread, task = setup(tmp_path)
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('save_document', {'title':'Missing draft','content':'Draft','artifact_id':'research_wrong'})
            invoke('update_research_plan', {'objective':'Compare','constraints':[], 'open_questions':[], 'work_items':[{'title':'Save document','status':'completed'}]})
            answer('Done with analysis.', True)
    StudioRunner(store, engine_factory=Engine).run(thread, task)
    state = store.snapshot(thread)
    assert state['tasks'][0]['status'] == 'failed'
    assert state['deliveries'][0]['status'] == 'failed'
    assert not state['artifacts']


def test_success_on_one_document_does_not_hide_other_failed_delivery(tmp_path):
    store, thread, task = setup(tmp_path); store.start(task)
    tools = StudioTools(store, thread, task)
    with pytest.raises(ValueError, match='Invalid document ID'):
        tools.save_document('Second requested document', 'Text', artifact_id='research_wrong')
    tools.create_document('First requested document', 'Saved')
    assert sorted(d['status'] for d in store.snapshot(thread)['deliveries']) == ['failed','saved']


def test_update_preserves_read_requirement_and_scoped_ids(tmp_path):
    store, thread, task = setup(tmp_path); store.start(task)
    tools = StudioTools(store, thread, task)
    doc = tools.create_document('Existing', 'Original')
    fresh = StudioTools(store, thread)  # No receipt from a different caller.
    with pytest.raises(ValueError, match='Read document'):
        fresh.update_document(doc['id'], 'Existing', 'Must not silently overwrite')
    tools.read_document(doc['id'])
    updated = tools.update_document(doc['id'], 'Existing', 'Updated after read')
    assert updated['id'] == doc['id'] and updated['version'] == 2
    other = store.create_thread()['id']
    with pytest.raises(ValueError, match='Invalid document ID'):
        StudioTools(store, other).update_document(doc['id'], 'Existing', 'Cross-account/thread attempt')


@pytest.mark.parametrize('kind,answer,expected', [('clarification','Low budget',False), ('execution','Continue',False), ('decision','Route A',True), ('decision','Do not choose Route A yet',False), ('decision','Route A\nBut first compare alternatives',False)])
def test_question_answers_are_not_all_scientific_decisions(tmp_path, kind, answer, expected):
    store, thread, task = setup(tmp_path); store.start(task)
    q = store.ask_question(thread,task,'Which direction?','Tradeoff',[{'label':answer if kind!='decision' else 'Route A','description':'Choice'}],question_kind=kind)
    store.submit(thread,answer,'reply',[],q['id'])
    state=store.snapshot(thread)
    assert bool(state['decisions']) == expected
    assert state['questions'][0]['payload']['source_message_id'] == state['messages'][-1]['id']
    if expected:
        assert state['decisions'][0]['title'] == answer
    else:
        assert json.dumps(answer, ensure_ascii=False)[1:-1] in context_messages(state)[0]['content']


def test_plan_cannot_reference_an_unsaved_or_foreign_result(tmp_path):
    store,thread,task=setup(tmp_path);store.start(task)
    with pytest.raises(ValueError,match='existing saved'):
        StudioTools(store,thread,task).update_research_plan('Deliver',[],[],[{'title':'Saved','status':'completed','result_ids':['artifact_missing']}])
