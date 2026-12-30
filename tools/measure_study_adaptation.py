"""H2: is a handful of reference readings worth more than a single offset correction?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_study_adaptation.py
    ... --dimensions 1,2,3 --supports 0,1,3,5 --region development

A researcher in an unfamiliar laboratory offers a few measurements of their own. The question
is what to do with them, and the baseline to beat is not "nothing" -- it is the obvious thing:
average the residuals and shift every prediction by that one number.

The protocol, and the three things it is careful about:

  * **The support comes from other targets, never from the one being asked about.** Support
    readings are drawn from the study's OTHER organisms, and the query set is the study's
    most-measured target. So an improvement is transfer -- what this laboratory's readings on
    E. coli say about its readings on S. aureus -- and never the policy having been handed the
    answer. (The open setting, where a measurement may be taken on the decision target
    itself, is the acquisition question and lives in measure_acquisition_policies.py.)
  * **One query set for every support size.** The support pool is shuffled once and support
    sizes are its prefixes, so 0, 1, 3 and 5 are a curve over one evaluation set rather than
    four, and a larger support cannot be a luckier draw.
  * **Two decisions, scored separately.** Ranking a study's peptides and deciding which clear
    an absolute activity threshold are different questions, and the study's overall offset
    CANCELS in the first and IS the second. The method note says these cannot share one
    uncertainty number; this script reports both so that the difference is visible rather
    than asserted.

It does not replace production models. Optional receipts preserve the evaluation rows.
"""
import argparse
import collections
import json
import math
import random
import statistics
import sys
from pathlib import Path
import time

sys.path.insert(0, "backend")

import numpy as np

from amp.measure.adaptation import (StudyBasis, StudyModel, fit_prior, plug_in_offset,
                                    support_and_query)
from amp.measure.baselines import (PER_READING_DROPPED, Prediction, TREATMENTS,
                                   censored_log_score, fit_baseline, metrics)
from amp.measure.observations import (EXACT, MIC, WET_LAB_MEASURED,
                                      WET_LAB_MEASURED_OR_UNCLEAR, load_observations)
from amp.measure.replay import decision_target
from amp.measure.oracle import (loss_bounds, truncated_bounds, truncated_truth,
                                unidentified_pairs)
from amp.measure.splits import (CALIBRATION, CONFIRMATION, DEVELOPMENT, study_groups, three_way, check_fold_records,
                                fold_record, blocked_bootstrap,
                                component_of_study)

NONE = "none"
PLUG_IN = "plug_in_offset"


def variant_names(dimensions: list[int]) -> list[str]:
    return [NONE, PLUG_IN] + [f"bayes_r{d}" for d in dimensions]


def threshold_scores(predictions, query, truth, target, threshold_log2, probabilities,
                     bounds=None):
    """Probability error and undetermined share for the absolute-threshold decision.

    A candidate whose truncated value the record pins only to an interval, and whose interval
    STRADDLES the threshold, carries no label: the data does not say whether it is active.
    Scoring a model against the upper end there measures the imputation, so those candidates
    are excluded and counted under `truth_undetermined` instead.
    """
    actual, estimated = [], []
    excluded = 0
    for observation, probability in zip(query, probabilities):
        key = (observation.sequence, target)
        if key not in truth:
            continue
        low, high = (bounds or {}).get(key, (None, None))
        if low is not None and low <= threshold_log2 + 1e-9 < high - 1e-9:
            excluded += 1
            continue
        actual.append(1.0 if truth[key] <= threshold_log2 + 1e-9 else 0.0)
        estimated.append(probability)
    if not actual:
        return {"truth_undetermined": float(excluded)}
    actual_array = np.asarray(actual)
    estimated_array = np.asarray(estimated)
    called = (estimated_array >= 0.5).astype(float)
    return {
        "probability_error": float(np.mean(np.abs(estimated_array - actual_array))),
        "brier": float(np.mean((estimated_array - actual_array) ** 2)),
        "error_rate": float(np.mean(called != actual_array)),
        "undetermined_share": float(np.mean((estimated_array >= 0.2) & (estimated_array <= 0.8))),
        "truth_undetermined": float(excluded),
        "active_share": float(np.mean(actual_array)),
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--tier", default=WET_LAB_MEASURED,
                        choices=[WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR])
    parser.add_argument("--region", default=DEVELOPMENT, choices=[DEVELOPMENT, CONFIRMATION])
    parser.add_argument("--dimensions", default="1,2,3")
    parser.add_argument("--supports", default="0,1,3,5")
    parser.add_argument("--seeds", default="1,2,3")
    parser.add_argument("--threshold-um", type=float, default=8.0)
    parser.add_argument("--results", default="", help="Write per-study, seed and variant scores as JSON")
    parser.add_argument("--manifest", default="",
                        help="write one auditable record per fold: digests and the component "
                             "intersection between each fold's training rows and the study "
                             "it was scored against, which has to be zero")
    parser.add_argument("--max-studies", type=int, default=0,
                        help="stop after this many held-out studies (0 = all); for checking "
                             "a change without paying the whole run")
    parser.add_argument("--base", default=PER_READING_DROPPED, choices=list(TREATMENTS))
    args = parser.parse_args()
    dimensions = [int(value) for value in args.dimensions.split(",")]
    supports = [int(value) for value in args.supports.split(",")]
    seeds = [int(value) for value in args.seeds.split(",")]
    threshold_log2 = math.log2(args.threshold_um)
    variants = variant_names(dimensions)

    started = time.time()
    observations = load_observations(MIC, wet_lab_status=args.tier)
    partition = three_way(observations)
    region_rows = partition.select(observations, args.region)
    calibration_rows = partition.select(observations, CALIBRATION)
    training_rows = partition.select(observations, DEVELOPMENT)
    # The base model, the study basis and the prior are fitted INSIDE the study loop, each
    # time excluding the evaluated study's whole family-study component. Fitting them once
    # on the development region and then evaluating studies drawn from that same region --
    # which is what this tool did until 2026-10-15 -- means the query readings already
    # trained the model they are scored against, whatever the support/query split does. The
    # prior was never the problem (fit_prior reads the calibration region, which no
    # development study touches) but it is refitted anyway, because it is fitted THROUGH the
    # base model's residuals and has to match the fold's base.
    #
    # Cost: one forest per study per dimension instead of one in total. That is the price of
    # the measurement meaning what its heading says.
    def fit_fold(train_rows):
        fold_base = fit_baseline(args.base, train_rows).calibrate(calibration_rows)
        fold_bases, fold_priors = {}, {}
        for dimension in dimensions:
            basis = StudyBasis.fit(train_rows, dimension)
            fold_bases[dimension] = basis
            fold_priors[dimension] = fit_prior(calibration_rows, fold_base, basis)
        return fold_base, fold_bases, fold_priors

    print(f"tier {args.tier}   region {args.region}   base {args.base}")
    print(f"  per-fold refit: the evaluated study's components are excluded from the base "
          f"model, the basis and the prior")
    reference_base, reference_bases, reference_priors = fit_fold(training_rows)
    print(f"  reference fit on the whole region, for the prior scales only: "
          f"{reference_base.train_rows} training rows, predictive sd {reference_base.sd:.3f}")
    for dimension in dimensions:
        prior = reference_priors[dimension]
        print(f"  r = {dimension}: study offset sd {prior.intercept_sd:.3f}, slope sd "
              f"{prior.slope_sd:.3f}, within-study sigma {prior.sigma:.3f} "
              f"(repeat noise {prior.repeat_sigma:.3f}), from {prior.studies_used} studies, "
              f"{prior.notes['studies_with_a_slope']:.0f} slope fits")
        print(f"      contrast rank over the region's peptides: "
              f"{reference_bases[dimension].effective_rank(sorted({o.sequence for o in region_rows})[:600])}")
    print(f"  threshold {args.threshold_um:g} uM = {threshold_log2:.2f} log2")

    eligible = study_groups(observations, partition, args.region)
    if args.max_studies:
        eligible = eligible[:args.max_studies]
    print(f"  held-out studies {len(eligible)}   supports {supports}   seeds {seeds}")
    if args.region == CONFIRMATION:
        print("  *** sealed region. One unblinding. ***")

    # per (variant, support) -> list of per-(study, seed) metric dicts
    collected: dict[tuple[str, int], list[dict]] = collections.defaultdict(list)
    # truncated_truth picks the upper end of the interval a censored reading leaves open, so
    # the ranking loss and the threshold labels carry a declared sensitivity analysis. Size:
    unidentified: dict[str, float] = {}
    folds: list[dict] = []
    # 14 of the 30 studies share one family-study component, so excluding any of them
    # excludes all of them and their scores come from one model. Resampling studies treats
    # those 14 as 14 independent pieces of evidence; resampling components does not.
    study_components = component_of_study(observations, partition)
    gaps: list[float] = []
    for index, study in enumerate(eligible, start=1):
        rows = [o for o in region_rows if o.study_key == study]
        target = decision_target(rows)
        query = [o for o in rows if o.target_key == target]
        pool_rows = [o for o in rows if o.target_key != target]
        if len(query) < 5 or len(pool_rows) < max(supports):
            print(f"  [{index}/{len(eligible)}] {study}: skipped "
                  f"(query {len(query)}, pool {len(pool_rows)})")
            continue
        # Exclude the evaluated study's whole components, not just its rows: a peptide one
        # substitution away in another paper is the same leak by a longer route.
        held = {partition.component_of_peptide[o.sequence] for o in rows}
        fold_train = [o for o in training_rows
                      if partition.component_of_peptide[o.sequence] not in held]
        if len(fold_train) < 500:
            print(f"  [{index}/{len(eligible)}] {study}: skipped "
                  f"({len(fold_train)} training rows after excluding its components)")
            continue
        base, bases, priors = fit_fold(fold_train)
        folds.append(fold_record(study, partition=partition, training=fold_train,
                                 calibration=calibration_rows, held=rows,
                                 support=pool_rows, query=query))
        assert not ({o.sequence for o in fold_train} & {o.sequence for o in rows}), (
            "the fold's training rows still contain the evaluated study's peptides")
        open_intervals = unidentified_pairs(query, max(
            (o.log2_bounds()[0] if o.channel != EXACT else math.log2(o.value_um))
            for o in query))
        if open_intervals:
            unidentified[study] = max(open_intervals.values())
        ceiling = max(
            (o.log2_bounds()[0] if o.channel != EXACT else math.log2(o.value_um))
            for o in query)
        truth_bounds = truncated_bounds(query, ceiling)
        truth = truncated_truth(query, max(
            (o.log2_bounds()[0] if o.channel != EXACT else math.log2(o.value_um))
            for o in query))
        for seed in seeds:
            pool, _ = support_and_query(pool_rows, max_support=max(supports), seed=seed)
            for size in supports:
                support = pool[:size]
                for variant in variants:
                    if variant == NONE:
                        predictions = base.predict(query)
                        probabilities = [
                            float(0.5 * math.erfc(-(threshold_log2 - p.mean)
                                                  / (p.sd * math.sqrt(2.0))))
                            for p in predictions]
                    elif variant == PLUG_IN:
                        offset = plug_in_offset(base, support)
                        raw = base.predict(query)
                        predictions = [Prediction(mean=p.mean + offset, sd=p.sd) for p in raw]
                        probabilities = [
                            float(0.5 * math.erfc(-(threshold_log2 - p.mean)
                                                  / (p.sd * math.sqrt(2.0))))
                            for p in predictions]
                    else:
                        dimension = int(variant.split("_r")[1])
                        model = StudyModel.start(base, bases[dimension], priors[dimension],
                                                 nodes=10).observe_all(support)
                        predictions = model.predict(query)
                        # The same event as the other two arms, and it was not before.
                        # `grid.probability_below` sums posterior weight over LATENT MEANS
                        # below the threshold, while `none` and `plug_in` ask whether the
                        # NEXT READING falls below it -- two different random variables, with
                        # the adapted arm answering the easier question. It also read the
                        # 10-node Gauss-Hermite grid directly, which can only return ten
                        # distinct probabilities and exactly one of them (0.5) inside
                        # [0.2, 0.8], so the undetermined band was pinned by the node
                        # spacing rather than by what the readings established.
                        # `prediction.sd` is already sqrt(contrast variance + sigma^2): the
                        # predictive sd for one more reading from THIS study.
                        probabilities = [
                            float(0.5 * math.erfc(-(threshold_log2 - p.mean)
                                                  / (p.sd * math.sqrt(2.0))))
                            for p in predictions]
                        if size and dimension == max(dimensions):
                            reference = (bases[dimension].design(query[0].sequence)
                                         - bases[dimension].design(query[-1].sequence))
                            gaps.append(model.gaussian_gap(reference))
                    row = {"log_score": censored_log_score(predictions, query)}
                    exact = [(p, o) for p, o in zip(predictions, query) if o.channel == EXACT]
                    if exact:
                        row["mae_log2"] = float(np.mean([
                            abs(math.log2(o.value_um) - p.mean) for p, o in exact]))
                    row.update(threshold_scores(predictions, query, truth, target,
                                                threshold_log2, probabilities,
                                                bounds=truth_bounds))
                    # Simple regret of the ranking the posterior means imply.
                    order = sorted(range(len(query)),
                                   key=lambda i: predictions[i].mean)
                    chosen = query[order[0]]
                    values = [truth[(o.sequence, target)] for o in query
                              if (o.sequence, target) in truth]
                    if values and (chosen.sequence, target) in truth:
                        row["ranking_loss_log2"] = (truth[(chosen.sequence, target)]
                                                    - min(values))
                        (row["ranking_loss_lower_log2"],
                         row["ranking_loss_upper_log2"]) = loss_bounds(
                            truth_bounds, [(o.sequence, target) for o in query],
                            (chosen.sequence, target))
                    row["study"] = study
                    row["seed"] = seed
                    collected[(variant, size)].append(row)
        print(f"  [{index}/{len(eligible)}] {study:<18} query {len(query):3d} on "
              f"{target[:28]:<28} pool {len(pool_rows):3d}   {time.time() - started:5.0f}s")

    if args.results:
        Path(args.results).write_text(json.dumps({
            "schema": "ampilot.h2-replay.v1", "arguments": vars(args),
            "study_components": study_components,
            "rows": [dict(row, variant=variant, support=size)
                     for (variant, size), rows in collected.items() for row in rows],
        }, indent=2), encoding="utf-8")

    fields = ["log_score", "mae_log2", "probability_error", "brier", "error_rate",
              "undetermined_share", "ranking_loss_log2"]
    isolation = check_fold_records(folds)
    print(f"\n  fold isolation: {isolation['folds']} folds, "
          f"{isolation['distinct_training_digests']} distinct training sets, component "
          f"overlap with the scored study 0 in every one")
    if args.manifest:
        Path(args.manifest).write_text(json.dumps(
            {"tier": args.tier, "region": args.region, "base": args.base,
             "isolation": isolation, "folds": folds}, indent=1), encoding="utf-8")
        print(f"  wrote {args.manifest}")
    print(f"\n  truth identification: {len(unidentified)} of {len(eligible)} studies carry "
          f"a query pair the record does not pin down; widest interval "
          f"{max(unidentified.values(), default=0.0):.3f} log2. The ranking loss takes the "
          f"upper end of those intervals and is also reported as the interval the record "
          f"bounds; a threshold candidate whose interval straddles the threshold is excluded "
          f"from the error rates rather than labelled from the upper end.")
    print(f"\n=== means over held-out studies ({len(set(r['study'] for v in collected.values() for r in v))} studies) ===")
    # The bounded loss is a summary line rather than two more columns: it is the same
    # quantity as ranking_loss_log2 and only its WIDTH is news, so a table twice as wide
    # would hide the finding rather than report it.
    widths = [row["ranking_loss_upper_log2"] - row["ranking_loss_lower_log2"]
              for group in collected.values() for row in group
              if "ranking_loss_upper_log2" in row]
    excluded = sum(row.get("truth_undetermined", 0.0)
                   for group in collected.values() for row in group)
    if widths:
        print(f"  ranking loss bounds: the interval the record bounds is at most "
              f"{max(widths):.3f} log2 wide on any (study, variant, support) cell, mean "
              f"{sum(widths) / len(widths):.4f}; {excluded:.0f} query candidates were "
              f"excluded from the threshold rates for carrying no label the data supports")
    print(f"  {'variant':<14}{'k':>3}" + "".join(f"{field[:11]:>13}" for field in fields))
    for variant in variants:
        for size in supports:
            # No adaptation does not depend on the support size, so it is printed once.
            if variant == NONE and size != supports[0]:
                continue
            rows = collected[(variant, size)]
            if not rows:
                continue
            line = f"  {variant:<14}{size:>3}"
            for field in fields:
                values = [r[field] for r in rows if field in r and not math.isnan(r[field])]
                line += f"{statistics.fmean(values):>13.4f}" if values else f"{'-':>13}"
            print(line)

    print("\n=== paired contrasts over studies, bootstrap 95% CI ===")
    rng = random.Random(4321)

    def paired(high: tuple[str, int], low: tuple[str, int], field: str):
        by_study_high = collections.defaultdict(list)
        by_study_low = collections.defaultdict(list)
        for row in collected[high]:
            if field in row and not math.isnan(row[field]):
                by_study_high[row["study"]].append(row[field])
        for row in collected[low]:
            if field in row and not math.isnan(row[field]):
                by_study_low[row["study"]].append(row[field])
        shared = sorted(set(by_study_high) & set(by_study_low))
        deltas = [statistics.fmean(by_study_high[s]) - statistics.fmean(by_study_low[s])
                  for s in shared]
        if len(deltas) < 3:
            return None
        draws = sorted(statistics.fmean([deltas[rng.randrange(len(deltas))] for _ in deltas])
                       for _ in range(4000))
        _, block_lo, block_hi = blocked_bootstrap(
            deltas, [study_components.get(study, study) for study in shared], draws=4000)
        return (statistics.fmean(deltas), draws[100], draws[3899], block_lo, block_hi,
                sum(1 for d in deltas if d > 0), len(deltas))

    for field in ("log_score", "probability_error", "undetermined_share", "mae_log2",
                  "ranking_loss_log2"):
        print(f"\n  {field}")
        for size in supports:
            if size == 0:
                continue
            for variant in variants:
                if variant == NONE:
                    continue
                result = paired((variant, size), (NONE, 0), field)
                if result:
                    point, lo, hi, block_lo, block_hi, wins, n = result
                    print(f"    k={size} {variant:<12} - no adaptation      {point:+.4f}  "
                          f"95% CI [{lo:+.4f}, {hi:+.4f}]  "
                          f"{'YES' if lo > 0 or hi < 0 else 'no ':3s}  {wins}/{n}   "
                          f"by component [{block_lo:+.4f}, {block_hi:+.4f}] "
                          f"{'YES' if block_lo > 0 or block_hi < 0 else 'no'}")
            for variant in variants:
                if variant in (NONE, PLUG_IN):
                    continue
                result = paired((variant, size), (PLUG_IN, size), field)
                if result:
                    point, lo, hi, block_lo, block_hi, wins, n = result
                    print(f"    k={size} {variant:<12} - plug-in offset     {point:+.4f}  "
                          f"95% CI [{lo:+.4f}, {hi:+.4f}]  "
                          f"{'YES' if lo > 0 or hi < 0 else 'no ':3s}  {wins}/{n}   "
                          f"by component [{block_lo:+.4f}, {block_hi:+.4f}] "
                          f"{'YES' if block_lo > 0 or block_hi < 0 else 'no'}")

    finite_gaps = [value for value in gaps if math.isfinite(value)]
    if finite_gaps:
        print(f"\n=== the Gaussian approximation, after censored readings arrived ===")
        print(f"  variance ratio (closed form / integrated): mean "
              f"{statistics.fmean(finite_gaps):.4f}, min {min(finite_gaps):.4f}, max "
              f"{max(finite_gaps):.4f}, over {len(finite_gaps)} adapted studies "
              f"({len(gaps) - len(finite_gaps)} with a zero integrated variance, which is a "
              f"contrast the basis cannot express)")
        print("  1.0 means the two agree. The closed-form measurement value is computed from "
              "the\n  Gaussian posterior, so this is what that rests on.")
    print(f"\n{time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
