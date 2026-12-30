"""Bound launchd logs using copy/truncate; a few concurrent log bytes may be lost."""
from pathlib import Path
import shutil

root = Path(__file__).resolve().parents[1]
# Parenthesised: attribute access binds tighter than `/`, so this read
# `'AMPilot'.glob(...)` -- a method call on a string literal -- and the script raised
# AttributeError on its first line every time it ran.
for path in (Path.home() / 'Library' / 'Logs' / 'AMPilot').glob('*.log'):
    if path.stat().st_size < 10 * 1024 * 1024:
        continue
    for i in range(4, 0, -1):
        old = Path(str(path) + '.' + str(i))
        if old.exists(): old.replace(Path(str(path) + '.' + str(i + 1)))
    shutil.copyfile(path, str(path) + '.1')
    Path(str(path) + '.1').chmod(0o600)
    with path.open('r+b') as stream: stream.truncate(0)
