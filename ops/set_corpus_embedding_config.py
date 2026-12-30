#!/usr/bin/env python
"""Record the verified embedding configuration in both copies of the manifest.

An imported corpus keeps its manifest twice: as manifest.json, and as a snapshot
inside corpus.sqlite. SemanticCorpus refuses to load unless every key present in
the snapshot matches the file, which is what stops a vector set from being quietly
re-described after import. The embedding block is the one part that is legitimately
filled in later -- it records which model produced the vectors, and it can only be
established after the fact -- so it has to be written to both copies together.

Editing manifest.json alone leaves the corpus unloadable. That is the check working,
not a bug, and this script is the supported way through it.

The sqlite snapshot cannot contain index_sha256 (hashing the file would change it),
so the order is: write the snapshot, re-hash corpus.sqlite, then write manifest.json.

    .venv/bin/python ops/set_corpus_embedding_config.py path/to/embedding.json
    .venv/bin/python ops/set_corpus_embedding_config.py --show
"""
from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = Path(__file__).resolve().parent.parent / 'data' / 'research_corpus'
REQUIRED = ('verified', 'model', 'query_prefix', 'document_prefix')


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1 << 20), b''):
            digest.update(block)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('config', type=Path, nargs='?', help='JSON file holding the embedding block')
    parser.add_argument('--corpus', type=Path, default=CORPUS)
    parser.add_argument('--show', action='store_true', help='print both copies and exit')
    args = parser.parse_args()

    manifest_path, index_path = args.corpus / 'manifest.json', args.corpus / 'corpus.sqlite'
    manifest = json.loads(manifest_path.read_text())
    db = sqlite3.connect(f'file:{index_path}?mode=ro', uri=True)
    snapshot = json.loads(db.execute("SELECT value FROM metadata WHERE key='manifest'").fetchone()[0])
    db.close()

    if args.show or not args.config:
        print('manifest.json   :', json.dumps(manifest.get('embedding'), ensure_ascii=False, indent=2))
        print('corpus.sqlite   :', json.dumps(snapshot.get('embedding'), ensure_ascii=False, indent=2))
        print('\nin agreement    :', manifest.get('embedding') == snapshot.get('embedding'))
        return 0 if manifest.get('embedding') == snapshot.get('embedding') else 1

    embedding = json.loads(args.config.read_text())
    missing = [key for key in REQUIRED if key not in embedding]
    if missing:
        raise SystemExit(f'The embedding config is missing required keys: {", ".join(missing)}')
    if embedding.get('verified') and not embedding.get('model'):
        raise SystemExit('A verified embedding config must name the model that produced the vectors.')

    # Only this one block may change. Anything else differing means the manifest and
    # the index describe different imports, and this script must not paper over that.
    divergent = [key for key, value in snapshot.items() if key != 'embedding' and manifest.get(key) != value]
    if divergent:
        raise SystemExit(f'manifest.json and corpus.sqlite disagree beyond the embedding block: {divergent}. '
                         'Re-import the corpus rather than editing it.')

    backup = index_path.with_suffix('.sqlite.bak')
    shutil.copy2(index_path, backup)
    print(f'index backed up to {backup.name}')
    snapshot['embedding'] = embedding
    write = sqlite3.connect(index_path)
    try:
        with write:
            write.execute("UPDATE metadata SET value=? WHERE key='manifest'",
                          (json.dumps(snapshot, ensure_ascii=False),))
    finally:
        write.close()

    manifest['embedding'] = embedding
    manifest['index_sha256'] = sha256(index_path)   # after the write, never before
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    print(f'embedding config written to both copies · index_sha256 {manifest["index_sha256"][:16]}…')

    sys.path.insert(0, str(ROOT / 'backend'))
    from amp.literature.semantic_corpus import SemanticCorpus
    corpus = SemanticCorpus(args.corpus)   # raises if the two copies still disagree
    print(f'corpus loads: {corpus.manifest["chunk_count"]} chunks · model {corpus.manifest["embedding"]["model"]}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
