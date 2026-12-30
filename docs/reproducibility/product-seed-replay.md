# Product seed and raw-output repair

The historical product wrapper replaced the requested seed on **every** chunk,
including the first. The old tool's statement that `--seed` fixed the first draw
was incorrect. Historical v1 product aggregates do not retain every original
candidate file. This repair cannot recover those runs or establish their exact
seed provenance; the historical 48/48, 35/48 and 0/48 counts remain historical
aggregates, not results of this new test.

## Current contract

`prepare_candidates(..., seed=0)` preserves zero. An explicit argument takes
precedence over `AEGIS_TC_SRF_SEED`; if neither is set, a random 32-bit base seed
is recorded. Chunk index i uses `(base_seed + i) % 2**32` (policy
`increment-mod-2^32-v1`). Specified seeds use the fixed chunk cap instead of the
wall-time budget. Unseeded interactive runs retain their time budget. Cancellation
and generator errors may interrupt either mode; they are not successful replays.
The optional seed is also exposed through the workbench tool schema.

Each call writes a local audit directory beneath its workspace's `studio-files`:
request, effective configuration, relevant source hashes, model fingerprints,
per-chunk inputs and outputs before product filtering, copies of generator JSON
files with SHA-256, and the final accepted sequence list. The manifest links the
audit files without sending raw sequences to the language model. Interrupted
calls may have inputs or raw chunks without a completed outcome. The measurement
tool v2 embeds the audit JSON files and final sequences in its exported report;
paths alone are insufficient for portable evidence. Local audit files need the
same backup/retention policy as the research workspace.

## Actual regression, 2026-10-19 (local date)

Using the installed checkpoint on this Mac mini, the real product wrapper was
called twice per arm with seed 0, count 8, and the `prompt_made_precise` request:
12–18 residues, no cysteine, charge +4 to +8, 4–10 cationic residues, hydrophobic
run at most 4. The old arm only receives the constraints its interface supports.

| Path | Raw draws per run | Chunks / effective seeds | Final sequences per run | Repeated raw and final sequence lists |
| --- | ---: | --- | ---: | --- |
| Constrained | 8 | 1 / [0] | 8 | identical, including order |
| Generate then filter | 13 | 2 / [0, 1] | 8 | identical, including order |

These are four new runs, not a repeat of all historical benchmark requests.
Timestamps, generated IDs and absolute paths differ and are intentionally retained.
The sequence equality check excludes those metadata fields. No wet experiment,
activity or safety result is implied. Cross-platform determinism and clean-machine
installation have not been verified by this test.

Run from the configured repository:

```sh
DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib .venv/bin/python \
  tools/verify_product_seed_replay.py --seed 0 --count 8 \
  --output-dir artifacts/my-product-seed-replay
```

The output directory must not already exist. The real checkpoint and the installed
TC-SRF Python environment are required; the audit archive does not include weights
or third-party pretrained assets. Those are described in the TC-SRF release record
and its fixed asset manifest. The raw `report.json` includes source fingerprints;
the downloadable archive includes the source snapshot, raw JSON and checksum manifest.

Validation: 26 focused seed/generation/checker tests passed. A further 66 existing
collaboration/science tests passed (two XML tests required the installed Homebrew
Expat library path). Real-model replay passed for both paths above. The full test
suite was not run.
