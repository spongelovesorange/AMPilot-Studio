# Constrained-decoding reports

Raw output of `prot_flow/scripts/run_constrained_decoding_benchmark.py` in **TC-SRF-AMP**,
which is this team's own generator but a separate open-source project under its own MIT
licence, run here as a subprocess. One file per seed.

They are committed here, rather than only in the generator's repository, because
`tools/measure_constrained_decoding.py` grades them with this repository's checker and a
test re-renders `docs/constrained_decoding.md` from them with `--check`. A generated
document whose input lives in another checkout cannot be checked.

Each file holds, per constraint set and per arm, the sequences that arm produced and what
it cost — and the generator's own residue-class table, so the grader can assert that both
sides mean the same thing by `cationic` instead of assuming it.

`product.json` is the other half and a different question. The seed files ask which way of
decoding produces admissible candidates; that one asks whether a researcher who states a
requirement gets candidates that satisfy it, by running
`studio.candidates.prepare_candidates` — the function behind the agent's tool — both ways on
the same request. A decoder that wins the comparison and is not reachable from the tool has
not changed anything for anyone. It is committed for the same reason as the others: the
product section of `docs/constrained_decoding.md` is rendered from it and `--check`ed.

It is deliberately NOT reproducible from its `--seed`, and that is a property of what it
measures: `prepare_candidates` draws a fresh seed for every chunk it runs, so each run of the
tool is a different sample. Making it reproducible would mean changing how the product
generates for a measurement's convenience. It runs each arm several times instead and the
file carries every draw.

These are sequences, not verdicts. Every admissibility judgement in
`docs/constrained_decoding.md` is made here by `amp.tools.sequence_constraints`, which
shares no code with the decoder that produced them. Nothing in these files is evidence of
activity; no peptide in them has been assayed.
