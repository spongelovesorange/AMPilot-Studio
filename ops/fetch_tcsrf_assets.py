"""Verify fixed TC-SRF inference assets; optionally download missing files anonymously."""
import argparse
import hashlib
import json
from pathlib import Path
import urllib.parse
import urllib.request


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(8 * 1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path, help='Extracted TC-SRF source root')
    parser.add_argument('--download', action='store_true')
    args = parser.parse_args()
    manifest = json.loads(Path(__file__).with_name('tcsrf-assets.lock.json').read_text())
    failed = []
    for item in manifest['assets']:
        path = args.root / item['path']
        if not path.is_file() and args.download:
            url = 'https://huggingface.co/{}/resolve/{}/{}'.format(
                manifest['repository'], manifest['revision'],
                urllib.parse.quote(item['path'], safe='/'))
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.name + '.part')
            try:
                with urllib.request.urlopen(url, timeout=120) as source, temporary.open('wb') as target:
                    for chunk in iter(lambda: source.read(8 * 1024 * 1024), b''):
                        target.write(chunk)
                if temporary.stat().st_size != item['size'] or digest(temporary) != item['sha256']:
                    raise ValueError('Downloaded asset failed SHA-256 verification: ' + item['path'])
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
        ok = path.is_file() and path.stat().st_size == item['size'] and digest(path) == item['sha256']
        print(('OK ' if ok else 'FAIL ') + item['path'])
        if not ok:
            failed.append(item['path'])
    return int(bool(failed))


if __name__ == '__main__':
    raise SystemExit(main())
