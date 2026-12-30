from __future__ import annotations

import math
from collections import Counter
from typing import Any, Iterable

from pydantic import BaseModel, ConfigDict, Field

from amp.domain.certainty import CertaintyLevel
from amp.tools.sequence_utils import (
    amino_acid_counts,
    estimate_charge,
    estimate_hydrophobic_moment,
    isoelectric_point_reading as _pi_reading,
    estimate_mw,
    mean_hydrophobicity,
    normalize_sequence,
)
from .sequence_assumptions import DEFAULT_PH, NOT_CLAIMED, RULE_COMPUTED_ASSUMPTION, RULE_COMPUTED_LIMITATION
from .sequence_feature_cards import RuleComputedValue
from .sequence_hashing import stable_sequence_hash


AMINO_ACIDS = tuple("ACDEFGHIKLMNPQRSTVWY")
BASIC = set("KRH")
ACIDIC = set("DE")
AROMATIC = set("FWY")
HYDROPHOBIC = set("AVILMFWYC")


class DeterministicSequenceProfile(BaseModel):
    sequence_length: int
    residue_counts: dict[str, int]
    amino_acid_composition: dict[str, float]
    basic_residue_count: int
    acidic_residue_count: int
    aromatic_residue_count: int
    hydrophobic_residue_count: int
    cys_count: int
    lys_arg_count: int
    trp_phe_tyr_count: int
    pro_gly_count: int
    exact_motif_matches: list[str] = Field(default_factory=list)
    sequence_hash: str
    duplicate_status: str = "not_checked"
    certainty_level: CertaintyLevel = CertaintyLevel.INPUT_DETERMINISTIC

    model_config = ConfigDict(use_enum_values=True, extra="forbid")


class RuleComputedSequenceProfile(BaseModel):
    estimated_molecular_weight: RuleComputedValue
    estimated_net_charge_at_ph: RuleComputedValue
    estimated_pI: RuleComputedValue
    hydrophobicity_index: RuleComputedValue
    gravy: RuleComputedValue
    aliphatic_index: RuleComputedValue
    instability_index: RuleComputedValue
    boman_index: RuleComputedValue
    sequence_complexity: RuleComputedValue
    amphipathic_pattern_proxy: RuleComputedValue
    helical_wheel_proxy: RuleComputedValue
    certainty_level: CertaintyLevel = CertaintyLevel.RULE_COMPUTED
    not_claimed: list[str] = Field(default_factory=lambda: list(NOT_CLAIMED))

    model_config = ConfigDict(use_enum_values=True, extra="forbid")


def _composition(counts: dict[str, int], length: int) -> dict[str, float]:
    if length <= 0:
        return {aa: 0.0 for aa in AMINO_ACIDS}
    return {aa: round(counts.get(aa, 0) / length, 6) for aa in AMINO_ACIDS}


def _entropy_complexity(seq: str) -> float:
    if not seq:
        return 0.0
    counts = Counter(seq)
    probabilities = [count / len(seq) for count in counts.values()]
    entropy = -sum(p * math.log2(p) for p in probabilities)
    max_entropy = math.log2(min(len(seq), len(AMINO_ACIDS)))
    if max_entropy <= 0:
        return 0.0
    return round(entropy / max_entropy, 6)


def _aliphatic_index(counts: dict[str, int], length: int) -> float:
    if length <= 0:
        return 0.0
    ala = counts.get("A", 0) / length * 100
    val = counts.get("V", 0) / length * 100
    ile_leu = (counts.get("I", 0) + counts.get("L", 0)) / length * 100
    return round(ala + 2.9 * val + 3.9 * ile_leu, 6)


def _instability_index(sequence: str) -> float:
    """Guruprasad's instability index, the one the number's name means.

    This was a composition proxy on its own scale -- 10 + 70 x (P+G+N+Q)/L + 20 x aromatic/L
    -- and it said so in its method line. The trouble is the name: the instability index is
    a published quantity with a threshold everybody reads it against, below 40 stable and
    above 40 unstable, and the proxy is not on that scale. Over real AMPs it sits between 17
    and 28 whatever the peptide, so everything reads comfortably stable; melittin, which
    Guruprasad puts at 44.7, read 26.9.

    The real one is a sum of dipeptide instability weights and Biopython has had it all
    along. There was never an advantage to the proxy, and no model is trained on it.
    """
    if len(sequence) < 2:
        return 0.0
    from Bio.SeqUtils.ProtParam import ProteinAnalysis

    return round(ProteinAnalysis(sequence).instability_index(), 6)


def _boman(seq: str) -> float:
    """Boman's published index, replacing a composition blend with invented coefficients.

    What stood here was `0.5 + 2.0*charged + 1.2*aromatic - 0.8*hydrophobic` -- four constants
    with no source, under a name that invokes a published index it did not implement. A second
    and DIFFERENT blend lived in candidate_evidence_dossier under a nearly identical name; on a
    magainin-like sequence they differed 2.79-fold, and on a purely cationic one they returned
    2.50 and 0.00.
    """
    from amp.tools.sequence_utils import boman_index

    return round(boman_index(seq), 6)


def _rule(value: Any, method: str, *, assumption: str = RULE_COMPUTED_ASSUMPTION, limitation: str = RULE_COMPUTED_LIMITATION) -> RuleComputedValue:
    return RuleComputedValue(value=value, method=method, assumption=assumption, limitation=limitation)


def build_deterministic_sequence_profile(
    sequence: str,
    *,
    exact_motifs: Iterable[str] | None = None,
    known_hashes: set[str] | None = None,
) -> DeterministicSequenceProfile:
    seq = normalize_sequence(sequence)
    counts = amino_acid_counts(seq)
    length = len(seq)
    sequence_hash = stable_sequence_hash(seq)
    motifs = []
    for motif in exact_motifs or []:
        motif_text = normalize_sequence(motif)
        if motif_text and motif_text in seq:
            motifs.append(motif_text)
    duplicate_status = "not_checked"
    if known_hashes is not None:
        duplicate_status = "duplicate" if sequence_hash in known_hashes else "unique"
    return DeterministicSequenceProfile(
        sequence_length=length,
        residue_counts={aa: counts.get(aa, 0) for aa in AMINO_ACIDS},
        amino_acid_composition=_composition(counts, length),
        basic_residue_count=sum(counts.get(aa, 0) for aa in BASIC),
        acidic_residue_count=sum(counts.get(aa, 0) for aa in ACIDIC),
        aromatic_residue_count=sum(counts.get(aa, 0) for aa in AROMATIC),
        hydrophobic_residue_count=sum(counts.get(aa, 0) for aa in HYDROPHOBIC),
        cys_count=counts.get("C", 0),
        lys_arg_count=counts.get("K", 0) + counts.get("R", 0),
        trp_phe_tyr_count=counts.get("W", 0) + counts.get("F", 0) + counts.get("Y", 0),
        pro_gly_count=counts.get("P", 0) + counts.get("G", 0),
        exact_motif_matches=motifs,
        sequence_hash=sequence_hash,
        duplicate_status=duplicate_status,
    )


def build_rule_computed_sequence_profile(sequence: str, *, ph: float = DEFAULT_PH) -> RuleComputedSequenceProfile:
    seq = normalize_sequence(sequence)
    counts = amino_acid_counts(seq)
    length = len(seq)
    hydrophobicity = mean_hydrophobicity(seq)
    charge = estimate_charge(seq)
    # The real one. estimate_hydrophobic_moment stays where it is -- it is a feature the
    # bundled regressors were trained on -- but what this profile reports is the moment it
    # says it reports, which the dossier has computed correctly all along.
    from amp.analysis.candidate_evidence_dossier import helical_moment
    hydrophobic_moment = helical_moment(seq, 100.0)
    return RuleComputedSequenceProfile(
        estimated_molecular_weight=_rule(
            round(estimate_mw(seq), 6),
            "Residue mass sum minus water for peptide bonds using local residue mass table.",
        ),
        # The label used to describe the other convention entirely: "from basic/acidic
        # residue counts", which is the integer rule this repo implements separately as
        # formal_charge and keeps apart on purpose. This value is the Bjellqvist
        # Henderson-Hasselbalch charge -- 4.55 for melittin where the counts give 5 -- so a
        # reader who took the stated method at face value recomputed it, got a whole charge
        # unit more, and had nothing in the record saying which number they were holding.
        estimated_net_charge_at_ph=_rule(
            round(charge, 6),
            f"Bjellqvist pKa model, Henderson-Hasselbalch sum over ionisable side chains and "
            f"both free termini at pH {ph} (Biopython IsoelectricPoint).",
            assumption=f"Linear peptide with free N and C termini at pH {ph}; histidine is titrated, "
                       f"not counted. This is not the integer (K+R)-(D+E) convention, which gives a "
                       f"different number for the same peptide.",
        ),
        estimated_pI=_rule(
            # None, not 12.0: Biopython bisects between 4.05 and 12, so a peptide still
            # positive at the top returns the ceiling rather than a pI, and 18.9% of the
            # shipped catalogue lands there. The workspace already publishes None with a
            # note; this endpoint was publishing the artefact as a measurement.
            _pi_reading(seq)["value"],
            "Bjellqvist pKa model over the sequence's ionisable side chains and free termini "
            "(Biopython ProtParam).",
            # The default when the search brackets the pI, not an empty string: `or ""` made
            # estimated_pI the only rule-computed field on this record with no assumption at
            # all, for every peptide whose pI is a real reading.
            assumption=_pi_reading(seq)["note"] or RULE_COMPUTED_ASSUMPTION,
        ),
        hydrophobicity_index=_rule(
            round(hydrophobicity, 6),
            "Mean residue hydrophobicity using the local hydrophobicity table.",
        ),
        gravy=_rule(
            round(hydrophobicity, 6),
            "GRAVY-like mean hydrophobicity proxy using the local sequence utility table.",
        ),
        aliphatic_index=_rule(
            _aliphatic_index(counts, length),
            "Aliphatic index from Ala, Val, Ile, and Leu mole percentages.",
        ),
        instability_index=_rule(
            _instability_index(seq),
            "Guruprasad dipeptide instability index (Biopython ProtParam). Below 40 is read as "
            "stable, above 40 as unstable; it is an in-vitro half-life correlate, not a "
            "measurement and not a prediction of stability in serum or wound fluid.",
            limitation="Proxy only; does not validate proteolytic or storage stability.",
        ),
        boman_index=_rule(
            _boman(seq),
            "Boman (2003) protein-interaction index: side-chain transfer energies summed over "
            "the sequence and divided by its length, negated so higher means more "
            "protein-binding potential. High-binding line 2.48.",
            limitation="Proline is absent from the published nineteen-residue scale and "
                       "contributes zero while still counting in the length, as in the "
                       "reference implementation; this matters for proline-rich peptides.",
        ),
        sequence_complexity=_rule(
            _entropy_complexity(seq),
            "Shannon entropy normalized by the maximum entropy for sequence length/amino-acid alphabet.",
        ),
        amphipathic_pattern_proxy=_rule(
            # None below four residues, where there is less than one period of the angle and
            # the "moment" is just the magnitude of whatever hydrophobicity is there.
            None if hydrophobic_moment is None else round(hydrophobic_moment, 6),
            "Eisenberg hydrophobic moment: vector sum of his normalised consensus "
            "hydrophobicity at 100 degrees per residue, maximum over an 11-residue window, "
            "via modlAMP's scale. Undefined below four residues.",
            assumption="Assumes an alpha-helical residue angle; no structure is inferred as fact.",
        ),
        helical_wheel_proxy=_rule(
            {"hydrophobic_moment": (None if hydrophobic_moment is None
                                    else round(hydrophobic_moment, 6)), "angle_degrees": 100},
            "Helical-wheel-style proxy using 100 degree residue spacing.",
            assumption="Visualization/geometry proxy only; not a solved or predicted 3D structure.",
        ),
    )


def _dump_model(model: BaseModel) -> dict[str, Any]:
    if hasattr(model, "model_dump"):
        return model.model_dump()
    return model.model_dump()


def build_sequence_review_profiles(sequence: str, **kwargs: Any) -> dict[str, Any]:
    deterministic = build_deterministic_sequence_profile(sequence, **kwargs)
    rule_computed = build_rule_computed_sequence_profile(sequence)
    return {
        "deterministic_profile": _dump_model(deterministic),
        "rule_computed_profile": _dump_model(rule_computed),
        "not_claimed": list(NOT_CLAIMED),
    }
