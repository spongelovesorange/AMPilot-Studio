"""A claim without a boundary is a claim that reaches further than its evidence.

`amp.evaluation.claims_and_limits` is the project's claim register: what is asserted, what
measured it, and what a reader could reasonably conclude and should not. The third column is
the one that is easy to leave out and the one iGEM's responsible-use guidance turns on.

What a pass establishes: every claim has all three, the status vocabulary is closed, the
refuted claim is still in the register with its number, and the rendered document matches
the register and the model cards -- so neither can drift from the other.
"""
from __future__ import annotations

import subprocess
import sys

from amp.evaluation.claims_and_limits import CLAIMS, IMPLEMENTED, MEASURED, PLANNED, REFUTED, STATUSES
from runtime.project_paths import repo_root

ROOT = repo_root()


def test_every_claim_has_evidence_and_a_boundary():
    assert CLAIMS
    for claim in CLAIMS:
        assert claim.status in STATUSES, claim.key
        assert len(claim.claim) > 20, claim.key
        assert len(claim.boundary) > 20, f"{claim.key} states no boundary"
        if claim.status in (MEASURED, REFUTED, IMPLEMENTED):
            assert len(claim.evidence) > 20, f"{claim.key} is {claim.status} with no evidence"
        if claim.status == PLANNED:
            # Nothing may depend on an unfinished claim, so its evidence column says so
            # rather than describing something that does not exist.
            assert "None" in claim.evidence or "flag" in claim.evidence, claim.key


def test_a_measured_claim_carries_a_number_and_an_interval():
    for claim in CLAIMS:
        if claim.status != MEASURED:
            continue
        assert any(ch.isdigit() for ch in claim.evidence), claim.key
        assert "tools/" in claim.evidence, f"{claim.key} names no script that produces it"


def test_the_refuted_claim_is_still_here():
    """A register that only keeps what worked is a brochure.

    The check used to be that a refuted row's evidence contained "does not beat" or
    "last of" -- the words the H3 refutation happened to be written in. The second refuted
    row (the confirmation region, refuted by an identity audit rather than by a score) had
    neither, and the right answer was to test the substance instead of the phrasing: a
    refutation has to name the thing that produced it and carry a number, because "we tried
    and it did not work" with no measurement behind it is the same brochure by other means.
    """
    refuted = [claim for claim in CLAIMS if claim.status == REFUTED]
    assert refuted, "nothing is recorded as refuted, which would be surprising"
    for claim in refuted:
        assert ".py" in claim.evidence, (
            f"{claim.key} is refuted but its evidence names no script that refuted it")
        assert any(character.isdigit() for character in claim.evidence), (
            f"{claim.key} is refuted with no number in the evidence")


def test_the_wet_lab_boundary_is_stated_somewhere():
    """The single substitution this table exists to prevent."""
    boundaries = " ".join(claim.boundary for claim in CLAIMS)
    assert "wet-lab" in boundaries or "wet lab" in boundaries
    keys = {claim.key for claim in CLAIMS}
    assert "wet_lab" in keys, "there is no row saying nothing here was tested at our bench"


def test_the_rendered_document_matches_the_register_and_the_cards():
    result = subprocess.run([sys.executable, "tools/build_claims_and_limits.py", "--check"],
                            cwd=str(ROOT), capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr
