"""Explicit removal from the live workspace, with retryable file cleanup.

This is not secure media erasure. Backups, exports, provider logs and feedback
have separate lifecycles. Retention maintenance is opt-in and dry-run by default.
"""
from datetime import datetime, timedelta, timezone
from pathlib import Path
import re
import shutil

from runtime.studio_store import Conflict, now


def _folder(store, thread_id):
    if not re.fullmatch(r'thread_[a-f0-9]{20}', thread_id):
        raise ValueError('Invalid research identifier')
    root = store.path.parent.resolve()
    base = root / 'studio-files'
    folder = base / thread_id
    if base.is_symlink() or folder.is_symlink() or not folder.resolve().is_relative_to(root):
        raise ValueError('Research files require administrator review: unsafe storage path')
    return folder


def cleanup_pending(store):
    """Retry only committed removals. Never follows a thread directory symlink."""
    with store.connect() as db:
        jobs = [r[0] for r in db.execute('SELECT thread_id FROM purge_jobs')]
    pending = []
    for ident in jobs:
        try:
            folder = _folder(store, ident)
            if folder.exists():
                shutil.rmtree(folder)
            with store.connect(True) as db:
                db.execute('DELETE FROM purge_jobs WHERE thread_id=?', (ident,))
        except (OSError, ValueError):
            pending.append(ident)
    return pending


def purge_thread(store, thread_id, confirmation):
    if confirmation != thread_id:
        raise ValueError('Confirm the exact research identifier before permanent deletion')
    folder = _folder(store, thread_id)
    with store.connect(True) as db:
        thread = store.require(db, 'threads', thread_id, include_deleted=True)
        if not thread['trashed_at']:
            raise Conflict('Move this research to Trash before permanently deleting it')
        if db.execute("SELECT 1 FROM tasks WHERE thread_id=? AND status IN ('queued','running')", (thread_id,)).fetchone():
            raise Conflict('Research is still running; wait until it has stopped')
        # Refuse legacy/shared attachment locations rather than unlinking outside
        # this research, or pretending that an incomplete removal was complete.
        for row in db.execute('SELECT path FROM attachments WHERE thread_id=?', (thread_id,)):
            if not Path(row[0]).resolve().is_relative_to(folder.resolve()):
                raise Conflict('An attachment uses legacy storage; ask the administrator to migrate it before removal')
        db.execute('INSERT INTO purge_jobs(thread_id,created) VALUES(?,?)', (thread_id, now()))
        # Remove child histories before their parent rows. Foreign keys stay ON;
        # an unhandled future relationship aborts the transaction safely.
        for child, parent, field in [('artifact_versions','artifacts','artifact_id'),
                                     ('document_review_baselines','artifacts','artifact_id'),
                                     ('research_item_versions','research_items','item_id'),
                                     ('researcher_note_versions','researcher_notes','note_id')]:
            db.execute(f'DELETE FROM {child} WHERE {field} IN (SELECT id FROM {parent} WHERE thread_id=?)', (thread_id,))
        db.execute('DELETE FROM document_review_requests WHERE thread_id=?', (thread_id,))
        db.execute('DELETE FROM document_reviews WHERE artifact_id IN (SELECT id FROM artifacts WHERE thread_id=?)', (thread_id,))
        for table in ('decision_requests','research_edit_requests','questions','messages','events','proposals',
                      'decisions','measurements','sources','attachments','research_items','researcher_notes','artifacts','tasks'):
            db.execute(f'DELETE FROM {table} WHERE thread_id=?', (thread_id,))
        db.execute('DELETE FROM threads WHERE id=?', (thread_id,))
    pending = cleanup_pending(store)
    return {'deleted': True, 'recoverable': False, 'files_pending': thread_id in pending,
            'scope': 'Live research records and the research file directory; backups, exports, shared library, feedback and provider logs are separate.'}


def expired_trash(store, days=30, at=None):
    if days < 1:
        raise ValueError('Retention must be at least one day')
    cutoff = (at or datetime.now(timezone.utc)) - timedelta(days=days)
    with store.connect() as db:
        rows = db.execute('SELECT id,trashed_at FROM threads WHERE trashed_at IS NOT NULL').fetchall()
    return [r['id'] for r in rows if datetime.fromisoformat(r['trashed_at']) <= cutoff]
