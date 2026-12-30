"""Import an aligned, pre-embedded corpus without re-embedding or normalizing it."""
from __future__ import annotations
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import tempfile
import numpy as np

SCHEMA = 'ampilot_embedding_corpus_v1'
TYPES = ('paper', 'trial', 'patent', 'drug', 'gene', 'protein', 'protein_sequence')

def sha256(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()

def import_corpus(chunks: Path, vectors: Path, destination: Path, *, dimensions: int, embedding: dict, vector_format='raw_float32_le'):
    """Build immutable files off-path; publish only after validation succeeds.

    JSONL physical row i maps to vector row i. Empty/invalid rows are errors,
    never skipped. Missing optional metadata remains missing in original_json.
    """
    chunks, vectors, destination = map(Path, (chunks, vectors, destination))
    if destination.exists():
        raise ValueError('Destination already exists; import a new version instead of overwriting it.')
    if not isinstance(dimensions, int) or isinstance(dimensions, bool) or dimensions <= 0:
        raise ValueError('A positive embedding dimension is required.')
    if vector_format not in ('raw_float32_le', 'npy'):
        raise ValueError('Declare raw_float32_le or npy; do not infer a format silently.')
    destination.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix='.import-', dir=destination.parent))
    db = None
    try:
        db = sqlite3.connect(staging / 'corpus.sqlite')
        db.executescript('''
            CREATE TABLE chunks (row_id INTEGER PRIMARY KEY, chunk_id TEXT NOT NULL UNIQUE,
                doc_id TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, title TEXT NOT NULL,
                text TEXT NOT NULL, chunk_index INTEGER NOT NULL, n_chunks INTEGER NOT NULL,
                text_sha256 TEXT NOT NULL, original_json TEXT NOT NULL);
            CREATE INDEX chunks_document ON chunks(doc_id,chunk_index);
            CREATE INDEX chunks_kind ON chunks(kind,row_id);
            CREATE VIRTUAL TABLE corpus_fts USING fts5(title,text,content='chunks',content_rowid='row_id', tokenize='unicode61');
            CREATE TABLE metadata (key TEXT PRIMARY KEY,value TEXT NOT NULL);
        ''')
        counts, sources, docs, blank_titles = Counter(), Counter(), defaultdict(list), 0
        digest, lengths = hashlib.sha256(), []
        with chunks.open('rb') as stream:
            for i, raw in enumerate(stream):
                digest.update(raw)
                row = json.loads(raw)
                if not isinstance(row,dict): raise ValueError(f'JSON object required at row {i}')
                for key in ('chunk_id','doc_id','type','source','text'):
                    if not isinstance(row.get(key),str) or not row[key].strip():
                        raise ValueError(f'Invalid {key} at row {i}')
                if row['type'] not in TYPES: raise ValueError(f'Unknown document type at row {i}')
                ix, total = row.get('chunk_index'), row.get('n_chunks')
                if type(ix) is not int or type(total) is not int or not 0 <= ix < total:
                    raise ValueError(f'Invalid chunk positions at row {i}')
                if row.get('title') is not None and not isinstance(row['title'],str):
                    raise ValueError(f'Invalid title at row {i}')
                title = row.get('title') or ''
                blank_titles += not bool(title.strip())
                docs[row['doc_id']].append((ix,total)); counts[row['type']] += 1; sources[row['source']] += 1
                lengths.append(len(row['text']))
                db.execute('INSERT INTO chunks VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                    (i+1,row['chunk_id'],row['doc_id'],row['type'],row['source'],title,row['text'],ix,total,
                    hashlib.sha256(row['text'].encode()).hexdigest(),raw.decode().strip()))
        count = len(lengths)
        if not count: raise ValueError('Corpus is empty.')
        for doc, positions in docs.items():
            if any(n != len(positions) for _,n in positions) or sorted(x for x,_ in positions) != list(range(len(positions))):
                raise ValueError(f'Incomplete/duplicate chunk positions in {doc}')
        if vector_format == 'raw_float32_le':
            if vectors.stat().st_size != count * dimensions * 4:
                raise ValueError('Vector byte count does not match JSONL rows × dimensions × float32.')
            array = np.memmap(vectors,mode='r',dtype='<f4',shape=(count,dimensions))
        else:
            array = np.load(vectors,mmap_mode='r',allow_pickle=False)
            if array.shape != (count,dimensions) or array.dtype != np.dtype('<f4'):
                raise ValueError('NPY shape/dtype does not match float32 corpus rows and dimensions.')
        norm_min, norm_max = float('inf'),0.
        for start in range(0,count,4096):
            block = array[start:start+4096]
            norms = np.linalg.norm(block.astype(np.float64),axis=1)
            if not np.isfinite(block).all() or np.any(np.abs(norms-1)>1e-4):
                raise ValueError(f'Nonfinite or non-unit vectors at rows {start}:{start+len(block)}; data was not normalized or repaired.')
            norm_min, norm_max = min(norm_min,float(norms.min())),max(norm_max,float(norms.max()))
        db.execute("INSERT INTO corpus_fts(corpus_fts) VALUES ('rebuild')")
        manifest = {'schema':SCHEMA,'imported_at':datetime.now(timezone.utc).isoformat(),
            'chunk_count':count,'document_count':len(docs),'type_counts':dict(counts),'source_counts':dict(sources),
            'missing_title_chunks':blank_titles,'text_characters':{'min':min(lengths),'median':float(np.median(lengths)),'max':max(lengths)},
            'dimensions':dimensions,'dtype':'<f4','vector_format':vector_format,'metric':'inner_product',
            'already_l2_normalized':True,'normalization_applied':False,'norm_min':norm_min,'norm_max':norm_max,
            'chunks_sha256':digest.hexdigest(),'vectors_sha256':sha256(vectors),'vector_bytes':vectors.stat().st_size,
            'row_alignment':'Physical JSONL line i corresponds to vector row i; no sorting, skipping, deduplication or re-embedding.',
            'embedding':embedding,'input_files':{'chunks':str(chunks.resolve()),'vectors':str(vectors.resolve())}}
        db.execute('INSERT INTO metadata VALUES (?,?)',('manifest',json.dumps(manifest)))
        db.commit()
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok': raise ValueError('SQLite integrity failure')
        db.close(); db=None
        # Byte-for-byte copies keep the source snapshot, row order and vectors auditable.
        shutil.copyfile(chunks,staging/'chunks.jsonl')
        shutil.copyfile(vectors,staging/'embeddings.npy')
        if sha256(staging/'chunks.jsonl')!=manifest['chunks_sha256'] or sha256(staging/'embeddings.npy')!=manifest['vectors_sha256']:
            raise ValueError('Source changed while importing; refusing inconsistent corpus.')
        manifest['index_sha256'] = sha256(staging/'corpus.sqlite')
        (staging/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
        staging.rename(destination)
        return manifest
    except BaseException:
        if db is not None: db.close()
        shutil.rmtree(staging,ignore_errors=True)
        raise

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('chunks',type=Path);p.add_argument('vectors',type=Path);p.add_argument('destination',type=Path)
    p.add_argument('--dimensions',required=True,type=int);p.add_argument('--embedding-config',required=True,type=Path)
    p.add_argument('--vector-format',choices=['raw_float32_le','npy'],default='raw_float32_le')
    a=p.parse_args()
    print(json.dumps(import_corpus(a.chunks,a.vectors,a.destination,dimensions=a.dimensions,
        embedding=json.loads(a.embedding_config.read_text()),vector_format=a.vector_format),indent=2))
