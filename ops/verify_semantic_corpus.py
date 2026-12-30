#!/usr/bin/env python
"""Confirm the query-embedding service matches the imported corpus, end to end.

The 213,846 corpus vectors were produced by one specific model. Embedding a query
with a different one yields a plausible-looking ranking built from an unrelated
vector space -- worse than no semantic search at all, because nothing looks wrong.

The library already refuses a query vector of the wrong dimension or a non-unit
length, and checks the model name the service reports. Those catch a different
model; they cannot catch the same model configured with a different prefix or a
different pooling. So this also runs real queries and prints what comes back, for
a person to judge: the top passages must obviously be about the query.

    AMPILOT_EMBEDDING_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1 \
    AMPILOT_EMBEDDING_API_KEY=sk-... \
    .venv/bin/python ops/verify_semantic_corpus.py
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for path in (ROOT / "backend", ROOT / "packages" / "amp-select"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

# Queries whose answers a reader can judge without domain argument. The last two
# exist to test what lexical search cannot do: a synonym the corpus does not use,
# and a Chinese query against an English corpus.
PROBES = [
    ("cystic fibrosis Pseudomonas aeruginosa antimicrobial peptide", "the literal topic"),
    ("antimicrobial peptide activity under physiological salt", "a concept, not a phrase"),
    ("peptide that lyses red blood cells", "a synonym for hemolysis"),
    ("抗菌肽在痰液中的稳定性", "a Chinese query over an English corpus"),
]


def main() -> int:
    from amp.literature.semantic_corpus import EmbeddingUnavailable, SemanticCorpus, corpus_root, corpus_status

    status = corpus_status()
    print(f"corpus   : {status.get('chunk_count')} chunks · {status.get('document_count')} documents "
          f"· {status.get('dimensions')}d · {status.get('metric')}")
    print(f"model    : {status.get('embedding_model')}  (configured: {status.get('semantic_configured')})")
    if not os.getenv("AMPILOT_EMBEDDING_BASE_URL"):
        print("\nAMPILOT_EMBEDDING_BASE_URL is not set, so only keyword search can run.")
        return 2

    corpus = SemanticCorpus(corpus_root())
    failures = 0
    for query, why in PROBES:
        print(f"\n{'=' * 72}\n{query}\n  ({why})")
        started = time.monotonic()
        try:
            vector, receipt = corpus.embed_query(query)
        except EmbeddingUnavailable as exc:
            print(f"  REFUSED: {exc}")
            failures += 1
            continue
        scores = corpus.inner_products(vector)
        order = scores.argsort()[::-1][:5]
        print(f"  embedded in {time.monotonic() - started:.2f}s · model {receipt.get('model')} "
              f"· cached={receipt.get('cached')}")
        with corpus.connect() as db:
            for rank, row_id in enumerate(order, 1):
                row = db.execute("SELECT title, kind, text FROM chunks WHERE row_id=?", (int(row_id) + 1,)).fetchone()
                title = " ".join((row["title"] or "untitled").split())[:70] if row else "missing row"
                text = " ".join((row["text"] if row else "").split())[:130]
                print(f"  {rank}. cos={scores[row_id]:+.4f}  [{row['kind'] if row else '?'}] {title}")
                print(f"      {text}…")
        # A unit query against unit passages cannot exceed 1, and a real topical
        # match sits well above the noise floor of this corpus.
        if scores[order[0]] < 0.3:
            print("  ^ top score is low; check the prefix convention used at build time.")
            failures += 1

    print(f"\n{'=' * 72}")
    if failures:
        print(f"{failures} probe(s) need attention. Read the passages above before trusting semantic search.")
        return 1
    print("Every probe returned on-topic passages. Judge the text above; the numbers alone do not prove it.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
