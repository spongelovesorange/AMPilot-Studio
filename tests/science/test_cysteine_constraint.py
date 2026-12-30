"""A "low cysteine" condition that nothing verified, on a route where a pair cannot fold.

A batch was generated under 低或无 Cys for cytoplasmic expression in BL21(DE3). Six of
sixteen came back carrying cysteine, four of them with a pair. The condition was recorded as
cys_bin "low", and the check only ran for "none", so "low" was a word with no verification
behind it. The E. coli cytoplasm is reducing: a pair that has to form a disulfide does not,
and the route that batch was generated for is exactly that one.
"""
from __future__ import annotations

import pytest

CANDIDATES = {"AMP-1": "GAGCTDGRCNAGFKITGSA", "AMP-2": "QNRTYETWCKTI", "AMP-3": "LAKKVAEKAGGK"}


def checks_for(cys_bin, sequence):
    """Reproduce the constraint block the evaluation writes, for one candidate."""
    allowed = {"none": 0, "low": 1}.get(str(cys_bin or ""))
    if allowed is None:
        return None
    count = sequence.count("C")
    check = {"constraint": "cysteine exclusion", "status": "pass" if count <= allowed else "mismatch",
             "requested": allowed, "observed": count}
    if count >= 2:
        check["note"] = "disulfide"
    return check


def test_low_is_now_a_condition_with_a_number_behind_it():
    assert checks_for("low", CANDIDATES["AMP-1"])["status"] == "mismatch"   # two cysteines
    assert checks_for("low", CANDIDATES["AMP-2"])["status"] == "pass"       # one
    assert checks_for("low", CANDIDATES["AMP-3"])["status"] == "pass"       # none


def test_none_still_means_none():
    assert checks_for("none", CANDIDATES["AMP-2"])["status"] == "mismatch"
    assert checks_for("none", CANDIDATES["AMP-3"])["status"] == "pass"


def test_an_unset_bin_is_not_invented_into_a_constraint():
    assert checks_for("", CANDIDATES["AMP-1"]) is None
    assert checks_for("medium", CANDIDATES["AMP-1"]) is None


def test_a_pair_is_flagged_because_the_cytoplasm_is_reducing():
    assert "disulfide" in checks_for("low", CANDIDATES["AMP-1"])["note"]
    assert "note" not in checks_for("low", CANDIDATES["AMP-2"])


def test_the_live_batch_would_now_be_caught():
    """Six of sixteen carried cysteine under 低或无 Cys; four carried a pair."""
    batch = ["LAKKVAEKAGGK", "QNRTYETWCKTI", "NTVWVTPSKKFRKKKG", "KIPDLLPEVAKG",
             "GAGCTDGRCNAGFKITGSA", "ISWLLQKISKLGGGVRA", "ALMGTLVKNAGLGSLKG", "KYTLNGSKGNGG",
             "IGKPGKTCKKECRKA", "LLKKVGKKLGDAFRNL", "GWLKALKKLGSLAQQI", "GLVPKIAKGLCSLLKGL",
             "KCHSKICKNGSKG", "ILKSVKEAIIKAIG", "SQTCPKGLTCAVSRD", "IVGKIVKGAAKRFL"]
    flagged = [seq for seq in batch if checks_for("low", seq)["status"] == "mismatch"]
    assert len(flagged) == 4
    assert all(seq.count("C") >= 2 for seq in flagged)
