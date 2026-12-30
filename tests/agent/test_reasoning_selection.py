import sqlite3
import pytest
from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.reasoning import selected_effort, request_parameters


def test_high_default_and_model_scoped_validation():
    config={'model':'gpt-5.4-mini','base_url':'https://provider.invalid'}
    assert selected_effort(None,config)=='high'
    assert request_parameters(config)['reasoning_effort']=='high'
    assert selected_effort('xhigh',config)=='xhigh'
    with pytest.raises(ValueError):selected_effort('ultra',config)
    with pytest.raises(ValueError):selected_effort('high',{**config,'model':'test-model'})
    assert selected_effort(None,{**config,'model':'test-model'})=='default'


def test_legacy_migration_preserves_history_and_retry_setting(tmp_path):
    p=tmp_path/'store.sqlite';store=StudioStore(p);tid=store.create_thread()['id']
    old,_=store.submit(tid,'Old question','old-question',[])
    store.start(old['id']);store.finish(tid,old['id'],'failed','Original error')
    # A database from before that column existed. Since the schema became versioned, that
    # is both facts together: the column gone AND a user_version from before the migration
    # that adds it. Dropping the column alone leaves a state that cannot arise -- a
    # database stamped as having a migration it does not have -- and the migration is
    # rightly skipped for it.
    with sqlite3.connect(p) as db:
        db.execute('ALTER TABLE tasks DROP COLUMN reasoning_effort')
        db.execute('PRAGMA user_version = 3')
    store=StudioStore(p);snap=store.snapshot(tid)
    assert snap['tasks'][0]['reasoning_effort'] is None
    assert snap['tasks'][0]['error']=='Original error' and snap['messages'][0]['text']=='Old question'
    task,_=store.retry(tid,old['id'],'new-retry',reasoning_effort='high')
    store.start(task['id']);store.finish(tid,task['id'],'failed','Temporary')
    retry,_=store.retry(tid,task['id'],'keep-retry')
    assert retry['reasoning_effort']=='high'
    duplicate,created=store.retry(tid,task['id'],'keep-retry',reasoning_effort='xhigh')
    assert not created and duplicate['reasoning_effort']=='high'


def test_runner_keeps_submitted_setting_when_server_default_changes(tmp_path,monkeypatch):
    import studio.agent as agent
    monkeypatch.setattr(agent,'model_config',lambda:{'model':'gpt-5.4-mini','allowed_models':['gpt-5.4-mini'],'engine':'compatible','reasoning_effort':'low','api_key':'fixture','base_url':'https://provider.invalid'})
    store=StudioStore(tmp_path/'store.sqlite');tid=store.create_thread()['id']
    task,_=store.submit(tid,'Explain status','immutable',[],model='gpt-5.4-mini',reasoning_effort='xhigh')
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            assert config['reasoning_effort']=='xhigh';answer('This is a research draft.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task['id'])
    assert store.snapshot(tid)['tasks'][-1]['reasoning_effort']=='xhigh'


def test_api_message_question_and_retry_capture_effort(tmp_path,monkeypatch):
    from api import studio
    from unittest.mock import Mock
    from studio.tools import StudioTools
    store=StudioStore(tmp_path/'store.sqlite');tid=store.create_thread()['id'];runner=Mock()
    monkeypatch.setattr(studio,'get_store',lambda:store);monkeypatch.setattr(studio,'get_runner',lambda:runner)
    monkeypatch.setattr(studio,'permitted_engine',lambda *_:None);monkeypatch.setattr(studio,'permitted_model',lambda m:m or 'gpt-5.4-mini')
    monkeypatch.setattr(studio,'model_config',lambda:{'model':'gpt-5.4-mini','reasoning_effort':'high'})
    first=studio.message(tid,studio.MessageInput(text='First request',client_id='first-1234'))['task']
    assert first['reasoning_effort']=='high'
    store.start(first['id']);q=StudioTools(store,tid,first['id']).ask_researcher('Which plastic?','Substrate changes the comparison.',
                                                                       [{'label':'PET','description':'Common packaging film.'},
                                                                        {'label':'Polypropylene','description':'Common device housing.'}],
                                                                       recommendation='Start with polypropylene; it is the harder surface to hold onto.')
    store.finish(tid,first['id'],'waiting')
    answer=studio.message(tid,studio.MessageInput(text='Unknown',question_id=q['id'],client_id='answer-1234',reasoning_effort='xhigh'))['task']
    assert answer['reasoning_effort']=='xhigh'
    store.start(answer['id']);store.finish(tid,answer['id'],'failed','Temporary')
    retry=studio.retry_task(tid,answer['id'],studio.RetryInput(client_id='retry-1234',reasoning_effort='medium'))['task']
    assert retry['reasoning_effort']=='medium'
    with pytest.raises(ValueError):studio.message(tid,studio.MessageInput(text='Bad',client_id='invalid-1234',reasoning_effort='ultra'))
