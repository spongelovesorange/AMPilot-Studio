"""Restore a verified runtime at the original absolute path; leave service stopped."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import sqlite3
import tarfile
import tempfile
from datetime import datetime, timezone

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('backup', type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
backup = args.backup.resolve()
os.umask(0o077)
with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1', 8765)) == 0:
        raise SystemExit('Stop AMPilot before restoring (port 8765 is listening).')
manifest = json.loads((backup / 'manifest.json').read_text())
if manifest['runtime_root'] != str(root / '.amp_runtime'):
    raise SystemExit('Restore to the original runtime path so absolute attachment paths remain valid.')
staging = Path(tempfile.mkdtemp(prefix='restore-', dir=backup))
with tarfile.open(backup / 'runtime.tar.gz') as archive:
    for member in archive.getmembers():
        target = (staging / member.name).resolve()
        if not target.is_relative_to(staging / '.amp_runtime') or member.issym() or member.islnk():
            raise SystemExit('Unsafe runtime archive member; current runtime was not changed.')
    archive.extractall(staging, filter='data')
files = {str(p.relative_to(staging)) for p in (staging / '.amp_runtime').rglob('*') if p.is_file()}
if files != set(manifest['files']):
    raise SystemExit('Backup file inventory differs from its manifest; current runtime was not changed.')
for name, expected in manifest['files'].items():
    h = hashlib.sha256()
    with (staging / name).open('rb') as stream:
        for chunk in iter(lambda: stream.read(8388608), b''): h.update(chunk)
    if h.hexdigest() != expected:
        raise SystemExit('Backup checksum failed; current runtime was not changed: ' + name)
for p in (staging / '.amp_runtime').rglob('*.sqlite'):
    with sqlite3.connect(f'file:{p}?mode=ro', uri=True) as db:
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise SystemExit('Backup database integrity failed; current runtime was not changed.')
previous = staging / 'previous-runtime'
if (root / '.amp_runtime').exists(): (root / '.amp_runtime').rename(previous)
try:
    (staging / '.amp_runtime').rename(root / '.amp_runtime')
except BaseException:
    if previous.exists(): previous.rename(root / '.amp_runtime')
    raise
print('Runtime restored and verified:', root / '.amp_runtime')
print('Previous runtime retained at:', previous)
print('Service remains stopped. Private .env files were left unchanged.')
