"""Real HTTP boundary checks for browser-local research and durable team feedback."""
import time
import pytest
from fastapi.testclient import TestClient
from backend.server import app
from runtime import guest
from runtime.access import accounts
from api import studio

HEADERS = {'X-AMPilot-Client': 'studio'}

@pytest.fixture
def guests(tmp_path, monkeypatch):
    monkeypatch.setenv('AEGIS_RUNTIME_ROOT', str(tmp_path))
    monkeypatch.setenv('AMPILOT_AUTH_MODE', 'guest')
    monkeypatch.delenv('AMPILOT_PUBLIC_ORIGIN', raising=False)
    clients = [TestClient(app, base_url='https://testserver', headers=HEADERS) for _ in range(2)]
    for client in clients:
        assert client.post('/api/auth/guest').status_code == 200
        assert client.post('/api/auth/guest/restore').status_code == 200
    yield clients
    for client in clients:
        client.close()


def test_guest_isolation_and_feedback_survives_cache_cleanup(guests):
    a, b = guests
    sa, sb = [c.get('/api/auth/session').json() for c in guests]
    assert sa['guest'] and not sa['required']
    assert sa['user']['id'] != sb['user']['id']
    assert sa['user']['role'] == 'guest'
    thread = a.post('/api/studio/threads', json={'title': 'Private browser research'}).json()['id']
    # A new browser is seeded with the published worked example, so "empty" is no longer the
    # test of isolation -- what matters is that B never sees A's thread, by listing or by id.
    assert thread not in [row['id'] for row in b.get('/api/studio/threads').json()]
    assert b.get('/api/studio/threads/' + thread).status_code == 404
    assert b.post('/api/studio/feedback', json={'text':'Example feedback', 'thread_id':thread}).status_code == 404
    feedback = a.post('/api/studio/feedback', json={'text':'Example feedback for the team', 'thread_id':thread})
    assert feedback.status_code == 200
    checkpoint = a.get('/api/auth/guest/checkpoint')
    assert checkpoint.status_code == 200
    assert a.get('/api/auth/guest/checkpoint', headers={'If-None-Match': checkpoint.headers['etag']}).status_code == 304
    guest.cleanup(force=True)
    assert a.get('/api/studio/threads').status_code == 410
    with accounts().connect() as db:
        row = db.execute('SELECT * FROM feedback').fetchone()
        assert row['text'] == 'Example feedback for the team'
        assert row['account_id'] == sa['user']['id']
    assert a.post('/api/auth/guest/restore', content=checkpoint.content).status_code == 200
    assert a.get('/api/studio/threads/' + thread).json()['thread']['title'] == 'Private browser research'
    assert b.post('/api/auth/guest/restore', content=checkpoint.content).status_code == 400
    corrupted = checkpoint.content[:-1] + bytes([checkpoint.content[-1] ^ 1])
    guest.cleanup(force=True)
    assert a.post('/api/auth/guest/restore', content=corrupted).status_code == 400


def test_uploaded_files_restore_and_other_browser_cannot_download(guests):
    a,b = guests
    thread = a.post('/api/studio/threads', json={}).json()['id']
    upload = a.post(f'/api/studio/threads/{thread}/files', content=b'Example notes for a local workspace', headers={'X-File-Name':'notes.txt'})
    assert upload.status_code == 200
    file_id = upload.json()['id']
    url = f'/api/studio/threads/{thread}/files/{file_id}/download'
    assert b.get(url).status_code == 404
    archive = a.get('/api/auth/guest/checkpoint').content
    guest.cleanup(force=True)
    assert a.post('/api/auth/guest/restore', content=archive).status_code == 200
    assert a.get(url).content == b'Example notes for a local workspace'


def test_guest_boundary_and_idle_expiry(guests):
    a,b = guests
    user = guest.identity(a.cookies.get(guest.COOKIE))
    path = guest.path_for(user)
    assert a.post('/api/auth/guest', headers={'Origin':'https://evil.example'}).status_code == 403
    a.cookies.clear()
    a.cookies.set(guest.COOKIE, '0'*32 + '.' + '0'*64)
    assert a.get('/api/studio/threads').status_code == 401
    guest._seen[str(path)] = time.time() - guest.IDLE_SECONDS - 1
    with guest.lease(path):
        guest._seen[str(path)] = time.time() - guest.IDLE_SECONDS - 1
        guest.cleanup()
        assert path.exists()
    guest._seen[str(path)] = time.time() - guest.IDLE_SECONDS - 1
    guest.cleanup()
    assert not path.exists()
    assert b.get('/api/studio/threads').status_code == 200


def test_agent_turn_checkpoint_restores_completed_history(guests, monkeypatch):
    from unittest.mock import Mock
    from studio.agent import StudioRunner
    a, b = guests
    monkeypatch.setattr(studio, 'get_runner', lambda: Mock())
    ident = a.post('/api/studio/threads', json={}).json()['id']
    result = a.post(f'/api/studio/threads/{ident}/messages', json={'text':'Local-only history check', 'client_id':'guest-model-check'})
    assert result.status_code == 200
    user = guest.identity(a.cookies.get(guest.COOKIE))
    store = studio._stores[str(guest.path_for(user) / 'studio.sqlite')]
    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            answer('A completed guest response.', True)
    StudioRunner(store, Engine).run(ident, result.json()['task']['id'])
    archive = a.get('/api/auth/guest/checkpoint').content
    guest.cleanup(force=True)
    assert a.post('/api/auth/guest/restore', content=archive).status_code == 200
    data = a.get('/api/studio/threads/' + ident).json()
    assert data['tasks'][0]['status'] == 'completed'
    assert any(m['text'] == 'A completed guest response.' for m in data['messages'])
    assert b.get('/api/studio/threads/' + ident).status_code == 410


def test_failed_restore_keeps_checkpoint_retryable(guests, monkeypatch):
    a, _ = guests
    ident = a.post('/api/studio/threads', json={'title':'Retryable restore'}).json()['id']
    archive = a.get('/api/auth/guest/checkpoint').content
    user = guest.identity(a.cookies.get(guest.COOKIE))
    path = guest.path_for(user)
    guest.cleanup(force=True)
    path.mkdir(parents=True)
    def disk_full(self, destination):
        (destination / 'studio.sqlite').write_bytes(b'incomplete')
        raise OSError('Simulated full disk')
    with monkeypatch.context() as patch:
        patch.setattr(guest.zipfile.ZipFile, 'extractall', disk_full)
        with pytest.raises(OSError):
            guest.restore(path, user['id'], archive)
    assert not (path / 'studio.sqlite').exists()
    assert a.post('/api/auth/guest/restore', content=archive).status_code == 200
    assert a.get('/api/studio/threads/' + ident).json()['thread']['title'] == 'Retryable restore'


@pytest.mark.parametrize('model', ['claude-sonnet-5-5', 'gpt-6.1-sol'])
def test_restart_preserves_recent_writes_newer_than_browser_checkpoint(guests, monkeypatch, model):
    import asyncio
    import os
    from backend.server import app_lifespan
    a, _ = guests
    path = guest.path_for(guest.identity(a.cookies.get(guest.COOKIE)))
    key = str(path / 'studio.sqlite')
    tid = a.post('/api/studio/threads', json={}).json()['id']
    store = studio._stores[key]
    previous = a.get('/api/auth/guest/checkpoint').content
    task, _ = store.submit(tid, 'Keep my reading notes.', 'notes-request', [], model=model)
    store.start(task['id'])
    doc = store.save_artifact(tid, 'Club', 'Room undecided.', author='agent', task_id=task['id'])
    studio._stores.pop(key)
    guest._seen.pop(str(path), None)
    old = time.time() - guest.IDLE_SECONDS - 60
    os.utime(path, (old, old))
    async def restart():
        async with app_lifespan(app):
            assert path.exists()
    asyncio.run(restart())
    assert a.post('/api/auth/guest/restore', content=previous).status_code == 200
    snap = a.get('/api/studio/threads/' + tid).json()
    assert snap['artifacts'][0]['id'] == doc['id']
    assert snap['tasks'][-1]['status'] == 'interrupted'
    resumed,_ = studio._stores[key].retry(tid, task['id'], 'retry-club')
    assert resumed['model'] == model
    assert len(studio._stores[key].snapshot(tid)['messages']) == 1


def test_a_new_browser_opens_on_the_worked_example_and_can_carry_on(guests):
    """What a visitor arrives to: the published run as a real thread, not an empty list.

    A read-only viewer shows a finished conversation but cannot be stepped through, opened
    or asked a question. This is their own copy of it, so the progress, the saved documents,
    the figures and the sequence maps are all there and the composer carries straight on.
    """
    a, b = guests
    threads = b.get('/api/studio/threads').json()
    assert len(threads) == 1, 'exactly the example, nothing else'
    seeded = threads[0]['id']

    state = b.get('/api/studio/threads/' + seeded).json()
    assert len(state['messages']) > 10, 'the whole exchange, not a summary'
    assert state['pipeline'] and all(stage['done'] for stage in state['pipeline']), 'a finished run'
    assert state['artifacts'], 'the saved report opens'
    assert [i for i in state['research_items'] if i['kind'] == 'figure'], 'its figures open'
    assert [f for f in state['attachments'] if f['name'].endswith('.gb')], 'its sequence maps open'

    # The release is portable. Every example attachment must work from a fresh
    # checkout and must point to this browser's copy, even when the cwd differs.
    from pathlib import Path
    import sqlite3
    root = guest.path_for({'id': b.get('/api/auth/session').json()['user']['id']})
    with sqlite3.connect(root / 'studio.sqlite') as db:
        files = db.execute('SELECT id,path FROM attachments WHERE thread_id=?', (seeded,)).fetchall()
    assert len(files) == len(state['attachments'])
    for fid, filename in files:
        local = Path(filename)
        assert local.is_absolute() and local.resolve().parent == root / 'studio-files' / seeded
        published = guest.SEED / 'studio-files' / seeded / local.name
        response = b.get(f'/api/studio/threads/{seeded}/files/{fid}/download')
        assert response.status_code == 200 and response.content == published.read_bytes()

    # Their copy: what they do here is invisible to the other browser, and the example in
    # the next visitor's workspace is untouched.
    mine = b.post('/api/studio/threads', json={'title': 'My own follow-up'}).json()['id']
    assert mine not in [row['id'] for row in a.get('/api/studio/threads').json()]


def test_the_examples_own_history_does_not_keep_a_workspace_alive(guests):
    """Its tasks carry the timestamps of the day it was recorded, and cleanup reads
    MAX(updated) to decide a workspace is in use. Unmarked, every seeded workspace would
    look permanently busy and guest-tmp would never empty."""
    import time
    from runtime import guest
    a, b = guests
    path = guest.path_for({'id': b.get('/api/auth/session').json()['user']['id']})
    assert (path / guest.SEED_MARKER).exists(), 'the seed records where its own history ends'

    guest._seen[str(path)] = time.time() - guest.IDLE_SECONDS - 1
    guest.cleanup()
    assert not path.exists(), 'an untouched seeded workspace still expires'


def test_a_browser_that_was_here_first_gets_the_example_beside_its_own_research(guests, tmp_path):
    """Seeding ran only for a brand-new workspace, so everyone who had already opened
    AMPilot kept seeing an empty-looking list -- including the person who asked where it
    was. Their own threads must survive untouched, and a second pass must change nothing."""
    import shutil
    from runtime import guest
    a, _ = guests
    mine = a.post('/api/studio/threads', json={'title': 'Research I already had'}).json()['id']
    path = guest.path_for({'id': a.get('/api/auth/session').json()['user']['id']})
    (path / guest.SEED_MARKER).unlink(missing_ok=True)   # as it was before the example shipped

    assert guest.seed(path) is True
    rows = {r['id']: r['title'] for r in a.get('/api/studio/threads').json()}
    assert mine in rows and rows[mine] == 'Research I already had', 'their own research is untouched'
    assert len(rows) == 2, 'the example is added beside it, once'

    assert guest.seed(path) is False, 'the marker stops a second pass'
    assert len(a.get('/api/studio/threads').json()) == 2


def test_an_example_the_visitor_threw_away_does_not_come_back(guests):
    from runtime import guest
    a, _ = guests
    path = guest.path_for({'id': a.get('/api/auth/session').json()['user']['id']})
    assert (path / guest.SEED_MARKER).exists()
    seeded = [r['id'] for r in a.get('/api/studio/threads').json()]
    for ident in seeded:
        a.delete('/api/studio/threads/' + ident)

    assert guest.seed(path) is False
    assert a.get('/api/studio/threads').json() == [], 'deleting it was their decision'


def test_grafting_into_a_workspace_whose_search_index_has_content(guests):
    """Graft into a workspace whose search index already holds something.

    HONEST LIMIT: this does NOT reproduce the failure that prompted the fix. Copying a
    full-text index's shadow tables raised a bare "constraint failed" on both live
    workspaces this was first run against, which hold hundreds of indexed rows; the
    handful inserted here is not enough to collide, and this test passes against the
    copying version too. It was checked. What the fix rests on is that run: skipping the
    shadow tables and rebuilding from the copied content made both grafts go through.
    Keep this as a smoke test of a non-empty index, not as the guard against that bug.
    """
    import sqlite3
    from runtime import guest
    a, _ = guests
    path = guest.path_for({'id': a.get('/api/auth/session').json()['user']['id']})
    db = sqlite3.connect(path / 'studio.sqlite')
    db.execute("INSERT OR REPLACE INTO research_library VALUES('lib_theirs','{}','2026-01-01')")
    db.execute("INSERT INTO research_library_fts VALUES('lib_theirs','Their own saved paper','nisin in chilled dairy')")
    db.commit(); db.close()
    (path / guest.SEED_MARKER).unlink(missing_ok=True)

    assert guest.seed(path) is True, 'an index with content in it must not stop the graft'

    db = sqlite3.connect(path / 'studio.sqlite')
    theirs = db.execute("SELECT COUNT(*) FROM research_library_fts WHERE research_library_fts MATCH 'nisin'").fetchone()[0]
    seeded = db.execute("SELECT COUNT(*) FROM research_library").fetchone()[0]
    # The check that tells a rebuilt index from one that was written into behind its back.
    # Copied shadow rows can slip past INSERT OR IGNORE and leave an index that still
    # answers some queries, so counting hits is not enough to catch it.
    db.execute("INSERT INTO research_library_fts(research_library_fts) VALUES('integrity-check')")
    db.close()
    assert theirs >= 1, 'their own index entry survived the rebuild'
    assert seeded > 1, "and the example's library came with it"


def test_the_seeded_library_is_searchable_and_not_merely_present(tmp_path):
    """733 rows arrived and the index held none of them.

    research_library_fts is a plain fts5(id UNINDEXED,title,body) with no content= option, so
    its rows ARE its data: there is no content table to rebuild them from. _graft skipped the
    virtual table along with its shadow tables -- correctly, since copying shadow rows mixes two
    indexes' internal ids and SQLite refuses the insert -- and left recovery to
    INSERT INTO v(v) VALUES('rebuild'), which does nothing here. The worked example's whole
    library was therefore grafted in and unsearchable, which is worse than the IntegrityError it
    replaced, because nothing says so.

    This asserts the index against the library rather than against a fixed number, so it holds
    whatever the seed grows to, and it searches, because a row count alone would not have caught
    an index that exists but cannot be matched.
    """
    import shutil
    import sqlite3

    workspace = tmp_path / 'studio.sqlite'
    shutil.copy(guest.SEED / 'studio.sqlite', workspace)
    with sqlite3.connect(workspace) as db:
        db.executescript('DELETE FROM research_library; DELETE FROM research_library_fts;')

    guest._graft(str(workspace))

    db = sqlite3.connect(f'file:{workspace}?mode=ro', uri=True)
    try:
        library = db.execute('SELECT count(*) FROM research_library').fetchone()[0]
        indexed = db.execute('SELECT count(*) FROM research_library_fts').fetchone()[0]
        assert library > 1, 'the seed has a library to graft'
        assert indexed == library, f'{library} rows in the library, {indexed} in the index'
        hits = db.execute("SELECT count(*) FROM research_library_fts"
                          " WHERE research_library_fts MATCH 'peptide'").fetchone()[0]
        assert hits > 0, 'the grafted library answers a search'
    finally:
        db.close()

    # Twice changes nothing: the index is filled by id, the way studio_store indexes one source.
    guest._graft(str(workspace))
    db = sqlite3.connect(f'file:{workspace}?mode=ro', uri=True)
    try:
        assert db.execute('SELECT count(*) FROM research_library_fts').fetchone()[0] == indexed
    finally:
        db.close()
