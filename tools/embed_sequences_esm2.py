#!/usr/bin/env python3
"""Mean-pooled ESM2 embeddings for a list of peptides, written once and reused.

    .venv-generator/bin/python tools/embed_sequences_esm2.py \
        --sequences seqs.txt --out esm2_embeddings.npz

Why this is a separate step in a separate interpreter, and not a feature function.

The comparison it feeds -- 34 descriptors against a protein language model, under the
leave-one-study-out protocol -- has to differ in the FEATURES and in nothing else. Two
things would otherwise differ with them:

  * the interpreter. `torch` and `transformers` are pinned for the generator environment
    (`ops/generator-installed.lock`, Python 3.10), and `modlamp`, which the descriptor arm
    needs, is 3.11-only. Running one arm in each would compare two interpreters.
  * scikit-learn. The generator environment carries 1.5.1 and the measurement environment
    1.6.1. A forest fitted under two versions is two fits.

So this script does the only thing that needs 3.10 -- turn sequences into vectors -- and
writes them to disk. Both arms are then fitted in 3.11, by the same estimator, on the same
splits, with the same calibration and the same scoring. The feature matrix is the only
thing that changes.

Pooling: over the RESIDUE positions only. ESM2's tokenizer wraps each sequence in <cls> and
<eos>, and a mean taken over the raw attention mask includes both -- a constant pair of
vectors whose weight grows as the peptide gets shorter, which for a median length of 18 is
10% of the average. The slice here is `hidden[1:length+1]`, so a 12-mer and an 80-mer are
pooled the same way.

Offline by construction: `local_files_only=True`, and the weights are the ones already on
disk for the generator's fallback decoder. Nothing is downloaded and nothing is trained.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_WEIGHTS = ROOT / "models" / "esm2_t12_35M_UR50D"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--sequences", required=True, help="one peptide per line")
    parser.add_argument("--out", required=True, help="where to write the .npz")
    parser.add_argument("--weights", default=str(DEFAULT_WEIGHTS))
    parser.add_argument("--batch", type=int, default=64)
    args = parser.parse_args()

    import numpy as np
    import torch
    from transformers import AutoModel, AutoTokenizer

    sequences = [line.strip() for line in Path(args.sequences).read_text().splitlines()
                 if line.strip()]
    if not sequences:
        print("no sequences", file=sys.stderr)
        return 1

    started = time.time()
    tokenizer = AutoTokenizer.from_pretrained(args.weights, local_files_only=True)
    model = AutoModel.from_pretrained(args.weights, local_files_only=True)
    model.eval()
    torch.set_grad_enabled(False)
    print(f"loaded {args.weights} in {time.time() - started:.2f}s", file=sys.stderr)

    vectors = []
    for start in range(0, len(sequences), args.batch):
        chunk = sequences[start:start + args.batch]
        encoded = tokenizer(chunk, return_tensors="pt", padding=True)
        hidden = model(**encoded).last_hidden_state
        for row, sequence in enumerate(chunk):
            # Residues only: position 0 is <cls> and position len+1 is <eos>.
            vectors.append(hidden[row, 1:len(sequence) + 1].mean(dim=0).numpy())
        if start % (args.batch * 20) == 0:
            print(f"  {start + len(chunk):,}/{len(sequences):,}", file=sys.stderr)

    matrix = np.vstack(vectors).astype("float32")
    digest = hashlib.sha256("\n".join(sequences).encode()).hexdigest()[:16]
    np.savez_compressed(
        args.out, sequences=np.array(sequences, dtype=object), embeddings=matrix,
        provenance=json.dumps({
            "model": Path(args.weights).name,
            "pooling": "mean over residue positions, special tokens excluded",
            "dimensions": int(matrix.shape[1]),
            "sequence_count": len(sequences),
            "sequence_list_sha256_16": digest,
            "torch": torch.__version__,
            "transformers": __import__("transformers").__version__,
            "python": sys.version.split()[0],
        }))
    print(f"wrote {args.out}: {matrix.shape[0]:,} x {matrix.shape[1]} in "
          f"{time.time() - started:.1f}s", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
