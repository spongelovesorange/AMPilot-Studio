"""Eight rows of assay guidance, unrequested, in front of someone who has never run it.

A first-time user said "可以，先做体外游离肽筛选" and got three candidates and an eight-row
manual on how to run a susceptibility test. They had not asked how to test, and had not yet
ordered a peptide. The content is right and pushing it is right -- a researcher who runs the
routine method on a cationic peptide gets a wrong number with no sign anything went wrong, and
a condition set the model has to remember to ask for is one that will sometimes be missing.
What was wrong was the volume: eight items at once is about where working memory gives out.

So the rows that decide whether the number means anything are shown and the refinements wait
behind a toggle. Which rows those are is a property of the row, not a guess by the interface.
"""
from __future__ import annotations

import pytest

from amp.bench.assay_conditions import condition_set


def test_the_decisive_rows_are_the_ones_that_hide_or_invert_the_answer():
    built = condition_set()
    decisive = {c.key for c in built.conditions if c.decisive}
    # Disk diffusion can mask activity entirely; MHB has given MICs 3 to >20-fold high; most
    # of the peptide can end up on the tube wall; and a single type strain can hand back the
    # most flattering number in the species, which the plate gives no way to notice -- the
    # literature asks for several strains and clinical isolates before a number is called an
    # MIC against a species. The rest shift a number that is already being read correctly.
    assert decisive == {"disk_diffusion", "medium", "labware", "strain_panel"}


def test_the_shown_set_stays_inside_working_memory():
    built = condition_set()
    assert len([c for c in built.conditions if c.decisive]) <= 4
    assert len(built.conditions) > len([c for c in built.conditions if c.decisive])


def test_nothing_is_dropped_only_deferred():
    built = condition_set()
    assert len(built.conditions) == 9
    for condition in built.conditions:
        assert condition.cost_zh and condition.peptide_zh


def test_the_flag_reaches_the_interface():
    data = condition_set().as_dict()
    assert all("decisive" in row for row in data["conditions"])
    assert sum(1 for row in data["conditions"] if row["decisive"]) == 4


def test_the_comparability_note_is_not_deferred():
    """It applies to every row and answers the first question a reviewer asks."""
    built = condition_set()
    assert "not CLSI or EUCAST" in built.comparability_en
    assert built.as_dict()["comparability_zh"]
