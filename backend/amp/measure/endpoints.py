"""Which endpoint a catalogue reading measures. One definition, every reader.

The catalogue files haemolysis and cytotoxicity in the same `hem` bucket of a peptide's
`detail_json`, because both are "what this peptide does to a mammalian cell at a stated
concentration". The endpoint survives only in the reading's `label`: `"50% 溶血"` is half the
red cells lysed, `"50% 细胞死亡"` is half of some other cell line dead, and nothing else in
the record distinguishes them -- no target cell, no assay, no readout.

Three paths in this repository read that bucket, and before this module existed they
disagreed about it:

  * `censored_bound_rows` isolated the endpoint, with the tuple `("溶血", "HC50", "HD50")`.
  * `tools/measure_censored_hc50.py` isolated it, with its own copy of the same tuple.
  * `hemolysis_percent_rows` did not isolate it at all.

So the percent model trained on 211 cell-death readings over 180 peptides -- 3.2% of its
6,497 rows -- and reported them as haemolysis. The two copies of the vocabulary are why: a
definition that exists twice is a definition the third reader can be written without, and
the third reader is the one that decides the labels.

The vocabulary is closed and complete against the shipped catalogue: 12,075 readings carry
exactly nine endpoint phrases, listed below with their counts. `unknown_phrases` is what a
test and the audit tool call to hold it that way -- a tenth phrase arriving in a future
import is a row this module cannot classify, and an unclassifiable row must be excluded and
reported, never kept because the number beside it looks like a percentage.
"""
from __future__ import annotations

import re
from typing import Any

# Endpoint phrase -> (what is measured, what the number means). Counts are readings in the
# catalogue shipped at data/amp_database/explorer/catalog.manifest.json; reproduce them with
# `tools/measure_endpoint_contamination.py`.
HAEMOLYSIS = "haemolysis"
CELL_DEATH = "cell_death"
LETHALITY = "lethality"
INHIBITION = "inhibition"
EFFECT = "effect"

PERCENT_AT_CONCENTRATION = "percent_at_concentration"
CONCENTRATION_FOR_HALF = "concentration_for_half"
CONCENTRATION_MINIMUM = "minimum_effective_concentration"

ENDPOINT_PHRASES: dict[str, tuple[str, str]] = {
    # 10,765 readings. Red blood cells lysed, as a percentage, at a stated concentration.
    "溶血": (HAEMOLYSIS, PERCENT_AT_CONCENTRATION),
    # 618. A viability or death percentage on a cell line that is not an erythrocyte. The
    # catalogue does not record which line, so these cannot be rescued into a cytotoxicity
    # task either: they are excluded and counted.
    "细胞死亡": (CELL_DEATH, PERCENT_AT_CONCENTRATION),
    # 140 / 25. The concentration at which half the red cells lyse.
    "HC50": (HAEMOLYSIS, CONCENTRATION_FOR_HALF),
    "HD50": (HAEMOLYSIS, CONCENTRATION_FOR_HALF),
    # 160. Minimum HAEMOLYTIC concentration -- the lowest dose with detectable lysis, which
    # is a different quantity from the dose that lyses half. Haemolysis, not an HC50.
    "MHC": (HAEMOLYSIS, CONCENTRATION_MINIMUM),
    # 163 / 63. Lethal concentration/dose for half of whatever organism or cell was exposed.
    "LC50": (LETHALITY, CONCENTRATION_FOR_HALF),
    "LD50": (LETHALITY, CONCENTRATION_FOR_HALF),
    # 46. Half-maximal inhibition, on cells or on an enzyme.
    "IC50": (INHIBITION, CONCENTRATION_FOR_HALF),
    # 95. Half-maximal effect, of an unnamed effect.
    "EC50": (EFFECT, CONCENTRATION_FOR_HALF),
}

_LEADING_PERCENT = re.compile(r"^\s*(?P<percent>\d+(?:\.\d+)?)\s*%\s*")


def endpoint_phrase(label: Any) -> str:
    """The endpoint phrase in a reading's label, with any leading percentage removed.

    `"13.9% 细胞死亡"` -> `"细胞死亡"`. `"HC50"` -> `"HC50"`. The percentage is the reading's
    own value, not part of the endpoint's name.
    """
    text = str(label or "").strip()
    return _LEADING_PERCENT.sub("", text).strip()


def stated_percent(label: Any) -> float | None:
    """The percentage written into the label, if it carries one."""
    match = _LEADING_PERCENT.match(str(label or "").strip())
    return float(match["percent"]) if match else None


def classify(label: Any) -> tuple[str, str] | None:
    """(what is measured, what the number means), or None for a phrase not in the vocabulary."""
    return ENDPOINT_PHRASES.get(endpoint_phrase(label))


DIRECT_PERCENT = "direct_percent"
INTERPOLATED_HALF = "interpolated_half"


def haemolysis_percent_reading(label: Any, percent: Any = None) -> tuple[float, str] | None:
    """(percent of red cells lysed, how that percentage was obtained), or None.

    This is the percent task's label, and two kinds of reading carry it:

      * `"47% 溶血"` at 64 uM -- read off the plate at the dose that was tested.
      * `"HC50"` at 64 uM -- the dose the paper interpolated for half lysis, which states
        50% at that dose by the definition of the endpoint. The catalogue encodes it that
        way already: every HC50 and HD50 reading carries `pct == 50`.

    Both are haemolysis at a stated concentration, so both belong to the task, and the
    second element says which so that a model trained on both can be measured without them.

    None for every other endpoint: `"50% 细胞死亡"` is half of an unnamed cell line dead,
    `"LC50"` is half of something killed, and `"MHC"` is the lowest dose with any detectable
    lysis -- haemolysis, but no stated percentage, which is why the catalogue leaves its
    `pct` null. A number that looks like a percentage is not one.
    """
    kind = classify(label)
    if kind is None or kind[0] != HAEMOLYSIS:
        return None
    if kind[1] == CONCENTRATION_FOR_HALF:
        return 50.0, INTERPOLATED_HALF
    if kind[1] != PERCENT_AT_CONCENTRATION:
        return None
    stated = stated_percent(label)
    if stated is None:
        try:
            stated = float(percent)
        except (TypeError, ValueError):
            return None
    return stated, DIRECT_PERCENT


def is_haemolysis_percent(label: Any, percent: Any = None) -> bool:
    """Whether this reading states a percentage of red cells lysed at a concentration."""
    return haemolysis_percent_reading(label, percent) is not None


def is_haemolysis_half(label: Any, percent: Any = None) -> bool:
    """The concentration at which half the red cells lyse -- the HC50 task's label.

    True for `HC50` and `HD50`, and for a `"50% 溶血"` reading, whose concentration is the
    dose that lysed half. False for `MHC` (the lowest detectable dose, not the half dose),
    and false for every non-haemolysis endpoint, however much a `LC50` resembles an HC50.
    """
    kind = classify(label)
    if kind is None or kind[0] != HAEMOLYSIS:
        return False
    if kind[1] == CONCENTRATION_FOR_HALF:
        return True
    if kind[1] != PERCENT_AT_CONCENTRATION:
        return False
    stated = stated_percent(label)
    if stated is not None:
        return stated == 50.0
    try:
        return percent is not None and float(percent) == 50.0
    except (TypeError, ValueError):
        return False


def unknown_phrases(labels: list[Any]) -> dict[str, int]:
    """Endpoint phrases this module cannot classify, with how many readings carry each.

    Empty against the shipped catalogue. A non-empty result is a real finding, not a test
    nuisance: it names readings whose endpoint nobody has decided, and the paths that call
    this module exclude them.
    """
    out: dict[str, int] = {}
    for label in labels:
        phrase = endpoint_phrase(label)
        if phrase and phrase not in ENDPOINT_PHRASES:
            out[phrase] = out.get(phrase, 0) + 1
    return out
