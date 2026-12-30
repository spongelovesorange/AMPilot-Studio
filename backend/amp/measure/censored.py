"""The likelihood of what was observed, and what one more observation would be worth.

Four things live here, in the order they depend on each other.

**1. The observation channels.** A reading establishes an interval, not a number, and the
likelihood has to say so: a point density for an exact value, a tail probability for a
censored one, a difference of two for a reported range. `log_likelihood` is the only place
in this package that turns a bound into a probability, so there is one definition of what
">64 uM" means.

**2. The study model.** With the base prediction mu(x) frozen, a study's departure from it is

    Y = mu(x) + u(x)^T beta + eps,    eps ~ N(0, sigma^2),    beta ~ N(m, V)

with Y in log2 micromolar and u(x) a handful of columns -- an intercept, which is the
study's overall offset, and one or two molecular directions along which studies disagree
about more than the offset. beta is shared by every reading in the study, which is the point:
a reference measurement on one peptide moves the predictions for all of them.

**3. The posterior.** Exact readings make it conjugate and `GaussianPosterior` is then the
whole truth. A censored reading does not: the posterior stops being Gaussian the moment one
arrives, and everything downstream that keeps treating it as Gaussian is an approximation
that has to say so. `GridPosterior` is the alternative -- a fixed, normalised discrete
mixture over beta, dense enough to integrate the censored likelihood directly, which is also
the form the sequential-confidence construction needs to be legitimate.

**4. What a measurement is worth.** Not how much it reduces uncertainty about beta, but how
much it reduces uncertainty about the comparison a decision turns on. For a contrast c and a
candidate measurement a, under the Gaussian single-step special case:

    G(a; c) = (c^T V u_a)^2 / (u_a^T V u_a + sigma_a^2) * eta(z_a)

    eta(z) = Phi(z) - z phi(z) + phi(z)^2 / (1 - Phi(z)),    z_a = (h - mu_a - u_a^T m) / s_a

The first factor is how strongly this measurement bears on that comparison. The second is
what the detection bound leaves of it: `eta` is the fraction of the information that survives
when everything above h comes back as "greater than h". It is NOT the probability of landing
below the bound -- at z = 0, where half the results are censored, eta(0) = 1/2 + 1/pi =
0.8183, because "above the bound" is itself informative.

None of this is new mathematics. The expected reduction in the variance of a target contrast
is c-optimal design (Han 2007; Roy & Pradhan 2019 for the Bayesian interval-censored case);
the Gaussian conditional-variance decomposition is textbook; censored information gain has
direct precedent in C-BALD (2025) and COBALT (UAI 2026). What this module is for is applying
them to the channels an AMP catalogue actually records, with the approximations named.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import numpy as np

SQRT_TWO = math.sqrt(2.0)
LOG_SQRT_TWO_PI = 0.5 * math.log(2.0 * math.pi)


def _dot(left: np.ndarray, right: np.ndarray) -> np.ndarray:
    """A matmul whose floating-point flags are the hardware's, not the data's.

    numpy's vectorised matmul raises divide-by-zero, overflow and invalid flags from lanes
    that are not part of the result when a grid's quadrature weights run down to 1e-30 --
    every value finite, every flag spurious. Ignoring the flags without checking the result
    would be hiding a real one, so the result is checked instead.
    """
    with np.errstate(divide="ignore", over="ignore", invalid="ignore", under="ignore"):
        out = left @ right
    if not np.all(np.isfinite(out)):
        raise FloatingPointError("a matrix product produced a non-finite value")
    return out


def normal_pdf(z: float) -> float:
    return math.exp(-0.5 * z * z - LOG_SQRT_TWO_PI)


def normal_cdf(z: float) -> float:
    """Phi(z), via erfc so that the far tail is not a subtraction of two numbers near one."""
    return 0.5 * math.erfc(-z / SQRT_TWO)


def normal_sf(z: float) -> float:
    """1 - Phi(z), accurate where 1 - Phi(z) is smaller than the spacing of floats near one."""
    return 0.5 * math.erfc(z / SQRT_TWO)


def inverse_mills(z: float) -> float:
    """phi(z) / (1 - Phi(z)), the hazard of the standard normal.

    Computed directly while the denominator is representable and from its asymptotic series
    beyond that. At z = 30 the denominator is 4.9e-199 and the ratio is 30.03; at z = 40 both
    terms have underflown and the series is the only thing left.
    """
    tail = normal_sf(z)
    if tail > 1e-300:
        return normal_pdf(z) / tail
    # lambda(z) = z + 1/z - 2/z^3 + 10/z^5 - ... for large z.
    inverse = 1.0 / z
    return z + inverse - 2.0 * inverse ** 3 + 10.0 * inverse ** 5


def information_retention(z: float) -> float:
    """eta(z): what a right-censoring bound at standardised position z leaves of a reading.

    eta(-inf) = 0 -- everything is censored and the reading says only "above the bound",
    which every peptide would have said. eta(+inf) = 1 -- nothing is censored. eta(0) =
    1/2 + 1/pi = 0.81831, which is the number worth remembering: when half the results come
    back as "greater than", four fifths of the information is still there.

    Derivation. For the merged observation O -- the exact value when Y <= h, the event
    {Y > h} otherwise -- the variance of the conditional expectation of the standardised
    latent variable is

        integral_{-inf}^{z} t^2 phi(t) dt + (1 - Phi(z)) * (phi(z) / (1 - Phi(z)))^2

    whose first term is Phi(z) - z phi(z). That is the whole content of the formula: the
    classical Gaussian conditional-variance decomposition, applied to a channel that reports
    an interval. `tools/measure_information_value.py` checks it against quadrature that
    integrates t^2 phi(t) numerically instead of using that identity.
    """
    if z == math.inf:
        return 1.0
    if z == -math.inf:
        return 0.0
    density = normal_pdf(z)
    retained = normal_cdf(z) - z * density + density * inverse_mills(z)
    # The quantity is a variance ratio and cannot leave [0, 1]; only rounding can take it out.
    return min(1.0, max(0.0, retained))


EXACT = "exact"
RIGHT = "right"
LEFT = "left"
INTERVAL = "interval"


def log_likelihood(low: float, high: float, mean: float, sigma: float) -> float:
    """log P(the reading) for a latent normal, from the interval the reading established.

    `low` and `high` are in the same space as `mean` -- log2 micromolar here -- with -inf and
    +inf for an open end, and low == high for an exact value. This is the only function that
    reads a bound as a probability.
    """
    if sigma <= 0.0:
        raise ValueError("sigma must be positive")
    if low == high:
        z = (low - mean) / sigma
        return -0.5 * z * z - LOG_SQRT_TWO_PI - math.log(sigma)
    upper = (high - mean) / sigma if high != math.inf else math.inf
    lower = (low - mean) / sigma if low != -math.inf else -math.inf
    if lower == -math.inf:
        probability = normal_cdf(upper)
    elif upper == math.inf:
        probability = normal_sf(lower)
    else:
        probability = normal_cdf(upper) - normal_cdf(lower)
    # An interval the model gives no mass to is a real event -- a prediction far outside the
    # reading -- and it has to cost rather than crash. The floor is the smallest double whose
    # log is finite, so the ordering of two impossible fits is still by their standardised
    # distance rather than by which underflowed first.
    if probability <= 1e-300:
        centre = 0.5 * ((low if low != -math.inf else high) + (high if high != math.inf else low))
        z = (centre - mean) / sigma
        return -0.5 * z * z - LOG_SQRT_TWO_PI - math.log(sigma) - 50.0
    return math.log(probability)


@dataclass
class GaussianPosterior:
    """N(mean, covariance) over a study's parameters, exact while every reading is exact."""

    mean: np.ndarray
    covariance: np.ndarray

    @classmethod
    def prior(cls, dimension: int, intercept_sd: float, slope_sd: float) -> "GaussianPosterior":
        """A study offset is a bigger thing than a study's change of slope, so they differ.

        Both scales are fitted in the calibration region by `adaptation.fit_prior`, never
        chosen here; these arguments are what that function passes in.
        """
        diagonal = [intercept_sd ** 2] + [slope_sd ** 2] * (dimension - 1)
        return cls(mean=np.zeros(dimension), covariance=np.diag(diagonal))

    def copy(self) -> "GaussianPosterior":
        return GaussianPosterior(self.mean.copy(), self.covariance.copy())

    def update_exact(self, design: np.ndarray, residual: float, sigma: float) -> "GaussianPosterior":
        """One exact reading, by the conjugate Gaussian update. Nothing approximate here."""
        design = np.asarray(design, dtype=float)
        covariance_u = self.covariance @ design
        denominator = float(design @ covariance_u) + sigma ** 2
        gain = covariance_u / denominator
        mean = self.mean + gain * (residual - float(design @ self.mean))
        covariance = self.covariance - np.outer(gain, covariance_u)
        return GaussianPosterior(mean=mean, covariance=covariance)

    def predict(self, design: np.ndarray) -> tuple[float, float]:
        """(mean, variance) of u^T beta, the study's departure for one peptide and target."""
        design = np.asarray(design, dtype=float)
        return float(design @ self.mean), float(design @ self.covariance @ design)

    def contrast(self, contrast: np.ndarray) -> tuple[float, float]:
        return self.predict(contrast)

    def contrast_variance(self, contrast: np.ndarray) -> float:
        return self.predict(contrast)[1]


def expected_variance_reduction(posterior: GaussianPosterior, design: np.ndarray,
                                contrast: np.ndarray, sigma: float, *,
                                standardised_bound: float = math.inf) -> float:
    """G(a; c): the expected reduction in Var(c^T beta) from one reading at `design`.

    `standardised_bound` is z_a = (h - mu_a - u_a^T m) / s_a, computed by the caller because
    only the caller knows the base prediction mu_a and the assay's top dose h. Pass +inf for
    a measurement that cannot be censored.

    Exact when the posterior really is Gaussian, which it is until the first censored reading
    arrives; after that this is the Gaussian approximation to it and `GridPosterior` is what
    says how good an approximation.
    """
    design = np.asarray(design, dtype=float)
    contrast = np.asarray(contrast, dtype=float)
    covariance_u = posterior.covariance @ design
    total_variance = float(design @ covariance_u) + sigma ** 2
    if total_variance <= 0.0:
        return 0.0
    coupling = float(contrast @ covariance_u)
    return (coupling ** 2 / total_variance) * information_retention(standardised_bound)


@dataclass
class GridPosterior:
    """A fixed, normalised discrete mixture over beta, for the censored channel.

    The posterior over a study's parameters is not Gaussian once a censored reading arrives,
    and the honest options are to integrate or to say the Gaussian form is an approximation.
    This integrates: a tensor-product Gauss-Hermite rule in the prior's own coordinates,
    which puts the nodes where the prior has mass, with the weights renormalised after every
    update. r is 1, 2 or 3 here, so 2^r to 32^r nodes is affordable.

    It is a *discrete mixture*, not a claim that the continuous posterior has been recovered.
    Section 6 of the method note turns on that distinction: a normalised finite mixture is a
    legitimate mixing distribution for a likelihood-ratio confidence sequence, whether or not
    it is a good approximation to the Bayesian posterior.
    """

    points: np.ndarray            # (n, r) parameter values
    weights: np.ndarray           # (n,) normalised, non-negative
    prior_mean: np.ndarray
    prior_covariance: np.ndarray
    nodes_per_dimension: int

    @classmethod
    def from_gaussian(cls, prior: GaussianPosterior, nodes_per_dimension: int = 12
                      ) -> "GridPosterior":
        dimension = len(prior.mean)
        nodes, weights = np.polynomial.hermite_e.hermegauss(nodes_per_dimension)
        weights = weights / weights.sum()
        grids = np.meshgrid(*[nodes] * dimension, indexing="ij")
        flat = np.stack([grid.ravel() for grid in grids], axis=1)
        weight_grids = np.meshgrid(*[weights] * dimension, indexing="ij")
        flat_weights = np.prod([grid.ravel() for grid in weight_grids], axis=0)
        # hermegauss integrates against exp(-x^2/2), so its nodes are already standard
        # normal; the Cholesky factor carries them to the prior.
        factor = np.linalg.cholesky(prior.covariance)
        points = prior.mean + _dot(flat, factor.T)
        return cls(points=points, weights=flat_weights / flat_weights.sum(),
                   prior_mean=prior.mean.copy(), prior_covariance=prior.covariance.copy(),
                   nodes_per_dimension=nodes_per_dimension)

    def copy(self) -> "GridPosterior":
        return GridPosterior(self.points.copy(), self.weights.copy(), self.prior_mean.copy(),
                             self.prior_covariance.copy(), self.nodes_per_dimension)

    def _channel_log_likelihood(self, design: np.ndarray, low: float, high: float,
                                sigma: float, offset: float) -> np.ndarray:
        means = offset + _dot(self.points, np.asarray(design, dtype=float))
        return np.array([log_likelihood(low, high, mean, sigma) for mean in means])

    def update(self, design: np.ndarray, low: float, high: float, sigma: float,
               offset: float = 0.0) -> "GridPosterior":
        """Reweight by one reading of any channel. `offset` is the base prediction mu(x)."""
        log_weights = np.log(np.maximum(self.weights, 1e-300))
        log_weights = log_weights + self._channel_log_likelihood(design, low, high, sigma, offset)
        log_weights -= log_weights.max()
        weights = np.exp(log_weights)
        total = weights.sum()
        if not np.isfinite(total) or total <= 0.0:
            return self.copy()
        updated = self.copy()
        updated.weights = weights / total
        return updated

    def mean(self) -> np.ndarray:
        return _dot(self.weights, self.points)

    def contrast(self, contrast: np.ndarray) -> tuple[float, float]:
        values = _dot(self.points, np.asarray(contrast, dtype=float))
        mean = float(_dot(self.weights, values))
        variance = float(_dot(self.weights, (values - mean) ** 2))
        return mean, variance

    def contrast_variance(self, contrast: np.ndarray) -> float:
        return self.contrast(contrast)[1]

    def effective_sample_size(self) -> float:
        """Kish's ESS. A grid whose weight has collapsed onto a few nodes is not integrating.

        Read it against its own starting value, not against the node count: a Gauss-Hermite
        rule is concentrated by construction, and 256 nodes start at an ESS of 21.
        """
        return float(1.0 / np.sum(self.weights ** 2))

    def probability_below(self, contrast: np.ndarray, threshold: float) -> float:
        values = _dot(self.points, np.asarray(contrast, dtype=float))
        return float(self.weights[values < threshold].sum())

    def expected_variance_reduction(self, design: np.ndarray, contrast: np.ndarray,
                                    sigma: float, *, bound: float = math.inf,
                                    offset: float = 0.0, outcome_nodes: int = 24) -> float:
        """G(a; c) by integration, with no Gaussian assumption about this posterior.

        The observation space is discretised the way the channel reports it: the exact region
        below the bound, on a Gauss-Hermite grid over the predictive distribution, plus the
        single censored event above it. Both are proper probabilities under the current
        mixture, so the result is an expectation over what could actually be seen.
        """
        design = np.asarray(design, dtype=float)
        contrast = np.asarray(contrast, dtype=float)
        before = self.contrast_variance(contrast)
        predictive_mean = offset + float(self.mean() @ design)
        predictive_sd = math.sqrt(max(self.contrast_variance(design) + sigma ** 2, 1e-12))
        nodes, weights = np.polynomial.hermite_e.hermegauss(outcome_nodes)
        weights = weights / weights.sum()
        after = 0.0
        mass = 0.0
        for node, weight in zip(nodes, weights):
            value = predictive_mean + predictive_sd * float(node)
            if value >= bound:
                continue
            updated = self.update(design, value, value, sigma, offset)
            after += weight * updated.contrast_variance(contrast)
            mass += weight
        if bound != math.inf:
            censored_mass = max(0.0, 1.0 - mass)
            if censored_mass > 1e-12:
                updated = self.update(design, bound, math.inf, sigma, offset)
                after += censored_mass * updated.contrast_variance(contrast)
                mass += censored_mass
        if mass <= 0.0:
            return 0.0
        return max(0.0, before - after / mass)


def repeat_noise_sd(groups: Sequence[Sequence[float]]) -> tuple[float, int]:
    """(pooled within-group sd, degrees of freedom) from genuine repeat readings.

    `groups` holds the log2 values of readings that are repeats of each other -- the same
    peptide, the same organism and strain, the same record. This is the only thing in this
    package allowed to set sigma, and it is deliberately narrow: pairs drawn from different
    strains, protocols or papers measure something else and would turn a between-study spread
    into a universal noise floor.
    """
    numerator = 0.0
    degrees = 0
    for values in groups:
        if len(values) < 2:
            continue
        mean = sum(values) / len(values)
        numerator += sum((value - mean) ** 2 for value in values)
        degrees += len(values) - 1
    if degrees == 0:
        return float("nan"), 0
    return math.sqrt(numerator / degrees), degrees
