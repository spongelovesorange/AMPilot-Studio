"""Utility functions for lightweight AMP sequence metrics."""
from __future__ import annotations

import math
from functools import lru_cache
from math import cos, inf, radians, sin, sqrt
from typing import Any

AminoAcidProperties = {
    "A": {"hydrophobicity": 1.8, "charge": 0, "volume": 88.6},
    "R": {"hydrophobicity": -4.5, "charge": 1, "volume": 173.4},
    "N": {"hydrophobicity": -3.5, "charge": 0, "volume": 96.0},
    "D": {"hydrophobicity": -3.5, "charge": -1, "volume": 91.0},
    "C": {"hydrophobicity": 2.5, "charge": 0, "volume": 108.5},
    "E": {"hydrophobicity": -3.5, "charge": -1, "volume": 109.1},
    "Q": {"hydrophobicity": -3.5, "charge": 0, "volume": 114.1},
    "G": {"hydrophobicity": -0.4, "charge": 0, "volume": 60.1},
    "H": {"hydrophobicity": -3.2, "charge": 0.1, "volume": 118.0},
    "I": {"hydrophobicity": 4.5, "charge": 0, "volume": 166.7},
    "L": {"hydrophobicity": 3.8, "charge": 0, "volume": 166.7},
    "K": {"hydrophobicity": -3.9, "charge": 1, "volume": 168.6},
    "M": {"hydrophobicity": 1.9, "charge": 0, "volume": 170.8},
    "F": {"hydrophobicity": 2.8, "charge": 0, "volume": 189.9},
    "P": {"hydrophobicity": -1.6, "charge": 0, "volume": 112.7},
    "S": {"hydrophobicity": -0.8, "charge": 0, "volume": 89.0},
    "T": {"hydrophobicity": -0.7, "charge": 0, "volume": 116.1},
    "W": {"hydrophobicity": -0.9, "charge": 0, "volume": 227.8},
    "Y": {"hydrophobicity": -1.3, "charge": 0, "volume": 193.6},
    "V": {"hydrophobicity": 4.2, "charge": 0, "volume": 140.0},
}

AA_MW = {
    "A": 89.10,
    "R": 174.20,
    "N": 132.12,
    "D": 133.10,
    "C": 121.16,
    "E": 147.13,
    "Q": 146.15,
    "G": 75.07,
    "H": 155.16,
    "I": 131.17,
    "L": 131.17,
    "K": 146.19,
    "M": 149.21,
    "F": 165.19,
    "P": 115.13,
    "S": 105.09,
    "T": 119.12,
    "W": 204.23,
    "Y": 181.19,
    "V": 117.15,
}

AROMATIC_SET = {"F", "W", "Y", "H", "R"}
CYS_SET = {"C"}
PRO_SET = {"P"}
GLY_SET = {"G"}
ALIPHATIC_SET = {"A", "V", "L", "I", "M", "P"}


def normalize_sequence(sequence: str) -> str:
    return "".join([a for a in str(sequence or "").upper().replace("-", "") if a.isalpha()])


def valid_sequence_length(sequence: str) -> int:
    return len(normalize_sequence(sequence))


def amino_acid_counts(sequence: str) -> dict[str, int]:
    seq = normalize_sequence(sequence)
    counts: dict[str, int] = {}
    for aa in seq:
        counts[aa] = counts.get(aa, 0) + 1
    return counts


# The integer charge the AMP literature reports, and the rule it reports it by. Verified
# against the primary records rather than assumed, because the three major databases disagree
# with each other and with us on the same peptide:
#   APD AP00146 melittin "Net charge: 6" and AP00144 magainin-2 "Net charge: 3" -- integers,
#     no pI at all, and NOT reproducible from any single formula: His counts +1 in histatin 5
#     (AP00505, reported 12, which needs all seven) and 0 in magainin-2 and buforin II.
#   DRAMP03002 melittin +5, DRAMP02271 magainin-2 +4 -- (K+R+H)-(D+E), His always +1, and the
#     record says "C-terminal Modification: Not included yet", so melittin's natural amide is
#     dropped.
#   DBAASP documents its own rule: "the sum of charges of charged amino acid residues
#     (K, R, D, E) ... at neutral pH" -- His excluded -- giving magainin-2 3.00.
#   Mason et al., Antimicrob Agents Chemother 2006;50:3305-3311 Table 1 gives magainin-2 a
#     "nominal charge" of +5 at pH 5.5 and +4 at neutral, the difference being the His switch,
#     and notes the peptides "are all C-terminally amidated, contributing one extra positive
#     charge overall".
# This deployment reported only a Bjellqvist Henderson-Hasselbalch value -- melittin 4.550,
# magainin-2 2.585 -- unlabelled, matching none of those. Both quantities are now reported,
# each with its rule named, because a reviewer reads the integer and the model consumes the
# fraction, and collapsing them into one "net charge" is what made our number incomparable.
FORMAL_CHARGE_RULE = ("(K+R) - (D+E) at pH 7, histidine counted as 0, +1 for a C-terminal "
                      "amide; the DBAASP convention, and the one most AMP papers report")


# Pace et al., Protein Sci 4:2411-2423 (1995): the per-residue contributions to A280.
# One copy, because there were four in a single expression in candidate_evidence_dossier.py and
# this module now has a second caller in amp/bench/synthesis_risk.py.
EXTINCTION_TRP = 5500
EXTINCTION_TYR = 1490
EXTINCTION_CYSTINE = 125


# Boman's protein-interaction index: side-chain transfer free energies summed over the sequence
# and divided by its length, negated so that a HIGHER number means more protein-binding
# potential. Boman (2003) proposed it to separate peptides that act on proteins (hormones) from
# peptides that act on membranes (antimicrobials), and put the high-binding line at 2.48.
#
# This replaced two different in-house blends that both called themselves "boman_like". Neither
# was this calculation, they disagreed with each other by up to 2.79x, and for a purely cationic
# peptide one returned 2.50 while the other returned 0.00.
#
# PROLINE IS ABSENT FROM THE PUBLISHED SCALE -- nineteen residues, not twenty. The reference
# implementation (R `Peptides`) drops it with na.rm and still divides by the full length, so a
# proline contributes zero while counting in the denominator. That behaviour is reproduced here
# rather than corrected, because matching the published number is the point of using a published
# index; but it is declared, and it matters for this domain specifically: proline-rich AMPs are
# an entire class, and for those the index is computed as though their prolines were neutral.
BOMAN_SIDE_CHAIN_ENERGY = {
    "L": 4.92, "I": 4.92, "V": 4.04, "F": 2.98, "M": 2.35, "W": 2.33, "A": 1.81, "C": 1.28,
    "G": 0.94, "Y": -0.14, "T": -2.57, "S": -3.40, "H": -4.66, "Q": -5.54, "K": -5.55,
    "N": -6.64, "E": -6.81, "D": -8.72, "R": -14.92,
}
BOMAN_HIGH_BINDING = 2.48
BOMAN_REFERENCE = (
    "Boman, Antibacterial peptides: basic facts and emerging concepts, J Intern Med "
    "254(3):197-215 (2003); side-chain transfer energies on the Radzicka & Wolfenden "
    "cyclohexane-to-water scale, summed and divided by length, negated so that higher means "
    "more protein-binding potential, with 2.48 as the high-binding line. Verified against the "
    "reference implementation in the R package Peptides: FLPVLAGLTPSIVPKLVCLLTKKC returns "
    "-1.235833, which the YADAMP database independently reports as -1.24. Proline is absent "
    "from the published scale and contributes zero while still counting in the length, as in "
    "the reference implementation")


def boman_index(sequence: str) -> float:
    """Boman's protein-interaction index in kcal/mol, higher meaning more protein-binding.

    Below about 1 the peptide is the membrane-acting kind this repository designs for; above
    2.48 it is the kind that binds other proteins, which for an antimicrobial candidate is a
    reason to look at serum-protein binding rather than a point in its favour.
    """
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    total = sum(BOMAN_SIDE_CHAIN_ENERGY.get(residue, 0.0) for residue in seq)
    return -total / len(seq)


def boman_index_detail(sequence: str) -> dict:
    """The index, plus whether the scale's missing proline is doing the deciding.

    Proline has no value in the published nineteen-residue scale, and the reference
    implementation lets it contribute zero while still counting in the length. For most
    peptides that is a rounding detail. For a few it is the whole answer: divide by the scored
    residues instead of all of them and the index rises by 1/(1 - proline fraction), which can
    carry a peptide across the 2.48 line.

    Measured over the 1040 real candidate sequences in this deployment: 32.4 % contain a
    proline at all, 0.9 % are more than a fifth proline, and the convention changes the verdict
    for 12 of them -- 1.2 %. The worst was LPFQQKPN at a quarter proline, which reads 1.92 under
    the published convention and 2.56 without it.

    So the caveat is not written on every peptide, where it would be noise nobody reads. It is
    attached to the ones where it decides something, with the number that shows it.
    """
    seq = normalize_sequence(sequence)
    value = boman_index(seq)
    prolines = seq.count("P")
    fraction = prolines / len(seq) if seq else 0.0
    scored = len(seq) - prolines
    # What the index would be if only the residues the scale actually scores were averaged.
    without_proline = (value / (1.0 - fraction)) if scored and fraction else value
    return {
        "value": value,
        "proline_count": prolines,
        "proline_fraction": round(fraction, 4),
        "value_if_proline_excluded": without_proline,
        # The only case that changes an answer: the published convention is holding it below
        # the line that the alternative would put it above.
        "proline_convention_decides": bool(
            fraction and value <= BOMAN_HIGH_BINDING < without_proline),
        "reference": BOMAN_REFERENCE,
    }


def molar_extinction_at_280(sequence: str, *, cystine_pairs: int | None = None) -> int:
    """Molar extinction coefficient at 280 nm, M-1 cm-1, by Pace et al. (1995).

    `cystine_pairs` defaults to None, meaning "fully reduced, no disulfides" -- which is the
    honest default for a synthetic peptide delivered as a TFA salt, since nothing has oxidised
    it. Pass a count to add the cystine term.

    Zero is a meaningful answer and the reason this function exists for the order form: a
    peptide with no Trp and no Tyr has no A280, so a researcher cannot check what is in the vial
    by absorbance at all, and many antimicrobial peptides are exactly that -- Lys/Arg/Leu-rich
    with no aromatic residue. Finding that out after buying spectrophotometer time is avoidable.
    """
    seq = normalize_sequence(sequence)
    total = seq.count("W") * EXTINCTION_TRP + seq.count("Y") * EXTINCTION_TYR
    if cystine_pairs:
        total += int(cystine_pairs) * EXTINCTION_CYSTINE
    return int(total)


def c_terminus_is_an_amide(c_terminus: str) -> bool:
    """Whether a recorded C-terminal state is an amide, for the +1 the convention gives it.

    The chemistry record's terminus fields are free text -- `_clean_text` of whatever the
    candidate carried -- so this matches rather than compares. It is deliberately not
    `!= "free_c_terminus"`: an ester, or the "unspecified" that a candidate with no stated
    chemistry defaults to, is not an amide and must not collect the extra charge.
    """
    text = str(c_terminus or "").strip().lower()
    return text.startswith("amid") or text in {"c_terminal_amide", "amidated_c_terminus",
                                               "c_term_amide", "nh2", "-nh2"}


def formal_charge(sequence: str, *, c_terminal_amide: bool = False) -> int:
    """The integer charge an AMP paper or database would print for this peptide.

    Histidine is 0 and the termini contribute nothing, which is not physics -- it is the
    convention, and the convention is the point: this number exists to be comparable with a
    published one. The fractional charge at a stated pH is estimate_charge, and the two are
    never added together or reported under one heading.
    """
    seq = normalize_sequence(sequence)
    if not seq:
        return 0
    basic = seq.count("K") + seq.count("R")
    acidic = seq.count("D") + seq.count("E")
    return basic - acidic + (1 if c_terminal_amide else 0)


def estimate_charge(sequence: str, ph: float = 7.4) -> float:
    """Net charge of the whole peptide at this pH, on the Bjellqvist pKa model.

    It used to sum integer per-residue charges, which is the count of basic residues minus
    acidic ones and not a charge at any pH: melittin came out +5.000 against +4.550, because
    the free carboxylate at the C terminus is a whole negative charge and the N-terminal
    ammonium is only about half a positive one at 7.4. Histidine, which sits near its own
    pKa in this range, counted as zero either way.

    7.4 rather than 7.0, because that is the pH every other charge in this system is
    reported at and two charges at two pH values is how a researcher ends up comparing
    numbers that are not comparable.
    """
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    from Bio.SeqUtils.IsoelectricPoint import IsoelectricPoint

    return round(IsoelectricPoint(seq).charge_at_pH(ph), 3)


def estimate_isoelectric_point(sequence: str) -> float:
    """Isoelectric point from the Bjellqvist pKa model, including free termini.

    This was a linear surrogate, `5.5 + charge / length * 2.4`, whose structural maximum
    is 7.9 -- charge/length cannot exceed 1. Every cationic peptide therefore displayed as
    near-neutral, and cationic peptides are this software's entire target class: a
    14-residue poly-lysine, the most cationic peptide there is, read 7.9 against a real
    11.1, and a designed +5 candidate read 6.36 against 10.60. Four pH units wrong, on the
    wrong side of neutral, under an evidence label that said "calculated" -- so a newcomer
    read "6.36" as "near neutral at physiological pH", which is the reverse of the truth.

    The correct computation was already in the repository, in the evaluation path; this
    makes the descriptor path use the same model rather than a second, wrong one.
    """
    from Bio.SeqUtils.ProtParam import ProteinAnalysis

    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    return round(ProteinAnalysis(seq).isoelectric_point(), 2)


# Biopython searches for the pI by bisection over a fixed interval: IsoelectricPoint.pi is
# declared `def pi(self, pH=7.775, min_=4.05, max_=12)`. A peptide still net positive at pH 12
# converges on the ceiling, and 12.00 comes back looking like a measurement. It is the same
# artefact as pepcalc's 14.00, which sits in DBAASP's Melittin-AMD record and in a published
# AAC table, and it is not rare here: 4,706 of the 24,843 computable sequences in the shipped
# catalogue -- 18.9%, nearly one in five -- report exactly 12.00. Melittin and buforin II both
# do, because each carries arginine (pKa 12.0) and no acidic residue at all.
PI_SEARCH_CEILING = 12.0
PI_SEARCH_FLOOR = 4.05


def isoelectric_point_reading(sequence: str) -> dict[str, Any]:
    """The pI, or an explicit statement that it lies outside the range that was searched.

    A number at the edge of a search interval is not a result. Returning None with the bound
    beside it means a reader -- and the claim reviewer, which reads `pi` -- sees "above 12"
    rather than a value that would be compared against another peptide's real pI.
    """
    value = estimate_isoelectric_point(sequence)
    if not normalize_sequence(sequence):
        return {"value": None, "note": "no sequence"}
    if abs(value - PI_SEARCH_CEILING) < 0.005:
        return {"value": None, "above": PI_SEARCH_CEILING,
                "note": ("still net positive at pH %.0f, the top of Biopython's bisection range, "
                         "so the pI is above it and is not computed here" % PI_SEARCH_CEILING)}
    if abs(value - PI_SEARCH_FLOOR) < 0.005:
        return {"value": None, "below": PI_SEARCH_FLOOR,
                "note": ("still net negative at pH %.2f, the bottom of Biopython's bisection "
                         "range, so the pI is below it" % PI_SEARCH_FLOOR)}
    return {"value": value, "note": ""}


WATER_MASS = 18.015  # average mass, the one a peptide bond releases


def estimate_mw(sequence: str) -> float:
    """Average mass of the free linear peptide, in daltons.

    AA_MW holds FREE amino acid masses -- A is 89.09, alanine with both termini -- so a
    peptide is their sum minus one water per bond. This also started the sum at 18.0, with
    the comment `# water minus? simplified`, which added a water the bonds never take back:
    every value was +18.03 Da, a single residue as much as a 26-mer.

    It stood because the eight bundled regressors were trained against it and a constant
    offset in one feature moves every split threshold in a tree. They are retrained on the
    corrected descriptors, so it no longer has to.
    """
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    weight = sum(AA_MW.get(aa, 110.0) for aa in seq)
    return round(weight - (len(seq) - 1) * WATER_MASS, 2)


def mean_hydrophobicity(sequence: str) -> float:
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    values = [AminoAcidProperties.get(aa, {}).get("hydrophobicity", 0.0) for aa in seq]
    return round(sum(values) / len(values), 3)


# Eisenberg's hydrophobic moment, computed by the implementation the AMP field publishes with:
# modlAMP's PeptideDescriptor.calculate_moment (Mueller, Gabernet, Schneider et al., modlAMP:
# Python for antimicrobial peptides, Bioinformatics 2017;33(17):2753-2755,
# doi:10.1093/bioinformatics/btx285, BSD-3-Clause). Three parameters, each of which this
# repository previously had wrong, and each of which changes the number:
#
#   SCALE. Eisenberg's moment is defined on his consensus scale, and the normalised form is
#   what ExPASy ProtScale and modlAMP both serve: A 0.62, I 1.4, L 1.1, V 1.1, F 1.2, R -2.5,
#   K -1.5, D -0.9. This used Kyte-Doolittle (A 0.77, I 1.7, R -1.3 on modlAMP's table, or
#   -4.5..4.5 raw), whose range is nothing like it, so the value could not be compared with
#   any published <muH> or with the amphipathicity threshold below.
#
#   WINDOW. The literature reports the maximum over a sliding window -- 11 residues, about
#   three helical turns -- not the mean over the whole peptide. Averaging over the whole
#   sequence dilutes an amphipathic segment inside a longer peptide away.
#
#   ANGLE. 100 degrees per residue for an alpha helix (3.6 residues per turn), 180 for a beta
#   strand. The dossier reported a "beta_moment_160deg", which is neither.
#
# What the three errors cost, measured on the peptides every AMP paper uses: this returned
# melittin 1.229, magainin-2 1.456, pexiganan 1.893 and poly-lysine 0.367 -- poly-K, the
# textbook non-amphipathic control, at 30% of melittin. modlAMP returns 0.574, 0.689, 0.794
# and 0.031: poly-K at 5%. The published threshold of <muH> >~ 0.20 for an amphipathic helix
# separates the three real AMPs from the control correctly on modlAMP's numbers and would have
# called poly-K amphipathic on ours.
ALPHA_HELIX_ANGLE = 100.0
BETA_STRAND_ANGLE = 180.0
MOMENT_WINDOW = 11
MOMENT_METHOD = ("Eisenberg hydrophobic moment, normalised consensus scale, maximum over an "
                 "11-residue window, via modlAMP PeptideDescriptor.calculate_moment")


@lru_cache(maxsize=1)
def _eisenberg_scale() -> dict[str, float]:
    """modlAMP's normalised Eisenberg consensus values, read from the package, not retyped."""
    from modlamp.core import load_scale

    return {aa: float(v[0]) for aa, v in load_scale("eisenberg")[1].items()}


@lru_cache(maxsize=4096)
def hydrophobic_moment(sequence: str, angle_degrees: float = ALPHA_HELIX_ANGLE,
                       window: int = MOMENT_WINDOW) -> float | None:
    """Maximum Eisenberg hydrophobic moment per residue over a sliding window, or None.

    The vector sum is computed here over modlAMP's scale rather than by calling
    PeptideDescriptor.calculate_moment, for one reason:
    `test_it_matches_modlamp_on_every_standard_sequence` pins the two to 1e-9 on standard
    sequences, so the arithmetic cannot drift from the reference, and this version can answer
    for a sequence the reference raises on.

    modlAMP raises KeyError on any residue outside the twenty, and X is ordinary -- UniProt
    sequences carry it and so do ambiguity codes B and Z. Switching this function to
    calculate_moment therefore turned a sequence a researcher can paste into a crash in
    predict_candidate, where the previous implementation had scored the unknown residue as 0.
    Zero is the right assumption: the scale has no value for X, so it contributes nothing to
    the moment, which is what `.get(aa, 0.0)` says.

    None when the sequence is shorter than one full period of the angle -- 4 residues at 100
    degrees, 2 at 180. Below that there is no angular information and the "moment" is just the
    magnitude of whatever hydrophobicity is there: a single lysine returned 1.500, which is
    above melittin's 0.574 and would have ranked a 1-mer as the most amphipathic peptide in a
    batch. A missing value a caller has to handle is better than a confident wrong one.
    """
    seq = normalize_sequence(sequence)
    period = max(2, int(math.ceil(360.0 / max(angle_degrees, 1e-9))))
    if len(seq) < period:
        return None
    scale = _eisenberg_scale()
    angle = radians(angle_degrees)
    span = min(window, len(seq))
    best = 0.0
    for start in range(len(seq) - span + 1):
        x = y = 0.0
        for offset, aa in enumerate(seq[start:start + span]):
            value = scale.get(aa, 0.0)
            x += value * cos(offset * angle)
            y += value * sin(offset * angle)
        best = max(best, sqrt(x * x + y * y) / span)
    return round(best, 6)


def estimate_hydrophobic_moment(sequence: str, angle_degrees: float = ALPHA_HELIX_ANGLE) -> float:
    """The name the feature vector and the dossier both already use. One moment, one value.

    0.0 where the moment is undefined, because FEATURE_NAMES needs a float and _feature_vector
    already maps a missing feature to 0.0. The sequences that reach it are shorter than one
    period of the angle, and the dossier records residue_alphabet separately for the other
    case, so nothing here is the only record that something was not computed.
    """
    value = hydrophobic_moment(sequence, angle_degrees)
    return 0.0 if value is None else value


def estimate_solubility_proxy(sequence: str) -> float:
    """A local triage score in [0,1], larger meaning more soluble. Not a published method.

    CamSol and Protein-Sol are the standards and neither can run here -- both are web services
    under academic licence -- so this stays a heuristic with constants chosen in this
    repository, registered as `local_solubility_heuristic` and carrying no published threshold.

    It used to take abs(mean hydropathy), which penalised a strongly hydrophilic peptide
    exactly as hard as a strongly hydrophobic one. Kyte-Doolittle is signed: +4.5 is Ile and
    -4.5 is Arg, so the absolute value threw away the only thing the term was for. Poly-N
    (hydropathy -3.5) scored 0.42 while poly-A (+1.8) scored 0.59 -- the hydrophobic peptide
    read as the more soluble one. Solubility falls as hydropathy rises, and rises with the
    net charge either side of neutral, which is what the two terms now say.
    """
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    hydrophobic = mean_hydrophobicity(seq)
    charges = estimate_charge(seq)
    return round(max(0.0, min(1.0, 0.75 - hydrophobic / 10.0 + abs(charges) / 20.0)), 4)


def estimate_aggregation_proxy(sequence: str) -> float:
    seq = normalize_sequence(sequence)
    if not seq:
        return 0.0
    hydrophobic_blocks = sum(1 for aa in seq if aa in ALIPHATIC_SET)
    stretch = 0
    max_stretch = 0
    current = 0
    for aa in seq:
        if aa in ALIPHATIC_SET:
            current += 1
            max_stretch = max(max_stretch, current)
        else:
            current = 0
    stretch_ratio = max_stretch / max(len(seq), 1)
    aggregation = (hydrophobic_blocks / max(len(seq), 1)) * 0.7 + stretch_ratio * 0.3
    return round(min(1.0, max(0.0, aggregation)), 4)


def simple_protease_flags(sequence: str) -> list[str]:
    seq = normalize_sequence(sequence)
    flags: list[str] = []
    if any(aa in seq for aa in ("K", "R")):
        flags.append("trypsin_like_basic_sites")
    if "RR" in seq or "KK" in seq or "KR" in seq or "RK" in seq:
        flags.append("dibasic_cleavage_motif")
    if "DP" in seq or "EP" in seq:
        flags.append("acidic_proline_motif")
    return flags


def synthesis_difficulty(sequence: str) -> str:
    seq = normalize_sequence(sequence)
    counts = amino_acid_counts(seq)
    hydrophobic_stretch = 0
    current = 0
    for aa in seq:
        if aa in ALIPHATIC_SET:
            current += 1
            hydrophobic_stretch = max(hydrophobic_stretch, current)
        else:
            current = 0
    if len(seq) > 45 or counts.get("C", 0) > 4 or hydrophobic_stretch >= 8:
        return "high"
    if len(seq) > 30 or counts.get("C", 0) > 2 or hydrophobic_stretch >= 6:
        return "moderate"
    return "low"


def calculate_sequence_metrics(sequence: str) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    length = len(seq)
    if length == 0:
        return {
            "sequence": "",
            "sequence_canonical": "",
            "length": 0,
            "molecular_weight": 0.0,
            "net_charge": 0.0,
            "isoelectric_point": 7.0,
            "hydrophobicity": 0.0,
            "hydrophobic_moment": 0.0,
            "amphiphilicity_index": 0.0,
            "aromatic_ratio": 0.0,
            "cationic_ratio": 0.0,
            "compositions": {},
            "aggregation_proxy": 0.0,
            "solubility_proxy": 0.5,
            "protease_cleavage_flags": [],
            "synthesis_difficulty": "unknown",
            "flags": ["empty_sequence"],
            "motifs": {},
        }

    counts = amino_acid_counts(seq)
    length = len(seq)
    charge = estimate_charge(seq)
    pI = estimate_isoelectric_point(seq)
    hydrophobic = mean_hydrophobicity(seq)
    hydrophobic_moment = estimate_hydrophobic_moment(seq)
    motifs = {
        "C": bool(CYS_SET.intersection(seq)),
        "P": bool(PRO_SET.intersection(seq)),
        "G": bool(GLY_SET.intersection(seq)),
    }
    flags = []
    if "X" in seq:
        flags.append("unknown_symbol")
    if length > 80:
        flags.append("long_peptide")
    if estimate_aggregation_proxy(seq) >= 0.72:
        flags.append("aggregation_watch")

    total_c = counts.get("R", 0) + counts.get("K", 0) + counts.get("H", 0)
    total_a = sum(counts.values()) or 1
    total_aromatic = sum(counts.get(aa, 0) for aa in AROMATIC_SET)
    return {
        "sequence": seq,
        "sequence_canonical": seq,
        "length": length,
        "molecular_weight": estimate_mw(seq),
        "net_charge": charge,
        "isoelectric_point": pI,
        "hydrophobicity": hydrophobic,
        "hydrophobic_moment": hydrophobic_moment,
        "amphiphilicity_index": round((hydrophobic + abs(max(charge, 0))) / max(length, 1), 4),
        "aromatic_ratio": round(total_aromatic / total_a, 4),
        "cationic_ratio": round(total_c / total_a, 4),
        "compositions": {
            "C": counts.get("C", 0),
            "P": counts.get("P", 0),
            "G": counts.get("G", 0),
            "K": counts.get("K", 0),
            "R": counts.get("R", 0),
            "H": counts.get("H", 0),
        },
        "aggregation_proxy": estimate_aggregation_proxy(seq),
        "solubility_proxy": estimate_solubility_proxy(seq),
        "protease_cleavage_flags": simple_protease_flags(seq),
        "synthesis_difficulty": synthesis_difficulty(seq),
        "flags": flags,
        "motifs": motifs,
    }
