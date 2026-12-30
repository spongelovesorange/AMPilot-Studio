"""Browser-owned workspaces with signed local checkpoints and expiring execution caches.

Only checkpoints produced by this server for this browser can be restored. This
keeps uploaded SQLite schemas and arbitrary filesystem paths out of the API.
"""
from __future__ import annotations
import hashlib
import hmac
import io
import os
import re
import secrets
import shutil
import sqlite3
import threading
import tempfile
import time
import zipfile
from datetime import datetime
from contextlib import contextmanager
from pathlib import Path
from fastapi import HTTPException
from runtime.project_paths import runtime_root

COOKIE = 'ampilot_guest'
SEED_MARKER = '.seeded-at'
MAX_BYTES = 256 * 1024 * 1024
IDLE_SECONDS = 15 * 60
_lock = threading.RLock()
_active = {}
_seen = {}


def enabled():
    return os.getenv('AMPILOT_AUTH_MODE', 'required') == 'guest'


def key():
    path = runtime_root() / 'guest-signing.key'
    with _lock:
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            with path.open('xb') as f:
                path.chmod(0o600)
                f.write(secrets.token_bytes(32))
        return path.read_bytes()


def signature(data):
    return hmac.new(key(), data, hashlib.sha256).digest()


def identity(token):
    if not token or not re.fullmatch(r'[a-f0-9]{32}\.[a-f0-9]{64}', token):
        return None
    ident, signed = token.split('.')
    if not hmac.compare_digest(signature(('guest:' + ident).encode()).hex(), signed):
        return None
    return {'id': ident, 'username': 'Guest', 'role': 'guest', 'workspace': ident}


def new_token():
    ident = secrets.token_hex(16)
    return ident + '.' + signature(('guest:' + ident).encode()).hex()


def path_for(user):
    return runtime_root().resolve() / 'guest-tmp' / user['id']


SEED = Path(__file__).resolve().parent.parent / 'resources' / 'seed_workspace'


def _graft(target):
    """Add the seeded thread to a workspace that already holds research of its own.

    Row by row through ATTACH, never by copying the file over theirs. INSERT OR IGNORE
    throughout, so running twice changes nothing and an id they already hold is left alone.
    """
    db = sqlite3.connect(target, timeout=60, isolation_level=None)
    try:
        db.execute("PRAGMA busy_timeout=60000")
        # Before ATTACH and before any transaction, or it does not take -- and with it on,
        # a child row copied ahead of its parent is refused. The seed is consistent once
        # every table is in; it is not consistent partway through.
        db.execute("PRAGMA foreign_keys=OFF")
        db.execute("ATTACH DATABASE ? AS seed", (str(SEED / 'studio.sqlite'),))
        try:
            here = {r[0] for r in db.execute(
                "SELECT name FROM main.sqlite_master WHERE type='table'")}
            virtual = [r[0] for r in db.execute(
                "SELECT name FROM main.sqlite_master WHERE type='table'"
                " AND sql LIKE 'CREATE VIRTUAL TABLE%'")]
            # A full-text index keeps shadow tables of its own. Copying their rows mixes two
            # indexes' internal ids and SQLite refuses the insert. Grafting into a real
            # workspace failed on exactly this, where a freshly created one had nothing in its
            # index to collide with. The index is therefore filled through the virtual table's
            # OWN column interface, below, inside this same transaction.
            #
            # It used to be left to INSERT INTO v(v) VALUES('rebuild') instead, which does
            # nothing for research_library_fts: that is a plain fts5(id UNINDEXED,title,body)
            # with no content= option, so its rows ARE its data and there is no content table
            # to rebuild them from. Measured on a copy of a real workspace: 733 library rows
            # arrived and the index held 0, so the worked example's whole library was there
            # and unsearchable. An IntegrityError had been traded for silence.
            shadow = {t for t in here for v in virtual if t == v or t.startswith(v + '_')}
            db.execute("BEGIN IMMEDIATE")
            try:
                tables = [r[0] for r in db.execute(
                    "SELECT name FROM seed.sqlite_master"
                    " WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
                seeded_tables = set(tables)
                for table in tables:
                    if table not in here or table in shadow:
                        continue
                    columns = {r[1] for r in db.execute('PRAGMA seed.table_info(' + table + ')')}
                    if columns != {r[1] for r in db.execute('PRAGMA main.table_info(' + table + ')')}:
                        continue  # A schema that has moved on is not worth guessing at.
                    names = ','.join(sorted(columns))
                    db.execute('INSERT OR IGNORE INTO main.' + table + '(' + names + ') '
                               'SELECT ' + names + ' FROM seed.' + table)
                # The search index, through the interface rather than the shadow tables, so
                # SQLite assigns its own internal ids and nothing collides. Delete-then-insert
                # by id is the same shape studio_store.py uses when it indexes one source, so
                # running this twice leaves the index as it was and a visitor's own entries,
                # which carry their own ids, are not touched.
                for name in virtual:
                    if name not in seeded_tables:
                        continue
                    columns = [r[1] for r in db.execute('PRAGMA seed.table_info(' + name + ')')]
                    if not columns or columns != [r[1] for r in db.execute(
                            'PRAGMA main.table_info(' + name + ')')]:
                        continue
                    names = ','.join(columns)
                    if 'id' in columns:
                        db.execute('DELETE FROM main.' + name +
                                   ' WHERE id IN (SELECT id FROM seed.' + name + ')')
                    db.execute('INSERT INTO main.' + name + '(' + names + ') '
                               'SELECT ' + names + ' FROM seed.' + name)
                db.execute("COMMIT")
            except Exception:
                try:
                    db.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
                raise
        finally:
            db.execute("DETACH DATABASE seed")
    finally:
        db.close()


def seed(path):
    """Give a brand-new browser the published worked example, as a real research thread.

    A guest workspace is its own SQLite file, so a visitor used to arrive at an empty list
    with nothing to look at. The read-only viewer shows a finished run but cannot be opened,
    stepped through or asked a question. This copies the example in as an ordinary thread:
    the progress bar, every saved document, figure, candidate table and sequence map, and a
    composer that carries straight on from it.

    It is THEIR copy. Asking a follow-up changes their workspace and no one else's, and the
    next visitor still gets the example as it was published.
    """
    if not (SEED / 'studio.sqlite').exists() or (path / SEED_MARKER).exists():
        # The marker means this workspace has had the example once. If the visitor threw it
        # away, that was their decision; it does not come back.
        return False
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (path / 'studio.sqlite').exists():
        # A browser that was here before the example existed, or that restored its own
        # checkpoint. Its research stays exactly as it is and the example is added beside it.
        _graft(path / 'studio.sqlite')
    else:
        staged = path / 'studio.sqlite.seeding'
        shutil.copyfile(SEED / 'studio.sqlite', staged)
        # Last, and by rename: a second tab that looks while the copy is running must not
        # find a half-written database and treat it as the workspace.
        staged.replace(path / 'studio.sqlite')
    files = SEED / 'studio-files'
    if files.is_dir():
        shutil.copytree(files, path / 'studio-files', dirs_exist_ok=True)
        # Only the published fixture has relative attachment paths. Resolve each
        # one against this guest's own copy, including on a graft into an older
        # workspace. Never retarget a visitor's existing absolute attachment.
        with sqlite3.connect(path / 'studio.sqlite') as db:
            for src in files.glob('thread_*/file_*'):
                if not src.is_file():
                    continue
                relative = src.relative_to(SEED)
                local = (path / relative).resolve()
                if not local.is_relative_to(path.resolve()):
                    raise ValueError('Unexpected example attachment path')
                db.execute('UPDATE attachments SET path=? WHERE thread_id=? AND path=?',
                           (str(local), src.parent.name, relative.as_posix()))
    # The example's own task timestamps are from the day it was recorded, and
    # `cleanup` reads MAX(updated) to decide a workspace is still in use. Without this
    # marker every seeded workspace looks permanently busy and guest-tmp never empties.
    # Only work done AFTER this line is the visitor's.
    try:
        with sqlite3.connect(path / 'studio.sqlite') as db:
            stamp = db.execute('SELECT MAX(updated) FROM tasks').fetchone()[0] or ''
    except sqlite3.Error:
        stamp = ''
    (path / SEED_MARKER).write_text(stamp)
    return True


@contextmanager
def lease(path):
    name = str(path)
    with _lock:
        _active[name] = _active.get(name, 0) + 1
        _seen[name] = time.time()
    try:
        yield
    finally:
        with _lock:
            _active[name] -= 1
            _seen[name] = time.time()


def seeded_at(path):
    try:
        return (path / SEED_MARKER).read_text()
    except OSError:
        return ''


def cleanup(force=False):
    from api.studio import _stores, _runners, _workspace_lock
    base = runtime_root().resolve() / 'guest-tmp'
    with _lock, _workspace_lock:
        for path in base.glob('*'):
            if not path.is_dir() or _active.get(str(path), 0):
                continue
            stamp = _seen.get(str(path))
            if stamp is None:
                # After restart there is no in-memory lease clock. An SQLite
                # write in an existing WAL need not change the directory time.
                stamp = path.stat().st_mtime
                for file in (path / "studio.sqlite", path / "studio.sqlite-wal"):
                    try:
                        stamp = max(stamp, file.stat().st_mtime)
                    except FileNotFoundError:
                        pass
            if not force and time.time() - stamp < IDLE_SECONDS:
                continue
            dbpath = str(path / 'studio.sqlite')
            store = _stores.get(dbpath)
            if store and not force:
                with store.connect() as db:
                    if db.execute("SELECT 1 FROM tasks WHERE status IN ('queued','running') LIMIT 1").fetchone():
                        continue
                    last = db.execute("SELECT MAX(updated) FROM tasks").fetchone()[0]
                    if last and last <= seeded_at(path):
                        last = None  # The example's own history, not this visitor's work.
                    if last and time.time() - datetime.fromisoformat(last).timestamp() < IDLE_SECONDS:
                        continue
            _stores.pop(dbpath, None)
            _runners.pop(dbpath, None)
            shutil.rmtree(path)
            _seen.pop(str(path), None)
            _active.pop(str(path), None)


def checkpoint(path, ident):
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as archive:
        source = sqlite3.connect(path / 'studio.sqlite')
        target = sqlite3.connect(':memory:')
        try:
            source.backup(target)
            archive.writestr('studio.sqlite', target.serialize())
        finally:
            target.close(); source.close()
        for item in sorted(path.rglob('*')):
            if item.is_file() and not item.is_symlink() and not item.name.startswith('studio.sqlite'):
                archive.write(item, str(item.relative_to(path)))
    data = out.getvalue()
    if len(data) > MAX_BYTES:
        raise HTTPException(413, 'This browser workspace is too large to save. Export and remove older research.')
    return signature(ident.encode() + data) + data


def restore(path, ident, data):
    if len(data) < 32 or len(data) > MAX_BYTES + 32 or not hmac.compare_digest(data[:32], signature(ident.encode() + data[32:])):
        raise HTTPException(400, 'The local checkpoint is invalid or belongs to another browser.')
    with zipfile.ZipFile(io.BytesIO(data[32:])) as archive:
        for item in archive.infolist():
            if Path(item.filename).is_absolute() or '..' in Path(item.filename).parts:
                raise HTTPException(400, 'Invalid checkpoint path.')
        # A failed disk write must not leave a half-restored database that the
        # next visit mistakes for a complete server cache.
        with tempfile.TemporaryDirectory(prefix='.restore-', dir=path.parent) as temporary:
            staged = Path(temporary) / 'workspace'
            staged.mkdir(mode=0o700)
            archive.extractall(staged)
            if path.exists():
                path.rmdir()  # Only the empty, not-yet-restored workspace is replaceable.
            os.replace(staged, path)
