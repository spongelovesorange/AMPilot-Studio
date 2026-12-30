"""q = 0.2 does not mean at most 20% of this list is wrong.

`amp.measure.selection` reproduces conformal selection (Jin & Candès, JMLR 24(244), 2023).
It is a standard method, implemented here because the project wanted the guarantee and
because the two ways to misread it had both appeared in its own planning documents:

  * that the guarantee is about the list in front of you -- it is about the mean over
    repeated draws, and `tools/measure_conformal_selection.py` measures 22% of lists above q
    on a 40-candidate list while the mean sits at 0.103
  * that a randomised p-value and the 1/(n+1) floor describe the same procedure -- the floor
    belongs to the non-randomised version, which is the one implemented here

What a pass establishes: the p-values have their floor and their orientation, the step-up is
the step-up, exchangeable data gives a mean proportion under q, and a single list routinely
is not.
"""
from __future__ import annotations

import random
import statistics

import pytest

from amp.measure.selection import (benjamini_hochberg, conformal_p_values,
                                   realised_false_discovery_proportion, select)


def test_a_conformal_p_value_has_a_floor_and_never_reaches_zero():
    """The non-randomised p-value cannot be smaller than 1/(n+1), whatever the score."""
    nulls = [float(value) for value in range(100)]
    labels = [True] * 100
    values = conformal_p_values(nulls, labels, [-1e9, 50.0, 1e9])
    assert values[0] == pytest.approx(1 / 101)
    assert values[-1] == pytest.approx(1.0)
    assert all(value > 0 for value in values)
    # A stronger candidate -- a LOWER score -- gets a smaller p-value.
    assert values[0] < values[1] < values[2]


def test_only_the_nulls_calibrate():
    scores = [1.0, 2.0, 3.0, 4.0]
    labels = [True, False, True, False]        # two nulls
    values = conformal_p_values(scores, labels, [2.5])
    assert values[0] == pytest.approx(2 / 3)   # one null at or below 2.5, of two, +1 over +1
    with pytest.raises(ValueError, match="no null calibration"):
        conformal_p_values(scores, [False] * 4, [1.0])


def test_the_step_up_is_the_step_up_and_not_a_first_failure_rule():
    """The property worth testing: a later p-value passing RESCUES the ones below it.

    With p = .03 and .049 at q = .05, the smallest p-value fails its own threshold (.03 >
    .025) and both are still selected, because .049 clears .05 at rank two. A rule that
    stopped at the first failure would return nothing, and would be a different procedure
    with a different guarantee.
    """
    assert benjamini_hochberg([0.03, 0.049], 0.05) == ([0, 1], pytest.approx(0.05))
    selected, threshold = benjamini_hochberg([0.005, 0.011, 0.02, 0.06], 0.05)
    assert selected == [0, 1, 2]
    assert threshold == pytest.approx(0.05 * 3 / 4)
    assert benjamini_hochberg([0.9, 0.8], 0.05) == ([], 0.0)
    assert benjamini_hochberg([], 0.05) == ([], 0.0)


def test_an_empty_selection_is_a_result_and_says_so():
    outcome = select([1.0] * 50, [True] * 50, [100.0, 200.0], q=0.2)
    assert outcome.empty and outcome.selected == ()
    assert outcome.calibration_size == 50
    with pytest.raises(ValueError, match="strictly between"):
        select([1.0], [True], [1.0], q=1.5)


def test_the_mean_proportion_is_controlled_and_a_single_list_is_not():
    """The whole point, on exchangeable data where the procedure's condition actually holds.

    Nulls and actives are drawn from two overlapping normals, split at random into
    calibration and test on every repeat, so exchangeability is by construction. The mean
    realised proportion has to sit under q; individual lists routinely do not, and a test
    that only checked the mean would license the sentence this module exists to retire.
    """
    rng = random.Random(7)
    proportions = []
    for _ in range(300):
        scores, is_null = [], []
        for _ in range(240):
            null = rng.random() < 0.6
            is_null.append(null)
            scores.append(rng.gauss(2.0 if null else 0.0, 1.0))
        order = list(range(240))
        rng.shuffle(order)
        calibration, test = order[:200], order[200:]
        outcome = select([scores[i] for i in calibration], [is_null[i] for i in calibration],
                         [scores[i] for i in test], q=0.2)
        proportions.append(realised_false_discovery_proportion(
            outcome.selected, [is_null[i] for i in test]))
    assert statistics.fmean(proportions) <= 0.2 + 1e-9, (
        f"mean realised proportion {statistics.fmean(proportions):.4f} is above q")
    exceeded = sum(1 for value in proportions if value > 0.2) / len(proportions)
    assert exceeded > 0.05, (
        "no individual list exceeded q, so this test is not showing the difference between "
        "an expectation and a bound on your own list")
    assert max(proportions) > 0.2


def test_the_realised_proportion_is_about_the_list_you_got():
    assert realised_false_discovery_proportion([], [True, True]) == 0.0
    assert realised_false_discovery_proportion([0, 1], [True, False, False]) == 0.5
    assert realised_false_discovery_proportion([1, 2], [True, False, False]) == 0.0
