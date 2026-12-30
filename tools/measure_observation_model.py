"""H1: does keeping the reading beat keeping one number per peptide, on an unseen study?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_observation_model.py
    ... --tier measured_or_unclear      the declared wider tier
    ... --region confirmation           the sealed region; once, after the rest is frozen

Five treatments of the same readings at the same capacity -- minimum aggregation per peptide,
minimum aggregation per peptide-organism pair, one row per
reading with the censored rows dropped, with them written in as values, and with them as
bounds the fit may not cross. Every one is fitted on the same training readings, calibrated on
the same separate region, and scored the same way.

The unit of evaluation is a STUDY, held out whole: its sequence family and its paper both go
out of the training set, because a held-out peptide whose paper trained the model is not an
unseen research environment and neither is a held-out paper whose peptides are one
substitution from the training set. Leave-one-study-out over the region's eligible studies,
paired, with a bootstrap over studies.

The primary metric is the censored log predictive score, which is the only one every channel
can enter: a right-censored reading has no value to put in a mean absolute error, and an
evaluation that drops those rows scores every treatment on the subset that suits the
treatment which dropped them at training time.

This trains nothing into the repository and writes no artifact.
"""
import argparse
import collections
import json
from pathlib import Path
import math
import random
import statistics
import sys
import time

sys.path.insert(0, "backend")

from amp.measure.baselines import (DESCRIPTOR_FEATURES, EMBEDDING_FEATURES, ESTIMATORS,
                                   FOREST_ESTIMATOR, TREATMENTS, feature_source, fit_baseline,
                                   metrics)
from amp.measure.observations import (MIC, WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR,
                                      load_observations)
from amp.measure.splits import (CALIBRATION, CONFIRMATION, DEVELOPMENT, FROZEN_SEED,
                                SIMILARITY_THRESHOLD, blocked_bootstrap, check_fold_records,
                                component_of_study, fold_record, resplit_within,
                                study_groups, three_way)

PRIMARY = "log_score"
SECONDARY = ("mae_log2", "spearman", "within_one_dilution", "bound_satisfaction")


def bootstrap(deltas: list[float], seed: int = 97, draws: int = 4000) -> tuple[float, float, float]:
    if not deltas:
        return float("nan"), float("nan"), float("nan")
    rng = random.Random(seed)
    means = sorted(statistics.fmean([deltas[rng.randrange(len(deltas))] for _ in deltas])
                   for _ in range(draws))
    return (statistics.fmean(deltas), means[int(0.025 * draws)], means[int(0.975 * draws)])


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tier", default=WET_LAB_MEASURED,
                        choices=[WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR])
    parser.add_argument("--region", default=DEVELOPMENT, choices=[DEVELOPMENT, CONFIRMATION])
    parser.add_argument("--manifest", default="",
                        help="write one auditable record per leave-one-study-out fold to "
                             "this path: row counts, identity digests and the component "
                             "intersection between each fold's training rows and the study "
                             "it was scored against, which has to be zero")
    parser.add_argument("--max-studies", type=int, default=0,
                        help="stop after this many held-out studies (0 = all eligible)")
    parser.add_argument("--treatments", default=",".join(TREATMENTS))
    # The exclusion's boundary is strict: a pair scoring exactly 0.800 is not grouped,
    # because RapidFuzz turns the ratio into an integer distance bound. Reading the
    # threshold inclusively instead is the same rule as a cutoff of 0.7999 -- the longest
    # peptide in the table is 80 residues, so the closest a real pair can come to 0.80
    # from below is 1/80, and nothing lives in between. That makes this flag the way to
    # ask what the correction would cost: 0.7999 merges 207 more families (3,758, not
    # 3,965) and is the stricter exclusion. docs/claims_and_limits.md carries the result.
    # The partition is frozen at one seed, and that was the whole weakness of the first
    # version of this measurement: a paired bootstrap over held-out studies says how much
    # of the gain is study-to-study noise, and nothing at all about how much is the draw of
    # the split itself. Varying this re-splits the table, so it is allowed on the
    # development region -- which is provisional by construction -- and refused on the
    # sealed one, where a second split would be a second look.
    parser.add_argument("--partition-seed", type=int, default=None,
                        help="re-split the table under this seed instead of the frozen one "
                             "(development region only; it is a sensitivity check, and the "
                             "frozen partition is what the reported numbers are measured on)")
    parser.add_argument("--similarity-threshold", type=float, default=SIMILARITY_THRESHOLD,
                        help="normalised edit similarity for the family exclusion "
                             "(0.7999 reads the 0.80 boundary inclusively)")
    # The third axis, and the one section 9 owes a number on: what a peptide IS, as
    # numbers. Everything else -- estimator, splits, calibration region, scoring -- is held
    # where it already is, so a difference between these two columns is a difference in the
    # representation and in nothing else. The embeddings are produced by
    # tools/embed_sequences_esm2.py in the generator interpreter and read from disk here,
    # so both arms are fitted by the same scikit-learn.
    parser.add_argument("--features", default=DESCRIPTOR_FEATURES,
                        help=f"comma-separated: {DESCRIPTOR_FEATURES}, {EMBEDDING_FEATURES}")
    parser.add_argument("--embeddings", default="",
                        help="the .npz from tools/embed_sequences_esm2.py")
    parser.add_argument("--estimators", default=FOREST_ESTIMATOR,
                        help="comma-separated: forest, boosting. More than one compares them "
                             "on the same studies, the same splits and the same features.")
    args = parser.parse_args()
    wanted = [t for t in args.treatments.split(",") if t in TREATMENTS]
    estimators = [e for e in args.estimators.split(",") if e in ESTIMATORS] or [FOREST_ESTIMATOR]
    representations = [f for f in args.features.split(",")
                       if f in (DESCRIPTOR_FEATURES, EMBEDDING_FEATURES)] or [DESCRIPTOR_FEATURES]
    embeddings = {}
    if EMBEDDING_FEATURES in representations:
        if not args.embeddings:
            parser.error("--features embeddings needs --embeddings pointing at the .npz "
                         "written by tools/embed_sequences_esm2.py")
        import numpy as np
        cached = np.load(args.embeddings, allow_pickle=True)
        embeddings = {str(sequence): row for sequence, row
                      in zip(cached["sequences"], cached["embeddings"])}
        print(f"embeddings {len(embeddings):,} sequences x "
              f"{cached['embeddings'].shape[1]} columns   "
              f"{json.loads(str(cached['provenance']))['model']}")
    # Every (treatment, estimator, features) triple is its own column, so the table stays one
    # comparison per row and nothing is averaged across two different models.
    columns = [(treatment, estimator, representation) for treatment in wanted
               for estimator in estimators for representation in representations]

    def label_for(treatment, estimator, representation):
        name = treatment
        if len(estimators) > 1:
            name += f"+{estimator}"
        if len(representations) > 1:
            name += f"+{representation[:4]}"
        return name

    labels = {column: label_for(*column) for column in columns}

    # A re-draw is any partition that differs from the frozen one in EITHER argument. Both
    # re-partition the whole table, and refusing `--region confirmation` does not stop a
    # sealed peptide from being assigned to development by the next draw and then trained on:
    # tools/audit_sealed_membership.py measured 45-53% of the sealed region's observations
    # moving into a looked-at region at seeds 11/22/33, and up to 62% at threshold 0.7999.
    # So a re-draw is confined to the frozen development pool, which is already exposed.
    redrawing = (args.partition_seed is not None
                 or args.similarity_threshold != SIMILARITY_THRESHOLD
                 or args.tier != WET_LAB_MEASURED)
    if redrawing and args.region == CONFIRMATION:
        parser.error("the confirmation region is sealed under the frozen partition. "
                     "Re-splitting it and reading the result is a second unblinding, "
                     "which is the one thing the seal exists to prevent.")

    started = time.time()
    observations = load_observations(MIC, wet_lab_status=args.tier)
    protection = {}
    if redrawing:
        # The seal is defined on the measured tier, which is the list the frozen partition
        # was drawn on. Passing it separately is what stops `--tier` from redefining which
        # peptides count as sealed -- the widest of the three leaks, at 60% of the region.
        canonical = (observations if args.tier == WET_LAB_MEASURED
                     else load_observations(MIC, wet_lab_status=WET_LAB_MEASURED))
        observation_rows, partition, protection = resplit_within(
            observations, canonical=canonical,
            seed=args.partition_seed if args.partition_seed is not None else FROZEN_SEED,
            threshold=args.similarity_threshold)
    else:
        observation_rows, partition = observations, three_way(
            observations, threshold=args.similarity_threshold)
    region_rows = partition.select(observation_rows, args.region)
    calibration_rows = partition.select(observation_rows, CALIBRATION)
    eligible = study_groups(observation_rows, partition, args.region)
    if args.max_studies:
        eligible = eligible[:args.max_studies]

    from amp.measure.baselines import FOREST
    print(f"tier {args.tier}   region {args.region}   seed {partition.seed}   "
          f"similarity {args.similarity_threshold:.4f}   families "
          f"{len({*partition.family_of_peptide.values()})}")
    # On the record, because it changes the number. Treatment D refits to a 2e-3
    # tolerance, so forest parallelism moves the converged log score by about 0.007 --
    # the size of the differences this table reports. A run at anything but 1 is
    # exploratory, and the line above says which kind of run produced the table below.
    print(f"  forest n_jobs {FOREST['n_jobs']}"
          + ("" if FOREST["n_jobs"] == 1 else
             "   EXPLORATORY: parallel refitting perturbs treatment D by ~0.007; "
             "re-run at AMPILOT_MEASURE_FOREST_JOBS=1 before quoting anything"))
    if protection:
        print(f"  RE-DRAW, confined to the frozen development pool: "
              f"{protection['pool_observations']} observations / "
              f"{protection['pool_peptides']} peptides, with "
              f"{protection['sealed_peptides_excluded']} sealed peptides excluded before "
              f"the draw. Not comparable to the frozen run's absolute size: the calibration "
              f"slice comes out of this pool too.")
    print(f"  observations {len(observation_rows)}   region {len(region_rows)}   "
          f"calibration {len(calibration_rows)}")
    print(f"  held-out studies {len(eligible)}")
    print(f"  censored share: region {sum(1 for o in region_rows if o.is_censored) / max(len(region_rows), 1):.3%}")
    if args.region == CONFIRMATION:
        print("  *** this is the sealed region. One unblinding, and the result stands. ***")

    per_study: dict[str, dict[str, dict]] = {}
    folds: list[dict] = []
    for index, study in enumerate(eligible, start=1):
        held = [o for o in region_rows if o.study_key == study]
        components = {partition.component_of_peptide[o.sequence] for o in held}
        train = [o for o in region_rows
                 if partition.component_of_peptide[o.sequence] not in components]
        if len(train) < 500 or len(held) < 20:
            print(f"  [{index}/{len(eligible)}] {study}: skipped, {len(train)} train rows")
            continue
        folds.append(fold_record(study, partition=partition, training=train,
                                 calibration=calibration_rows, held=held))
        row = {}
        for treatment, estimator, representation in columns:
            # The whole chain inside the switch: `calibrate` and `predict` build features
            # too, and a fit on embeddings scored against descriptor-built rows would be
            # neither arm.
            with feature_source(representation, embeddings if representation ==
                                EMBEDDING_FEATURES else None):
                fitted = fit_baseline(treatment, train, estimator=estimator).calibrate(
                    calibration_rows)
                scored = metrics(fitted.predict(held), held)
            row[labels[(treatment, estimator, representation)]] = scored
        per_study[study] = row
        names = [labels[column] for column in columns]
        best = max(names, key=lambda name: row[name][PRIMARY])
        print(f"  [{index}/{len(eligible)}] {study:<18} readings {len(held):4d}  "
              + "  ".join(f"{name.split('_')[0]} {row[name][PRIMARY]:+.3f}" for name in names)
              + f"   best {best}   {time.time() - started:5.0f}s")

    if not per_study:
        raise SystemExit("no study could be held out")

    isolation = check_fold_records(folds)
    print(f"\n  fold isolation: {isolation['folds']} folds, "
          f"{isolation['distinct_training_digests']} distinct training sets, component "
          f"overlap with the scored study 0 in every one")
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(
            {"tier": args.tier, "region": args.region, "seed": partition.seed,
             "similarity_threshold": args.similarity_threshold,
             "isolation": isolation, "folds": folds}, indent=1), encoding="utf-8")
        print(f"  wrote {args.manifest}")

    print(f"\n=== per-treatment means over {len(per_study)} held-out studies ===")
    header = f"  {'treatment':<34}{'log score':>11}{'MAE log2':>10}{'rho':>8}" \
             f"{'within 1':>10}{'bound ok':>10}{'test rows':>11}"
    print(header)
    names = [labels[column] for column in columns]
    for treatment in names:
        rows = [per_study[s][treatment] for s in per_study]
        def mean(field, default=float("nan")):
            values = [r.get(field, default) for r in rows if r.get(field) is not None]
            values = [v for v in values if isinstance(v, (int, float)) and not math.isnan(v)]
            return statistics.fmean(values) if values else float("nan")
        print(f"  {treatment:<34}{mean(PRIMARY):>11.4f}{mean('mae_log2'):>10.3f}"
              f"{mean('spearman'):>8.3f}{mean('within_one_dilution'):>10.3f}"
              f"{mean('bound_satisfaction'):>10.3f}{mean('readings'):>11.0f}")

    # Two name collisions in one function, found the expensive way. This map was first built
    # before the fold loop, which binds `components` to the held-out study's own component
    # set and shadowed it, so the contrast block died on `set.get` after all thirty folds had
    # been fitted -- thirty minutes in, because the contrast block is the last thing to run.
    # Moving it here hit the second one: `rows` is rebound at the per-treatment table. The
    # observation list is now `observation_rows`, a name nothing else in main() touches.
    study_components = component_of_study(observation_rows, partition)
    print("\n=== paired contrasts over studies, bootstrap 95% CI ===")
    pairs = [(b, a) for a in names for b in names if names.index(b) > names.index(a)]
    for field in (PRIMARY,) + SECONDARY:
        shown = False
        for high, low in pairs:
            deltas, delta_groups = [], []
            for study in per_study:
                first = per_study[study][high].get(field)
                second = per_study[study][low].get(field)
                if first is None or second is None:
                    continue
                if isinstance(first, float) and (math.isnan(first) or math.isnan(second)):
                    continue
                deltas.append(float(first) - float(second))
                delta_groups.append(study_components.get(study, study))
            if not deltas:
                continue
            if not shown:
                print(f"\n  {field}  (higher is better except mae_log2)")
                shown = True
            point, lo, hi = bootstrap(deltas)
            # The same interval with the 14 studies of the largest family-study component
            # resampled as one block. They share a training set, so the study-level interval
            # above treats one model's noise as fourteen independent pieces of evidence.
            _, block_lo, block_hi = blocked_bootstrap(deltas, delta_groups)
            wins = sum(1 for d in deltas if d > 0)
            def short(name):
                # 'B_per_reading_censored_dropped+boosting' -> 'B+boosting'. Two columns of
                # the same treatment under different estimators both printed as 'B' before,
                # which made the contrast unreadable in exactly the comparison it was for.
                treatment, _, extra = name.partition('+')
                return treatment[0] + ('+' + extra if extra else '')

            print(f"    {short(high)} - {short(low)}   {point:+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  "
                  f"excludes zero: {'YES' if lo > 0 or hi < 0 else 'no':3s}  "
                  f"positive in {wins}/{len(deltas)}   "
                  f"by component [{block_lo:+.4f}, {block_hi:+.4f}] "
                  f"{'YES' if block_lo > 0 or block_hi < 0 else 'no'}")

    print(f"\n{time.time() - started:.0f}s")
    print(json.dumps({"tier": args.tier, "region": args.region,
                      "similarity_threshold": args.similarity_threshold,
                      "partition_seed": partition.seed,
                      "region_digest": partition.region_digest,
                      "redraw_protection": protection or None,
                      "studies": sorted(per_study), "columns": names}, indent=1))


if __name__ == "__main__":
    main()
