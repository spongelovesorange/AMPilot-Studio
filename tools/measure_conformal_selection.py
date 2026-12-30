"""Does the FDR procedure control what people think it controls?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_conformal_selection.py

A reproduction of conformal selection (Jin & Candès, JMLR 24(244), 2023) on this catalogue,
and a measurement of the thing the guarantee does NOT say.

The claim people reach for is "at most 20% of this list is wrong". The claim the procedure
makes is that the EXPECTED proportion of false discoveries, over repeated draws, is at most
q. Those are different, and the difference is measurable: this script runs the procedure 400
times on random splits of one pool and prints the whole distribution of the realised
proportion, not its mean.

Exchangeability is arranged rather than assumed. A single pool of peptides is split at random
into calibration and test on every repeat, which is the one arrangement in which calibration
and test points are exchangeable by construction. That is also the honest limit of the
exercise: a held-out STUDY is not exchangeable with the calibration set, because its readings
share a laboratory, and a designed peptide is not exchangeable with a measured catalogue at
all. Neither of those is what is being run here, and no result here transfers to them.

Trains nothing into the repository and writes no artifact.
"""
import argparse
import math
import random
import statistics
import sys

sys.path.insert(0, "backend")

import numpy as np

from amp.measure.baselines import PER_READING_DROPPED, fit_baseline
from amp.measure.observations import EXACT, MIC, load_observations
from amp.measure.selection import (realised_false_discovery_proportion, select)
from amp.measure.splits import CALIBRATION, DEVELOPMENT, three_way


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--q", type=float, default=0.2)
    parser.add_argument("--threshold-um", type=float, default=8.0)
    parser.add_argument("--repeats", type=int, default=400)
    parser.add_argument("--calibration-fraction", type=float, default=0.5)
    parser.add_argument("--test-size", type=int, default=0,
                        help="cap the test set, which is where the realised proportion stops "
                             "concentrating and starts behaving like the random quantity it is")
    args = parser.parse_args()
    threshold_log2 = math.log2(args.threshold_um)

    observations = load_observations(MIC)
    if not observations:
        raise SystemExit("the AMP catalogue is not built")
    partition = three_way(observations)
    development = partition.select(observations, DEVELOPMENT)
    pool_rows = [o for o in partition.select(observations, CALIBRATION) if o.channel == EXACT]
    base = fit_baseline(PER_READING_DROPPED, development).calibrate(pool_rows)

    # One reading per peptide and target, so the pool holds distinct units rather than
    # repeats of the same well, and a random split cannot put a reading on both sides.
    seen: set[tuple[str, str]] = set()
    pool = []
    for observation in pool_rows:
        key = (observation.sequence, observation.target_key)
        if key in seen:
            continue
        seen.add(key)
        pool.append(observation)
    scores = {id(o): p.mean for o, p in zip(pool, base.predict(pool))}
    truth = {id(o): math.log2(o.value_um) <= threshold_log2 for o in pool}
    actives = sum(truth.values())
    print(f"pool {len(pool)} readings, {actives} at or below {args.threshold_um:g} uM "
          f"({actives / len(pool):.1%}), scored by {base.treatment}")
    print(f"q = {args.q}, {args.repeats} random calibration/test splits at "
          f"{args.calibration_fraction:.0%}")

    rng = random.Random(20261015)
    proportions, sizes, empties, powers = [], [], 0, []
    for _ in range(args.repeats):
        shuffled = list(pool)
        rng.shuffle(shuffled)
        cut = int(len(shuffled) * args.calibration_fraction)
        calibration, test = shuffled[:cut], shuffled[cut:]
        if args.test_size:
            test = test[:args.test_size]
        calibration_scores = [scores[id(o)] for o in calibration]
        calibration_null = [not truth[id(o)] for o in calibration]
        test_scores = [scores[id(o)] for o in test]
        test_null = [not truth[id(o)] for o in test]
        outcome = select(calibration_scores, calibration_null, test_scores, q=args.q)
        proportions.append(realised_false_discovery_proportion(outcome.selected, test_null))
        sizes.append(len(outcome.selected))
        empties += outcome.empty
        true_positives = sum(1 for index in outcome.selected if not test_null[index])
        powers.append(true_positives / max(sum(1 for value in test_null if not value), 1))

    mean = statistics.fmean(proportions)
    print(f"\n=== what the guarantee is about ===")
    print(f"  mean realised false-discovery proportion   {mean:.4f}   (q = {args.q})")
    print(f"  {'controlled' if mean <= args.q + 1e-9 else 'NOT CONTROLLED'}")
    print(f"\n=== what it is not about: one list ===")
    ordered = sorted(proportions)
    for label, value in (("minimum", ordered[0]), ("25th percentile", ordered[len(ordered) // 4]),
                         ("median", statistics.median(ordered)),
                         ("75th percentile", ordered[3 * len(ordered) // 4]),
                         ("90th percentile", ordered[int(0.9 * len(ordered))]),
                         ("maximum", ordered[-1])):
        print(f"  {label:<18} {value:.4f}")
    over = sum(1 for value in proportions if value > args.q) / len(proportions)
    print(f"  lists whose own proportion EXCEEDS q: {over:.1%}")
    if over > 0.0:
        print(f"  -- so 'at most {args.q:.0%} of this list is wrong' is false for "
              f"{over:.0%} of the lists this\n     procedure produces, while its mean is "
              f"{mean:.3f} and the guarantee holds. The guarantee is\n     about the mean.")
    else:
        print(f"  -- none exceeded it HERE, on {len(test_scores)} test points, where the\n"
              f"     proportion concentrates. That is a property of this pool size and not of\n"
              f"     the guarantee: run with --test-size 40 for the same procedure on a list\n"
              f"     the size a researcher would actually order.")

    print(f"\n=== what it costs ===")
    print(f"  mean selected          {statistics.fmean(sizes):.1f} of "
          f"{len(pool) - int(len(pool) * args.calibration_fraction)} tested")
    print(f"  mean power             {statistics.fmean(powers):.1%} of the true actives")
    print(f"  empty selections       {empties / args.repeats:.1%}")
    print("\nExchangeability here is arranged by the random split. A held-out STUDY is not "
          "exchangeable\nwith the calibration set and a designed peptide is not exchangeable "
          "with a measured\ncatalogue; neither is what was run, and no number above transfers "
          "to them.")


if __name__ == "__main__":
    main()
