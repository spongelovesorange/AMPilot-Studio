from concurrent.futures import Future
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from runtime.studio_store import StudioStore, Conflict
from runtime.lifecycle import purge_thread, expired_trash, cleanup_pending
from studio.agent import StudioRunner


def populated(tmp_path):
    store = StudioStore(tmp_path / 'studio.sqlite')
    ident = store.create_thread()['id']
    folder = tmp_path / 'studio-files' / ident
    folder.mkdir(parents=True)
    file = folder / 'result.csv'; file.write_text('sequence\nKRLK\n')
    store.add_attachment(ident, 'result.csv', str(file), {}, 'file_test')
    task, _ = store.submit(ident, 'private prompt', 'request-test', [])
    store.start(task['id'])
    store.save_artifact(ident, 'report', 'private report')
    store.save_item(ident, task['id'], 'generation', 'candidate', 'summary', {'sequence':'KRLK'})
    store.save_researcher_note(ident, 'note', 'experience', 'private note')
    store.trash_thread(ident)
    return store, ident, folder


def test_full_removal_keeps_other_research(tmp_path):
    store, ident, folder = populated(tmp_path)
    other = store.create_thread('keep me')['id']
    result = purge_thread(store, ident, ident)
    assert result['deleted'] and not result['files_pending'] and not result['recoverable']
    assert not folder.exists()
    with pytest.raises(KeyError): store.restore_thread(ident)
    assert store.snapshot(other)['thread']['title'] == 'keep me'
    with store.connect() as db:
        for table in ['threads','attachments','tasks','messages','events','research_items','research_item_versions','artifacts','artifact_versions','researcher_notes','researcher_note_versions','purge_jobs']:
            count = db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]
            assert count == (1 if table == 'threads' else 0), table
        assert not db.execute('PRAGMA foreign_key_check').fetchall()


def test_confirmation_and_trash_required(tmp_path):
    store, ident, folder = populated(tmp_path)
    with pytest.raises(ValueError): purge_thread(store, ident, 'yes')
    store.restore_thread(ident)
    with pytest.raises(Conflict): purge_thread(store, ident, ident)
    assert folder.exists() and store.snapshot(ident)


def test_failed_cleanup_is_retryable_after_commit(tmp_path):
    store, ident, folder = populated(tmp_path)
    with patch('runtime.lifecycle.shutil.rmtree', side_effect=PermissionError):
        assert purge_thread(store, ident, ident)['files_pending']
    assert folder.exists()
    assert cleanup_pending(store) == []
    assert not folder.exists()


def test_path_escape_is_refused_before_changes(tmp_path):
    store, ident, folder = populated(tmp_path)
    with store.connect(True) as db:
        db.execute('UPDATE attachments SET path=?', (str(tmp_path / 'outside.txt'),))
    with pytest.raises(Conflict): purge_thread(store, ident, ident)
    assert store.list_trash()[0]['id'] == ident and folder.exists()


def test_symlink_target_is_never_removed(tmp_path):
    store, ident, folder = populated(tmp_path)
    moved = folder.with_name('keep'); folder.rename(moved); folder.symlink_to(moved, target_is_directory=True)
    with pytest.raises(ValueError): purge_thread(store, ident, ident)
    assert (moved / 'result.csv').exists()


def test_worker_must_finish_even_after_db_cancellation(tmp_path):
    store, ident, folder = populated(tmp_path)
    runner = StudioRunner(store, engine_factory=object())
    future = Future(); runner._futures['test'] = (ident, future)
    with pytest.raises(Conflict): runner.purge(ident, ident)
    assert folder.exists()
    future.set_result(None)
    assert not runner.purge(ident, ident)['files_pending']


def test_retention_boundary_and_archive_exclusion(tmp_path):
    store, ident, _ = populated(tmp_path)
    at = datetime.now(timezone.utc)
    with store.connect(True) as db:
        db.execute('UPDATE threads SET trashed_at=? WHERE id=?', ((at-timedelta(days=30)).isoformat(), ident))
    archived = store.create_thread()['id']
    with store.connect(True) as db: db.execute('UPDATE threads SET archived=1 WHERE id=?',(archived,))
    assert expired_trash(store, at=at) == [ident]
    assert expired_trash(store, at=at-timedelta(seconds=1)) == []
    with pytest.raises(ValueError): expired_trash(store, 0)


def test_unknown_foreign_key_rolls_back_without_removing_files(tmp_path):
    store, ident, folder = populated(tmp_path)
    with store.connect(True) as db:
        db.execute('CREATE TABLE future_child(thread_id TEXT REFERENCES threads(id))')
        db.execute('INSERT INTO future_child VALUES(?)', (ident,))
    import sqlite3
    with pytest.raises(sqlite3.IntegrityError): purge_thread(store, ident, ident)
    assert folder.exists() and store.list_trash()[0]['id'] == ident
    with store.connect() as db: assert not db.execute('SELECT * FROM purge_jobs').fetchall()
