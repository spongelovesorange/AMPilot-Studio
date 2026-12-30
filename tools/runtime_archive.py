"""Private runtime backup/restore for a STOPPED service, including Docker volumes.

Restore accepts only a new/empty directory. Never restore over existing research.
Credentials/configuration outside the runtime must be backed up separately.
"""
from contextlib import closing
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import sqlite3
import tarfile
import tempfile


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def inventory(root):
    result = {}
    for p in sorted(root.rglob('*')):
        if p.is_symlink():
            raise ValueError('Runtime symlinks are not supported')
        if p.is_file():
            result[p.relative_to(root).as_posix()] = digest(p)
    return result


def check_sqlite(root):
    for p in root.rglob('*'):
        if p.is_file():
            with p.open('rb') as f:
                signature = f.read(16)
            if signature == b'SQLite format 3\x00':
                # Validate a copy: even read-only SQLite can update shared-memory
                # bookkeeping when WAL files exist. Never mutate the source backup.
                with tempfile.TemporaryDirectory() as d:
                    probe = Path(d) / 'database'
                    shutil.copy2(p, probe)
                    for suffix in ('-wal', '-shm'):
                        sidecar = Path(str(p) + suffix)
                        if sidecar.exists():
                            shutil.copy2(sidecar, Path(str(probe) + suffix))
                    with closing(sqlite3.connect(probe.as_uri() + '?mode=ro', uri=True)) as db:
                        if db.execute('PRAGMA integrity_check').fetchall() != [('ok',)]:
                            raise ValueError('SQLite integrity check failed')



def backup(root, archive):
    if not root.is_dir():
        raise ValueError('Runtime directory does not exist')
    if archive.resolve().is_relative_to(root.resolve()):
        raise ValueError('Archive must be outside runtime')
    before = inventory(root)
    check_sqlite(root)
    with tempfile.TemporaryDirectory() as d:
        manifest = Path(d) / 'manifest.json'
        manifest.write_text(json.dumps({'format': 'ampilot-runtime-v1', 'files': before}, indent=2))
        with archive.open('xb') as output:
            os.chmod(archive, 0o600)
            with tarfile.open(fileobj=output, mode='w:gz') as tar:
                tar.add(manifest, arcname='manifest.json')
                tar.add(root, arcname='runtime')
    if inventory(root) != before:
        archive.unlink()
        raise ValueError('Runtime changed during backup; stop all writers and retry')
    # Validate the archive itself before reporting success.
    with tempfile.TemporaryDirectory() as d:
        restore(Path(d) / 'runtime', archive)
    return {'files': len(before), 'sha256': digest(archive)}


def restore(root, archive):
    if root.is_symlink() or (root.exists() and any(root.iterdir())):
        raise ValueError('Restore requires an empty runtime; existing research is never overwritten')
    with tempfile.TemporaryDirectory() as d:
        stage = Path(d)
        with tarfile.open(archive, 'r:gz') as tar:
            names = set()
            for member in tar.getmembers():
                path = PurePosixPath(member.name)
                if (path.is_absolute() or '..' in path.parts or member.name in names
                        or not (member.isfile() or member.isdir())
                        or not path.parts or path.parts[0] not in ('runtime', 'manifest.json')):
                    raise ValueError('Unsafe archive member')
                names.add(member.name)
            tar.extractall(stage, filter='data')
        manifest = json.loads((stage / 'manifest.json').read_text())
        if manifest['format'] != 'ampilot-runtime-v1' or inventory(stage / 'runtime') != manifest['files']:
            raise ValueError('Backup checksum verification failed')
        check_sqlite(stage / 'runtime')
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        shutil.copytree(stage / 'runtime', root, dirs_exist_ok=True)
        if inventory(root) != manifest['files']:
            raise ValueError('Restored files differ')
        return {'files': len(manifest['files']), 'sqlite_integrity': 'passed'}


if __name__ == '__main__':
    os.umask(0o077)
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['backup', 'restore'])
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--archive', type=Path, required=True)
    a = p.parse_args()
    print(json.dumps(globals()[a.action](a.root.absolute(), a.archive.resolve())))
