"""Our MIC model on the QMAP benchmark, under QMAP's own protocol and its own metrics.

    PYTHONPATH=<dir holding qmap>:<dir holding its deps> \
        .venv/bin/python tools/measure_qmap_benchmark.py --data <dir with benchmark_split_*.json>

QMAP (Scientific Reports, 2026, doi:10.1038/s41598-026-56004-8, CC BY) is a homology-aware
benchmark for MIC and HC50 regression with five fixed test splits, published on Hugging Face
at `anthol42/qmap_benchmark_2025`. This runs our model the way the benchmark says to: for
each split, call `get_train_mask` on OUR training sequences, drop the ones it marks, refit on
what is left, and score with the benchmark's own `compute_metrics`.

**It replaced an approximation, and the approximation was wrong in BOTH directions.** Until
2026-10-16 this script could not reach `qmap` -- the docstring said the package "cannot be
installed on this machine", which was only ever true of `pip` -- so it substituted our own
80 % normalised-edit-similarity rule, applied in the opposite direction: it dropped THEIR
test peptides that were close to OUR training set, rather than dropping our training peptides
close to their test set. That is not a weaker version of the protocol, it is a different
experiment, and it erred both ways at once:

  * it trained on the peptides homologous to the test set, which flatters the model;
  * and it then scored only the test peptides UNLIKE its training data, which are the hard
    ones, on 14 % of the benchmark's E. coli column where the protocol reaches 34 %.

Those cancel to a degree nobody could have guessed, and in fact the old row came out LOWER:
E. coli PCC min/mean/max of 0.415 / 0.529 / 0.654 then against 0.466 / 0.571 / 0.654 under
the protocol. So the honest statement is not "the old number was too high", it is "the old
number was not a measurement of this" -- which is why the three defects below matter
individually rather than as a direction.

**1. The two exclusion rules are not variants of each other, and one strictly contains the
other.** The official mask is global identity under BLOSUM45 at threshold 0.6 with gap
penalties 5/1; ours was normalised edit similarity at 0.8. Of our 6,158
development+calibration peptides, per split:

    split              0      1      2      3      4
    official       1,399  1,523  1,766  1,510  1,684   (22.7 - 28.7 %)
    ours (strict)  1,177  1,310  1,496  1,260  1,379   (19.1 - 24.3 %)
    only official    222    213    270    250    305
    only ours          0      0      0      0      0

"Strict" because rapidfuzz's `score_cutoff` does not count a similarity of exactly 0.800 as a
hit, which is a boundary this repository has a separate finding about; under an inclusive
boundary split 0 reads 1,182 and 217 instead of 1,177 and 222. The last row is zero in all
of it -- 40 cells over five splits, four comparison sets and both boundaries.

The containment is an OBSERVATION over these five splits and nothing more. An earlier version
of this docstring claimed to prove it in general: that the engine normalises identity by the
longer sequence, the same denominator normalised edit similarity uses, and that an optimal
edit script of distance d must leave at least max_len - d identical columns, so
identity >= edit similarity for every pair. **That argument is wrong and is withdrawn.** It
conflates two different alignments: the path that minimises edit distance and the path that
maximises a BLOSUM45 score under gap penalties are chosen by different objectives, and how
many identical columns the first one keeps implies nothing about the second.

The refutation is a number this docstring already carried two sentences later. Of the 5,390
pairs on split 0 with edit similarity >= 0.8, the lowest global identity is 0.684. If
identity >= edit similarity held for every pair, no pair at edit similarity >= 0.8 could have
identity below 0.8, and that minimum could not exist. The measurement that was offered as
support was the disproof.

What survives is what was measured, and it is still the thing that matters here: across all
five splits and both sides of our own boundary, no peptide is excluded by our rule and kept
by theirs. The 0.684 figure also stands on its own -- every pair our rule catches is far from
their 0.6 threshold on this data -- which is why the containment holds here. It is not
guaranteed to hold on other data, and the official mask is called directly rather than
approximated, so nothing in the protocol below depends on the claim either way.

One caveat for anyone quoting 1,399 to the unit: the third-party engine is inconsistent
exactly at its own threshold. 46 peptides score 0.6000000238 and `compute_binary_mask`
excludes 44 of them while keeping 2, and asking for 0.6000001 instead drops the count from
1,399 to 1,355. Neither of the two kept peptides is in our rule's set, so the containment is
untouched.

**2. We scored a quantity the benchmark does not score.** Each target is a triple, and the
old script inferred it to be (min, max, mean) and reported a correlation against all three.
`qmap.benchmark.dataset.target.Target` names them (min_activity, max_activity, consensus),
and `compute_metrics` scores the CONSENSUS and nothing else -- confirmed by mutation rather
than by reading, in this script's own configuration so that it can be reproduced: split 0's
official arm, 2,802 scored readings, weighted-mean RMSE 0.8113867508977703. Overwriting every
min_activity and max_activity with -1e9 and 1e9 leaves that bit-identical; multiplying the
consensus by ten moves it to 1.5394594600828386 while the Pearson correlation barely moves at
all, 0.4732179315265384 to 0.47321793152653835, because a correlation does not notice a
positive rescaling of its target and a root-mean-square error does.

The old label was not a bad description of that third field. Of the 6,365 two-sided brackets
(min < max) among the 36,443 distinct (peptide, target) pairs in the five files, 58.3 % have
the third value at exactly (min + max) / 2 -- which is what a mean over two readings is. The
error was not the word "mean", it was treating all three numbers as candidate targets when
the benchmark only ever scores one of them.

On those 36,443 distinct pairs the third value lies inside [min, max] in 98.14 % of cases.
Of the 679 that fall outside, 48 are only floating-point representation noise -- rows like
(2.8, 2.8, 2.7999999999999994) -- so the real violation rate is 631, or 1.73 %. Of the 679,
565 (83.2 %) have min == max with a LARGER third value and 43 (6.3 %) have min == max with a
smaller one, which is the signature of min and max not having been recomputed from the same
record set as the consensus. Ten pairs have min > max outright, so the bracket is not even
always an interval -- and in nine of those ten the third value is still exactly the midpoint
of the two fields, e.g. (256.0, 50.0, 153.0), which reads as the first two fields having been
written in the wrong order rather than as a different convention. Counted per file rather than
deduplicated these are 63,907 triples, because the splits are homology-aware draws from one
pool and share peptides -- 9,541 pairwise id overlaps -- so the pooled figure counts many
peptides several times. The deduplicated set is the one quoted here.

**3. It silently converted D-amino acids to L.** The old `usable()` uppercased a sequence
before checking it against the 20-letter alphabet, and in this dataset lowercase means a
D-amino acid. So `rllrllrlll` and `kRkIaArArLvA` passed, and the probe was then built with
`sequence=entry["sequence"].upper()`, predicting them as their all-L twins. The filter
admitted 18, 20, 20, 10 and 17 such peptides on splits 0 to 4 -- 1.0 % to 2.4 % of what it
admitted -- and of those, 7, 4, 7, 6 and 4 distinct peptides survived the old script's
exact-sequence drop and 80 % identity exclusion to be scored, 42 peptide-species readings of
the 3,090 it scored in total (1.36 %). Both numbers are given because they answer different
questions and an earlier version of this docstring reported the first under the second's
name. Selection is now done by the benchmark's own filters, which know what the letters mean.

What no code can fix: **their test set and our training set are the same database.** Both are
DBAASP-derived, so what survives the mask is an external *curation* of a source we also use,
not an independent test set. The APEXgo panel in `tools/measure_external_panel.py` is the
independent one. And we score only the share of each split that is unmodified linear
L-peptide -- 34.4 % of the benchmark's E. coli readings, 3,933 of 11,442 -- while the
leaderboard's "Full" rows are on all of it. A different denominator is a different
measurement, so this is still not a leaderboard position.

**The two control arms, and why there are two.** `leakage` refits on everything, with no mask:
the gap to the official arm is what the overlap plus the lost training data were worth
together, and it is +0.207 weighted-mean Pearson. That number on its own cannot say which of
the two it measures, because the mask takes 23-29 % of our peptides away as well as the
homologous ones. So `size control` discards the same NUMBER of peptides, drawn at random
under a declared seed, three draws per split. It lands at +0.648 against the masked +0.476
and the unmasked +0.683, which splits the gap into **+0.172 from removing the homologues and
+0.035 from the smaller training set**, in that direction on every one of the five splits.
Without that arm the honest report would have been "+0.207, attribution unknown".

Two limits on that split, both in the direction that flatters it. The control matches the
peptide COUNT exactly and the READING count only to about 1.5 % -- 24,768 to 24,884 against
the masked arm's 24,508 on split 0, because the peptides the mask removes carry slightly
fewer readings each -- so the control is marginally stronger than a perfect match would be.
And it fixes ONE variable: it equalises how much data the model is fitted on and makes the
selection random rather than similarity-targeted, which is what makes the split mean
anything, but it does not equalise the target distribution or the training set's composition
in any other respect. So "+0.172 is the causal effect of homology" claims more than this
experiment delivers. What it delivers is that the drop is NOT explained by training-set size
alone, and that most of it survives removing the same amount of data at random.
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

sys.path.insert(0, "backend")

import numpy as np

from amp.measure.baselines import PER_READING_DROPPED, fit_baseline
from amp.measure.observations import MIC, Observation, load_observations
from amp.measure.splits import CALIBRATION, DEVELOPMENT, three_way
from amp.tools.organism_classes import organism_class

ALPHABET = set("ACDEFGHIKLMNPQRSTVWY")
# The two the leaderboard reports per species and the two our catalogue knows best. The
# benchmark's own weighted mean over every target is the headline; these are for continuity
# with the table this script used to print.
SPECIES = ("Escherichia coli", "Staphylococcus aureus")
LOG10_OF_2 = math.log10(2.0)
# Declared, not tuned: the same constant the measurement splits are frozen under.
SIZE_CONTROL_SEED = 20261015

MISSING_PACKAGE = """\
The QMAP benchmark package is not importable, so this measurement did not run and nothing
below should be attributed to the model.

It is a pip package, `qmap-benchmark`, and on a machine where pip works:

    pip install qmap-benchmark==0.1.1

Where pip does not work, the wheels can be fetched by hand onto PYTHONPATH -- the project's
own notes record doing exactly that, verifying each file against the sha256 PyPI reports:

    qmap_benchmark-0.1.1-cp311-cp311-macosx_11_0_arm64.whl
    plus huggingface_hub==0.34.3, hf-xet, filelock, fsspec, tqdm, texttable, igraph, leidenalg

The five split files come from Hugging Face, `anthol42/qmap_benchmark_2025`, as
benchmark_split_0.json .. benchmark_split_4.json, and are passed with --data.

ops/qmap-benchmark.lock pins every wheel and every split file with the sha256 this
measurement was actually run against, so what is reported here can be reproduced against the
same bytes rather than against whatever those names resolve to later, and
backend/amp/data/qmap_benchmark/per_split_metrics.json is the committed output of the run the
documentation quotes, with the protocol recorded beside it.
"""


def _probe(sequence: str, organism: str, identifier: str) -> Observation:
    """A single prediction request. No value is read from it; only the features are used."""
    return Observation(
        observation_id=identifier, peptide_id=identifier, sequence=sequence,
        endpoint="mic", channel="exact", value_um=1.0, low_um=1.0, high_um=1.0,
        organism=organism, strain="", organism_class=organism_class(organism),
        organism_group="bacteria", gram="", reported_value="", reported_unit="uM",
        converted=False, molecular_form_complete=True, source_context="qmap",
        source_databases=(), study_key="qmap")


def scorable_targets(datasets, minimum: int) -> tuple[list[str], int, int]:
    """Targets with at least `minimum` in-domain readings in EVERY split, and the coverage.

    Two reasons this set is fixed in advance rather than per split. The benchmark's own
    `compute_metrics` calls `scipy.stats.pearsonr` on whatever it is handed and raises on a
    property with a single reading, and 315 of the 315 targets include organisms measured
    once; and a correlation averaged over a target set that changes between splits is not an
    average of anything. `minimum` is 20 because that is the threshold this repository
    already declares for a scorable group in `splits.study_groups`, not a number tuned here.
    """
    counts: list[dict[str, int]] = []
    for dataset in datasets:
        here: dict[str, int] = {}
        for sample in dataset.samples:
            if not sample.sequence or set(sample.sequence) - ALPHABET:
                continue
            for name in sample.targets:
                here[name] = here.get(name, 0) + 1
        counts.append(here)
    every = set().union(*(set(c) for c in counts)) if counts else set()
    kept = sorted(name for name in every
                  if all(c.get(name, 0) >= minimum for c in counts))
    total = sum(sum(c.values()) for c in counts)
    covered = sum(c.get(name, 0) for c in counts for name in kept)
    return kept, covered, total


def _predictions_for(dataset, base, targets) -> tuple[list[dict], int, int]:
    """One dict per sample, in dataset order, as compute_metrics requires.

    An empty dict is a declined sample: compute_metrics gathers nothing for it rather than
    failing, and the count is reported so a reader knows the coverage.
    """
    wanted = set(targets)
    requests: list[tuple[int, str]] = []
    probes: list[Observation] = []
    declined = 0
    for index, sample in enumerate(dataset.samples):
        sequence = sample.sequence
        if not sequence or set(sequence) - ALPHABET:
            # Not our domain: a non-canonical residue, or a D-amino acid in lower case.
            declined += 1
            continue
        for name in sample.targets:
            if name not in wanted:
                continue
            requests.append((index, name))
            probes.append(_probe(sequence, name, f"qmap-{index}-{name}"))
    predictions: list[dict] = [{} for _ in range(len(dataset))]
    if probes:
        predicted = base.predict(probes)
        for (index, name), point in zip(requests, predicted):
            predictions[index][name] = point.mean * LOG10_OF_2
    return predictions, declined, len(probes)


def offset_decomposition(dataset, predictions, targets) -> dict:
    """Split the squared error into what a constant could fix and what it could not.

    A Pearson correlation near 0.48 beside an R2 near 0.00 is not a contradiction, it is a
    signature: the ordering carries information and the absolute level does not. This
    separates the two on the same predictions, with no refitting.

      r2                 POOLED over every scored reading, as predicted
      r2_after_offset    pooled, after adding the ONE constant that minimises squared error
      r2_ceiling         pooled pearson squared -- the most any affine rescaling could reach

    Pooled, and that word is load-bearing: the benchmark's own `r2` is the n-weighted mean of
    a separate r2 per target, which is a different quantity and will not match this one. On
    split 0 the benchmark reports +0.007 and the pooled figure is +0.047. Neither is wrong;
    they are two summaries, and mixing them would put two numbers under one name.

    NEITHER of the last two is a result. Both are fitted on the evaluation set, so they are
    an upper bound and a decomposition, not a score, and they are labelled that way wherever
    they are printed. What they are for: if r2_after_offset is far above r2, then the model's
    deficit on this corpus is an unknown laboratory offset rather than a wrong ordering --
    which is the premise the whole measurement method rests on, and the thing it asks a
    researcher for a handful of their own readings in order to fix.
    """
    wanted = set(targets)
    truth: list[float] = []
    predicted: list[float] = []
    for sample, prediction in zip(dataset.samples, predictions):
        for name, value in prediction.items():
            if name not in wanted or name not in sample.targets:
                continue
            consensus = sample.targets[name].consensus
            if consensus is None or consensus <= 0 or math.isnan(consensus):
                continue
            truth.append(math.log10(consensus))
            predicted.append(value)
    if len(truth) < 3:
        return {}
    y = np.asarray(truth, dtype=float)
    p = np.asarray(predicted, dtype=float)
    total = float(((y - y.mean()) ** 2).sum())
    if total <= 0:
        return {}
    raw = 1.0 - float(((y - p) ** 2).sum()) / total
    shift = float((y - p).mean())
    shifted = 1.0 - float(((y - (p + shift)) ** 2).sum()) / total
    correlation = float(np.corrcoef(y, p)[0, 1])
    return {"n": len(y), "r2": raw, "r2_after_offset": shifted,
            "r2_ceiling": correlation ** 2, "offset_log10": shift}


def _report(label: str, metrics: dict, scored: int, declined: int) -> dict:
    mean = metrics.get("mean")
    print(f"  {label}")
    print(f"    samples declined (outside our domain): {declined}   "
          f"target readings scored: {scored}")
    header = (f"      {'property':<26}{'n':>6}{'pearson':>10}{'spearman':>10}"
              f"{'r2':>8}{'rmse':>8}{'mae':>8}")
    print(header)
    for key in ("mean",) + SPECIES:
        metric = metrics.get(key)
        if metric is None:
            print(f"      {key:<26}{'--':>6}   not scored on this split")
            continue
        print(f"      {key:<26}{metric.n:>6}{metric.pearson:>+10.3f}"
              f"{metric.spearman:>+10.3f}{metric.r2:>+8.3f}{metric.rmse:>8.3f}"
              f"{metric.mae:>8.3f}")
    return {"pearson": mean.pearson, "spearman": mean.spearman, "r2": mean.r2,
            "rmse": mean.rmse, "mae": mean.mae, "n": mean.n} if mean else {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--data", required=True, help="directory with benchmark_split_*.json")
    parser.add_argument("--splits", default="0,1,2,3,4")
    parser.add_argument("--min-length", type=int, default=5)
    parser.add_argument("--max-length", type=int, default=80)
    parser.add_argument("--size-control-draws", type=int, default=3,
                        help="random same-size training subsets per split, to separate the "
                             "homology mask from the loss of training data it causes")
    parser.add_argument("--min-readings", type=int, default=20,
                        help="a target must have this many in-domain readings in EVERY "
                             "split to be scored (default 20, the threshold "
                             "splits.study_groups already declares)")
    parser.add_argument("--json", dest="json_path", default="",
                        help="also write the per-split metrics here")
    args = parser.parse_args()

    try:
        from qmap import DBAASPDataset
    except Exception as exc:
        print(MISSING_PACKAGE)
        print(f"(import failed: {type(exc).__name__}: {exc})")
        return 0

    root = Path(args.data)
    observations = load_observations(MIC)
    partition = three_way(observations)
    training = partition.select(observations, DEVELOPMENT)
    calibration = partition.select(observations, CALIBRATION)
    ours = sorted({o.sequence for o in training + calibration})
    print(f"our development + calibration peptides: {len(ours):,}")

    rng = np.random.default_rng(SIZE_CONTROL_SEED)
    unmasked = fit_baseline(PER_READING_DROPPED, training).calibrate(calibration)
    print(f"unmasked fit: {unmasked.treatment}, {unmasked.train_rows:,} training readings, "
          f"predictive sd {unmasked.sd:.3f}")

    wanted = [int(value) for value in args.splits.split(",")]
    loaded: dict[int, tuple[object, object]] = {}
    for number in wanted:
        path = root / f"benchmark_split_{number}.json"
        if not path.exists():
            print(f"\n=== split {number} === {path} is not here")
            continue
        full = DBAASPDataset(json.loads(path.read_text(encoding="utf-8")))
        # The benchmark's own filters decide what is in our domain -- they know that a
        # lowercase letter is a D-amino acid and that O and B are Ornithine and DAB.
        evaluation = (full
                      .with_canonical_only()
                      .with_l_aa_only()
                      .with_terminal_modification(False, False)
                      .with_bond([None])
                      .with_length_range(args.min_length, args.max_length))
        loaded[number] = (full, evaluation)
    if not loaded:
        print("no split file was found under --data")
        return 0

    targets, covered, total_readings = scorable_targets(
        [evaluation for _, evaluation in loaded.values()], args.min_readings)
    print(f"scorable targets (>= {args.min_readings} in-domain readings in every split): "
          f"{len(targets)} of "
          f"{len({n for _, ev in loaded.values() for s in ev.samples for n in s.targets})}, "
          f"covering {covered:,} of {total_readings:,} in-domain readings "
          f"({covered / max(total_readings, 1):.1%})")
    print("  " + ", ".join(targets))
    if not targets:
        print("no target clears the minimum; nothing to score")
        return 0

    collected: dict[str, list[dict]] = {"official": [], "leakage": [], "size_control": []}
    per_split: list[dict] = []
    for number, (full, evaluation) in loaded.items():
        # Masked against the FULL split, not the filtered subset: stricter than the protocol
        # requires, and it can only cost us training data.
        mask = np.asarray(full.get_train_mask(ours, show_progress=False), dtype=bool)
        allowed = {sequence for sequence, keep in zip(ours, mask) if keep}
        masked_training = [o for o in training if o.sequence in allowed]
        masked_calibration = [o for o in calibration if o.sequence in allowed]

        print(f"\n=== split {number} ===")
        print(f"  benchmark samples {len(full):,}   in our domain after their filters "
              f"{len(evaluation):,}")
        print(f"  official mask (blosum45, identity 0.6, gap 5/1): "
              f"{int((~mask).sum()):,} of our {len(ours):,} peptides excluded "
              f"({1 - mask.mean():.2%}), {int(mask.sum()):,} allowed")
        print(f"  refit on {len(masked_training):,} of {len(training):,} training readings "
              f"and {len(masked_calibration):,} of {len(calibration):,} calibration readings")
        if not evaluation or not masked_training or not masked_calibration:
            print("  nothing left to score on this split")
            continue

        masked = (fit_baseline(PER_READING_DROPPED, masked_training)
                  .calibrate(masked_calibration))
        row = {"split": number, "benchmark_samples": len(full),
               "in_domain": len(evaluation), "our_peptides": len(ours),
               "excluded_by_mask": int((~mask).sum())}
        # The masked model is handicapped twice over: it loses the peptides homologous to the
        # test set AND it is fitted on less data. Without separating those, "the leakage was
        # worth X" is really "leakage plus a smaller training set was worth X". So: draw
        # random subsets of our peptides of the SAME SIZE as the allowed set, refit, and see
        # how much of the gap survives when only the size changes.
        size_controls = []
        for draw in range(args.size_control_draws):
            keep = set(rng.choice(np.asarray(ours, dtype=object), size=int(mask.sum()),
                                  replace=False).tolist())
            control_training = [o for o in training if o.sequence in keep]
            control_calibration = [o for o in calibration if o.sequence in keep]
            if not control_training or not control_calibration:
                continue
            model = (fit_baseline(PER_READING_DROPPED, control_training)
                     .calibrate(control_calibration))
            predictions, _, _ = _predictions_for(evaluation, model, targets)
            metrics = evaluation.compute_metrics(predictions, log=True)
            if metrics.get("mean"):
                size_controls.append(metrics["mean"].pearson)
            print(f"      size control draw {draw + 1}: same peptide count "
                  f"({int(mask.sum()):,}) drawn at random, "
                  f"{len(control_training):,} training readings, weighted-mean pearson "
                  f"{metrics['mean'].pearson:+.3f}")
        if size_controls:
            row["size_control_pearson"] = statistics.fmean(size_controls)
            collected["size_control"].append({"pearson": statistics.fmean(size_controls)})
        for label, model in (("official (masked, refitted)", masked),
                             ("leakage control (no mask, NOT a result)", unmasked)):
            predictions, declined, scored = _predictions_for(evaluation, model, targets)
            metrics = evaluation.compute_metrics(predictions, log=True)
            summary = _report(label, metrics, scored, declined)
            key = "official" if label.startswith("official") else "leakage"
            pieces = offset_decomposition(evaluation, predictions, targets)
            if pieces:
                print(f"      pooled decomposition (NOT a result -- the offset and the "
                      f"ceiling are fitted on the evaluation set): pooled r2 "
                      f"{pieces['r2']:+.3f}"
                      f"  ->  after one oracle offset of {pieces['offset_log10']:+.3f} log10 "
                      f"{pieces['r2_after_offset']:+.3f}"
                      f"  ->  affine ceiling {pieces['r2_ceiling']:+.3f}")
                summary = {**summary, **{f"decomp_{k}": v for k, v in pieces.items()}}
            collected[key].append(summary)
            row[key] = summary
        per_split.append(row)

    print("\n=== across the splits that ran ===")
    if not collected["official"]:
        print("  no split produced a score")
        return 0
    print(f"  {'arm':<40}{'pearson':>18}{'spearman':>18}{'r2':>16}")
    for key, label in (("official", "official protocol"),
                       ("size_control", "same-size random subset (a control)"),
                       ("leakage", "leakage control (NOT a result)")):
        rows = collected[key]
        if not rows:
            continue
        line = f"  {label:<40}"
        for field, width in (("pearson", 18), ("spearman", 18), ("r2", 16)):
            values = [r[field] for r in rows if field in r]
            if not values:
                # The size-control arm records pearson only: it exists to answer one
                # question, and reporting a column it never measured would invent a number.
                line += f"{'--':>8}{'':<{width - 8}}"
                continue
            spread = (f" +/- {statistics.stdev(values):.3f}" if len(values) > 1 else "")
            line += f"{statistics.fmean(values):>+8.3f}{spread:<{width - 8}}"
        print(line)
    official = [r["pearson"] for r in collected["official"] if "pearson" in r]
    leaky = [r["pearson"] for r in collected["leakage"] if "pearson" in r]
    control = [r["pearson"] for r in collected["size_control"] if "pearson" in r]
    if official and leaky and len(official) == len(leaky):
        gaps = [a - b for a, b in zip(leaky, official)]
        print("\n  unmasked minus masked, per split, in weighted-mean pearson:\n    "
              + "  ".join(f"{g:+.3f}" for g in gaps)
              + f"   (mean {statistics.fmean(gaps):+.3f})")
        if control and len(control) == len(official):
            # The control holds the training-set SIZE fixed and changes only how the
            # peptides were chosen, so:
            #   official -> control  same count, homology-targeted removal vs random
            #                        => the effect of removing the HOMOLOGUES
            #   control  -> leaky    both keep homologues, different count
            #                        => the effect of the SIZE
            # Getting these two round the wrong way reverses the conclusion, and the first
            # version of this block did exactly that.
            from_homology = [c - o for c, o in zip(control, official)]
            from_size = [l - c for l, c in zip(leaky, control)]
            print(f"  of which removing the HOMOLOGUES accounts for     "
                  f"{statistics.fmean(from_homology):+.3f}")
            print(f"  and the smaller training set for                  "
                  f"{statistics.fmean(from_size):+.3f}")
            print("  The control is what makes that split mean anything: it discards the "
                  "same NUMBER of\n  peptides, chosen at random instead of by similarity to "
                  "the test set. Whatever it\n  recovers was never about homology; whatever "
                  "it does not recover was.")
        else:
            print("  NOT attributed: the same-size control did not run, so this gap mixes "
                  "the\n  homology overlap with the training data the mask removes.")

    print("\nNot a leaderboard entry even so: their test set and our training set are the "
          "same\ndatabase, so what survives the mask is an external CURATION of a source we "
          "also use.\nThe independent external panel is APEXgo -- tools/measure_external_"
          "panel.py.")

    if args.json_path:
        Path(args.json_path).write_text(json.dumps(per_split, indent=1), encoding="utf-8")
        print(f"wrote {args.json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
