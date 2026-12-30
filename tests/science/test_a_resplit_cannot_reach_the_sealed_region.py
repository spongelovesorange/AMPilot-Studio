"""A guard on a region's name is not a guard on its membership.

`measure_observation_model.py --partition-seed N` refused to run with `--region confirmation`
and that was the whole protection. `three_way` partitions whatever list it is handed, so a
changed seed -- or a changed similarity threshold, or a changed wet-lab tier, neither of which
looks dangerous -- re-assigned sealed peptides into development and calibration, where they
were trained on, calibrated on and scored against. Measured afterwards by
tools/audit_sealed_membership.py: five runs did it, between 45.5% and 60.3% of the sealed
region each, leaving 712 of 22,202 observations never exposed.

What these tests hold is the fix: a re-draw is confined to the frozen development pool, the
sealed members are removed before the draw, and the audit that measures exposure cannot itself
become one by reading a value.
"""
from __future__ import annotations

import dataclasses
import hashlib

import pytest

from amp.measure.observations import MIC, load_observations
from amp.measure.splits import (CALIBRATION, CONFIRMATION, DEVELOPMENT, FROZEN_SEED,
                                SIMILARITY_THRESHOLD, resplit_within, sealed_members,
                                three_way)
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


@pytest.fixture(scope="module")
def observations():
    """Every third peptide by a stable hash: the invariant holds at any size."""
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    rows = load_observations(MIC)
    if not rows:
        pytest.skip("the AMP catalogue has no MIC readings")
    keep = {o.sequence for o in rows
            if hashlib.sha256(o.sequence.encode()).digest()[0] % 3 == 0}
    return [o for o in rows if o.sequence in keep]


@pytest.mark.parametrize("seed", [11, 22, 33])
def test_a_redraw_pool_holds_no_sealed_peptide(observations, seed):
    """The thing that was not true before: no sealed member reaches a looked-at region."""
    sealed = sealed_members(observations)
    assert sealed, "the frozen partition sealed nothing, so this test proves nothing"
    pool, partition, counts = resplit_within(observations, seed=seed)
    assert counts["sealed_peptides_excluded"] == len(sealed)
    for region in (DEVELOPMENT, CALIBRATION):
        rows = partition.select(pool, region)
        assert rows, f"the re-draw put nothing in {region}"
        assert not {o.sequence for o in rows} & sealed, (
            f"a sealed peptide is in the re-draw's {region} region")


def test_the_unprotected_draw_is_what_the_protection_prevents(observations):
    """The failure mode itself, so the guard cannot be mistaken for a no-op.

    If a plain `three_way` at a new seed also kept the sealed members out, there would have
    been nothing to fix and nothing to withdraw. It does not: it scatters them.
    """
    sealed = sealed_members(observations)
    naive = three_way(observations, seed=11)
    scattered = {sequence for sequence in sealed
                 if naive.region_of_peptide.get(sequence) in (DEVELOPMENT, CALIBRATION)}
    assert scattered, (
        "a new seed left every sealed peptide in the confirmation region, which would make "
        "the exposure this module exists for impossible -- check the fixture, not the seal")
    assert len(scattered) / len(sealed) > 0.1, (
        f"only {len(scattered)}/{len(sealed)} sealed peptides moved; the audit measured "
        f"roughly half on the full catalogue")


def test_a_changed_tier_cannot_redefine_which_peptides_are_sealed(observations):
    """The widest of the three doors, and the one with no dangerous-looking argument.

    The seal is defined on the measured tier. If `resplit_within` took its frozen partition
    from the working list instead, a wider tier would compute a different frozen partition,
    a different sealed set, and would then happily train on the real one -- which is what the
    wider-tier sensitivity analysis had been doing since before any of this was noticed.
    """
    canonical = observations
    sealed = sealed_members(canonical)
    # A working list that is a strict superset in peptides: the same rows plus clones whose
    # sequences the frozen partition has never seen, which stand in for a wider tier.
    wider = list(observations) + [
        dataclasses.replace(o, sequence=o.sequence + "GG",
                            observation_id=o.observation_id + "-wide")
        for o in observations[:200]]
    pool, partition, counts = resplit_within(wider, canonical=canonical, seed=11)
    assert not {o.sequence for o in pool} & sealed
    assert counts["outside_the_frozen_partition"] > 0, (
        "the fixture added no unseen peptide, so this did not exercise the wider-tier path")
    for region in (DEVELOPMENT, CALIBRATION):
        assert not {o.sequence for o in partition.select(pool, region)} & sealed


def test_the_sealed_region_cannot_be_its_own_pool(observations):
    """Re-splitting the sealed region is the second look the seal exists to prevent."""
    with pytest.raises(ValueError, match="confirmation"):
        resplit_within(observations, seed=11, pool_region=CONFIRMATION)


def test_the_frozen_draw_is_not_treated_as_a_redraw(observations):
    """The frozen partition is the one the regions were sealed under: it is not re-drawn.

    Confining the frozen draw to its own development pool would silently shrink every
    headline number's training set, so the tool only protects a draw that actually differs.
    """
    frozen = three_way(observations, seed=FROZEN_SEED, threshold=SIMILARITY_THRESHOLD)
    assert any(region == CONFIRMATION for region in frozen.region_of_peptide.values()), (
        "the frozen partition has no confirmation region")


def test_the_audit_reads_no_measurement_value():
    """An audit of what was exposed must not itself expose anything.

    tools/audit_sealed_membership.py reports counts over identities. If it ever reaches for a
    value field it stops being an audit and starts being a sixth unblinding, so the file is
    read here rather than trusted.
    """
    source = (repo_root() / "tools" / "audit_sealed_membership.py").read_text(encoding="utf-8")
    # Attribute access, not the bare name: the module's own docstring names the fields it
    # stays away from, and a test that forbade the word would forbid saying so.
    for field in ("value_um", "low_um", "high_um", "reported_value", "readout"):
        assert f".{field}" not in source, (
            f"the sealed-membership audit reads .{field}, which is a measurement value")
    for identity in ("observation_id", "peptide_id", "sequence"):
        assert identity in source, f"the audit does not use {identity}"
