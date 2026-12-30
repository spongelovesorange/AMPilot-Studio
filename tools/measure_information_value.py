"""Does the measurement-value formula compute what it claims, and where does it stop?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_information_value.py

Five checks, none of which is a result about peptides. They are checks that the
implementation computes the quantity the method note defines, and that the places where it
stops being exact are the places the note says they are.

  1. eta(z) against quadrature that integrates t^2 phi(t) numerically, rather than using the
     identity Phi(z) - z phi(z) that the closed form is derived from. An agreement here says
     the algebra and the code agree; it says nothing about biology.
  2. eta(0) = 1/2 + 1/pi exactly, which is the number the note quotes: when half the results
     come back as "above the bound", four fifths of the information survives.
  3. G(a; c) from the Gaussian closed form against G(a; c) by integration over a normalised
     discrete mixture, with and without a censoring bound, over a spread of designs.
  4. The degeneracy the note excludes: with r = 2 -- an intercept and ONE molecular direction
     -- every ranking contrast is collinear, so the formula's ordering over candidate
     measurements cannot depend on which pair is being compared. With r = 3 it can. If this
     check ever passes for r = 2, the method has silently become one that cannot tell the
     decisions apart.
  5. Batch non-additivity: two measurements' values do not add, because two readings can be
     near-duplicates of each other. A batch rule that sums them overstates by however much
     this check reports.
"""
import math
import statistics
import sys
import time

import numpy as np

sys.path.insert(0, "backend")

from amp.measure.censored import (GaussianPosterior, GridPosterior, expected_variance_reduction,
                                  information_retention, normal_pdf, normal_sf)

PASS = "ok"
FAIL = "FAIL"


def quadrature_eta(z: float, points: int = 2_000_001, lower: float = -40.0) -> float:
    """eta(z) with the truncated second moment integrated numerically.

    Composite Simpson over [lower, z] of t^2 phi(t), plus the censored point mass
    (1 - Phi(z)) * lambda(z)^2. Nothing here uses Phi(z) - z phi(z), which is the identity
    the closed form rests on, so an agreement is between two different computations.
    """
    if z <= lower:
        return (normal_sf(z) * (normal_pdf(z) / normal_sf(z)) ** 2) if normal_sf(z) > 0 else 0.0
    grid = np.linspace(lower, z, points if points % 2 else points + 1)
    step = grid[1] - grid[0]
    values = grid ** 2 * np.exp(-0.5 * grid ** 2) / math.sqrt(2.0 * math.pi)
    simpson = step / 3.0 * (values[0] + values[-1]
                            + 4.0 * values[1:-1:2].sum() + 2.0 * values[2:-1:2].sum())
    tail = normal_sf(z)
    censored = (normal_pdf(z) ** 2 / tail) if tail > 1e-300 else 0.0
    return float(simpson) + censored


def check_eta() -> bool:
    print("=== 1. eta(z) against independent quadrature ===")
    worst = 0.0
    print(f"  {'z':>6}  {'closed form':>18}  {'quadrature':>18}  {'abs diff':>10}")
    for z in (-5.0, -3.0, -1.0, 0.0, 1.0, 3.0, 5.0):
        closed = information_retention(z)
        quad = quadrature_eta(z)
        worst = max(worst, abs(closed - quad))
        print(f"  {z:>6.1f}  {closed:>18.15f}  {quad:>18.15f}  {abs(closed - quad):>10.2e}")
    good = worst < 1e-9
    print(f"  worst absolute difference {worst:.2e} -> {PASS if good else FAIL}")

    print("\n=== 2. eta(0) = 1/2 + 1/pi, and the shape of the curve ===")
    exact = 0.5 + 1.0 / math.pi
    at_zero = information_retention(0.0)
    print(f"  eta(0)        {at_zero:.15f}")
    print(f"  1/2 + 1/pi    {exact:.15f}")
    print(f"  difference    {abs(at_zero - exact):.2e}")
    monotone = all(information_retention(a) < information_retention(b)
                   for a, b in zip(np.linspace(-6, 6, 60), np.linspace(-6, 6, 60)[1:]))
    limits = (information_retention(-math.inf) == 0.0
              and information_retention(math.inf) == 1.0)
    # The mistake the factor exists to prevent: multiplying by the uncensored probability.
    naive = 1.0 - 0.5
    print(f"  monotone increasing: {monotone}   limits 0 and 1: {limits}")
    print(f"  the wrong answer at z=0 -- 'half the results are censored so half the "
          f"information is gone' -- would be {naive:.4f}, which understates it by "
          f"{(at_zero - naive) / naive:.1%}")
    return good and abs(at_zero - exact) < 1e-15 and monotone and limits


def check_g() -> bool:
    print("\n=== 3. G(a; c): Gaussian closed form against integration over a mixture ===")
    rng = np.random.default_rng(20261015)
    rows = []
    print(f"  {'case':>5}  {'bound z':>8}  {'closed form':>14}  {'integrated':>14}  "
          f"{'rel diff':>9}  {'ESS':>7}")
    for case in range(8):
        dimension = 3
        scales = [1.0, 0.4, 0.25]
        prior = GaussianPosterior(mean=rng.normal(0, 0.3, dimension),
                                  covariance=np.diag(np.array(scales) ** 2))
        design = np.concatenate([[1.0], rng.normal(0, 1.0, dimension - 1)])
        contrast = np.concatenate([[0.0], rng.normal(0, 1.0, dimension - 1)])
        sigma = float(rng.uniform(0.5, 1.5))
        grid = GridPosterior.from_gaussian(prior, 14)
        for z in (math.inf, 1.0, 0.0, -1.0):
            predicted = float(design @ prior.mean)
            total_sd = math.sqrt(float(design @ prior.covariance @ design) + sigma ** 2)
            bound = math.inf if z == math.inf else predicted + z * total_sd
            closed = expected_variance_reduction(prior, design, contrast, sigma,
                                                 standardised_bound=z)
            integrated = grid.expected_variance_reduction(design, contrast, sigma,
                                                          bound=bound, outcome_nodes=40)
            relative = abs(closed - integrated) / max(closed, 1e-12)
            rows.append(relative)
            label = "none" if z == math.inf else f"{z:+.1f}"
            print(f"  {case:>5}  {label:>8}  {closed:>14.9f}  {integrated:>14.9f}  "
                  f"{relative:>9.2e}  {grid.effective_sample_size():>7.1f}")
    worst = max(rows)
    good = worst < 2e-3
    print(f"  worst relative difference {worst:.2e} over {len(rows)} cases -> "
          f"{PASS if good else FAIL}")
    print("  The two are not the same computation: the closed form assumes the posterior is\n"
          "  Gaussian, the integration does not assume it and discretises the observation\n"
          "  space. They agree here because the posterior IS Gaussian before any reading has\n"
          "  arrived. After a censored reading it is not, and the gap between the two is\n"
          "  then a real approximation error, which tools/measure_study_adaptation.py\n"
          "  reports where it matters -- on the readings of actual studies.")
    return good


def check_degeneracy() -> bool:
    print("\n=== 4. the degeneracy r = 3 exists to avoid ===")
    rng = np.random.default_rng(7)
    verdicts = []
    for dimension, scales in ((2, [1.0, 0.4]), (3, [1.0, 0.4, 0.25])):
        prior = GaussianPosterior(mean=np.zeros(dimension),
                                  covariance=np.diag(np.array(scales) ** 2))
        designs = [np.concatenate([[1.0], rng.normal(0, 1, dimension - 1)]) for _ in range(12)]
        orders = []
        for _ in range(6):
            # A ranking contrast is u_i - u_j, so its intercept entry is zero.
            contrast = np.concatenate([[0.0], rng.normal(0, 1, dimension - 1)])
            scores = [expected_variance_reduction(prior, design, contrast, 1.0,
                                                  standardised_bound=0.3)
                      for design in designs]
            orders.append(tuple(np.argsort(scores)))
        identical = len(set(orders)) == 1
        verdicts.append((dimension, identical, len(set(orders))))
        print(f"  r = {dimension}: {len(set(orders))} distinct orderings over 6 different "
              f"candidate pairs  ->  {'all identical' if identical else 'they differ'}")
    collapsed = dict((d, same) for d, same, _ in verdicts)
    good = collapsed.get(2) is True and collapsed.get(3) is False
    print("  Expected: identical at r = 2 (every ranking contrast is a multiple of the one\n"
          "  molecular direction, so the formula cannot tell two decisions apart) and\n"
          f"  different at r = 3  ->  {PASS if good else FAIL}")
    return good


def check_batch() -> bool:
    print("\n=== 5. two measurements' values do not add ===")
    prior = GaussianPosterior(mean=np.zeros(3), covariance=np.diag([1.0, 0.16, 0.0625]))
    contrast = np.array([0.0, 1.0, -0.4])
    sigma = 1.0
    first = np.array([1.0, 0.9, 0.1])
    cases = {"a near-duplicate of the first": np.array([1.0, 0.88, 0.12]),
             "a different direction": np.array([1.0, -0.7, 0.9])}
    worst = 0.0
    for label, second in cases.items():
        one = expected_variance_reduction(prior, first, contrast, sigma)
        other = expected_variance_reduction(prior, second, contrast, sigma)
        after = prior.update_exact(first, 0.0, sigma)
        joint = one + expected_variance_reduction(after, second, contrast, sigma)
        error = (one + other) / joint - 1.0 if joint > 0 else float("inf")
        worst = max(worst, abs(error))
        direction = "overstates" if error > 0 else "UNDERstates"
        print(f"  {label:<30}  sum of singles {one + other:.6f}  "
              f"sequential {joint:.6f}  summing {direction} by {abs(error):.1%}")
    good = worst > 0.05
    print(f"  Adding single-measurement values is wrong in both directions: it overstates\n"
          f"  when the second reading repeats the first, and understates when the second\n"
          f"  completes it, because conditioning on one can make the other matter more. The\n"
          f"  largest error here is {worst:.0%} -> {PASS if good else FAIL} (the check is "
          f"that a batch rule cannot just add them)")
    return good


def main() -> None:
    started = time.time()
    results = {
        "eta against quadrature": check_eta(),
        "G closed form against integration": check_g(),
        "the r = 2 degeneracy": check_degeneracy(),
        "batch non-additivity": check_batch(),
    }
    print("\n=== summary ===")
    for name, passed in results.items():
        print(f"  {PASS if passed else FAIL}  {name}")
    print(f"  {time.time() - started:.1f}s")
    print("\nNone of this is evidence about antimicrobial peptides. It is evidence that the\n"
          "implementation computes the quantity the method note defines, and that the two\n"
          "degenerate cases the note excludes are excluded.")
    if not all(results.values()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
