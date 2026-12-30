"""A design constraint is a property of a sequence, and it is checked by reading one.

The generator currently produces freely and the pipeline filters afterwards, so a researcher
who needs "18-22 residues, cysteine at position 4, net charge +4 to +6, at most two
tryptophans" spends most of a generation budget on candidates that were never admissible.
Applying the constraint during decoding is the fix and it cannot live here: TC-SRF-AMP is a
separate project run as a subprocess in its own virtualenv, so AMPilot never sees its logits.

What lives here is the half any approach needs first, and these tests hold the two properties
that make it worth having: the vocabulary is data, and the checker reads the sequence and
nothing else. When a masking decoder exists, this is what it has to agree with -- and it must
not share code with it, because a decoder bug that emits an inadmissible sequence has to be
caught by something that does not share the decoder's assumptions.

Nothing here is about activity. A sequence that satisfies every constraint has been shown to
satisfy the constraints.
"""
from __future__ import annotations

import pytest

from amp.tools.sequence_constraints import (ALPHABET, CLASSES, ConstraintSet, Unsatisfiable,
                                            admissible_yield, check, edit_distance)


def test_an_empty_constraint_set_admits_any_peptide_and_nothing_else():
    empty = ConstraintSet()
    assert check("KRWWKWWRRC", empty).admissible
    assert check("krwwkwwrrc", empty).admissible, "case is formatting"
    assert check("KRWW KWW-RRC", empty).admissible, "so are spaces and hyphens"
    assert check("", empty).violated == ("not_a_sequence",)
    assert not check("KRXWKWWRRC", empty).admissible, "X is not one of the twenty"


def test_a_digit_in_the_input_is_refused_rather_than_quietly_removed():
    """normalize_sequence keeps only letters, and that is a trap for a checker.

    "KRWW1KWWRR" normalises to a NINE-residue peptide, which then fails a length-ten
    constraint for a reason the researcher cannot see in their own input. A checker whose
    whole job is to explain a refusal must not silently change what it was asked about.
    """
    from amp.tools.sequence_utils import normalize_sequence
    assert normalize_sequence("KRWW1KWWRR") == "KRWWKWWRR", (
        "if this stops dropping the digit, the guard below is no longer the thing to test")
    verdict = check("KRWW1KWWRR", ConstraintSet(length=(10, 10)))
    assert verdict.violated == ("not_a_sequence",), (
        "the digit must be reported, not absorbed into a length failure")


def test_every_constraint_kind_can_fail_on_its_own():
    """One kind at a time, so a failure mode cannot be attributed to the wrong rule.

    Each assertion uses a set containing ONLY the constraint it is about. An earlier version
    of this test shared one base set across all of them, and the first assertion failed
    because the fixture's charge was 7 against a range of (4, 6) -- a test fixture reporting
    the wrong rule is the same defect it is here to catch.
    """
    good = "KRWCKWRRKK"                      # 10 residues, C at 4, two W, charge 7
    assert check(good, ConstraintSet()).admissible

    assert check(good, ConstraintSet(length=(10, 12))).admissible
    assert check(good, ConstraintSet(length=(11, 12))).violated == ("length",)

    assert check(good, ConstraintSet(fixed={4: "C"})).admissible
    assert check(good, ConstraintSet(fixed={4: "W"})).violated == ("fixed:4W",)

    assert check(good, ConstraintSet(counts={"W": (0, 2)})).admissible
    assert check(good, ConstraintSet(counts={"W": (0, 1)})).violated == ("count:W",)
    assert check(good, ConstraintSet(counts={"cationic": (7, 9)})).admissible

    assert check(good, ConstraintSet(net_charge=(7, 7))).admissible
    assert check(good, ConstraintSet(net_charge=(4, 6))).violated == ("net_charge",)

    assert check(good, ConstraintSet(allowed=ALPHABET)).admissible
    assert check(good, ConstraintSet(allowed="KR")).violated == ("allowed",)

    assert check("AVILMKKKKK", ConstraintSet(max_run={"hydrophobic": 5})).admissible
    assert check("AVILMKKKKK",
                 ConstraintSet(max_run={"hydrophobic": 4})).violated == ("max_run:hydrophobic",)


def test_every_violation_is_reported_not_just_the_first():
    """A repair step and a yield measurement both need the whole list."""
    verdict = check("DDDD", ConstraintSet(length=(10, 12), fixed={4: "C"},
                                          net_charge=(4, 6)))
    assert not verdict.admissible
    assert set(verdict.violated) >= {"length", "fixed:4C", "net_charge"}


def test_a_constraint_set_that_nothing_can_satisfy_says_so_before_anything_tries():
    with pytest.raises(Unsatisfiable, match="length"):
        ConstraintSet(length=(12, 8))
    with pytest.raises(Unsatisfiable, match="position 30"):
        ConstraintSet(length=(10, 20), fixed={30: "C"})
    with pytest.raises(Unsatisfiable, match="excludes"):
        ConstraintSet(allowed="KR", fixed={1: "C"})
    with pytest.raises(Unsatisfiable, match="not a residue"):
        ConstraintSet(fixed={1: "B"})
    with pytest.raises(Unsatisfiable, match="class"):
        ConstraintSet(max_run={"greasy": 3})


def test_the_vocabulary_survives_a_round_trip_as_data():
    """It has to cross the API boundary, so prose is not an option."""
    original = ConstraintSet(length=(18, 22), fixed={4: "C"}, allowed=ALPHABET,
                             counts={"W": (0, 2), "cationic": (4, 8)},
                             net_charge=(4, 6), max_run={"hydrophobic": 3},
                             c_terminal_amide=True)
    again = ConstraintSet.from_data(original.to_data())
    assert again == original
    assert ConstraintSet.from_data(None) == ConstraintSet()
    assert ConstraintSet.from_data({}) == ConstraintSet()


def test_the_charge_constraint_uses_the_repositorys_own_charge():
    """Not a third charge implementation.

    This repository has already shipped a bug where two charge numbers disagreed because one
    could not express a C-terminal amide, so a constraint that recomputed charge here would
    be the third convention. It calls formal_charge, and the amide is a declared field rather
    than an assumption.
    """
    from amp.tools.sequence_utils import formal_charge
    sequence = "KRWWKWWRRC"
    plain = formal_charge(sequence)
    amidated = formal_charge(sequence, c_terminal_amide=True)
    assert amidated == plain + 1, "the fixture does not exercise the amide"
    assert check(sequence, ConstraintSet(net_charge=(plain, plain))).admissible
    assert check(sequence, ConstraintSet(net_charge=(plain, plain),
                                         c_terminal_amide=True)).violated == ("net_charge",)


def test_a_named_class_means_the_same_thing_to_every_caller():
    for name, members in CLASSES.items():
        assert members and all(residue in ALPHABET for residue in members), name
    # "hydrophobic" is used by both a count and a run constraint; one definition, not two.
    run = check("AVILMAVILM", ConstraintSet(max_run={"hydrophobic": 5}))
    count = check("AVILMAVILM", ConstraintSet(counts={"hydrophobic": (0, 5)}))
    assert run.violated == ("max_run:hydrophobic",)
    assert count.violated == ("count:hydrophobic",)


def test_yield_counts_unique_admissible_sequences_and_names_the_failures():
    """The metric a constrained decoder has to beat, and the two ways to fake it."""
    constraints = ConstraintSet(length=(10, 10), fixed={1: "K"})
    proposals = ["KRWWKWWRRC",      # admissible
                 "KRWWKWWRRC",      # the same one again
                 "ARWWKWWRRC",      # wrong residue at position 1
                 "KRWWKWWRR",       # too short
                 "KRWWKWWRRK"]      # admissible
    report = admissible_yield(proposals, constraints)
    assert report["proposals"] == 5
    assert report["unique_admissible"] == 2, "forty copies of one peptide is not forty"
    assert report["failures"]["duplicate"] == 1
    assert report["failures"]["fixed:1K"] == 1
    assert report["failures"]["length"] == 1
    assert report["yield"] == pytest.approx(2 / 5)


def test_a_repair_that_replaces_the_proposal_is_not_a_repair():
    """Bounding the edit distance is what keeps a constrained decoder honest.

    Satisfying a constraint by emitting something the generator never suggested makes the
    generator irrelevant -- the control for that is a solver with no generator scores at all.
    So a harness that repairs has to be able to say how far it moved, and a move that is too
    far counts as a failure rather than as a success.
    """
    constraints = ConstraintSet(length=(10, 10), fixed={1: "K"})
    reference = ["ARWWKWWRRC", "ARWWKWWRRC"]
    repaired = ["KRWWKWWRRC",   # one substitution: a repair
                "KKKKKKKKKK"]   # nine: a replacement
    assert edit_distance(reference[0], repaired[0]) == 1
    report = admissible_yield(repaired, constraints, reference=reference, max_edits=2)
    assert report["unique_admissible"] == 1
    assert report["failures"]["too_far"] == 1


def test_an_edit_budget_that_cannot_be_checked_refuses_rather_than_waives():
    """A proposal with no reference must not count as being within the budget.

    `admissible_yield` used to guard the bound with `index < len(references)`, so a proposal
    past the end of a short reference list skipped the edit check entirely and was counted
    admissible. An external review found the same defect in the generator's own bounded
    decoder, where an EMPTY reference sequence bypassed an eight-edit limit and let four
    sequences per published set exceed it -- the counts there were 744 and 222 where an
    independent recount gave 740 and 218.

    The shape of the defect is what matters: a budget silently waived exactly where it cannot
    be applied reports a full yield for the arm that was supposed to be the constrained one.
    So an unusable reference is now its own named failure.
    """
    from amp.tools.sequence_constraints import ConstraintSet, admissible_yield

    constraints = ConstraintSet(length=(10, 10))
    proposals = ["KRWWKWWRRW", "FLPIIGKLLS", "GLFDIIKKIA"]

    # One reference for three proposals: the second and third cannot be checked.
    short = admissible_yield(proposals, constraints, reference=["KRWWKWWRRW"], max_edits=2)
    assert short["unique_admissible"] == 1, (
        "only the proposal whose reference exists may be admitted")
    assert short["failures"].get("no_reference") == 2, (
        "the two proposals with no reference are refused by name, not waived")

    # An empty string is a reference that is present and unusable. Same answer.
    empty = admissible_yield(proposals, constraints,
                             reference=["KRWWKWWRRW", "", "   "], max_edits=2)
    assert empty["unique_admissible"] == 1
    assert empty["failures"].get("no_reference") == 2

    # With no budget at all there is nothing to check and nothing to refuse.
    unbounded = admissible_yield(proposals, constraints)
    assert unbounded["unique_admissible"] == 3 and not unbounded["failures"]

    # And a real reference within the budget still passes, so the guard is not just a block.
    near = admissible_yield(["KRWWKWWRRW"], constraints,
                            reference=["KRWWKWWRRK"], max_edits=2)
    assert near["unique_admissible"] == 1 and not near["failures"]
