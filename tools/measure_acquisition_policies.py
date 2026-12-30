"""H3: from the same posterior, does choosing the measurement for the DECISION win?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_acquisition_policies.py
    ... --budget 5 --kinds ranking,threshold --pools all,other_targets --control shuffle

Nine policies, one posterior, one budget. The proposal weights each competitor by whether it
could still change the choice and scores a measurement by how much it would shrink the
uncertainty in that comparison. The eight it is measured against include the two that matter
most -- a greedy rule that measures whatever currently looks best, which the protein-UQ
benchmark (PLoS Comput Biol 2025) found beats Bayesian optimisation on several real tasks,
and a censoring-aware parameter information gain in the same single-step form, so the only
difference from the proposal is what it targets.

Every policy reads the same `StudyModel`, takes readings through the same `Oracle`, and is
charged the same way. A policy cannot see a value it has not paid for: the `Candidate` it
chooses from has no value field.

Two settings, because they are different questions:

    all             a measurement may be taken on the decision target itself. The realistic
                    allocation problem: 14 peptides, 5 wells, which wells?
    other_targets   the decision target is sealed, so a policy has to transfer from the
                    study's other organisms. No policy can measure the answer.

And a control, because a harness can produce a winner on its own: `--control shuffle` permutes
the study's readings among its own (peptide, target) pairs, keeping every marginal identical
and destroying the structure. A policy that still looks good there is reading the harness.
"""
import argparse
import collections
from dataclasses import asdict
import json
import math
import random
import statistics
import sys
from pathlib import Path
import time

sys.path.insert(0, "backend")

from amp.measure.adaptation import StudyBasis, fit_prior
from amp.measure.baselines import PER_READING_DROPPED, TREATMENTS, fit_baseline
from amp.measure.observations import (MIC, WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR,
                                      load_observations)
from amp.measure.oracle import planning_bounds
from amp.measure.policies import (CENSORED_BALD, GREEDY_MEAN, POLICIES, RANDOM, RANKING,
                                  TARGET_CONTRAST, THRESHOLD)
from amp.measure.replay import POOL_ALL, POOL_OTHER_TARGETS, replay_study
from amp.measure.splits import (CALIBRATION, CONFIRMATION, DEVELOPMENT, study_groups, three_way, check_fold_records,
                                fold_record, blocked_bootstrap,
                                component_of_study)

# `acceptable` and `found_the_best` are now the share of replays the record CLEARLY settles
# in the policy's favour, and the two `_undetermined` columns are the share it cannot settle
# because the loss interval straddles the criterion. The three shares sum to one, so a policy
# that looks worse than before may only have had its unsettled replays moved out of its
# favour rather than into it.
RANKING_FIELDS = ("loss_log2", "acceptable", "acceptable_undetermined",
                  "found_the_best", "found_the_best_undetermined", "margin_log2")
# Which fields get a paired contrast against the strong baselines. Named rather than taken
# as a prefix of RANKING_FIELDS, so adding a column to the table cannot silently remove one
# from the comparison.
CONTRASTED_FIELDS = ("loss_log2", "acceptable", "found_the_best")
THRESHOLD_FIELDS = ("error_rate", "balanced_error_rate", "mean_probability_error",
                    "undetermined_share")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tier", default=WET_LAB_MEASURED,
                        choices=[WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR])
    parser.add_argument("--region", default=DEVELOPMENT, choices=[DEVELOPMENT, CONFIRMATION])
    parser.add_argument("--budget", type=int, default=5)
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument("--kinds", default=f"{RANKING},{THRESHOLD}")
    parser.add_argument("--pools", default=f"{POOL_ALL},{POOL_OTHER_TARGETS}")
    parser.add_argument("--policies", default=",".join(POLICIES))
    parser.add_argument("--dimension", type=int, default=3)
    parser.add_argument("--threshold-um", type=float, default=8.0)
    parser.add_argument("--results", default="", help="Write every policy replay as JSON")
    parser.add_argument("--manifest", default="",
                        help="write one auditable record per replayed study: digests and the "
                             "component intersection between its fold's training rows and "
                             "the study itself, which has to be zero")
    parser.add_argument("--max-studies", type=int, default=0,
                        help="stop after this many replayed studies (0 = all)")
    parser.add_argument("--control", default="", choices=["", "shuffle"])
    parser.add_argument("--base", default=PER_READING_DROPPED, choices=list(TREATMENTS))
    args = parser.parse_args()
    seeds = [int(v) for v in args.seeds.split(",")]
    kinds = [v for v in args.kinds.split(",") if v in (RANKING, THRESHOLD)]
    pools = [v for v in args.pools.split(",") if v in (POOL_ALL, POOL_OTHER_TARGETS)]
    policies = [v for v in args.policies.split(",") if v in POLICIES]
    threshold_log2 = math.log2(args.threshold_um)

    started = time.time()
    observations = load_observations(MIC, wet_lab_status=args.tier)
    partition = three_way(observations)
    region_rows = partition.select(observations, args.region)
    calibration_rows = partition.select(observations, CALIBRATION)
    training_rows = partition.select(observations, DEVELOPMENT)
    # Fitted per study inside the loop, excluding the evaluated study's whole family-study
    # component. Fitting once on the development region and then replaying studies drawn
    # from that same region -- what this tool did until 2026-10-15 -- means every policy is
    # choosing measurements for a study the base model has already seen, which is the one
    # thing a measurement-planning experiment must not do. `planning_bounds` is refitted for
    # the same reason: it reads the training rows' doses, and the evaluated study's own
    # dose grid is exactly what a planner would not know in advance.
    def fit_fold(train_rows):
        fold_base = fit_baseline(args.base, train_rows).calibrate(calibration_rows)
        fold_basis = StudyBasis.fit(train_rows, args.dimension)
        return (fold_base, fold_basis, fit_prior(calibration_rows, fold_base, fold_basis),
                planning_bounds(train_rows))

    eligible = study_groups(observations, partition, args.region)
    if getattr(args, "max_studies", 0):
        eligible = eligible[:args.max_studies]
    reference_base, _, reference_prior, reference_bounds = fit_fold(training_rows)

    print(f"tier {args.tier}   region {args.region}   budget {args.budget}   r = {args.dimension}")
    print(f"  per-fold refit: base model, basis, prior and planning bounds all exclude the "
          f"replayed study's components")
    print(f"  reference fit on the whole region, for scale only -- base {args.base}: sd "
          f"{reference_base.sd:.3f};  study offset sd {reference_prior.intercept_sd:.3f}, "
          f"slope sd {reference_prior.slope_sd:.3f}, within-study sigma "
          f"{reference_prior.sigma:.3f}")
    print(f"  planning bounds for {len(reference_bounds)} keys; studies {len(eligible)}; "
          f"policies {len(policies)}; control {args.control or 'none'}")
    if args.region == CONFIRMATION:
        print("  *** sealed region. One unblinding. ***")

    results: dict[tuple[str, str, str], list] = collections.defaultdict(list)
    # The ranking loss is computed against truncated_truth, which picks the upper end of the
    # interval a censored reading leaves open. That is a declared choice and this is its size.
    unidentified: dict[str, float] = {}
    folds: list[dict] = []
    receipt_rows = []
    # Same correlation as H1 and H2: 14 of the 30 studies share one family-study component,
    # so their replays run against one model and a study-level bootstrap overstates how much
    # independent evidence there is.
    study_components = component_of_study(observations, partition)
    for index, study in enumerate(eligible, start=1):
        rows = [o for o in region_rows if o.study_key == study]
        held = {partition.component_of_peptide[o.sequence] for o in rows}
        fold_train = [o for o in training_rows
                      if partition.component_of_peptide[o.sequence] not in held]
        if len(fold_train) < 500:
            print(f"  [{index}/{len(eligible)}] {study}: skipped "
                  f"({len(fold_train)} training rows after excluding its components)")
            continue
        base, basis, prior, bounds = fit_fold(fold_train)
        folds.append(fold_record(study, partition=partition, training=fold_train,
                                 calibration=calibration_rows, held=rows))
        assert not ({o.sequence for o in fold_train} & {o.sequence for o in rows}), (
            "the fold's training rows still contain the replayed study's peptides")
        for kind in kinds:
            for pool in pools:
                for policy in policies:
                    for seed in seeds:
                        outcome = replay_study(
                            rows, base=base, basis=basis, prior=prior, policy=policy,
                            budget=args.budget, seed=seed, study=study, planning=bounds,
                            kind=kind, threshold_log2=threshold_log2, pool=pool,
                            shuffle_truth=args.control == "shuffle")
                        if not outcome.note:
                            results[(kind, pool, policy)].append(outcome)
                            receipt_rows.append(dict(asdict(outcome), seed=seed, pool=pool))
        print(f"  [{index}/{len(eligible)}] {study:<18} {time.time() - started:5.0f}s")
        unidentified[study] = max(
            (o.widest_unidentified_log2
             for group in results.values() for o in group if o.study == study),
            default=0.0)

    if args.results:
        Path(args.results).write_text(json.dumps({
            "schema": "ampilot.h3-replay.v1", "arguments": vars(args),
            "study_components": study_components,
            "rows": receipt_rows,
        }, indent=2), encoding="utf-8")

    for kind in kinds:
        fields = RANKING_FIELDS if kind == RANKING else THRESHOLD_FIELDS
        for pool in pools:
            rows_by_policy = {p: results[(kind, pool, p)] for p in policies
                              if results[(kind, pool, p)]}
            if not rows_by_policy:
                continue
            if (kind, pool) == (kinds[0], pools[0]):
                isolation = check_fold_records(folds)
                print(f"\n  fold isolation: {isolation['folds']} folds, "
                      f"{isolation['distinct_training_digests']} distinct training sets, "
                      f"component overlap with the replayed study 0 in every one")
                excluded = sum(outcome.truth_undetermined
                               for group in results.values() for outcome in group)
                widest = max((outcome.loss_upper_log2 - outcome.loss_lower_log2
                              for group in results.values() for outcome in group
                              if math.isfinite(outcome.loss_upper_log2)
                              and math.isfinite(outcome.loss_lower_log2)), default=0.0)
                print(f"  loss bounds: loss_log2 below is the point imputation; the interval "
                      f"the record bounds is at most {widest:.3f} log2 wide on any replay, "
                      f"and {excluded} threshold candidates were excluded for carrying no "
                      f"label the data supports")
                if args.manifest:
                    Path(args.manifest).write_text(json.dumps(
                        {"tier": args.tier, "region": args.region, "budget": args.budget,
                         "isolation": isolation, "folds": folds}, indent=1),
                        encoding="utf-8")
                    print(f"  wrote {args.manifest}")
                open_studies = {k: v for k, v in unidentified.items() if v > 0}
                print(f"\n  truth identification: {len(open_studies)} of "
                      f"{len(unidentified)} studies carry a decision-target pair the record "
                      f"does not pin down; widest interval "
                      f"{max(open_studies.values(), default=0.0):.3f} log2. The loss below "
                      f"takes the upper end of those intervals, which is the pessimistic "
                      f"choice for a policy that recommends such a candidate.")
            print(f"\n=== {kind} decision, reference pool = {pool} ===")
            # Not field[:13]: "found_the_best" is 14 characters, so it and
            # "found_the_best_undetermined" both truncated to "found_the_bes" and the table
            # had two columns with the same name. The suffix is what distinguishes them, so
            # it is the suffix that has to survive.
            def heading(field: str) -> str:
                if len(field) <= 13:
                    return field
                return field[:5] + ".." + field[-6:]

            print(f"  {'policy':<26}{'replays':>8}" +
                  "".join(f"{heading(field):>15}" for field in fields)
                  + f"{'censored':>10}")
            for policy, rows in rows_by_policy.items():
                line = f"  {policy:<26}{len(rows):>8}"
                for field in fields:
                    values = [float(getattr(r, field)) for r in rows
                              if not math.isnan(float(getattr(r, field)))
                              and math.isfinite(float(getattr(r, field)))]
                    line += f"{statistics.fmean(values):>15.4f}" if values else f"{'-':>15}"
                line += f"{statistics.fmean([r.censored_reveals for r in rows]):>10.2f}"
                print(line)

            print(f"\n  paired over studies against the strong baselines:")
            rng = random.Random(991)
            for reference in (RANDOM, GREEDY_MEAN, CENSORED_BALD):
                if reference not in rows_by_policy:
                    continue
                # Named, not sliced. `fields[:3]` used to mean loss/acceptable/found_the_best
                # and silently became loss/acceptable/acceptable_undetermined the moment a
                # column was inserted, dropping found_the_best's paired contrast with no
                # error. A positional slice over a list someone will extend is a trap.
                for field in CONTRASTED_FIELDS:
                    for policy in policies:
                        if policy == reference or policy not in rows_by_policy:
                            continue
                        by_study_a = collections.defaultdict(list)
                        by_study_b = collections.defaultdict(list)
                        for row in rows_by_policy[policy]:
                            value = float(getattr(row, field))
                            if math.isfinite(value):
                                by_study_a[row.study].append(value)
                        for row in rows_by_policy[reference]:
                            value = float(getattr(row, field))
                            if math.isfinite(value):
                                by_study_b[row.study].append(value)
                        shared = sorted(set(by_study_a) & set(by_study_b))
                        deltas = [statistics.fmean(by_study_a[s]) - statistics.fmean(by_study_b[s])
                                  for s in shared]
                        if len(deltas) < 3:
                            continue
                        draws = sorted(
                            statistics.fmean([deltas[rng.randrange(len(deltas))]
                                              for _ in deltas]) for _ in range(3000))
                        lo, hi = draws[75], draws[2924]
                        _, block_lo, block_hi = blocked_bootstrap(
                            deltas,
                            [study_components.get(study, study) for study in shared],
                            draws=3000)
                        point = statistics.fmean(deltas)
                        if policy != TARGET_CONTRAST and abs(point) < 1e-9:
                            continue
                        print(f"    {field:<24} {policy:<26} - {reference:<22} "
                              f"{point:+.4f} [{lo:+.4f}, {hi:+.4f}] "
                              f"{'YES' if lo > 0 or hi < 0 else 'no ':3s} "
                              f"{sum(1 for d in deltas if d > 0)}/{len(deltas)}  "
                              f"by component [{block_lo:+.4f}, {block_hi:+.4f}] "
                              f"{'YES' if block_lo > 0 or block_hi < 0 else 'no'}")

    print(f"\n{time.time() - started:.0f}s")
    print("`acceptable` and `found_the_best` are the share of replays whose WHOLE loss "
          "interval satisfies the criterion; the two _undetermined columns are the share the "
          "record cannot settle because the interval straddles it, and clearly-failed is the "
          "remainder, so the three sum to one. They were computed from the point imputation "
          "until 2026-10-15, which reported a verdict the readings do not support.")
    print("Lower is better for loss_log2, error_rate, balanced_error_rate, "
          "mean_probability_error, undetermined_share and the two _undetermined columns "
          "(a share the record cannot settle is not a good outcome, it is an absent one)."
          "\nHigher is better for acceptable, "
          "found_the_best and margin_log2.")


if __name__ == "__main__":
    main()
