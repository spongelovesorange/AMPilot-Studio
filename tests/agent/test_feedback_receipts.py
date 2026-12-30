"""Feedback is acknowledged only after durable storage, and retries do not duplicate it."""
from concurrent.futures import ThreadPoolExecutor
import json
import sqlite3
import pytest
from fastapi.testclient import TestClient
from backend.server import app
from runtime.access import AccountStore, accounts

@pytest.fixture
def clients(tmp_path, monkeypatch):
    monkeypatch.setenv('AEGIS_RUNTIME_ROOT', str(tmp_path))
    monkeypatch.setenv('AMPILOT_AUTH_MODE', 'guest')
    monkeypatch.delenv('AMPILOT_PUBLIC_ORIGIN', raising=False)
    rows = [TestClient(app, base_url='https://testserver', headers={'X-AMPilot-Client':'studio'}) for _ in range(2)]
    for client in rows:
        assert client.post('/api/auth/guest').status_code == 200
        assert client.post('/api/auth/guest/restore').status_code == 200
    yield rows
    for client in rows: client.close()


def payload(**overrides):
    return {'title':'Export did not start','text':'I clicked export and no file downloaded.',
            'client_id':'feedback-test-request-001', **overrides}


def test_receipt_survives_repeat_and_preserves_optional_details(clients):
    a,_=clients
    body=payload(reply_email='person@example.org', context={'page':'research','model':'example-model','language':'en'})
    first=a.post('/api/studio/feedback',json=body)
    assert first.status_code==200
    receipt=first.json()
    assert receipt['saved'] and receipt['created']>0
    assert a.post('/api/studio/feedback',json=body).json()==receipt
    with accounts().connect() as db:
        assert db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]==1
        row=db.execute('SELECT * FROM feedback_details').fetchone()
        assert row['reply_email']=='person@example.org'
        assert json.loads(row['context'])==body['context']


def test_retry_is_scoped_to_owner_and_changed_payload_is_not_silently_accepted(clients):
    a,b=clients
    first=a.post('/api/studio/feedback',json=payload()).json()
    assert a.post('/api/studio/feedback',json=payload(text='A different problem happened.')).status_code==409
    second=b.post('/api/studio/feedback',json=payload()).json()
    assert first['id']!=second['id']
    assert b.get('/api/studio/feedback').status_code==405


def test_limit_never_claims_unsaved_feedback_was_saved_and_old_receipt_still_works(clients):
    a,_=clients
    first=a.post('/api/studio/feedback',json=payload()).json()
    for n in range(19):
        assert a.post('/api/studio/feedback',json=payload(client_id=f'feedback-test-more-{n:03}')).status_code==200
    limited=a.post('/api/studio/feedback',json=payload(client_id='feedback-test-over-limit'))
    assert limited.status_code==429
    assert 'not saved' in limited.json()['detail']
    assert int(limited.headers['retry-after'])>0
    assert a.post('/api/studio/feedback',json=payload()).json()==first
    with accounts().connect() as db: assert db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]==20


def test_only_allowlisted_context_and_valid_text_are_accepted(clients):
    a,_=clients
    for changes in [dict(text='     '),dict(title='x'*141),dict(reply_email='invalid'),dict(context={'page':'research','cookies':'secret'}),dict(context={'page':'https://private.example'})]:
        assert a.post('/api/studio/feedback',json=payload(**changes)).status_code==422
    saved=a.post('/api/studio/feedback',json=payload()).json()
    with accounts().connect() as db:
        row=db.execute('SELECT * FROM feedback_details WHERE feedback_id=?',(saved['id'],)).fetchone()
        assert row['reply_email']=='' and json.loads(row['context'])=={}


def test_foreign_thread_reference_is_rejected_but_saved_retry_needs_no_longer_existing_thread(clients):
    a,b=clients
    thread=a.post('/api/studio/threads',json={}).json()['id']
    body=payload(thread_id=thread)
    assert b.post('/api/studio/feedback',json=body).status_code==404
    first=a.post('/api/studio/feedback',json=body).json()
    # The receipt belongs to the account, independent of a later workspace removal.
    store=accounts()
    got=store.feedback(a.get('/api/auth/session').json()['user']['id'],'problem',body['text'],thread,
                       client_id=body['client_id'],title=body['title'],
                       validate_thread=lambda: (_ for _ in ()).throw(KeyError('removed')))
    assert got==first


def test_concurrent_retries_commit_once(tmp_path):
    store=AccountStore(tmp_path)
    def submit(_): return store.feedback('guest','idea','Make exports clearer.',None,client_id='concurrent-feedback-001')
    with ThreadPoolExecutor(max_workers=5) as pool: receipts=list(pool.map(submit,range(10)))
    assert all(row==receipts[0] for row in receipts)
    with store.connect() as db: assert db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]==1


def test_old_feedback_is_preserved_when_new_tables_are_created(tmp_path):
    db=sqlite3.connect(tmp_path/'accounts.sqlite')
    db.execute('CREATE TABLE feedback(id TEXT PRIMARY KEY,account_id TEXT,category TEXT,text TEXT,thread_id TEXT,created REAL)')
    db.execute("INSERT INTO feedback VALUES('old','guest','idea','Keep this feedback',NULL,1)")
    db.commit();db.close()
    store=AccountStore(tmp_path)
    store.feedback('guest','idea','A new suggestion.',None)
    with store.connect() as db:
        assert db.execute("SELECT text FROM feedback WHERE id='old'").fetchone()[0]=='Keep this feedback'
        assert db.execute('SELECT COUNT(*) FROM feedback').fetchone()[0]==2
