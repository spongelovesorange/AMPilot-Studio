"""Two blends called themselves "boman_like" and neither was Boman's index.

One lived in `deterministic_profile` as `0.5 + 2.0*charged + 1.2*aromatic - 0.8*hydrophobic`,
four constants with no source. The other lived in `candidate_evidence_dossier` as
`(|net charge at 7.4| + sum of positive Kyte-Doolittle) / length`. They fed different surfaces
-- the first reference peptides, the second the candidate comparison table -- so a researcher
comparing their candidate against a reference was comparing two different quantities under one
name. On a magainin-like sequence they differed 2.79-fold; on a purely cationic one, one
returned 2.50 and the other 0.00.

Boman's actual index is published, has a reference implementation, and has a value an
independent database agrees with, so there was no reason to keep either blend.
"""
from __future__ import annotations

import pytest

from amp.tools.sequence_utils import (BOMAN_HIGH_BINDING, BOMAN_SIDE_CHAIN_ENERGY,
                                      boman_index)

# The example in the R package `Peptides`, which cites YADAMP entry 845 for the same sequence.
REFERENCE_SEQUENCE = "FLPVLAGLTPSIVPKLVCLLTKKC"
REFERENCE_VALUE = -1.235833


def test_it_reproduces_the_published_reference_value():
    """The point of using a published index is matching the published number."""
    assert boman_index(REFERENCE_SEQUENCE) == pytest.approx(REFERENCE_VALUE, abs=1e-6)
    # And the independent database value, to the precision it is reported at.
    assert boman_index(REFERENCE_SEQUENCE) == pytest.approx(-1.24, abs=0.01)


def test_the_scale_is_the_published_one_including_what_it_is_missing():
    """Nineteen residues, not twenty: proline has no value in the published scale.

    The reference implementation drops it and still divides by the full length, so a proline
    contributes zero while counting in the denominator. That is reproduced rather than
    corrected -- but it is declared, because proline-rich AMPs are an entire class and for
    those the index is computed as though their prolines were neutral.
    """
    assert len(BOMAN_SIDE_CHAIN_ENERGY) == 19
    assert "P" not in BOMAN_SIDE_CHAIN_ENERGY
    # Arginine is the extreme of the scale, which is why cationic AMPs score high on it.
    assert min(BOMAN_SIDE_CHAIN_ENERGY, key=BOMAN_SIDE_CHAIN_ENERGY.get) == "R"
    assert BOMAN_SIDE_CHAIN_ENERGY["R"] == -14.92

    # The proline behaviour, stated as a test so it cannot be "fixed" by accident: adding a
    # proline lowers the index purely by growing the denominator.
    assert boman_index("KKKK") > boman_index("KKKKP")


def test_the_sign_convention_puts_protein_binders_high():
    """Negated, so higher means more protein-binding -- the convention the 2.48 line assumes.

    Sources disagree on the sign, so this pins the one the threshold belongs to.
    """
    assert boman_index("RRRRRRKKKK") > BOMAN_HIGH_BINDING, "a polycation binds proteins"
    assert boman_index("LLLLLLLLLL") < 0, "a polyleucine is the membrane-acting extreme"
    # A real antimicrobial peptide sits below the line: that is Boman's own point.
    assert boman_index("GIGAVLKVLTTGLPALISWIKRKRQQ") < BOMAN_HIGH_BINDING


def test_one_definition_reaches_both_the_candidate_and_the_reference():
    """The two surfaces were the whole problem, so they are checked against each other."""
    from amp.analysis.deterministic_profile import build_sequence_review_profiles

    sequence = "KWKLFKKIGDGKFLHSAKKFGKAFVGEIMNS"
    rule = build_sequence_review_profiles(sequence)["rule_computed_profile"]
    assert rule["boman_index"]["value"] == pytest.approx(boman_index(sequence), abs=1e-6)
    # The method string names the source rather than describing a house blend.
    assert "Boman (2003)" in rule["boman_index"]["method"]
    assert "2.48" in rule["boman_index"]["method"]
    assert "Proline" in rule["boman_index"]["limitation"]


def test_the_liability_threshold_is_the_published_line():
    """An unsourced 2.0 on an unsourced blend became the source's own 2.48."""
    from amp.bench.translation_risk import BOMAN_BINDING_WATCH

    assert BOMAN_BINDING_WATCH == BOMAN_HIGH_BINDING == 2.48


def test_no_boman_like_blend_survives_anywhere():
    """Both blends are gone, not merely unreferenced."""
    import pathlib

    repo = pathlib.Path(__file__).resolve().parents[2]
    for name in ("backend/amp/analysis/deterministic_profile.py",
                 "backend/amp/analysis/candidate_evidence_dossier.py"):
        source = (repo / name).read_text()
        # The old identifiers must not be computed any more. They may still be named in a
        # comment explaining what was replaced, so the check is on the key, not the word.
        assert '"boman_like_binding_proxy":' not in source
        assert "def _boman_like_proxy" not in source


def test_the_missing_proline_is_flagged_only_where_it_decides_something():
    """A caveat on every peptide is noise; a caveat on the ones it changes is a finding.

    Measured over the 1040 real candidate sequences in this deployment: 32.4 % contain a
    proline, 0.9 % are more than a fifth proline, and the published convention changes the
    verdict for 12 of them -- 1.2 %. The worst, LPFQQKPN at a quarter proline, reads 1.92 under
    the published convention and 2.56 without it, which is the difference between
    "membrane-acting" and "binds proteins".
    """
    from amp.tools.sequence_utils import boman_index_detail

    decides = boman_index_detail("LPFQQKPN")
    assert decides["proline_fraction"] == pytest.approx(0.25, abs=1e-4)
    assert decides["value"] == pytest.approx(1.92, abs=0.01)
    assert decides["value_if_proline_excluded"] == pytest.approx(2.56, abs=0.01)
    assert decides["proline_convention_decides"] is True

    # Half proline, but already far above the line: the convention changes nothing, so no flag.
    already_high = boman_index_detail("PPPPRRRR")
    assert already_high["proline_fraction"] == pytest.approx(0.5, abs=1e-4)
    assert already_high["value"] > BOMAN_HIGH_BINDING
    assert already_high["proline_convention_decides"] is False

    # No proline at all: nothing to decide.
    assert boman_index_detail("KWKLFKKIGDGKFLHSAKKFGKAFVGEIMNS")["proline_convention_decides"] is False


def test_the_undecided_verdict_reaches_the_liability_list():
    """Computed once beside the value and read, rather than recomputed by each reader."""
    from amp.bench.translation_risk import in_vivo_liabilities

    flagged = in_vivo_liabilities({"boman_index": 1.92,
                                   "boman_proline_convention_decides": True})["liabilities"]
    names = [entry["liability"] for entry in flagged]
    assert names == ["protein_binding_undecided"]
    assert "proline" in flagged[0]["basis"]
    # It says the reading is unestablished, not that the peptide binds proteins.
    assert "unestablished" in flagged[0]["in_vivo_meaning"]

    # Above the line it is the ordinary liability, not the undecided one.
    high = in_vivo_liabilities({"boman_index": 7.46,
                                "boman_proline_convention_decides": False})["liabilities"]
    assert [e["liability"] for e in high] == ["protein_binding"]
