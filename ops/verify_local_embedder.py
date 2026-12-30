#!/usr/bin/env python
"""Prove a local embedding model is the same one the corpus was built with.

Semantic search is only meaningful when the query and the 213,846 stored passages
live in one vector space. Nothing about a wrong model looks wrong from the outside:
it returns a confident, well-ordered, unrelated ranking.

There is an offline way to settle it. Every stored vector has its passage text right
beside it in corpus.sqlite. Re-embed that exact text locally and take the cosine
against the stored row: the same model returns ~1.0, and anything else does not come
close. This needs no API key and no judgement call about whether a result "looks
on-topic".

It also settles what the query side must do. The vectors came from an external run,
so the text form used at build time -- passage alone, or title prepended, or an
instruction prefix -- is not recorded anywhere. Each candidate form is scored here,
and the winner is the convention query embedding has to follow.

    .venv-generator/bin/python ops/verify_local_embedder.py [--samples 12]
"""
from __future__ import annotations

import argparse
import json
import random
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CORPUS = ROOT / 'data' / 'research_corpus'
sys.path.insert(0, str(ROOT / 'ops'))

# Conventions a BGE-M3 pipeline plausibly used. bge-m3 itself is instruction-free,
# but wrappers add these, and a mismatch here quietly costs retrieval quality.
FORMS = {
    'text': lambda row: row['text'],
    'title + text': lambda row: f"{row['title']}\n{row['text']}",
    'title: text': lambda row: f"{row['title']}: {row['text']}",
    'passage: prefix': lambda row: f"passage: {row['text']}",
    'represent instruction': lambda row: f"Represent this document for retrieval: {row['text']}",
}
MATCH = 0.99      # Same model, same text, different arithmetic order: ~0.999+.
SUSPECT = 0.90    # Below this, no amount of prefix tuning will rescue it.


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--samples', type=int, default=12)
    parser.add_argument('--seed', type=int, default=20260920)
    args = parser.parse_args()

    import numpy as np
    from local_embedding_server import MODEL_ID, embed

    manifest = json.loads((CORPUS / 'manifest.json').read_text())
    rows_total, dimensions = manifest['chunk_count'], manifest['dimensions']
    vectors = np.memmap(CORPUS / 'embeddings.npy', dtype='<f4', mode='r', shape=(rows_total, dimensions))
    print(f"corpus   : {rows_total} vectors x {dimensions}d  (built as {manifest['embedding']['model']})")
    print(f"local    : {MODEL_ID}")

    db = sqlite3.connect(f'file:{CORPUS / "corpus.sqlite"}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    rng = random.Random(args.seed)
    # Spread the sample across the file: a contiguous block is all one source.
    row_ids = sorted(rng.sample(range(1, rows_total + 1), args.samples))
    sampled = [db.execute('SELECT row_id,kind,title,text FROM chunks WHERE row_id=?', (r,)).fetchone()
               for r in row_ids]
    db.close()

    stored = np.asarray(vectors[[row['row_id'] - 1 for row in sampled]], dtype=np.float64)
    print(f"sampled  : rows {row_ids[0]}…{row_ids[-1]} · kinds {sorted({r['kind'] for r in sampled})}\n")

    results = {}
    for label, render in FORMS.items():
        local = np.asarray(embed([render(row) for row in sampled]), dtype=np.float64)
        # Both sides are unit length, so the dot product is the cosine directly.
        cosines = (local * stored).sum(axis=1)
        results[label] = cosines
        print(f"  {label:<24} median {np.median(cosines):+.4f}   min {cosines.min():+.4f}   max {cosines.max():+.4f}")

    best = max(results, key=lambda label: float(np.median(results[label])))
    score = float(np.median(results[best]))
    print(f"\n{'=' * 72}")
    if score >= MATCH:
        print(f"MATCH. The local model reproduces the stored vectors under: {best}  (median {score:.4f})")
        print("Query embedding may use this corpus. Queries take no prefix under this convention."
              if best == 'text' else
              f"Passages were embedded as '{best}'; check whether the query side needs a matching prefix.")
        return 0
    if score >= SUSPECT:
        print(f"CLOSE BUT NOT EQUAL: best is {best} at {score:.4f}, under the {MATCH} bar.")
        print("Same family, different checkpoint or pooling. Do not serve this for queries yet.")
        return 1
    print(f"MISMATCH: best is {best} at only {score:.4f}.")
    print("This is not the model the corpus was built with. Serving it would return confident nonsense.")
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
