"""Adversarial checks through the real app boundary; no model or external calls."""
import asyncio
import json
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from backend.server import app
from api import studio
from runtime.project_paths import workspace_context, workspace_root
from runtime.access import AccountStore, accounts, COOKIE
from runtime.studio_store import StudioStore, Conflict, UsageLimit
from studio.agent import StudioRunner

PASSWORD = "Only-a-test-password-42"
HEADERS = {"X-AMPilot-Client": "studio"}


@pytest.fixture
def users(tmp_path, monkeypatch):
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path))
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "required")
    monkeypatch.delenv("AMPILOT_PUBLIC_ORIGIN", raising=False)
    registry = accounts()
    registry.create("owner", PASSWORD, admin=True, claim_local=True)
    registry.create("researcher", PASSWORD)
    clients = []
    for name in ("owner", "researcher"):
        client = TestClient(app, base_url="https://testserver", headers=HEADERS)
        assert client.post('/api/auth/login', json={"username": name, "password": PASSWORD}).status_code == 200
        clients.append(client)
    yield registry, *clients
    for client in clients:
        client.close()


def store_for(registry, client):
    user = registry.session(client.cookies.get(COOKIE))
    return StudioStore(registry.workspace_path(user) / 'studio.sqlite', limited=True)


def test_model_allowlist_and_per_turn_account_isolation(users, monkeypatch):
    registry, a, b = users
    monkeypatch.setenv('AMPILOT_ALLOWED_MODELS', 'gpt-5.4-mini,gpt-4.1-mini')
    monkeypatch.setenv('AMPILOT_RESEARCH_MODEL', 'expensive-old-default')
    runner = Mock()
    monkeypatch.setattr(studio, 'get_runner', lambda: runner)
    status = a.get('/api/studio/status').json()
    assert status['model'] == 'gpt-5.4-mini'
    assert status['models'] == ['gpt-5.4-mini', 'gpt-4.1-mini']
    assert 'api_key' not in status
    threads = [client.post('/api/studio/threads', json={}).json()['id'] for client in (a, b)]
    base = '/api/studio/threads/' + threads[0]
    for model in ('gpt-5.4-pro', 'unknown-model', ' gpt-5.4-mini '):
        assert a.post(base + '/messages', json={'text': 'Hello', 'client_id': 'rejected-' + model, 'model': model}).status_code == 400
    assert not a.get(base).json()['tasks']
    runner.submit.assert_not_called()
    tasks = []
    for client, thread, model in zip((a, b), threads, status['models']):
        body = {'text': 'A discussion', 'client_id': 'own-model-request', 'model': model}
        task = client.post(f'/api/studio/threads/{thread}/messages', json=body).json()['task']
        tasks.append(task)
        assert task['model'] == model
        # An idempotent resubmission cannot rewrite the already queued model.
        replay = client.post(f'/api/studio/threads/{thread}/messages', json={**body, 'model': status['models'][0]}).json()
        assert not replay['created'] and replay['task']['model'] == model
    seen = []
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            seen.append(config['model'])
            answer('Connection check', True)
    # Changing the server default must not alter either queued choice.
    monkeypatch.setenv('AMPILOT_RESEARCH_MODEL', 'gpt-4.1-mini')
    for client, thread, task in zip((a, b), threads, tasks):
        store = store_for(registry, client)
        StudioRunner(store, Engine).run(thread, task['id'])
        snapshot = store.snapshot(thread)
        assert snapshot['tasks'][0]['status'] == 'completed'
        assert snapshot['tasks'][0]['model'] == task['model']
        trace = store.events(thread)
        assert next(event['data']['model'] for event in trace if event['kind'] == 'engine.started') == task['model']
    assert seen == status['models']
    assert a.get('/api/studio/threads/' + threads[1]).status_code == 404


def test_model_revocation_blocks_queued_work_and_retries(users, monkeypatch):
    registry, a, _ = users
    monkeypatch.setenv('AMPILOT_ALLOWED_MODELS', 'gpt-5.4-mini,gpt-4.1-mini')
    monkeypatch.setattr(studio, 'get_runner', lambda: Mock())
    thread = a.post('/api/studio/threads', json={}).json()['id']
    base = '/api/studio/threads/' + thread
    task = a.post(base + '/messages', json={'text': 'Hello', 'client_id': 'queued-revocation', 'model': 'gpt-5.4-mini'}).json()['task']
    monkeypatch.setenv('AMPILOT_ALLOWED_MODELS', 'gpt-4.1-mini')
    engine = Mock()
    store = store_for(registry, a)
    StudioRunner(store, lambda: engine).run(thread, task['id'])
    engine.run.assert_not_called()
    assert store.snapshot(thread)['tasks'][0]['status'] == 'failed'
    path = base + '/tasks/' + task['id'] + '/retry'
    assert a.post(path, json={'client_id': 'retry-removed-model'}).status_code == 400
    assert len(store.snapshot(thread)['tasks']) == 1
    result = a.post(path, json={'client_id': 'retry-allowed-model', 'model': 'gpt-4.1-mini'}).json()
    assert result['task']['model'] == 'gpt-4.1-mini'
    assert len(store.snapshot(thread)['messages']) == 1


def test_retry_retains_original_model_without_explicit_switch(users, monkeypatch):
    registry, a, _ = users
    monkeypatch.setenv('AMPILOT_ALLOWED_MODELS', 'gpt-5.4-mini,gpt-4.1-mini')
    monkeypatch.setenv('AMPILOT_RESEARCH_MODEL', 'gpt-5.4-mini')
    monkeypatch.setattr(studio, 'get_runner', lambda: Mock())
    thread = a.post('/api/studio/threads', json={}).json()['id']
    base = '/api/studio/threads/' + thread
    task = a.post(base + '/messages', json={'text': 'Hello', 'client_id': 'retained-model', 'model': 'gpt-4.1-mini'}).json()['task']
    store = store_for(registry, a)
    store.start(task['id']); store.finish(thread, task['id'], 'failed', 'Test interruption')
    result = a.post(base + '/tasks/' + task['id'] + '/retry', json={'client_id': 'retry-original-model'}).json()
    assert result['task']['model'] == 'gpt-4.1-mini'


def test_account_boundary_covers_projects_materials_and_actions(users, monkeypatch):
    registry, a, b = users
    runner = Mock()
    monkeypatch.setattr(studio, 'get_runner', lambda: runner)
    thread = a.post('/api/studio/threads', json={'title':'Private alpha research'}).json()['id']
    a_store = store_for(registry, a)
    b_thread = b.post('/api/studio/threads', json={}).json()['id']
    document = a.post(f'/api/studio/threads/{thread}/documents', json={'title':'Private document','content':'Private annotation'}).json()['id']
    file = a.post(f'/api/studio/threads/{thread}/files', content=b'private file notes', headers={'X-File-Name':'lab.txt'}).json()['id']
    project = a.post('/api/studio/projects', json={'title':'Private project'}).json()['id']
    task, _ = a_store.submit(thread, 'Private task', 'isolation-task', [])
    a_store.start(task['id'])
    item = a_store.save_item(thread, task['id'], 'figure', 'Private figure', 'private', {'svg':'<svg xmlns="http://www.w3.org/2000/svg"/>'})['id']
    assert 'Private alpha' not in b.get('/api/studio/threads?q=Private').text
    assert 'Private project' not in b.get('/api/studio/projects').text
    base = f'/api/studio/threads/{thread}'
    for suffix in ('', '/events', '/export', '/research', f'/research/{item}/figure', f'/files/{file}/download', f'/documents/{document}/versions', f'/documents/{document}/export'):
        assert b.get(base + suffix).status_code == 404, suffix
    for method, suffix, body in (
        ('PATCH','', {'title':'overwritten'}), ('DELETE','',None),
        ('POST','/stop',{}), ('POST','/messages',{'text':'intrusion','client_id':'intrusion-request'}),
        ('PUT',f'/documents/{document}',{'title':'overwrite','content':'attack','version':1}),
        ('POST','/tools/read_history',{}),
    ):
        assert b.request(method, base+suffix, json=body).status_code == 404, (method,suffix)
    assert b.put('/api/studio/projects/'+project, json={'title':'changed','version':1}).status_code == 404
    assert b.post(f'/api/studio/threads/{b_thread}/messages', json={'text':'Use their file','client_id':'cross-file-request','attachment_ids':[file]}).status_code == 404
    assert b.post('/api/studio/feedback', json={'text':'Feedback with stolen reference','thread_id':thread}).status_code == 404
    assert b.post(f'/api/studio/trash/{thread}/restore', json={}).status_code == 404
    assert a.get(base).json()['thread']['title'] == 'Private alpha research'
    assert a.get(f'{base}/files/{file}/download').content == b'private file notes'
    assert registry.workspace_path(registry.session(a.cookies.get(COOKIE))) != registry.workspace_path(registry.session(b.cookies.get(COOKIE)))
    runner.submit.assert_not_called()


def test_sessions_fail_closed_and_reset_revokes_cookies(users):
    registry, a, b = users
    guest = TestClient(app, base_url='https://testserver', headers=HEADERS)
    assert guest.get('/api/studio/threads').status_code == 401
    assert guest.get('/api/ampdb/status').status_code == 401
    assert guest.get('/api/auth/session').json()['user'] is None
    assert b.post('/api/ampdb/ingest/all', json={}).status_code == 403
    registry.manage('researcher', password='A-second-test-password')
    assert b.get('/api/studio/threads').status_code == 401
    assert a.get('/api/studio/threads').status_code == 200
    registry.manage('owner', enabled=False)
    assert a.get('/api/studio/threads').status_code == 401


def test_cookie_csrf_engine_and_login_rate_limit(users):
    registry, a, b = users
    login = a.post('/api/auth/login', json={'username':'owner','password':PASSWORD})
    cookie = login.headers['set-cookie'].lower()
    assert all(x in cookie for x in ('httponly','secure','samesite=strict','path=/'))
    assert a.post('/api/studio/threads', json={}, headers={'Origin':'https://attacker.example'}).status_code == 403
    assert a.post('/api/studio/threads', json={}, headers={'X-AMPilot-Client':''}).status_code == 403
    assert a.get('/api/studio/projects', headers={'Host':'attacker.example'}).status_code == 403
    thread = a.post('/api/studio/threads', json={}).json()['id']
    assert a.post(f'/api/studio/threads/{thread}/messages', json={'text':'Do work','client_id':'engine-override','engine':'codex'}).status_code == 403
    assert a.get('/api/studio/status').json()['engine_locked']
    for _ in range(8):
        assert b.post('/api/auth/login', json={'username':'nobody','password':'wrong-password'}).status_code == 401
    assert b.post('/api/auth/login', json={'username':'nobody','password':'wrong-password'}).status_code == 429
    with registry.connect() as db:
        assert PASSWORD not in str([tuple(r) for r in db.execute('SELECT * FROM accounts')])
        assert a.cookies.get(COOKIE) not in str([tuple(r) for r in db.execute('SELECT * FROM sessions')])


def test_trash_cancels_late_writes_blocks_links_and_restores(users):
    registry, a, b = users
    thread = a.post('/api/studio/threads', json={}).json()['id']
    store = store_for(registry, a)
    task, _ = store.submit(thread, 'A running task', 'trash-task-id', [])
    store.start(task['id']); store.answer(thread, task['id'], 'Partial answer')
    doc = store.save_artifact(thread, 'Saved note', 'Researcher content')
    assert a.delete(f'/api/studio/threads/{thread}').status_code == 200
    assert a.delete(f'/api/studio/threads/{thread}').status_code == 200
    assert a.get(f'/api/studio/threads/{thread}').status_code == 404
    assert a.get(f'/api/studio/threads/{thread}/documents/{doc["id"]}/export').status_code == 404
    assert a.get('/api/studio/threads').json() == []
    assert a.get('/api/studio/trash').json()[0]['id'] == thread
    assert b.get('/api/studio/trash').json() == []
    assert not store.answer(thread, task['id'], 'Late answer')
    assert not store.emit(thread, task['id'], 'late', {})
    with pytest.raises((KeyError, Conflict)):
        store.save_artifact(thread, 'Late', 'Late content', task_id=task['id'])
    with pytest.raises(KeyError):
        store.save_sources(thread, [{'id':'late-source'}])
    with pytest.raises(KeyError):
        store.events(thread)
    assert a.post(f'/api/studio/trash/{thread}/restore', json={}).status_code == 200
    restored = a.get(f'/api/studio/threads/{thread}').json()
    assert restored['artifacts'][0]['content'] == 'Researcher content'
    assert restored['messages'][-1]['text'] == 'Partial answer'
    assert restored['tasks'][0]['status'] == 'cancelled'


def test_background_jobs_keep_their_account_after_http_context_ends(users):
    registry, a, b = users
    ready = threading.Barrier(2)
    class FakeEngine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            ready.wait(timeout=10)
            path = workspace_root() / 'private-job.txt'
            path.write_text(str(workspace_root()))
            answer(str(workspace_root()), True)
    futures = []
    for client in (a,b):
        store = store_for(registry, client)
        thread = store.create_thread()['id']
        task, _ = store.submit(thread, 'Test scope', 'scoped-job-test', [])
        token = workspace_context.set(store.path.parent)
        try:
            futures.append((store, thread, StudioRunner(store, FakeEngine).submit(thread, task['id'], 'compatible')))
        finally:
            workspace_context.reset(token)
    for store, thread, future in futures:
        future.result(timeout=15)
        snapshot = store.snapshot(thread)
        assert snapshot['tasks'][0]['status'] == 'completed'
        assert snapshot['messages'][-1]['text'] == str(store.path.parent)
        assert (store.path.parent / 'private-job.txt').read_text() == str(store.path.parent)


def test_daily_allowance_is_atomic_and_replays_do_not_charge_twice(users, monkeypatch):
    registry, a, b = users
    monkeypatch.setenv('AMPILOT_DAILY_TURNS', '1')
    store = store_for(registry, a); thread = store.create_thread()['id']
    def submit(index):
        try: return store.submit(thread, 'Test limit', f'limit-request-{index}', [])[1]
        except UsageLimit: return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(submit, range(8))) == 1
    saved = store.snapshot(thread)['tasks'][0]
    assert store.submit(thread, 'Test limit', saved['client_id'], [])[1] is False
    assert store.usage()['used'] == 1
    assert store_for(registry,b).usage()['used'] == 0
    store.trash_thread(thread)
    assert store.usage()['used'] == 1


def test_public_origin_and_local_mode_reject_unsafe_sharing(users, monkeypatch):
    _, a, _ = users
    monkeypatch.setenv('AMPILOT_PUBLIC_ORIGIN', 'https://pilot.example')
    assert a.post('/api/studio/threads', json={}, headers={'Origin':'https://pilot.example'}).status_code == 200
    assert a.post('/api/studio/threads', json={}, headers={'Origin':'https://other.example'}).status_code == 403
    monkeypatch.delenv('AMPILOT_PUBLIC_ORIGIN')
    monkeypatch.setenv('AMPILOT_AUTH_MODE', 'local')
    assert a.get('/api/studio/threads').status_code == 403
    local = TestClient(app, client=('127.0.0.1',40000))
    assert local.get('/api/studio/threads').status_code == 200
    assert local.get('/api/studio/threads', headers={'X-Forwarded-For':'8.8.8.8'}).status_code == 403


def test_shared_model_allowance_is_reserved_atomically(users, monkeypatch):
    registry, _, _ = users
    monkeypatch.setenv('AMPILOT_DAILY_MODEL_REQUESTS', '3')
    def reserve(_):
        try:
            registry.reserve_model_request()
            return True
        except RuntimeError:
            return False
    with ThreadPoolExecutor(max_workers=8) as pool:
        assert sum(pool.map(reserve, range(12))) == 3
    with pytest.raises(RuntimeError, match='allowance'):
        registry.reserve_model_request()


def test_zero_model_requests_means_no_cap_not_a_cap_of_one(users, monkeypatch):
    """Settings documents 0 as no cap and the turn allowance beside it already honours that.

    This read max(1, ...), so the documented "unlimited" became the tightest possible limit:
    one model request per day. The production plist works around it by setting a hundred
    million, which is how the confusion shows up on a running server rather than in a test.
    """
    registry, _, _ = users
    monkeypatch.setenv('AMPILOT_DAILY_MODEL_REQUESTS', '0')
    for _ in range(25):
        registry.reserve_model_request()      # would raise on the second with max(1, 0)


def test_a_real_cap_is_still_enforced(users, monkeypatch):
    registry, _, _ = users
    monkeypatch.setenv('AMPILOT_DAILY_MODEL_REQUESTS', '2')
    registry.reserve_model_request()
    registry.reserve_model_request()
    with pytest.raises(RuntimeError, match='allowance'):
        registry.reserve_model_request()


def test_legacy_owner_claim_and_feedback_are_not_global_research(users):
    registry, a, b = users
    (registry.root / 'runs.json').write_text(json.dumps({'old-private-run': {'run_id':'old-private-run','title':'Old private research'}}))
    assert 'Old private research' not in b.get('/api/studio/legacy').text
    with pytest.raises(ValueError): registry.create('another-owner',PASSWORD,admin=True,claim_local=True)
    result = b.post('/api/studio/feedback', json={'category':'idea','text':'Please make source comparison easier.'})
    assert result.status_code == 200
    assert a.get('/api/studio/feedback').status_code == 405


@pytest.mark.parametrize('kind', ['logout','delete'])
def test_open_event_stream_stops_on_revocation_or_deletion(users, monkeypatch, kind):
    registry, a, _ = users
    store = store_for(registry,a); thread = store.create_thread()['id']
    session_token = a.cookies.get(COOKIE)
    class Request:
        headers = {}; cookies = {COOKIE:session_token}
        async def is_disconnected(self): return False
    chunks=[]
    monkeypatch.setattr(studio,'get_store',lambda:store)
    async def consume():
        response = await studio.events(thread,Request())
        async for chunk in response.body_iterator:
            chunks.append(chunk)
            if len(chunks)==1:
                if kind=='logout': registry.logout(session_token)
                else: store.trash_thread(thread)
        return chunks
    chunks = asyncio.run(asyncio.wait_for(consume(),3))
    assert ('session.ended' if kind=='logout' else 'thread.deleted') in chunks[-1]


def test_unlimited_daily_turns_preserve_usage_and_concurrency(users, monkeypatch):
    registry, a, _ = users
    monkeypatch.setenv('AMPILOT_DAILY_TURNS', '0')
    runner = Mock()
    monkeypatch.setattr(studio, 'get_runner', lambda: runner)
    store = store_for(registry, a)
    thread = store.create_thread()['id']
    # Existing activity beyond the old daily cap must not prevent the next turn.
    for index in range(31):
        assert store.submit(thread, 'Continue', f'unlimited-{index}', [])[1]
    response = a.post('/api/studio/threads/' + thread + '/messages', json={
        'text': 'Continue after the old cap', 'client_id': 'unlimited-http'})
    assert response.status_code == 200
    usage = a.get('/api/studio/usage').json()
    assert usage['used'] == 32
    assert usage['daily_limit'] is None
    second = store.create_thread()['id']
    store.submit(second, 'Second active conversation', 'parallel-two', [])
    third = store.create_thread()['id']
    with pytest.raises(UsageLimit, match='Two of your conversations'):
        store.submit(third, 'Third active conversation', 'parallel-three', [])


def test_an_archived_research_is_listed_where_it_can_be_restored(tmp_path):
    """Archiving was a one-way door.

    The research list filters archived=0 and the recovery view only looked at trashed_at,
    so a thread archived through the API -- PATCH /threads/<id> {"archived": true} is
    accepted -- appeared in neither and was reachable only by its URL. The UI function that
    would have done it was never wired to anything, which is the only reason no one hit it.
    """
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / 'isolated.sqlite')
    kept = store.create_thread()['id']
    archived = store.create_thread()['id']
    binned = store.create_thread()['id']
    store.update_thread(archived, archived=True)
    store.trash_thread(binned)

    listed = {row['id'] for row in store.list_threads()} if hasattr(store, 'list_threads') else None
    if listed is not None:
        assert kept in listed and archived not in listed, 'the research list still hides it'

    recovery = {row['id']: row for row in store.list_trash()}
    assert set(recovery) == {archived, binned}
    assert recovery[archived]['state'] == 'archived' and recovery[archived]['trashed_at'] is None
    assert recovery[archived]['updated'], 'the row needs a date to show'
    assert recovery[binned]['state'] == 'trashed'

    store.restore_thread(archived)
    assert archived not in {row['id'] for row in store.list_trash()}


def test_permanent_removal_is_authenticated_confirmed_and_account_scoped(users, monkeypatch):
    registry, a, b = users
    store = store_for(registry, a)
    runner = StudioRunner(store, engine_factory=object())
    # Keep the real per-request account selection for the route.
    monkeypatch.setattr(studio, 'get_runner', lambda: runner if studio.get_store().path == store.path else StudioRunner(studio.get_store(), engine_factory=object()))
    ident = a.post('/api/studio/threads', json={}).json()['id']
    purge = f'/api/studio/trash/{ident}/purge'
    assert a.post(purge, json={'confirm_thread_id': ident}).status_code == 409
    assert a.delete(f'/api/studio/threads/{ident}').status_code == 200
    assert b.post(purge, json={'confirm_thread_id': ident}).status_code == 404
    assert a.post(purge, json={'confirm_thread_id': 'wrong'}).status_code == 400
    response = a.post(purge, json={'confirm_thread_id': ident})
    assert response.status_code == 200 and response.json()['recoverable'] is False
    assert a.get(f'/api/studio/threads/{ident}').status_code == 404
    assert a.post(f'/api/studio/trash/{ident}/restore', json={}).status_code == 404
