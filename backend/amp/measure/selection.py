"""Conformal selection with a false-discovery guarantee, reproduced and bounded.

This is not a new algorithm and is not presented as one. It is the procedure of
[Jin & Candès, JMLR 24(244), 2023](https://jmlr.org/papers/v24/22-1176.html): score every
candidate, compare each one against a labelled calibration set to get a conformal p-value,
and apply Benjamini-Hochberg. Under exchangeability of the calibration and test points, the
expected proportion of false discoveries in the selected set is at most q.

Two things this module exists to keep straight, because both are easy to state wrongly and
the second has appeared in this project's own planning documents:

  * **The exchangeability condition is a condition.** A peptide a generator designed is not
    exchangeable with a catalogue of measured ones, and neither is a held-out study, whose
    readings share a laboratory. `select` therefore takes a calibration set and a test set
    and says nothing about where they came from; `tools/measure_conformal_selection.py`
    supplies them by randomly splitting ONE pool, which is the only arrangement here in
    which exchangeability holds by construction rather than by assumption.
  * **FDR is an expectation, not a bound on your list.** "At most 20% of this list is wrong"
    is not what q = 0.2 gives you. It gives you an average over repeated draws; a single
    list's realised proportion is a random quantity that is routinely higher, and routinely
    zero. The measurement tool plots that distribution rather than quoting the mean.

The p-value here is the non-randomised one, which is conservative and has a floor of
1/(n+1). The randomised version is strictly uniform and can come arbitrarily close to zero;
the two are different procedures and mixing their properties -- a randomised p-value with a
1/(n+1) floor -- describes neither.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence


@dataclass(frozen=True)
class Selection:
    selected: tuple[int, ...]
    p_values: tuple[float, ...]
    threshold: float
    q: float
    calibration_size: int
    note: str = ""

    @property
    def empty(self) -> bool:
        return not self.selected


def conformal_p_values(calibration_scores: Sequence[float], calibration_labels: Sequence[bool],
                       test_scores: Sequence[float]) -> list[float]:
    """One-sided conformal p-values for "this candidate is a true positive".

    `calibration_labels` is True where the calibration point is a NULL -- a candidate that
    does not meet the criterion. The p-value for a test point is the proportion of null
    calibration scores at least as extreme as its own, with the usual +1 correction, so its
    smallest possible value is 1/(n+1) and never zero.

    Scores are oriented so that a LOWER score means a stronger candidate, which is what a
    predicted MIC already is.
    """
    nulls = [score for score, is_null in zip(calibration_scores, calibration_labels) if is_null]
    size = len(nulls)
    if size == 0:
        raise ValueError("no null calibration points: a conformal p-value has nothing to "
                         "compare against")
    ordered = sorted(nulls)
    out = []
    for score in test_scores:
        # |{null calibration scores <= this score}| + 1, over n + 1.
        count = 0
        low, high = 0, size
        while low < high:
            middle = (low + high) // 2
            if ordered[middle] <= score:
                low = middle + 1
            else:
                high = middle
        count = low
        out.append((count + 1) / (size + 1))
    return out


def benjamini_hochberg(p_values: Sequence[float], q: float) -> tuple[list[int], float]:
    """(indices selected, the threshold used). Ties are handled by the step-up rule itself."""
    if not p_values:
        return [], 0.0
    order = sorted(range(len(p_values)), key=lambda index: p_values[index])
    threshold = 0.0
    cut = 0
    for rank, index in enumerate(order, start=1):
        if p_values[index] <= q * rank / len(p_values):
            cut = rank
            threshold = q * rank / len(p_values)
    return sorted(order[:cut]), threshold


def select(calibration_scores: Sequence[float], calibration_labels: Sequence[bool],
           test_scores: Sequence[float], *, q: float = 0.2) -> Selection:
    """The cfBH procedure. Returns an empty selection when nothing clears, which is a result.

    `calibration_labels[i]` is True when that calibration point is a null -- it does NOT meet
    the criterion. The guarantee is on the expected proportion of selected test points that
    are nulls, under exchangeability, and this function cannot check that condition for you.
    """
    if not 0.0 < q < 1.0:
        raise ValueError("q is a proportion strictly between 0 and 1")
    p_values = conformal_p_values(calibration_scores, calibration_labels, test_scores)
    selected, threshold = benjamini_hochberg(p_values, q)
    nulls = sum(1 for is_null in calibration_labels if is_null)
    note = ""
    if math.isclose(min(p_values, default=1.0), 1.0 / (nulls + 1)):
        note = (f"the smallest p-value is at the floor 1/(n+1) = {1.0 / (nulls + 1):.4f}; with "
                f"{nulls} null calibration points no list shorter than "
                f"{math.ceil(q and 1 / q or 0)} can be selected at this q")
    return Selection(selected=tuple(selected), p_values=tuple(p_values), threshold=threshold,
                     q=q, calibration_size=nulls, note=note)


def realised_false_discovery_proportion(selected: Sequence[int],
                                        test_is_null: Sequence[bool]) -> float:
    """The proportion of THIS list that is wrong. Not the quantity FDR bounds."""
    if not selected:
        return 0.0
    return sum(1 for index in selected if test_is_null[index]) / len(selected)
