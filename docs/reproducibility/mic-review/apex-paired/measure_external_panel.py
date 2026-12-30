"""The censored-channel question, on a panel that is 60% censored.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_external_panel.py

H1 asked whether a right-censored reading is worth keeping as a bound. On our own catalogue
the answer could not be separated from zero, and the reason was in the data rather than in
the method: 2% of the wet-lab tier's readings are censored, and only 5 of 30 held-out studies
carried one at all. A channel that 2% of the rows exercise cannot be shown to matter.

This is the same four treatments against an external panel where 854 of 1,430 readings --
59.7% -- are ">64 uM": APEXgo (Nature Machine Intelligence 8, 841-856, 2026, CC BY 4.0), 130
peptides none of our models have seen, measured in another laboratory against 11 strains.
Zero of its peptides have a neighbour at 80% identity anywhere in our 9,474-peptide
catalogue, which is checked here rather than assumed.

The primary metric is the censored log predictive score over every reading, which is the
only one all of them can enter. A mean absolute error here would be computed on the 40% that
happen to be exact -- the active half -- and would be measuring the easy question.

Bootstrap is over PEPTIDES, not readings: the eleven strains are eleven tasks measured by one
group in one laboratory, so a peptide's eleven readings are not eleven independent draws.

Trains nothing into the repository and writes no artifact.
"""
import argparse
import collections
import math
import random
import statistics
import sys
import time

sys.path.insert(0, "backend")

import numpy as np

from amp.measure.baselines import (PER_READING_AS_BOUNDS, PER_READING_DROPPED, TREATMENTS,
                                   censored_log_score, fit_baseline, metrics)
from amp.measure.censored import log_likelihood
from amp.measure.external import APEXGO, load_panel, overlap_with, panel_notes
from amp.measure.observations import EXACT, MIC, RIGHT, load_observations
from amp.measure.splits import CALIBRATION, DEVELOPMENT, three_way


def censoring_response(tested, training, calibration, draws: int = 4000) -> None:
    """Does the bound channel pay more where there are more bounds?

    The per-strain table shows a pattern the overall mean hides: the minimum-aggregating
    model leads the strains that are barely censored and the bounds treatment leads the ones
    that are almost entirely censored. Eleven strains spanning 18% to 98% censoring is a
    dose-response curve, and this is its slope, with the correlation and a bootstrap over
    strains.
    """
    predictions = {}
    for treatment in (PER_READING_DROPPED, PER_READING_AS_BOUNDS, "A_minimum"):
        fitted = fit_baseline(treatment, training).calibrate(calibration)
        predictions[treatment] = fitted.predict(tested)
    strains = sorted({o.target_key for o in tested})
    share, advantage_over_dropped, advantage_over_minimum = [], [], []
    for strain in strains:
        rows = [(index, o) for index, o in enumerate(tested) if o.target_key == strain]
        censored = sum(1 for _, o in rows if o.channel == RIGHT) / len(rows)

        def mean_score(treatment):
            return statistics.fmean([
                log_likelihood(*o.log2_bounds(), predictions[treatment][index].mean,
                               predictions[treatment][index].sd) for index, o in rows])

        share.append(censored)
        advantage_over_dropped.append(mean_score(PER_READING_AS_BOUNDS)
                                      - mean_score(PER_READING_DROPPED))
        advantage_over_minimum.append(mean_score(PER_READING_AS_BOUNDS)
                                      - mean_score("A_minimum"))

    def report(label, values):
        slope, intercept = np.polyfit(share, values, 1)
        correlation = float(np.corrcoef(share, values)[0, 1])
        rng = random.Random(2718)
        drawn = sorted(
            float(np.polyfit([share[i] for i in idx], [values[i] for i in idx], 1)[0])
            for idx in ([rng.randrange(len(share)) for _ in share] for _ in range(draws))
            if len({share[i] for i in idx}) > 1)
        lo, hi = drawn[int(0.025 * len(drawn))], drawn[int(0.975 * len(drawn))]
        print(f"  {label}")
        print(f"    slope per unit censoring {slope:+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  "
              f"excludes zero: {'YES' if lo > 0 or hi < 0 else 'no'}")
        print(f"    Pearson r {correlation:+.3f} over {len(share)} strains; at 20% censoring "
              f"{intercept + 0.2 * slope:+.4f}, at 95% {intercept + 0.95 * slope:+.4f}")

    print("\n=== does the bound channel pay more where there are more bounds? ===")
    report("bounds - dropped", advantage_over_dropped)
    report("bounds - minimum aggregation", advantage_over_minimum)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--panel", default=APEXGO)
    parser.add_argument("--identity-threshold", type=float, default=0.8)
    parser.add_argument("--draws", type=int, default=4000)
    parser.add_argument("--output-dir", help="New directory for per-reading predictions and paired strain results")
    args = parser.parse_args()

    started = time.time()
    panel = load_panel(args.panel)
    if not panel:
        raise SystemExit(f"the panel {args.panel} is not installed")
    notes = panel_notes(args.panel)
    observations = load_observations(MIC)
    partition = three_way(observations)
    training = partition.select(observations, DEVELOPMENT)
    calibration = partition.select(observations, CALIBRATION)

    print(f"panel {args.panel}: {notes['title']}")
    print(f"  {notes['source']['citation']}")
    print(f"  {notes['counts']}")
    print(f"  training {len(training)} readings, calibration {len(calibration)}")

    overlap = overlap_with(panel, training + calibration, threshold=args.identity_threshold)
    print(f"\n=== is it external? ===")
    print(f"  panel peptides with a neighbour at {args.identity_threshold:.0%} identity in "
          f"our training or calibration data: {len(overlap)} of "
          f"{len({o.sequence for o in panel})}")
    for sequence, neighbour in list(overlap.items())[:5]:
        print(f"    {sequence} ~ {neighbour}")
    tested = [o for o in panel if o.sequence not in overlap]
    if len(tested) != len(panel):
        print(f"  excluded, leaving {len(tested)} readings")

    censored = sum(1 for o in tested if o.channel == RIGHT)
    print(f"  readings scored: {len(tested)}, of which {censored} censored "
          f"({censored / len(tested):.1%}); our own tier is 2%")

    print(f"\n=== four treatments, trained on our development region ===")
    header = (f"  {'treatment':<34}{'log score':>11}{'on censored':>13}{'on exact':>11}"
              f"{'MAE log2':>10}{'rho':>8}{'bound ok':>10}")
    print(header)
    all_predictions = {}
    scores: dict[str, dict] = {}
    per_peptide: dict[str, dict[str, list[float]]] = {}
    for treatment in TREATMENTS:
        fitted = fit_baseline(treatment, training).calibrate(calibration)
        predictions = fitted.predict(tested)
        all_predictions[treatment] = predictions
        summary = metrics(predictions, tested)
        exact_rows = [(p, o) for p, o in zip(predictions, tested) if o.channel == EXACT]
        censored_rows = [(p, o) for p, o in zip(predictions, tested) if o.channel == RIGHT]
        summary["log_score_censored_only"] = censored_log_score(
            [p for p, _ in censored_rows], [o for _, o in censored_rows])
        scores[treatment] = summary
        grouped: dict[str, list[float]] = collections.defaultdict(list)
        for prediction, observation in zip(predictions, tested):
            low, high = observation.log2_bounds()
            grouped[observation.peptide_id].append(
                log_likelihood(low, high, prediction.mean, prediction.sd))
        per_peptide[treatment] = {name: values for name, values in grouped.items()}
        print(f"  {treatment:<34}{summary['log_score']:>11.4f}"
              f"{summary['log_score_censored_only']:>13.4f}"
              f"{summary.get('log_score_exact_only', float('nan')):>11.4f}"
              f"{summary.get('mae_log2', float('nan')):>10.3f}"
              f"{summary.get('spearman', float('nan')):>8.3f}"
              f"{summary.get('bound_satisfaction', float('nan')):>10.3f}")

    if args.output_dir:
        from external_panel_receipt import export_receipt
        export_receipt(args.output_dir, tested, all_predictions, training, calibration)

    print(f"\n=== paired over the {len(per_peptide[TREATMENTS[0]])} peptides, "
          f"bootstrap 95% CI ===")
    rng = random.Random(31415)
    names = sorted(per_peptide[TREATMENTS[0]])
    for high, low in ((PER_READING_DROPPED, "A_minimum"),
                      (PER_READING_AS_BOUNDS, "A_minimum"),
                      ("C_per_reading_censored_as_values", PER_READING_DROPPED),
                      (PER_READING_AS_BOUNDS, PER_READING_DROPPED),
                      (PER_READING_AS_BOUNDS, "C_per_reading_censored_as_values")):
        deltas = [statistics.fmean(per_peptide[high][name]) - statistics.fmean(per_peptide[low][name])
                  for name in names]
        draws = sorted(statistics.fmean([deltas[rng.randrange(len(deltas))] for _ in deltas])
                       for _ in range(args.draws))
        lo, hi = draws[int(0.025 * args.draws)], draws[int(0.975 * args.draws)]
        point = statistics.fmean(deltas)
        print(f"  {high[0]} - {low[0]}  log score  {point:+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  "
              f"excludes zero: {'YES' if lo > 0 or hi < 0 else 'no ':3s}  "
              f"better in {sum(1 for d in deltas if d > 0)}/{len(deltas)}")

    print(f"\n=== per strain, best treatment by log score ===")
    by_strain: dict[str, dict[str, list[float]]] = collections.defaultdict(
        lambda: collections.defaultdict(list))
    for treatment in TREATMENTS:
        fitted = fit_baseline(treatment, training).calibrate(calibration)
        for prediction, observation in zip(fitted.predict(tested), tested):
            low, high = observation.log2_bounds()
            by_strain[observation.target_key][treatment].append(
                log_likelihood(low, high, prediction.mean, prediction.sd))
    print(f"  {'strain':<38}{'censored':>9}" + "".join(f"{t[0]:>9}" for t in TREATMENTS))
    for strain in sorted(by_strain):
        rows = by_strain[strain]
        share = sum(1 for o in tested if o.target_key == strain and o.channel == RIGHT) / \
            max(sum(1 for o in tested if o.target_key == strain), 1)
        best = max(TREATMENTS, key=lambda t: statistics.fmean(rows[t]))
        line = f"  {strain[:37]:<38}{share:>8.0%} "
        for treatment in TREATMENTS:
            value = statistics.fmean(rows[treatment])
            line += f"{value:>8.3f}" + ("*" if treatment == best else " ")
        print(line)

    censoring_response(tested, training, calibration, draws=args.draws)

    print(f"\n{time.time() - started:.0f}s")
    for note in notes["what_it_is_not"]:
        print(f"  - {note}")


if __name__ == "__main__":
    main()
