"""The hydrophobic moment is Eisenberg's, on his scale, over a window, at the right angle.

Three parameters, each of which this repository had wrong, and each of which changes the
number. It used the Kyte-Doolittle scale instead of Eisenberg's normalised consensus, the mean
over the whole sequence instead of the maximum over an 11-residue window, and reported a
"beta moment at 160 degrees", which is neither the helix periodicity (100) nor the strand's
(180).

It is a model input -- "hydrophobic_moment" is in predictor_training.FEATURE_NAMES -- so the
values below are not cosmetic, and the change that fixed them moved every one of them by
roughly a factor of two with 1,923 tests passing. Nothing asserted them. This does.
"""
import pytest

from amp.tools.sequence_utils import (ALPHA_HELIX_ANGLE, BETA_STRAND_ANGLE, MOMENT_WINDOW,
                                      estimate_hydrophobic_moment, hydrophobic_moment)

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"
PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"
POLY_K = "KKKKKKKKKKKK"

# The published amphipathicity threshold: <muH> of about 0.20 or more suggests an amphipathic
# helix. It is defined on Eisenberg's scale, so it only means anything if we are on that scale.
AMPHIPATHIC_THRESHOLD = 0.20


def test_the_threshold_separates_real_amps_from_the_control():
    """The test that matters. On the previous implementation poly-lysine scored 0.367 -- above
    the threshold, so the textbook non-amphipathic control would have been called an
    amphipathic helix. The three real AMPs have to clear it and poly-K has to fail it."""
    for peptide in (MELITTIN, MAGAININ2, PEXIGANAN):
        assert hydrophobic_moment(peptide) > AMPHIPATHIC_THRESHOLD, peptide
    assert hydrophobic_moment(POLY_K) < AMPHIPATHIC_THRESHOLD


def test_poly_lysine_is_near_zero_and_not_merely_last():
    """Ordering was already right before this change -- poly-K came last. The magnitude was
    not: 0.367 against melittin's 1.229 is 30% of it. A non-amphipathic peptide has to be near
    zero, not a third of the way to melittin."""
    assert hydrophobic_moment(POLY_K) < 0.1
    assert hydrophobic_moment(POLY_K) < hydrophobic_moment(MELITTIN) / 5


def test_the_values_are_on_eisenbergs_scale_not_kyte_doolittles():
    """Kyte-Doolittle's range is far wider, so every moment computed on it came out about
    twice as large. These are modlAMP's numbers for the four reference peptides; if the scale
    silently changes back, they move by that factor and this fails."""
    assert hydrophobic_moment(MELITTIN) == pytest.approx(0.574, abs=0.002)
    assert hydrophobic_moment(MAGAININ2) == pytest.approx(0.689, abs=0.002)
    assert hydrophobic_moment(PEXIGANAN) == pytest.approx(0.794, abs=0.002)
    assert hydrophobic_moment(POLY_K) == pytest.approx(0.031, abs=0.002)


def test_a_window_maximum_and_not_a_whole_sequence_mean():
    """An amphipathic stretch inside a longer peptide is what the window finds. Averaging over
    the whole sequence dilutes it: the same helix padded with glycine has to keep its moment."""
    padded = MAGAININ2 + "GGGGGGGGGGGG"
    assert hydrophobic_moment(padded) == pytest.approx(hydrophobic_moment(MAGAININ2), abs=0.02)
    assert MOMENT_WINDOW == 11


def test_the_sheet_moment_uses_the_strand_periodicity():
    """180 degrees per residue for a beta strand. The dossier reported 160, which is neither."""
    assert BETA_STRAND_ANGLE == 180.0 and ALPHA_HELIX_ANGLE == 100.0
    assert hydrophobic_moment(MELITTIN, BETA_STRAND_ANGLE) != pytest.approx(
        hydrophobic_moment(MELITTIN, ALPHA_HELIX_ANGLE), abs=0.05)


def test_one_moment_one_value():
    """The dossier had its own copy over whatever scale the caller passed. Both now resolve to
    the same function, so a candidate's displayed moment is the one the models were given."""
    from amp.analysis.candidate_evidence_dossier import _hydrophobic_moment

    for peptide in (MELITTIN, MAGAININ2, PEXIGANAN, POLY_K):
        assert _hydrophobic_moment(peptide, {"A": 99.0}, ALPHA_HELIX_ANGLE) == (
            hydrophobic_moment(peptide))
        assert estimate_hydrophobic_moment(peptide) == hydrophobic_moment(peptide)


def test_it_is_a_model_input_so_this_file_has_to_exist():
    from amp.tools.predictor_training import FEATURE_NAMES

    assert "hydrophobic_moment" in FEATURE_NAMES


MODLAMP_REFERENCE = [
    ("GIGAVLKVLTTGLPALISWIKRKRQQ", 0.573884),
    ("GIGKFLHSAKKFGKAFVGEIMNS", 0.688802),
    ("GIGKFLKKAKKFGKAFVKILKK", 0.793553),
    ("KKKKKKKKKKKK", 0.030911),
    ("ACDEFGHIKLMNPQRSTVWY", 0.277837),
    ("AKKAAKKAAKKA", 0.635652),
]


@pytest.mark.parametrize("sequence,expected", MODLAMP_REFERENCE)
def test_it_matches_modlamp_on_every_standard_sequence(sequence, expected):
    """The vector sum is computed here rather than by calling calculate_moment, so this is what
    stops the arithmetic drifting from the reference. modlAMP's own values, to 1e-6."""
    assert hydrophobic_moment(sequence) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize("sequence,expected", MODLAMP_REFERENCE)
def test_the_reference_implementation_still_agrees(sequence, expected):
    """And the other direction: if modlAMP changes its scale or its windowing in a future
    version, this fails rather than our numbers silently parting from the package we cite."""
    from modlamp.descriptors import PeptideDescriptor

    descriptor = PeptideDescriptor(sequence, "eisenberg")
    descriptor.calculate_moment(window=MOMENT_WINDOW, angle=100, modality="max")
    assert float(descriptor.descriptor[0][0]) == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize("sequence", ["AKKAXKKAAKKA", "AKKABZKAAKKA", "AKKAUKKAAKKA"])
def test_a_residue_outside_the_twenty_does_not_crash(sequence):
    """X is ordinary -- UniProt carries it, and B and Z are ambiguity codes. modlAMP raises
    KeyError on all three, so switching this function to calculate_moment turned a sequence a
    researcher can paste into a crash inside predict_candidate. The scale has no value for
    them, so they contribute nothing, which is what the previous implementation did."""
    value = hydrophobic_moment(sequence)
    assert value is not None and 0.0 <= value < 2.0


def test_the_crash_is_gone_from_the_prediction_path():
    """Where it actually bit: predict_candidate raised KeyError: 'X' for the whole candidate."""
    from amp.tools.predictors import predict_candidate

    rows = predict_candidate({"candidate_id": "T", "sequence": "AKKAXKKAAKKA"}, None)
    assert rows, "a sequence with a non-standard residue produced no predictions at all"


@pytest.mark.parametrize("sequence", ["", "K", "KW", "KWK"])
def test_a_sequence_too_short_to_carry_a_moment_returns_none(sequence):
    """A moment needs one full period of its angle: 3.6 residues at 100 degrees, so four. Below
    that it is the magnitude of whatever hydrophobicity is present -- a single lysine returned
    1.500, above melittin's 0.574, which would rank a 1-mer as the most amphipathic peptide in
    a batch. None is a value a caller has to handle; 1.500 is a confident wrong answer."""
    assert hydrophobic_moment(sequence) is None


def test_four_residues_is_enough_at_the_helix_angle_and_two_at_the_strand_angle():
    assert hydrophobic_moment("KWKL") is not None
    assert hydrophobic_moment("KW", BETA_STRAND_ANGLE) is not None
    assert hydrophobic_moment("K", BETA_STRAND_ANGLE) is None


def test_the_feature_vector_still_gets_a_float():
    """FEATURE_NAMES needs a number. _feature_vector already maps a missing feature to 0.0 and
    the dossier records residue_alphabet separately, so this is not the only record."""
    assert estimate_hydrophobic_moment("K") == 0.0
    assert isinstance(estimate_hydrophobic_moment("AKKAAKKAAKKA"), float)
