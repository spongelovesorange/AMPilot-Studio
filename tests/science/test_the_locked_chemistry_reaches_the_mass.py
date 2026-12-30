"""The "exact formula" ignored the C-terminal amide, and the displayed mass ignores disulfides.

Two masses live in one dossier and they are two different molecular states:

  * `calculated_method_dependent` carries the **reduced linear** mass -- sequence only, by
    design, since that whole section declares that termini, cyclization and modifications are
    not interpreted as chemistry.
  * `chemistry_dependent` carries the **locked** state, and exists for no other purpose.

The locked one was not locking the C terminus. An amidated pexiganan returned a formula
byte-identical to the free acid's, under the key `exact_formula`. Amidation is the commonest
modification in AMP design and it moves the monoisotopic mass by -0.984 Da -- the shift
amidation is recognised by on a spectrum -- so the one number a wet-lab team would set an MS
target from was the wrong molecule's.

The registry's own implementation note then claimed the disulfide correction for the displayed
mass, which does not apply it. For a three-disulfide defensin the displayed mass is 6.047 Da
above the bonded form and the m/z is off by 6.047/z. That is not a bug in the calculation --
the reduced form is the right thing for a sequence-only section -- it was a bug in the
sentence describing it, and now the section says what it omits where the number is read.
"""
import pytest

from amp.analysis.candidate_evidence_dossier import (
    MONO_ELEMENT_MASS,
    _mass_from_formula,
    _peptide_formula,
    build_candidate_chemistry,
    build_chemistry_dependent_metrics,
    build_method_dependent_metrics,
)
from amp.tools.sequence_utils import normalize_sequence

PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"
DEFENSIN = "DHYNCVSSGGQCLYSACPIFTKIQGTCYRGKAKCCK"
AMIDATION_SHIFT = -0.98401          # -O +N +H
DISULFIDE_SHIFT = -2.01565          # -2H, two monoisotopic hydrogens


def chemistry(sequence, **record):
    return build_candidate_chemistry({"sequence": sequence, **record}, normalize_sequence(sequence))


def locked(sequence, **record):
    return build_chemistry_dependent_metrics(chemistry(sequence, **record), sequence)


def test_the_amide_changes_the_formula():
    """-O +N +H. The free acid's hydroxyl becomes an amide; the element counts must move."""
    free = _peptide_formula(PEXIGANAN)
    amide = _peptide_formula(PEXIGANAN, c_terminal_amide=True)
    assert amide["O"] == free["O"] - 1
    assert amide["N"] == free["N"] + 1
    assert amide["H"] == free["H"] + 1


def test_the_amide_moves_the_monoisotopic_mass_by_the_published_shift():
    free = _mass_from_formula(_peptide_formula(PEXIGANAN), MONO_ELEMENT_MASS)
    amide = _mass_from_formula(_peptide_formula(PEXIGANAN, c_terminal_amide=True), MONO_ELEMENT_MASS)
    assert amide - free == pytest.approx(AMIDATION_SHIFT, abs=1e-4)


def test_the_locked_chemistry_section_applies_the_amide():
    """The defect: these two were byte-identical."""
    free, amide = locked(PEXIGANAN), locked(PEXIGANAN, c_terminus="c_terminal_amide")
    assert free["exact_formula"]["value"]["formula"] != amide["exact_formula"]["value"]["formula"]
    assert (amide["monoisotopic_mass"]["value"] - free["monoisotopic_mass"]["value"]
            == pytest.approx(AMIDATION_SHIFT, abs=1e-4))
    assert (amide["average_mass"]["value"] - free["average_mass"]["value"]
            == pytest.approx(AMIDATION_SHIFT, abs=5e-3))


def test_a_free_acid_is_unchanged_by_the_repair():
    """Every candidate today is a free acid, so this is the number that must not have moved."""
    assert locked(PEXIGANAN)["exact_formula"]["value"]["formula"] == "C122H209N31O23"


def test_the_disulfide_shift_is_two_hydrogens_per_bond():
    bonded = _mass_from_formula(_peptide_formula(DEFENSIN, disulfide_count=3), MONO_ELEMENT_MASS)
    reduced = _mass_from_formula(_peptide_formula(DEFENSIN), MONO_ELEMENT_MASS)
    assert bonded - reduced == pytest.approx(3 * DISULFIDE_SHIFT, abs=1e-3)
    assert reduced - bonded == pytest.approx(6.047, abs=1e-3)


def test_the_sequence_only_section_says_what_it_leaves_out():
    """It is the reduced linear form on purpose; a reader of the number has to be told."""
    seq = normalize_sequence(DEFENSIN)
    chem = chemistry(DEFENSIN, disulfide_bonds=[[5, 34], [12, 36], [17, 35]],
                     c_terminus="c_terminal_amide")
    note = build_method_dependent_metrics(seq, chem)["declared_chemistry_not_applied_to_this_mass"]
    assert note["value"]["declared_disulfide_count"] == 3
    assert note["value"]["c_terminal_amide_declared"] is True
    assert note["value"]["disulfide_shift_da"] == pytest.approx(3 * DISULFIDE_SHIFT, abs=1e-4)
    assert note["value"]["amide_shift_da"] == pytest.approx(AMIDATION_SHIFT, abs=1e-4)
    assert "chemistry_dependent" in note["value"]["where_the_corrected_mass_is"]


def test_a_candidate_with_no_declared_chemistry_reports_nothing_to_apply():
    """So the flag cannot become noise on the free-acid candidates that are all of them today."""
    note = build_method_dependent_metrics(
        normalize_sequence(PEXIGANAN), chemistry(PEXIGANAN))["declared_chemistry_not_applied_to_this_mass"]
    assert note["value"]["declared_disulfide_count"] == 0
    assert note["value"]["c_terminal_amide_declared"] is False
    assert note["value"]["disulfide_shift_da"] == 0.0
    assert note["value"]["amide_shift_da"] == 0.0


def test_the_registry_no_longer_claims_the_disulfide_correction_for_the_displayed_mass():
    from amp.evaluation.registry import profile_registry_summary

    mass = profile_registry_summary()["canonical_implementations"]["mass"]
    assert "REDUCED LINEAR" in mass
    assert "chemistry_dependent" in mass
    assert "plus one H2O for the free termini;" in mass, (
        "the note must not read 'and minus 2H per declared disulfide' for this path")
