"""Run with AMPilot stopped. Back up runtime and environment separately."""
import hashlib
import json
import os
from pathlib import Path
import socket
import tarfile
from datetime import datetime, timezone

root = Path(__file__).resolve().parents[1]
os.umask(0o077)
with socket.socket() as probe:
    if probe.connect_ex(('127.0.0.1', 8765)) == 0:
        raise SystemExit('Stop AMPilot before backing up (port 8765 is listening).')
stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
dest = root.parent / 'AMPilot-backups' / stamp
dest.mkdir(mode=0o700, parents=True)
manifest = {}
for p in (root / '.amp_runtime').rglob('*'):
    if p.is_file() and 'guest-tmp' not in p.relative_to(root / '.amp_runtime').parts:
        h = hashlib.sha256()
        with p.open('rb') as f:
            for chunk in iter(lambda: f.read(8388608), b''): h.update(chunk)
        manifest[str(p.relative_to(root))] = h.hexdigest()
with tarfile.open(dest / 'runtime.tar.gz', 'x:gz') as archive:
    archive.add(root / '.amp_runtime', arcname='.amp_runtime',
                filter=lambda member: None if 'guest-tmp' in Path(member.name).parts else member)
with tarfile.open(dest / 'environment.tar.gz', 'x:gz') as archive:
    for name in ('.env', '.env.local'):
        if (root / name).exists(): archive.add(root / name, arcname=name)
(dest / 'manifest.json').write_text(json.dumps({'runtime_root':str(root / '.amp_runtime'), 'files':manifest}, indent=2))
print(dest)
