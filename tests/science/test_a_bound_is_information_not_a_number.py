"""">64 uM" is a measurement. It is not 64, and it is not nothing.

The three ways to get it wrong are all in the literature as the things not to do: write the
bound in as a value, drop the row, or keep the row and multiply the information it carries by
the probability that it was not censored. `amp.measure.censored` is where this repository
decides, so this is where it is checked.

What a pass establishes:

  * The four channels the catalogue records all reach a likelihood, and a censored reading's
    likelihood is a tail probability rather than a density at its bound.
  * eta(0) = 1/2 + 1/pi. When half the results come back as "above the bound", 82 % of the
    information is still there, not 50 %.
  * The closed-form measurement value and the integrated one agree while the posterior is
    Gaussian, which is the only regime in which the closed form is exact.
  * The degeneracy at r = 2, where every ranking contrast is collinear and the formula cannot
    tell two decisions apart, is real and is what r = 3 exists to avoid.
"""
from __future__ import annotations

import math

import numpy as np
import pytest

from amp.measure import censored


def test_eta_at_zero_is_one_half_plus_one_over_pi():
    assert censored.information_retention(0.0) == pytest.approx(0.5 + 1.0 / math.pi, abs=1e-15)
    # The wrong answer this factor exists to prevent.
    assert censored.information_retention(0.0) > 0.5 * 1.6


def test_eta_runs_from_nothing_to_everything_and_never_leaves_the_unit_interval():
    assert censored.information_retention(-math.inf) == 0.0
    assert censored.information_retention(math.inf) == 1.0
    values = [censored.information_retention(z) for z in np.linspace(-8, 8, 200)]
    assert all(0.0 <= value <= 1.0 for value in values)
    assert all(a <= b for a, b in zip(values, values[1:]))
    # Strictly increasing where a double can still tell two values apart: past z = 7 the
    # factor is 1 - 2e-14 and saturates, which is the arithmetic and not the function.
    inner = [censored.information_retention(z) for z in np.linspace(-5, 5, 120)]
    assert all(a < b for a, b in zip(inner, inner[1:]))
    # Far above the bound nothing is lost; far below, nothing survives.
    assert censored.information_retention(6.0) > 0.999999
    assert censored.information_retention(-6.0) < 1e-7


def test_the_far_tail_is_computed_and_not_divided_by_zero():
    """phi(z)/(1-Phi(z)) underflows around z = 37; the asymptotic series takes over."""
    for z in (20.0, 30.0, 37.0, 50.0, 200.0):
        assert censored.inverse_mills(z) == pytest.approx(z, rel=0.01)
        assert math.isfinite(censored.information_retention(z))
    assert censored.normal_sf(40.0) > 0.0 or censored.information_retention(40.0) == 1.0


def test_a_right_censored_reading_is_a_tail_and_not_a_point():
    exact = censored.log_likelihood(6.0, 6.0, 6.0, 1.0)
    bounded = censored.log_likelihood(6.0, math.inf, 6.0, 1.0)
    assert bounded == pytest.approx(math.log(0.5), abs=1e-12), (
        "a bound at the predicted mean is a half, not a density")
    assert exact != bounded
    # The bound says the value is ABOVE it, so a higher prediction fits it better. A model
    # that treated the bound as a value would peak at the bound instead.
    rising = [censored.log_likelihood(6.0, math.inf, mean, 1.0) for mean in (4.0, 6.0, 8.0, 10.0)]
    assert all(a < b for a, b in zip(rising, rising[1:]))
    peaked = [censored.log_likelihood(6.0, 6.0, mean, 1.0) for mean in (4.0, 6.0, 8.0, 10.0)]
    assert peaked[1] == max(peaked)


def test_every_channel_reaches_a_likelihood_and_an_interval_is_a_difference():
    left = censored.log_likelihood(-math.inf, 3.0, 3.0, 1.0)
    assert left == pytest.approx(math.log(0.5), abs=1e-12)
    interval = censored.log_likelihood(2.0, 4.0, 3.0, 1.0)
    expected = censored.normal_cdf(1.0) - censored.normal_cdf(-1.0)
    assert interval == pytest.approx(math.log(expected), abs=1e-12)
    # A narrower interval is less probable than a wider one containing it.
    assert censored.log_likelihood(2.9, 3.1, 3.0, 1.0) < interval
    with pytest.raises(ValueError):
        censored.log_likelihood(1.0, 1.0, 1.0, 0.0)


def test_an_impossible_fit_costs_rather_than_crashes():
    """A prediction 60 sigma from the reading gives the interval no representable mass."""
    far = censored.log_likelihood(0.0, 1.0, 400.0, 1.0)
    farther = censored.log_likelihood(0.0, 1.0, 800.0, 1.0)
    assert math.isfinite(far) and math.isfinite(farther)
    assert farther < far, "two impossible fits have to be ordered by how impossible they are"


def test_an_exact_reading_updates_the_posterior_in_closed_form():
    prior = censored.GaussianPosterior.prior(3, 1.0, 0.3)
    design = np.array([1.0, 0.5, -0.2])
    before = prior.predict(design)[1]
    after = prior.update_exact(design, 1.5, 1.0)
    assert after.predict(design)[1] < before
    assert np.all(np.linalg.eigvalsh(after.covariance) > 0)
    # The update moves the mean towards the residual it was given, and no further.
    assert 0.0 < float(design @ after.mean) < 1.5


def test_the_closed_form_value_and_the_integrated_one_agree_while_it_is_gaussian():
    prior = censored.GaussianPosterior(mean=np.zeros(3), covariance=np.diag([1.0, 0.16, 0.0625]))
    grid = censored.GridPosterior.from_gaussian(prior, 14)
    design = np.array([1.0, 0.8, -0.3])
    contrast = np.array([0.0, 1.0, 0.4])
    sigma = 0.9
    closed = censored.expected_variance_reduction(prior, design, contrast, sigma)
    integrated = grid.expected_variance_reduction(design, contrast, sigma, outcome_nodes=40)
    assert integrated == pytest.approx(closed, rel=1e-6)
    # With a bound at the predictive mean, the retained fraction is eta(0).
    predicted = float(design @ prior.mean)
    total_sd = math.sqrt(float(design @ prior.covariance @ design) + sigma ** 2)
    bounded = censored.expected_variance_reduction(prior, design, contrast, sigma,
                                                   standardised_bound=0.0)
    assert bounded == pytest.approx(closed * (0.5 + 1 / math.pi), rel=1e-12)
    integrated_bound = grid.expected_variance_reduction(
        design, contrast, sigma, bound=predicted, outcome_nodes=40)
    assert integrated_bound == pytest.approx(bounded, rel=5e-3)


def test_the_grid_is_a_normalised_mixture_that_knows_when_it_has_collapsed():
    prior = censored.GaussianPosterior.prior(2, 1.0, 0.4)
    grid = censored.GridPosterior.from_gaussian(prior, 16)
    assert grid.weights.sum() == pytest.approx(1.0)
    assert grid.contrast_variance(np.array([0.0, 1.0])) == pytest.approx(0.16, rel=1e-6)
    # The effective sample size of a Gauss-Hermite rule is concentrated by construction --
    # 21 for these 256 nodes -- so what it is read against is its own starting value, never
    # the node count.
    full = grid.effective_sample_size()
    assert full < len(grid.weights) / 4
    # A reading far outside the prior pushes the weight onto a few nodes, and the posterior
    # says so rather than reporting a variance computed from three points as if it were fine.
    collapsed = grid.update(np.array([1.0, 0.0]), 9.0, 9.0, 0.05)
    assert collapsed.effective_sample_size() < 0.3 * full
    assert collapsed.weights.sum() == pytest.approx(1.0)


def test_one_molecular_direction_cannot_tell_two_decisions_apart():
    """The degeneracy r = 3 exists to avoid, as the method note states it."""
    rng = np.random.default_rng(11)
    orderings = {}
    for dimension, scales in ((2, [1.0, 0.4]), (3, [1.0, 0.4, 0.25])):
        prior = censored.GaussianPosterior(mean=np.zeros(dimension),
                                           covariance=np.diag(np.array(scales) ** 2))
        designs = [np.concatenate([[1.0], rng.normal(0, 1, dimension - 1)]) for _ in range(10)]
        seen = set()
        for _ in range(6):
            contrast = np.concatenate([[0.0], rng.normal(0, 1, dimension - 1)])
            scores = [censored.expected_variance_reduction(prior, design, contrast, 1.0,
                                                           standardised_bound=0.3)
                      for design in designs]
            seen.add(tuple(np.argsort(scores)))
        orderings[dimension] = len(seen)
    assert orderings[2] == 1, (
        "r = 2 no longer collapses, so either the contrast construction changed or this "
        "guard has stopped testing the degeneracy it was written for")
    assert orderings[3] > 1


def test_sigma_comes_from_repeats_and_says_how_many():
    sigma, degrees = censored.repeat_noise_sd([[1.0, 2.0], [3.0, 3.0, 3.0], [5.0]])
    assert degrees == 3
    assert sigma == pytest.approx(math.sqrt(0.5 / 3))
    assert math.isnan(censored.repeat_noise_sd([[1.0], [2.0]])[0])
