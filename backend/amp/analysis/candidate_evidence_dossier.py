from __future__ import annotations

import hashlib
import json
import math
import re
import os
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

from amp.analysis.sequence_hashing import stable_sequence_hash
from amp.datahub.search_service import get_amp_database_service
from amp.evaluation import EVIDENCE_TYPE_LEGEND, normalize_evidence_payload
from amp.evaluation.registry import profile_registry_summary
from amp.tools.external_model_adapters import discover_external_model_adapters
from amp.tools.sequence_utils import (
    boman_index,
    boman_index_detail,
    ALPHA_HELIX_ANGLE,
    BETA_STRAND_ANGLE,
    MOMENT_METHOD,
    MOMENT_WINDOW,
    AminoAcidProperties,
    amino_acid_counts,
    c_terminus_is_an_amide,
    molar_extinction_at_280,
    estimate_aggregation_proxy,
    estimate_charge,
    estimate_hydrophobic_moment,
    estimate_isoelectric_point,
    estimate_mw,
    estimate_solubility_proxy,
    hydrophobic_moment,
    mean_hydrophobicity,
    normalize_sequence,
    simple_protease_flags,
    synthesis_difficulty,
)
from runtime.project_paths import repo_root, esm2_model_root


AA_ORDER = "ACDEFGHIKLMNPQRSTVWY"
STANDARD_AA = set(AA_ORDER)
BASIC = set("KRH")
ACIDIC = set("DE")
AROMATIC = set("FWY")
HYDROPHOBIC = set("AVILMFWYC")
POLAR = set("STNQ")
CHARGED = BASIC | ACIDIC
ALIPHATIC = set("AVILMP")
POSITIVE = set("KRH")
NEGATIVE = set("DE")
NONPOLAR = set("AVILMFWYCPG")
SULFUR = set("CM")
HYDROXYL = set("STY")
AMIDE = set("NQ")
BETA_BRANCHED = set("VIT")
TINY = set("ACGST")
SMALL = set("ACDGNPSTV")
HELIX_BREAKER = set("PG")

RESIDUE_FORMULAS = {
    "A": {"C": 3, "H": 5, "N": 1, "O": 1},
    "R": {"C": 6, "H": 12, "N": 4, "O": 1},
    "N": {"C": 4, "H": 6, "N": 2, "O": 2},
    "D": {"C": 4, "H": 5, "N": 1, "O": 3},
    "C": {"C": 3, "H": 5, "N": 1, "O": 1, "S": 1},
    "E": {"C": 5, "H": 7, "N": 1, "O": 3},
    "Q": {"C": 5, "H": 8, "N": 2, "O": 2},
    "G": {"C": 2, "H": 3, "N": 1, "O": 1},
    "H": {"C": 6, "H": 7, "N": 3, "O": 1},
    "I": {"C": 6, "H": 11, "N": 1, "O": 1},
    "L": {"C": 6, "H": 11, "N": 1, "O": 1},
    "K": {"C": 6, "H": 12, "N": 2, "O": 1},
    "M": {"C": 5, "H": 9, "N": 1, "O": 1, "S": 1},
    "F": {"C": 9, "H": 9, "N": 1, "O": 1},
    "P": {"C": 5, "H": 7, "N": 1, "O": 1},
    "S": {"C": 3, "H": 5, "N": 1, "O": 2},
    "T": {"C": 4, "H": 7, "N": 1, "O": 2},
    "W": {"C": 11, "H": 10, "N": 2, "O": 1},
    "Y": {"C": 9, "H": 9, "N": 1, "O": 2},
    "V": {"C": 5, "H": 9, "N": 1, "O": 1},
}
# Monoisotopic masses are the masses of the most abundant stable isotope of each element:
# 12C (12 exactly, the definition of the dalton), 1H, 14N, 16O and 32S, as CIAAW publishes
# them. These are the numbers an MS target is set from, and they check out: the masses this
# module computes from them agree with Biopython's independent implementation to within
# 1e-5 Da on every reference peptide.
MONO_ELEMENT_MASS = {"C": 12.0, "H": 1.00782503223, "N": 14.00307400443, "O": 15.99491461957, "S": 31.9720711744}
# Standard atomic weights, the IUPAC table ExPASy ProtParam and the peptide-synthesis houses
# report average mass against. Carbon used to read 12.011 here -- the abridged 2021 value --
# beside H, N, O and S from the earlier table, and one mixed digit was the whole of a
# systematic disagreement with Biopython: +0.0178 Da on a 60-carbon peptide rising to
# +0.0619 Da on LL-37's 205. With carbon at 12.0107 the table is one edition throughout and
# the agreement is within +/-0.0004 Da on every reference peptide. Nothing an MS window would
# have missed -- but a researcher checking our sheet against ProtParam saw a mismatch in the
# fourth digit and had no way to tell which number to trust.
AVG_ELEMENT_MASS = {"C": 12.0107, "H": 1.00794, "N": 14.0067, "O": 15.9994, "S": 32.065}
PROTON_MASS = 1.007276466812
HYDROPATHY_SCALES = {
    "kyte_doolittle": {aa: AminoAcidProperties.get(aa, {}).get("hydrophobicity", 0.0) for aa in AA_ORDER},
    "eisenberg_consensus": {
        "A": 0.25, "C": 0.04, "D": -0.72, "E": -0.62, "F": 0.61,
        "G": 0.16, "H": -0.40, "I": 0.73, "K": -1.10, "L": 0.53,
        "M": 0.26, "N": -0.64, "P": -0.07, "Q": -0.69, "R": -1.76,
        "S": -0.26, "T": -0.18, "V": 0.54, "W": 0.37, "Y": 0.02,
    },
    "hopp_woods": {
        "A": -0.5, "C": -1.0, "D": 3.0, "E": 3.0, "F": -2.5,
        "G": 0.0, "H": -0.5, "I": -1.8, "K": 3.0, "L": -1.8,
        "M": -1.3, "N": 0.2, "P": 0.0, "Q": 0.2, "R": 3.0,
        "S": 0.3, "T": -0.4, "V": -1.5, "W": -3.4, "Y": -2.3,
    },
}
ESM2_LOCAL_MODEL = esm2_model_root()

def _clean_text(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text if text else default


def _round(value: Any, digits: int = 4) -> Any:
    try:
        number = float(value)
    except Exception:
        return value
    if math.isnan(number) or math.isinf(number):
        return None
    return round(number, digits)


def _bounded_probability(value: Any) -> float | None:
    try:
        number = float(value)
    except Exception:
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number if 0.0 <= number <= 1.0 else None


def _safe_div(numerator: float, denominator: float, digits: int = 6) -> float:
    return round(float(numerator) / float(denominator), digits) if denominator else 0.0


def _positions(sequence: str, residues: set[str]) -> list[int]:
    return [idx + 1 for idx, aa in enumerate(sequence) if aa in residues]


def _count_group(counts: dict[str, int], residues: set[str]) -> int:
    return sum(int(counts.get(aa, 0)) for aa in residues)


def _formula_add(base: dict[str, int], addition: dict[str, int], multiplier: int = 1) -> None:
    for element, count in addition.items():
        base[element] = base.get(element, 0) + int(count) * multiplier


def _peptide_formula(sequence: str, disulfide_count: int = 0,
                     c_terminal_amide: bool = False) -> dict[str, int]:
    """Element counts for a peptide: residues, plus H2O for the free termini, minus the bonds.

    Each declared disulfide removes 2 H. A C-terminal amide replaces the hydroxyl with NH2,
    so it removes one O and adds one N and one H -- a net -0.984 Da, which is the number an MS
    target moves by and the one amidation is recognised by on a spectrum. It was not applied
    at all: an amidated pexiganan returned a formula byte-identical to the free acid's, under
    the key `exact_formula`, in the section whose entire purpose is the locked chemistry state.
    """
    formula: dict[str, int] = {"H": 2, "O": 1}
    for aa in sequence:
        _formula_add(formula, RESIDUE_FORMULAS.get(aa, {}))
    if disulfide_count:
        formula["H"] = formula.get("H", 0) - (2 * int(disulfide_count))
    if c_terminal_amide:
        formula["O"] = formula.get("O", 0) - 1
        formula["N"] = formula.get("N", 0) + 1
        formula["H"] = formula.get("H", 0) + 1
    return {element: count for element, count in formula.items() if count}


def _formula_string(formula: dict[str, int]) -> str:
    order = ["C", "H", "N", "O", "S"]
    parts = []
    for element in order:
        count = int(formula.get(element, 0))
        if count:
            parts.append(f"{element}{count if count != 1 else ''}")
    return "".join(parts) or "-"


def _mass_from_formula(formula: dict[str, int], masses: dict[str, float]) -> float:
    return round(sum(float(masses.get(element, 0.0)) * int(count) for element, count in formula.items()), 6)


def _mz_series(neutral_mass: float, max_charge: int = 8) -> dict[str, float]:
    return {
        f"z{charge}": _round((float(neutral_mass) + charge * PROTON_MASS) / charge, 6)
        for charge in range(1, max_charge + 1)
    }


def _sliding_values(sequence: str, window: int, residue_value) -> list[float]:
    if len(sequence) < window or window <= 0:
        return []
    out = []
    for idx in range(0, len(sequence) - window + 1):
        segment = sequence[idx : idx + window]
        out.append(float(residue_value(segment)))
    return out


def _window_summary(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"min": None, "max": None, "mean": None}
    return {"min": _round(min(values), 4), "max": _round(max(values), 4), "mean": _round(sum(values) / len(values), 4)}


def _hydropathy_profile(sequence: str, scale: dict[str, float]) -> list[float]:
    return [float(scale.get(aa, 0.0)) for aa in sequence]


def _mean(values: list[float]) -> float:
    return round(sum(values) / len(values), 6) if values else 0.0


def _hydrophobic_moment(sequence: str, scale: dict[str, float], angle_degrees: float) -> float:
    """Eisenberg's moment, through the one implementation. `scale` is ignored and kept so the
    call sites read unchanged: this used to take whatever table the caller had -- the
    Kyte-Doolittle one -- over the whole sequence, which is not Eisenberg's moment. See
    sequence_utils.hydrophobic_moment for what the three parameters cost when they are wrong.
    """
    from amp.tools.sequence_utils import hydrophobic_moment

    return hydrophobic_moment(sequence, angle_degrees)


def _linear_moment(sequence: str, values: list[float]) -> float:
    if not sequence or not values:
        return 0.0
    center = (len(sequence) + 1) / 2.0
    return round(sum((idx + 1 - center) * values[idx] for idx in range(len(values))) / len(values), 6)


def _charge_values(sequence: str, ph: float = 7.4) -> list[float]:
    """Per-residue side-chain charge at this pH, on the same pKa set as the whole-peptide value.

    Biopython returns only a total, so the positional descriptors below -- charge centroid,
    dispersion, asymmetry, linear moment, the sliding profile and the two terminal windows --
    need their own per-residue computation. That is a reason for a second implementation. It
    was not a reason for a second pKa set, and this carried one: K 10.5, R 12.5, H 6.0, D 3.9,
    E 4.1, C 8.3, Y 10.1, matching none of Bjellqvist, EMBOSS, CRC or Thurlkill and citing
    nothing. So a candidate's charge centroid and its net charge were computed from different
    tables, and nothing could have told a reader which.

    The set is now read out of the installed Biopython -- the same object
    ProteinAnalysis.charge_at_pH titrates -- rather than retyped, so the two cannot drift.
    Side chains only: the termini are a whole-peptide property and belong to the total, not to
    a position, and test_the_positional_charges_and_the_total_use_one_table pins the
    relationship between them.
    """
    from Bio.SeqUtils.IsoelectricPoint import negative_pKs, positive_pKs

    values = []
    for aa in sequence:
        if aa in {"K", "R", "H"}:
            values.append(1.0 / (1.0 + 10 ** (ph - positive_pKs[aa])))
        elif aa in {"D", "E", "C", "Y"}:
            values.append(-1.0 / (1.0 + 10 ** (negative_pKs[aa] - ph)))
        else:
            values.append(0.0)
    return values


def _charge_distribution(sequence: str, ph: float = 7.4) -> dict[str, Any]:
    values = _charge_values(sequence, ph=ph)
    if not values:
        return {
            "charge_centroid": None,
            "charge_dispersion": None,
            "charge_asymmetry": None,
            "linear_charge_moment": None,
        }
    weights = [abs(value) for value in values]
    total_weight = sum(weights)
    centroid = sum((idx + 1) * weights[idx] for idx in range(len(weights))) / total_weight if total_weight else None
    dispersion = (
        math.sqrt(sum(weights[idx] * ((idx + 1) - centroid) ** 2 for idx in range(len(weights))) / total_weight)
        if total_weight and centroid is not None
        else None
    )
    midpoint = (len(sequence) + 1) / 2.0
    n_charge = sum(values[: max(1, len(values) // 2)])
    c_charge = sum(values[max(1, len(values) // 2) :])
    return {
        "charge_centroid": _round(centroid, 4),
        "charge_dispersion": _round(dispersion, 4),
        "charge_asymmetry": _round((centroid - midpoint) / max(len(sequence), 1), 4) if centroid is not None else None,
        "linear_charge_moment": _linear_moment(sequence, values),
        "n_half_charge": _round(n_charge, 4),
        "c_half_charge": _round(c_charge, 4),
    }


def _longest_region_by_charge(sequence: str, positive: bool = True) -> dict[str, Any]:
    residues = POSITIVE if positive else NEGATIVE
    return _longest_run(sequence, residues)


def _aa_composition(counts: dict[str, int], length: int) -> dict[str, Any]:
    return {
        "counts": {aa: int(counts.get(aa, 0)) for aa in AA_ORDER},
        "fractions": {aa: _safe_div(int(counts.get(aa, 0)), length) for aa in AA_ORDER},
    }


def _group_composition(counts: dict[str, int], length: int) -> dict[str, Any]:
    groups = {
        "basic_KRH": BASIC,
        "acidic_DE": ACIDIC,
        "positive_residues": POSITIVE,
        "negative_residues": NEGATIVE,
        "charged_residues": CHARGED,
        "polar_uncharged": POLAR,
        "nonpolar": NONPOLAR,
        "hydrophobic": HYDROPHOBIC,
        "aromatic": AROMATIC,
        "aliphatic": ALIPHATIC,
        "sulfur": SULFUR,
        "hydroxyl": HYDROXYL,
        "amide": AMIDE,
        "beta_branched": BETA_BRANCHED,
        "tiny": TINY,
        "small": SMALL,
        "helix_breaker_PG": HELIX_BREAKER,
    }
    group_counts = {name: _count_group(counts, residues) for name, residues in groups.items()}
    ratios = {
        "basic_to_acidic": _safe_div(group_counts["basic_KRH"], group_counts["acidic_DE"]),
        "hydrophobic_to_charged": _safe_div(group_counts["hydrophobic"], group_counts["charged_residues"]),
        "positive_per_length": _safe_div(group_counts["positive_residues"], length),
        "negative_per_length": _safe_div(group_counts["negative_residues"], length),
        "aromatic_per_length": _safe_div(group_counts["aromatic"], length),
        "cys_per_length": _safe_div(int(counts.get("C", 0)), length),
        "pro_gly_per_length": _safe_div(int(counts.get("P", 0)) + int(counts.get("G", 0)), length),
    }
    return {
        "counts": group_counts,
        "fractions": {name: _safe_div(count, length) for name, count in group_counts.items()},
        "ratios": ratios,
    }


def _terminal_local_charge(sequence: str, window: int = 5) -> dict[str, float]:
    if not sequence:
        return {"n_terminal_window": 0.0, "c_terminal_window": 0.0}
    return {
        "n_terminal_window": _round(sum(_charge_values(sequence[:window], ph=7.4)), 4),
        "c_terminal_window": _round(sum(_charge_values(sequence[-window:], ph=7.4)), 4),
    }


def _sliding_charge_summary(sequence: str, window: int = 5) -> dict[str, Any]:
    values = _sliding_values(sequence, window, lambda segment: sum(_charge_values(segment, ph=7.4)))
    summary = _window_summary(values)
    summary["window"] = window
    return summary


def _hydrophobic_window_summaries(sequence: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    scale = HYDROPATHY_SCALES["kyte_doolittle"]
    for window in (5, 7, 9, 11):
        values = _sliding_values(sequence, window, lambda segment: _mean(_hydropathy_profile(segment, scale)))
        out[f"window_{window}"] = _window_summary(values)
    return out


def _dipeptide_top(sequence: str, limit: int = 12) -> list[dict[str, Any]]:
    if len(sequence) < 2:
        return []
    counts = Counter(sequence[idx : idx + 2] for idx in range(len(sequence) - 1))
    return [
        {"dipeptide": motif, "count": count, "fraction": _safe_div(count, len(sequence) - 1)}
        for motif, count in counts.most_common(limit)
    ]


@lru_cache(maxsize=1)
def _load_esm2_model() -> Any:
    from transformers import AutoModel, AutoTokenizer, logging as hf_logging

    hf_logging.set_verbosity_error()
    tokenizer = AutoTokenizer.from_pretrained(str(ESM2_LOCAL_MODEL), local_files_only=True)
    try:
        model = AutoModel.from_pretrained(str(ESM2_LOCAL_MODEL), local_files_only=True, add_pooling_layer=False)
    except TypeError:
        model = AutoModel.from_pretrained(str(ESM2_LOCAL_MODEL), local_files_only=True)
    model.eval()
    return tokenizer, model


def _esm2_feature_summary(sequence: str) -> dict[str, Any]:
    if os.environ.get("AEGIS_ENABLE_ESM2_DOSSIER", "1").strip() == "0":
        return _not_computed("ESM2 dossier feature extraction disabled by environment.", method="local ESM2 adapter")
    if not ESM2_LOCAL_MODEL.exists():
        return _not_computed("Local ESM2 model directory is not present.", method="local ESM2 adapter")
    seq = normalize_sequence(sequence)
    if not seq:
        return _not_computed("Empty sequence.", method="local ESM2 adapter")
    try:
        import torch

        tokenizer, model = _load_esm2_model()
        spaced = " ".join(seq)
        with torch.no_grad():
            encoded = tokenizer(spaced, return_tensors="pt", add_special_tokens=True)
            result = model(**encoded)
            hidden = result.last_hidden_state
            mask = encoded.get("attention_mask")
            if mask is not None:
                token_mask = mask.bool()[0]
                pooled_tensor = hidden[0][token_mask].mean(dim=0)
            else:
                pooled_tensor = hidden[0].mean(dim=0)
            pooled = pooled_tensor.detach().cpu().float()
            norm = float(torch.linalg.vector_norm(pooled).item())
            mean = float(torch.mean(pooled).item())
            std = float(torch.std(pooled).item())
            head = [round(float(value), 6) for value in pooled[:12].tolist()]
    except Exception as exc:
        return _not_computed(f"Local ESM2 feature extraction failed: {str(exc)[:220]}", method="local ESM2 adapter")
    return _metric(
        {
            "model_id": "esm2_t12_35M_UR50D",
            "embedding_dimension": int(pooled.shape[0]),
            "pooled_l2_norm": round(norm, 6),
            "pooled_mean": round(mean, 6),
            "pooled_std": round(std, 6),
            "first_12_pooled_dimensions": head,
            "sequence_projection": "canonical amino-acid sequence only",
            "raw_sequence_stored_in_embedding_summary": False,
        },
        "CALCULATED_METHOD_DEPENDENT",
        "Local ESM-2 model forward pass with mean-pooled token embeddings.",
        assumptions=["Embedding is a feature representation, not activity, safety, MIC, or formulation evidence."],
        limitations=["No ESM2 classifier head or calibration is asserted by this feature summary."],
    )



def _metric(
    value: Any,
    evidence_type: str,
    method: str,
    *,
    assumptions: list[str] | None = None,
    limitations: list[str] | None = None,
    unit: str | None = None,
    status: str = "computed",
) -> dict[str, Any]:
    row = {
        "value": value,
        "status": status,
        "evidence_type": evidence_type,
        "method": method,
        "assumptions": assumptions or [],
        "limitations": limitations or [],
    }
    if unit:
        row["unit"] = unit
    return row


def _not_computed(reason: str, *, method: str = "not computed") -> dict[str, Any]:
    return _metric(
        None,
        "UNKNOWN",
        method,
        limitations=[reason],
        status="not_computed",
    )


def _entropy(sequence: str) -> float:
    if not sequence:
        return 0.0
    counts = Counter(sequence)
    probabilities = [count / len(sequence) for count in counts.values()]
    entropy = -sum(probability * math.log2(probability) for probability in probabilities)
    max_entropy = math.log2(min(len(sequence), len(STANDARD_AA))) if sequence else 0.0
    return round(entropy / max_entropy, 6) if max_entropy > 0 else 0.0


def _longest_run(sequence: str, residues: set[str] | None = None) -> dict[str, Any]:
    best = {"length": 0, "start": None, "end": None, "motif": ""}
    current_start = 0
    current = ""
    for idx, aa in enumerate(sequence):
        allowed = aa in residues if residues is not None else (not current or aa == current[-1])
        if allowed:
            if not current:
                current_start = idx
            current += aa
        else:
            if len(current) > best["length"]:
                best = {"length": len(current), "start": current_start + 1, "end": idx, "motif": current}
            current = aa if residues is None else ""
            current_start = idx
    if len(current) > best["length"]:
        best = {"length": len(current), "start": current_start + 1, "end": len(sequence), "motif": current}
    return best


def _repeated_motifs(sequence: str) -> list[dict[str, Any]]:
    repeats: list[dict[str, Any]] = []
    for size in (2, 3, 4):
        seen: dict[str, list[int]] = {}
        for idx in range(0, max(0, len(sequence) - size + 1)):
            motif = sequence[idx : idx + size]
            seen.setdefault(motif, []).append(idx + 1)
        for motif, starts in seen.items():
            if len(starts) >= 2:
                repeats.append({"motif": motif, "size": size, "count": len(starts), "starts": starts[:8]})
    repeats.sort(key=lambda row: (row["count"], row["size"]), reverse=True)
    return repeats[:12]


def _low_complexity_regions(sequence: str, window: int = 6) -> list[dict[str, Any]]:
    if len(sequence) < window:
        return []
    regions = []
    for idx in range(0, len(sequence) - window + 1):
        segment = sequence[idx : idx + window]
        counts = Counter(segment)
        dominant = max(counts.values()) / window
        if dominant >= 0.67 or _entropy(segment) <= 0.58:
            regions.append({"start": idx + 1, "end": idx + window, "segment_hash": stable_sequence_hash(segment), "dominant_fraction": round(dominant, 3)})
    return regions[:12]


def whole_peptide_charge_at_ph(sequence: str, ph: float,
                  n_terminus_free: bool = True, c_terminus_free: bool = True) -> float:
    """Net charge of the whole peptide at this pH, termini included.

    It used to sum side chains only, on its own pKa table, and report the result as
    net_charge_at_ph_7_4. For melittin that is 4.998 -- the integer count of its basic
    residues -- against 4.550 for the peptide, because the free carboxylate at the C
    terminus is a whole negative charge and the ammonium at the N terminus is only about
    half a positive one at pH 7.4. On a 13-mer that gap is most of a unit of the property
    this software selects candidates on.

    The evaluation path has had the right number all along, from Biopython's Bjellqvist
    model including free termini, and saves it as whole_peptide_charge_at_selected_ph; the
    dossier carried a second one beside it. This is the same call, so there is one.

    The termini are arguments because for an AMP they are a design decision, not a detail.
    C-terminal amidation is what most natural AMPs carry and it is worth about +1: it
    removes the carboxylate. N-terminal acetylation removes the ammonium. The dossier
    already records which the candidate has; now the charge reads it.
    """
    if not sequence:
        return 0.0
    from Bio.SeqUtils.IsoelectricPoint import IsoelectricPoint
    import Bio.SeqUtils.IsoelectricPoint as _model

    charge = IsoelectricPoint(sequence).charge_at_pH(ph)
    if not n_terminus_free:
        pka = _model.pKnterminal.get(sequence[0], _model.positive_pKs["Nterm"])
        charge -= 1.0 / (1.0 + 10 ** (ph - pka))
    if not c_terminus_free:
        pka = _model.pKcterminal.get(sequence[-1], _model.negative_pKs["Cterm"])
        charge += 1.0 / (1.0 + 10 ** (pka - ph))
    return round(charge, 4)


def terminal_isoelectric_point(sequence, free_n=True, free_c=True):
    """Root of the terminal-aware charge curve; bounds remain explicit."""
    low, high = 0.0, 14.0
    charge = lambda ph: whole_peptide_charge_at_ph(sequence, ph, free_n, free_c)
    if charge(low) < 0:
        return {"value": None, "note": "pI below pH 0 under the recorded terminal model"}
    if charge(high) > 0:
        return {"value": None, "note": "pI above pH 14 under the recorded terminal model"}
    for _ in range(60):
        mid = (low + high) / 2
        if charge(mid) > 0:
            low = mid
        else:
            high = mid
    return {"value": round((low + high) / 2, 4), "note": "Bjellqvist pKa with recorded terminal groups"}


def _pi_from_charge_scan(sequence: str) -> float:
    if not sequence:
        return 7.0
    best_ph = 7.0
    best_abs = float("inf")
    current = 2.0
    while current <= 12.001:
        charge = abs(whole_peptide_charge_at_ph(sequence, round(current, 2)))
        if charge < best_abs:
            best_abs = charge
            best_ph = current
        current += 0.05
    return round(best_ph, 3)


def _band(value: Any, low: float, high: float, *, invert: bool = False) -> str:
    try:
        number = float(value)
    except Exception:
        return "Unknown"
    if invert:
        if number <= low:
            return "Lower concern"
        if number >= high:
            return "Higher concern"
        return "Review"
    if number >= high:
        return "Higher"
    if number <= low:
        return "Lower"
    return "Review"


def build_candidate_chemistry(candidate: dict[str, Any], sequence: str) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    residue_alphabet = "standard_amino_acids" if seq and set(seq).issubset(STANDARD_AA) else "ambiguous_or_nonstandard"
    standard_linear_assumption = residue_alphabet == "standard_amino_acids" and not (
        candidate.get("modifications")
        or candidate.get("disulfide_bonds")
        or candidate.get("cyclization")
        or candidate.get("proforma")
        or candidate.get("helm")
        or candidate.get("canonical_smiles")
    )
    n_terminus = _clean_text(
        candidate.get("n_terminus") or candidate.get("n_term"),
        "free_n_terminus" if standard_linear_assumption else "unspecified",
    )
    c_terminus = _clean_text(
        candidate.get("c_terminus") or candidate.get("c_term"),
        "free_c_terminus" if standard_linear_assumption else "unspecified",
    )
    chirality = _clean_text(
        candidate.get("chirality") or candidate.get("stereochemistry"),
        "L_amino_acids" if standard_linear_assumption else "unspecified",
    )
    chirality_map = candidate.get("chirality_map") if isinstance(candidate.get("chirality_map"), dict) else {}
    cyclization = _clean_text(candidate.get("cyclization"), "linear" if standard_linear_assumption else "unspecified")
    disulfides = candidate.get("disulfide_bonds") if isinstance(candidate.get("disulfide_bonds"), list) else []
    modifications = candidate.get("modifications") if isinstance(candidate.get("modifications"), list) else []
    proforma = _clean_text(candidate.get("proforma"), "")
    helm = _clean_text(candidate.get("helm"), "")
    canonical_smiles = _clean_text(candidate.get("canonical_smiles"), "")
    chemistry_for_hash = {
        "canonical_sequence": seq,
        "residue_alphabet": residue_alphabet,
        "n_terminus": n_terminus,
        "c_terminus": c_terminus,
        "chirality": chirality,
        "chirality_map": chirality_map,
        "cyclization": cyclization,
        "disulfide_bonds": disulfides,
        "modifications": modifications,
        "proforma": proforma,
        "helm": helm,
        "canonical_smiles": canonical_smiles,
    }
    chemistry_hash = hashlib.sha256(json.dumps(chemistry_for_hash, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()
    incomplete_reasons = []
    if residue_alphabet != "standard_amino_acids":
        incomplete_reasons.append("residue alphabet is not fully standard amino acids")
    for key, value in (("n_terminus", n_terminus), ("c_terminus", c_terminus), ("chirality", chirality), ("cyclization", cyclization)):
        if value == "unspecified":
            incomplete_reasons.append(f"{key} is unspecified")
    ignored_by_sequence_models = []
    if n_terminus != "free_n_terminus":
        ignored_by_sequence_models.append("N-terminal state")
    if c_terminus != "free_c_terminus":
        ignored_by_sequence_models.append("C-terminal state")
    if modifications:
        ignored_by_sequence_models.append("chemical modifications")
    if disulfides:
        ignored_by_sequence_models.append("declared disulfide bonds")
    if cyclization != "linear":
        ignored_by_sequence_models.append("cyclization state")
    return {
        **chemistry_for_hash,
        "standard_linear_assumption": standard_linear_assumption,
        "model_sequence_projection": {
            "projection": "canonical amino-acid sequence only",
            "accepted_by_sequence_models": residue_alphabet == "standard_amino_acids",
            "ignored_chemistry": ignored_by_sequence_models,
            "example": "PeptideBERT / ESM-style inputs receive residue tokens only; chemistry outside residue symbols must be reviewed separately.",
        },
        "structure_notations": {
            "proforma_available": bool(proforma),
            "helm_available": bool(helm),
            "canonical_smiles_available": bool(canonical_smiles),
        },
        "candidate_version": _clean_text(candidate.get("candidate_version"), "v1"),
        "sequence_hash": stable_sequence_hash(seq),
        "chemistry_hash": f"sha256:{chemistry_hash}",
        "chemistry_complete": not incomplete_reasons,
        "incomplete_reasons": incomplete_reasons,
        "lock_status": "candidate_and_chemistry_locked_for_evaluation",
    }


def build_exact_metrics(sequence: str) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    counts = amino_acid_counts(seq)
    length = len(seq)
    group_comp = _group_composition(counts, length)
    illegal = sorted(set(seq) - STANDARD_AA)
    unique_residues = sorted(set(seq).intersection(STANDARD_AA))
    positive_count = _count_group(counts, POSITIVE)
    negative_count = _count_group(counts, NEGATIVE)
    return {
        "sequence_length": _metric(length, "CALCULATED_EXACT", "Count residues in locked canonical sequence."),
        "standard_residue_count": _metric(sum(counts.get(aa, 0) for aa in STANDARD_AA), "CALCULATED_EXACT", "Count residues from the 20 standard amino-acid alphabet."),
        "nonstandard_residue_count": _metric(len([aa for aa in seq if aa not in STANDARD_AA]), "CALCULATED_EXACT", "Count unsupported or ambiguous residue symbols."),
        "d_residue_count": _metric(0, "CALCULATED_EXACT", "No D-residue notation is present in canonical one-letter input."),
        "modification_count": _metric(0, "CALCULATED_EXACT", "No modification notation is present in canonical one-letter input."),
        "unique_residue_types": _metric(len(unique_residues), "CALCULATED_EXACT", "Count unique standard amino-acid symbols."),
        "illegal_or_ambiguous_characters": _metric(illegal, "CALCULATED_EXACT", "Residue symbols outside the 20 standard amino-acid alphabet."),
        "sequence_sha256": _metric(hashlib.sha256(seq.encode("utf-8")).hexdigest() if seq else "", "CALCULATED_EXACT", "SHA-256 of the canonical amino-acid sequence."),
        "amino_acid_composition": _metric(_aa_composition(counts, length), "CALCULATED_EXACT", "Count and fraction for each of the 20 standard amino acids."),
        "residue_counts": _metric({aa: counts.get(aa, 0) for aa in AA_ORDER}, "CALCULATED_EXACT", "Count each standard residue symbol."),
        "residue_fractions": _metric({aa: _safe_div(counts.get(aa, 0), length) for aa in AA_ORDER}, "CALCULATED_EXACT", "Fraction of each standard residue symbol."),
        "group_composition": _metric(group_comp, "CALCULATED_EXACT", "Exact residue-group counts, fractions, and review ratios."),
        "group_fractions": _metric(group_comp["fractions"], "CALCULATED_EXACT", "Group fractions from exact residue counts."),
        "group_ratios": _metric(group_comp["ratios"], "CALCULATED_EXACT", "Composition ratios used by review filters."),
        "special_counts": _metric(
            {
                "C": counts.get("C", 0),
                "M": counts.get("M", 0),
                "W": counts.get("W", 0),
                "Y": counts.get("Y", 0),
                "P": counts.get("P", 0),
                "G": counts.get("G", 0),
                "K_plus_R": counts.get("K", 0) + counts.get("R", 0),
                "positive_residue_count": positive_count,
                "negative_residue_count": negative_count,
                "charged_residue_count": positive_count + negative_count,
                "positive_minus_negative": positive_count - negative_count,
            },
            "CALCULATED_EXACT",
            "Residue and residue-group counts used by downstream review.",
        ),
        "residue_positions": _metric(
            {
                "positive": _positions(seq, POSITIVE),
                "negative": _positions(seq, NEGATIVE),
                "cysteine": _positions(seq, {"C"}),
                "aromatic": _positions(seq, AROMATIC),
                "proline_glycine": _positions(seq, HELIX_BREAKER),
                "oxidation_watch": _positions(seq, set("MWC")),
            },
            "CALCULATED_EXACT",
            "One-based residue positions for review-relevant residue classes.",
        ),
        "longest_identical_run": _metric(_longest_run(seq), "CALCULATED_EXACT", "Find longest contiguous identical-residue run."),
        "longest_positive_region": _metric(_longest_region_by_charge(seq, positive=True), "CALCULATED_EXACT", "Longest contiguous K/R/H region."),
        "longest_negative_region": _metric(_longest_region_by_charge(seq, positive=False), "CALCULATED_EXACT", "Longest contiguous D/E region."),
        "repeated_motifs": _metric(_repeated_motifs(seq), "CALCULATED_EXACT", "Enumerate repeated 2-4 residue motifs."),
        "top_dipeptides": _metric(_dipeptide_top(seq), "CALCULATED_EXACT", "Most frequent observed dipeptides in this sequence."),
        "sequence_complexity": _metric(_entropy(seq), "CALCULATED_EXACT", "Normalized Shannon entropy over residue symbols."),
        "low_complexity_regions": _metric(_low_complexity_regions(seq), "CALCULATED_EXACT", "Sliding-window low-complexity scan."),
        "longest_hydrophobic_stretch": _metric(_longest_run(seq, HYDROPHOBIC), "CALCULATED_EXACT", "Longest contiguous segment using AVILMFWYC (including Y). The decoding constraint uses AVILMFWC (excluding Y); compare identical residue classes when checking its run cap."),
        "longest_charged_stretch": _metric(_longest_run(seq, CHARGED), "CALCULATED_EXACT", "Longest contiguous charged residue segment."),
        "unsupported_residues": _metric(sorted(set(seq) - STANDARD_AA), "CALCULATED_EXACT", "Residue symbols outside the 20 standard amino-acid alphabet."),
    }


def helical_moment(sequence: str, angle_degrees: float = 100.0) -> float | None:
    """The hydrophobic moment: the vector sum of hydropathy around a helical wheel.

    Public for the same reason average_mass is. The profile that reference peptides and
    saved evaluations read reported estimate_hydrophobic_moment under the label
    "hydrophobic moment proxy under an alpha-helical angular assumption", with
    angle_degrees: 100 beside it -- and that function performs no angular computation at
    all. It is (hydrophobic - polar) / length x mean hydropathy, which for a peptide with no
    hydrophobic residues is a product of two negatives.

    So it ranked amphipathicity backwards, on the three peptides every AMP paper uses:
    melittin 0.026, magainin-2 0.003, poly-lysine 3.9. The real moment on the same
    sequences is 1.229, 1.456 and 0.124 -- the two textbook amphipathic helices high, the
    one that cannot be amphipathic low.

    Kyte-Doolittle, the same scale and angle the dossier already reports as
    hydrophobic_moment_alpha, so the two numbers a researcher sees are one number.
    """
    return _hydrophobic_moment(sequence, HYDROPATHY_SCALES["kyte_doolittle"], angle_degrees)


def average_mass(sequence: str) -> float | None:
    """The neutral average mass of the free linear peptide, from its elemental formula.

    Public because three places need this one number and two of them used to get it from
    somewhere else. The candidates path substitutes it over the legacy feature in
    studio/research.py; the reference-peptide path did not, so a researcher who brought in
    melittin read 2865.48 Da against its real 2847.45 -- the same eighteen daltons, one
    branch of the same rule.
    """
    if not sequence:
        return None
    return _mass_from_formula(_peptide_formula(sequence), AVG_ELEMENT_MASS)


def monoisotopic_mass(sequence: str) -> float | None:
    """The same, with monoisotopic element masses -- the number an MS target is set from."""
    if not sequence:
        return None
    return _mass_from_formula(_peptide_formula(sequence), MONO_ELEMENT_MASS)


def build_method_dependent_metrics(sequence: str, chemistry: dict[str, Any]) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    assumptions = [
        "sequence-only descriptor calculation",
        "termini, chirality, cyclization, and modifications are not interpreted as measured chemistry",
    ]
    if chemistry.get("incomplete_reasons"):
        assumptions.append("chemistry definition is incomplete; chemistry-dependent exact descriptors are not inferred")
    ph_values = [round(2.0 + idx * 0.5, 1) for idx in range(21)]
    # What the chemistry says the termini are. A candidate whose C terminus is amidated is a
    # unit more cationic than the same sequence with a free acid, and that is a design
    # decision most natural AMPs make; reading it off the record costs nothing.
    free_n = chemistry.get("n_terminus") == "free_n_terminus"
    free_c = chemistry.get("c_terminus") == "free_c_terminus"
    charge_of = lambda ph: whole_peptide_charge_at_ph(seq, ph, free_n, free_c)
    charge_curve = {str(ph): charge_of(ph) for ph in ph_values}
    key_charge_points = {str(ph): charge_of(ph) for ph in (5.0, 5.5, 6.0, 6.5, 7.0, 7.4, 8.0)}
    estimated_mw = _round(estimate_mw(seq), 4)
    formula = _peptide_formula(seq)
    mono_mass = _mass_from_formula(formula, MONO_ELEMENT_MASS)
    avg_mass = _mass_from_formula(formula, AVG_ELEMENT_MASS)
    charge_distribution = _charge_distribution(seq, ph=7.4)
    hydropathy_scales = {}
    for name, scale in HYDROPATHY_SCALES.items():
        values = _hydropathy_profile(seq, scale)
        # Mean, min and max are genuinely per-scale. The two moments that used to sit here
        # were not: `_hydrophobic_moment` ignores its `scale` argument and always computes
        # Eisenberg's moment on Eisenberg's scale, so all three scales reported the same
        # number under three different scale names -- six keys for one value, each claiming a
        # scale it had not used. The moments live at `hydrophobic_moment_alpha_proxy` and
        # `hydrophobic_moment_beta`, where the method text comes from MOMENT_METHOD and names
        # the scale it really uses.
        hydropathy_scales[name] = {
            "mean": _round(_mean(values), 6),
            "min": _round(min(values), 4) if values else None,
            "max": _round(max(values), 4) if values else None,
            "moment_is_not_per_scale": ("Eisenberg's moment is defined on his own scale; see "
                                        "hydrophobic_moment_alpha_proxy and "
                                        "hydrophobic_moment_beta"),
        }
    aromaticity = _safe_div(sum(seq.count(aa) for aa in AROMATIC), len(seq))
    aliphatic_index = (
        _safe_div(seq.count("A"), len(seq), 4) * 100.0
        + _safe_div(seq.count("V"), len(seq), 4) * 290.0
        + _safe_div(seq.count("I") + seq.count("L"), len(seq), 4) * 390.0
    )
    return {
        "estimated_molecular_weight": _metric(
            estimated_mw,
            "CALCULATED_METHOD_DEPENDENT",
            "Local residue mass table with simplified peptide-bond water correction.",
            assumptions=assumptions,
            limitations=["Not a confirmed exact mass when termini or modifications are unspecified."],
            unit="Da",
        ),
        "standard_linear_formula": _metric(
            {
                "formula": _formula_string(formula),
                "elements": formula,
                "neutral_monoisotopic_mass": mono_mass,
                "neutral_average_mass": avg_mass,
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Standard linear peptide formula from residue formulas plus terminal H2O.",
            assumptions=assumptions,
            limitations=["Does not resolve modifications, adducts, salts, counterions, cyclization, or undefined termini."],
        ),
        "elemental_counts": _metric(
            {element: int(formula.get(element, 0)) for element in ("C", "H", "N", "O", "S")},
            "CALCULATED_METHOD_DEPENDENT",
            "Element counts from standard linear peptide formula.",
            assumptions=assumptions,
        ),
        # When the record declares disulfides or an amide, the sequence-only mass is not the
        # mass of the molecule the researcher would weigh, and saying so where the number is
        # read costs nothing. A three-disulfide defensin sits 6.047 Da above the bonded form.
        "declared_chemistry_not_applied_to_this_mass": _metric(
            {"declared_disulfide_count": len(chemistry.get("disulfide_bonds") or []),
             "c_terminal_amide_declared": c_terminus_is_an_amide(chemistry.get("c_terminus")),
             "disulfide_shift_da": _round(-2.01565 * len(chemistry.get("disulfide_bonds") or []), 5),
             "amide_shift_da": -0.98401 if c_terminus_is_an_amide(chemistry.get("c_terminus")) else 0.0,
             "where_the_corrected_mass_is": ("chemistry_dependent.monoisotopic_mass, which is "
                                             "produced only when the chemistry record is complete")},
            "CALCULATED_METHOD_DEPENDENT",
            "What the declared chemistry would change about the masses in this section, which "
            "are the reduced linear form.",
            assumptions=assumptions,
        ),
        "monoisotopic_mass": _metric(
            mono_mass,
            "CALCULATED_METHOD_DEPENDENT",
            "Monoisotopic neutral mass from standard linear peptide formula.",
            assumptions=assumptions,
            limitations=["Requires complete chemistry before use as an exact analytical target."],
            unit="Da",
        ),
        "average_mass": _metric(
            avg_mass,
            "CALCULATED_METHOD_DEPENDENT",
            "Average neutral mass from standard linear peptide formula.",
            assumptions=assumptions,
            limitations=["Requires complete chemistry before use as an exact analytical target."],
            unit="Da",
        ),
        "mass_per_residue": _metric(
            _round(avg_mass / max(len(seq), 1), 6),
            "CALCULATED_METHOD_DEPENDENT",
            "Average neutral mass divided by canonical sequence length.",
            assumptions=assumptions,
            unit="Da/aa",
        ),
        "theoretical_mz": _metric(
            _mz_series(mono_mass, max_charge=8),
            "CALCULATED_METHOD_DEPENDENT",
            "Approximate protonated m/z values z=1 through z=8 from monoisotopic neutral mass.",
            assumptions=assumptions,
            limitations=["Requires complete chemistry and instrument context before use as an analytical target."],
            unit="m/z",
        ),
        "disulfide_mass_shift": _metric(
            {
                "declared_disulfide_count": len(chemistry.get("disulfide_bonds") or []),
                "mass_delta_per_disulfide_da": -2.01565,
                "total_declared_delta_da": _round(-2.01565 * len(chemistry.get("disulfide_bonds") or []), 6),
                "possible_disulfide_pair_count_from_cys": seq.count("C") // 2,
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Mass shift accounting for declared disulfides only; possible pairs are shown separately.",
            assumptions=assumptions,
        ),
        "oxidation_mass_shift_watch": _metric(
            {
                "methionine_count": seq.count("M"),
                "tryptophan_count": seq.count("W"),
                "cysteine_count": seq.count("C"),
                "single_oxygen_addition_da": 15.994915,
                "max_single_oxidation_sites": seq.count("M") + seq.count("W") + seq.count("C"),
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Oxidation-prone residue count and nominal oxygen addition mass.",
            assumptions=assumptions,
            limitations=["Review signal only; not oxidative stability evidence."],
        ),
        "theoretical_extinction_coefficient": _metric(
            {
                "reduced": molar_extinction_at_280(seq),
                "cystine_assumed": molar_extinction_at_280(
                    seq, cystine_pairs=max(seq.count("C") // 2, 0)),
            },
            "CALCULATED_METHOD_DEPENDENT",
            "ProtParam-style Trp/Tyr/cystine extinction coefficient approximation.",
            assumptions=assumptions + ["Cys contribution assumes possible cystine pairs only for this optical proxy."],
            limitations=["Not measured absorbance and not valid for unresolved modifications."],
            unit="M-1 cm-1",
        ),
        "estimated_pI": _metric(
            _round(estimate_isoelectric_point(seq), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Bjellqvist pKa model over ionisable side chains and free termini (Biopython ProtParam).",
            assumptions=assumptions,
            limitations=["A different pKa set gives a different value; unmodified linear peptide assumed."],
        ),
        "estimated_pI_charge_scan": _metric(
            _pi_from_charge_scan(seq),
            "CALCULATED_METHOD_DEPENDENT",
            "Charge scan from pH 2.0 to 12.0 over the same Bjellqvist model, for the pH where "
            "the whole peptide is neutral.",
            assumptions=assumptions,
            limitations=["Modifications other than terminal capping are not resolved in this scan."],
        ),
        "charge_curve": _metric(
            charge_curve,
            "CALCULATED_METHOD_DEPENDENT",
            "Bjellqvist pKa model over ionisable side chains and termini, pH 2.0 to 12.0 in 0.5 increments.",
            assumptions=assumptions,
            limitations=["N- and C-terminus contributions are not asserted when termini are unspecified."],
        ),
        "key_charge_points": _metric(
            key_charge_points,
            "CALCULATED_METHOD_DEPENDENT",
            "Net charge at pH values commonly inspected for topical, wound-fluid, and formulation-context review.",
            assumptions=assumptions,
        ),
        "net_charge_at_ph_7_4": _metric(
            key_charge_points["7.4"],
            "CALCULATED_METHOD_DEPENDENT",
            "Bjellqvist pKa model over ionisable side chains and termini at pH 7.4; the same computation the evaluation path saves as whole_peptide_charge_at_selected_ph.",
            assumptions=assumptions,
        ),
        "net_charge_at_formulation_ph": _metric(
            key_charge_points["6.5"],
            "CALCULATED_METHOD_DEPENDENT",
            "Default formulation-context net-charge check at pH 6.5 when no exact formulation pH is selected.",
            assumptions=assumptions + ["default review pH is 6.5 until user selects a formulation pH"],
        ),
        "charge_density_at_ph_7_4": _metric(
            _round(key_charge_points["7.4"] / max(len(seq), 1), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Net charge at pH 7.4 divided by canonical sequence length.",
            assumptions=assumptions,
            unit="e/aa",
        ),
        "charge_per_kda": _metric(
            _round(key_charge_points["7.4"] / max((avg_mass / 1000.0), 1e-6), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Net charge at pH 7.4 divided by average mass in kDa.",
            assumptions=assumptions,
            unit="e/kDa",
        ),
        "charge_position_summary": _metric(
            {
                "positive_positions": _positions(seq, POSITIVE),
                "negative_positions": _positions(seq, NEGATIVE),
                "n_terminal_local_charge": _terminal_local_charge(seq)["n_terminal_window"],
                "c_terminal_local_charge": _terminal_local_charge(seq)["c_terminal_window"],
                "sliding_window_charge": _sliding_charge_summary(seq, window=5),
                "longest_positive_region": _longest_region_by_charge(seq, positive=True),
                "longest_negative_region": _longest_region_by_charge(seq, positive=False),
                **charge_distribution,
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Charge distribution and positional review descriptors at pH 7.4.",
            assumptions=assumptions,
        ),
        "local_hydrophobicity_mean": _metric(
            _round(mean_hydrophobicity(seq), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Mean residue hydrophobicity using the local Kyte-Doolittle-like table.",
            assumptions=["sequence-only descriptor calculation"],
        ),
        "hydropathy_scale_summary": _metric(
            hydropathy_scales,
            "CALCULATED_METHOD_DEPENDENT",
            "Multiple residue hydropathy scales with mean and hydrophobic-moment proxies.",
            assumptions=["sequence-only descriptor calculation"],
            limitations=["Hydrophobic moments are geometric proxies, not solved structure."],
        ),
        "hydrophobic_window_summary": _metric(
            _hydrophobic_window_summaries(seq),
            "CALCULATED_METHOD_DEPENDENT",
            "Sliding-window hydrophobicity summaries for local patch review.",
            assumptions=["Kyte-Doolittle scale; sequence-only calculation"],
        ),
        # Eisenberg's moment, both angles, through the one implementation. The method text is
        # `MOMENT_METHOD` rather than prose written here, so the description cannot drift from
        # what sequence_utils computes. The key keeps its `_proxy` suffix because saved
        # evaluations and the comparison table read it by that name; the `method` field is
        # what states the provenance, and the registry declares it as the published method.
        "hydrophobic_moment_alpha_proxy": _metric(
            _round(estimate_hydrophobic_moment(seq), 4),
            "CALCULATED_METHOD_DEPENDENT",
            f"{MOMENT_METHOD}, at the {ALPHA_HELIX_ANGLE:g} degree alpha-helical spacing.",
            assumptions=[f"{ALPHA_HELIX_ANGLE:g} degree residue spacing; maximum over an "
                         f"{MOMENT_WINDOW}-residue window"],
            limitations=["An amphipathicity measure, not a solved structure: it says the "
                         "sequence could form an amphipathic helix, not that it does."],
        ),
        # This was the alpha moment multiplied by 0.65. Measured over nine reference peptides
        # the real beta/alpha ratio runs from 0.000 to 0.830 (mean 0.386), so the constant was
        # wrong by up to 0.195 in both directions -- and because it was a constant, the "beta"
        # moment could only ever rank peptides in the alpha moment's order. It does not: at 180
        # degrees melittin (0.320) sits above magainin-2 (0.253), while the scaled number put
        # magainin-2 (0.448) above melittin (0.373).
        #
        # On a homopolymer the 180-degree moment is a parity question, not a flat zero, and the
        # first version of this comment got that wrong. At 180 degrees the direction alternates
        # with each residue, so over a window of n residues a constant scale value sums to 0
        # for even n and to one residue's worth for odd n. With MOMENT_WINDOW = 11, poly-K is
        # 0 at length 10 and |h_K| / 11 = 1.5 / 11 = 0.1364 at any length from 11 up. So the
        # scaling did invent amphipathicity for a length-10 poly-K (0.0818 against a true 0),
        # but "a homopolymer has none" is only true below the window and at even length.
        "hydrophobic_moment_beta": _metric(
            _round(hydrophobic_moment(seq, BETA_STRAND_ANGLE), 4),
            "CALCULATED_METHOD_DEPENDENT",
            f"{MOMENT_METHOD}, at the {BETA_STRAND_ANGLE:g} degree beta-strand spacing.",
            assumptions=[f"{BETA_STRAND_ANGLE:g} degree residue spacing; maximum over an "
                         f"{MOMENT_WINDOW}-residue window"],
            limitations=["A second angular view of the same sequence, not a structure "
                         "prediction and not evidence of a beta conformation."],
        ),
        "solubility_descriptor": _metric(
            _round(estimate_solubility_proxy(seq), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Composition-based local solubility descriptor.",
            assumptions=["sequence-only descriptor calculation"],
            limitations=["Not a measured solubility value."],
        ),
        "aggregation_descriptor": _metric(
            _round(estimate_aggregation_proxy(seq), 4),
            "CALCULATED_METHOD_DEPENDENT",
            "Hydrophobic composition and stretch descriptor.",
            assumptions=["sequence-only descriptor calculation"],
            limitations=["Not a measured aggregation result."],
        ),
        "sequence_physicochemical_indices": _metric(
            {
                "aromaticity": _round(aromaticity, 6),
                "aliphatic_index": _round(aliphatic_index, 4),
                # Was a second, different blend under a near-identical name. One definition now.
                "boman_index": _round(boman_index(seq), 6),
                # Travels with the value rather than being recomputed by each reader: true only
                # when the published scale's missing proline is what keeps this peptide below
                # the 2.48 line. On this deployment's 1040 real candidates that is 12 of them.
                "boman_proline_convention_decides": boman_index_detail(seq)["proline_convention_decides"],
                "instability_watch_proxy": _round(estimate_aggregation_proxy(seq) + _safe_div(seq.count("P") + seq.count("G"), len(seq), 6), 6),
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Sequence-only physicochemical review indices.",
            assumptions=["These are local descriptors for comparison, not measured endpoints."],
        ),
        "esm2_embedding_summary": _esm2_feature_summary(seq),
    }


def build_chemistry_dependent_metrics(chemistry: dict[str, Any], sequence: str = "") -> dict[str, Any]:
    if not chemistry.get("chemistry_complete"):
        reason = "chemistry definition incomplete: " + "; ".join(chemistry.get("incomplete_reasons") or ["unspecified chemistry"])
        return {
            "exact_formula": _not_computed(reason, method="requires complete termini, stereochemistry, cyclization, disulfides, and modifications"),
            "monoisotopic_mass": _not_computed(reason, method="requires complete chemistry definition"),
            "modification_resolved_charge": _not_computed(reason, method="requires complete chemistry definition"),
        }
    seq = normalize_sequence(sequence or chemistry.get("canonical_sequence") or "")
    disulfide_count = len(chemistry.get("disulfide_bonds") or [])
    # The locked chemistry state means every part of it, the C terminus included.
    amide = c_terminus_is_an_amide(chemistry.get("c_terminus"))
    formula = _peptide_formula(seq, disulfide_count=disulfide_count, c_terminal_amide=amide)
    mono = _mass_from_formula(formula, MONO_ELEMENT_MASS)
    average = _mass_from_formula(formula, AVG_ELEMENT_MASS)
    return {
        "exact_formula": _metric(
            {"formula": _formula_string(formula), "elements": formula},
            "CALCULATED_METHOD_DEPENDENT",
            "Formula for the locked standard linear chemistry state.",
            assumptions=["Free termini and L-amino-acid canonical sequence are used unless explicit chemistry notation overrides them."],
        ),
        "monoisotopic_mass": _metric(
            mono,
            "CALCULATED_METHOD_DEPENDENT",
            "Monoisotopic neutral mass for the locked standard linear chemistry state.",
            assumptions=["No adducts, salts, counterions, or unresolved modifications are included."],
            unit="Da",
        ),
        "average_mass": _metric(
            average,
            "CALCULATED_METHOD_DEPENDENT",
            "Average neutral mass for the locked standard linear chemistry state.",
            assumptions=["No adducts, salts, counterions, or unresolved modifications are included."],
            unit="Da",
        ),
        "modification_resolved_charge": _metric(
            {
                "charge_curve": {str(ph): whole_peptide_charge_at_ph(
                    seq, ph, chemistry.get("n_terminus") == "free_n_terminus",
                    chemistry.get("c_terminus") == "free_c_terminus")
                    for ph in (5.0, 5.5, 6.0, 6.5, 7.0, 7.4, 8.0)},
                "ignored_modification_count": len(chemistry.get("modifications") or []),
            },
            "CALCULATED_METHOD_DEPENDENT",
            "Sequence charge projection for the locked chemistry state.",
            assumptions=["No explicit nonstandard modification charge contribution is present in this candidate."],
        ),
    }


def build_heuristic_risks(sequence: str, metrics: dict[str, Any]) -> list[dict[str, Any]]:
    seq = normalize_sequence(sequence)
    risks: list[dict[str, Any]] = []

    def add(code: str, label: str, level: str, positions: list[int], basis: str, evidence_type: str = "HEURISTIC") -> None:
        risks.append(
            {
                "rule_id": code,
                "code": code,
                "label": label,
                "risk_level": level,
                "level": level,
                "positions": positions[:20],
                "reason": basis,
                "basis": basis,
                "cannot_prove": "This rule cannot prove actual activity, safety, stability, expression success, or formulation behavior.",
                "evidence_type": evidence_type,
                "limitations": ["Review signal only; not measured stability, safety, expression, or formulation behavior."],
            }
        )

    if any(aa in seq for aa in "MWC"):
        add("oxidation_watch", "Oxidation-sensitive residue review", "review", _positions(seq, set("MWC")), "Met, Trp, or Cys present.")
    if any(aa in seq for aa in "NQ"):
        add("deamidation_watch", "Deamidation review", "review", _positions(seq, set("NQ")), "Asn or Gln present.")
    if "D" in seq:
        add("asp_isomerization_watch", "Asp isomerization review", "review", _positions(seq, {"D"}), "Asp residues present.")
    if seq[:1] in {"Q", "E"}:
        add("n_terminal_qe_watch", "N-terminal Q/E cyclization review", "review", [1], "N-terminal Q or E motif present.")
    cys_count = seq.count("C")
    if cys_count:
        add("cys_pairing_watch", "Cys pairing or oxidation-state review", "review" if cys_count <= 2 else "higher_review", _positions(seq, {"C"}), f"{cys_count} cysteine residue(s) present.")
    hydrophobic_run = _longest_run(seq, HYDROPHOBIC)
    if int(hydrophobic_run.get("length") or 0) >= 6:
        add("hydrophobic_stretch_watch", "Long hydrophobic stretch review", "higher_review", list(range(int(hydrophobic_run["start"] or 1), int(hydrophobic_run["end"] or 0) + 1)), "Hydrophobic stretch length >= 6.")
    charged_run = _longest_run(seq, CHARGED)
    if int(charged_run.get("length") or 0) >= 6:
        add("charged_stretch_watch", "Long charged stretch review", "review", list(range(int(charged_run["start"] or 1), int(charged_run["end"] or 0) + 1)), "Charged stretch length >= 6.")
    difficulty = synthesis_difficulty(seq)
    if difficulty in {"moderate", "high"}:
        add("manufacturability_watch", "Manufacturability review", difficulty, [], f"Local synthesis difficulty descriptor is {difficulty}.")
    for flag in metrics.get("risk_flags", []) or []:
        add(str(flag), str(flag).replace("_", " ").title(), "review", [], "Carried from candidate risk register.")
    return risks


# P1 residue preferences, by the protease families a peptide actually meets. Which
# of these matters is a property of the matrix, not of the peptide: basic-residue
# cleavage is the serum and gut question, while airway secretions in cystic fibrosis
# are dominated by neutrophil elastase with cathepsin G and proteinase 3 alongside it.
# Counting only K/R answered the wrong question for a researcher working in sputum.
CLEAVAGE_RULES = (
    ("basic_residue_site", frozenset("KR"), "trypsin-like (serum, gut)"),
    ("small_aliphatic_site", frozenset("AVIGS"), "neutrophil elastase and proteinase 3 (airway secretions, inflammation)"),
    ("bulky_hydrophobic_site", frozenset("FYWLM"), "chymotrypsin-like, including cathepsin G"),
)


def build_rule_based_cleavage_map(sequence: str) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    sites = []
    for rule, residues, _ in CLEAVAGE_RULES:
        for idx, aa in enumerate(seq, start=1):
            # Cleaving after the final residue releases nothing, so the C-terminal
            # residue is not a site. Proline at P1' blocks most of these proteases.
            if aa in residues and idx < len(seq) and seq[idx] != "P":
                sites.append({"position": idx, "residue": aa, "rule": rule})
    for motif in ("RR", "KK", "KR", "RK", "DP", "EP"):
        start = seq.find(motif)
        while start >= 0:
            sites.append({"position": start + 1, "motif": motif, "rule": "simple_motif_watch"})
            start = seq.find(motif, start + 1)
    counts = {rule: sum(1 for site in sites if site.get("rule") == rule) for rule, _, _ in CLEAVAGE_RULES}
    return {
        "sites": sites[:60],
        "site_counts": counts,
        "rule_targets": {rule: target for rule, _, target in CLEAVAGE_RULES},
        "flags": simple_protease_flags(seq),
        "evidence_type": "HEURISTIC",
        "context_role": "RULE_BASED_CLEAVAGE_MAP",
        "method": ("Residue and motif scan by P1 preference, excluding the C-terminal residue and "
                   "any site followed by proline. Counts accessible sites in the sequence; it does "
                   "not model structure, which decides whether a site is actually reachable."),
        "limitations": ["Not a protease panel result, degradation rate, or half-life estimate.",
                        "Which of these protease families matters depends on the matrix the peptide has to work in."],
    }


def build_structure_propensity(sequence: str) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    length = len(seq) or 1
    helix_associated = set("ALMEQKRH")
    turn_breakers = set("PG")
    beta_associated = set("VIFYWT")
    return {
        "evidence_type": "HEURISTIC",
        "context_role": "HEURISTIC_STRUCTURE_PROPENSITY",
        "method": "Residue-class fractions and simple amphipathic pattern signals.",
        "values": {
            "helix_associated_fraction": round(sum(seq.count(aa) for aa in helix_associated) / length, 4),
            "turn_breaker_fraction": round(sum(seq.count(aa) for aa in turn_breakers) / length, 4),
            "beta_associated_fraction": round(sum(seq.count(aa) for aa in beta_associated) / length, 4),
            "hydrophobic_moment_alpha_proxy": _round(estimate_hydrophobic_moment(seq), 4),
            "possible_disulfide_pair_count": seq.count("C") // 2,
        },
        "limitations": ["This is not secondary-structure prediction, AlphaFold output, NMR, or crystal structure evidence."],
    }


def build_database_neighborhood(sequence: str, novelty: dict[str, Any], evidence_rows: list[dict[str, Any]]) -> dict[str, Any]:
    seq = normalize_sequence(sequence)
    matches: list[dict[str, Any]] = []
    if novelty:
        nearest_id = novelty.get("ampdb_nearest_internal_id") or novelty.get("nearest_source_id") or novelty.get("nearest_known_amp")
        if nearest_id:
            matches.append(
                {
                    "internal_id": nearest_id,
                    "name": novelty.get("nearest_name", ""),
                    "identity_percent": _round(novelty.get("ampdb_nearest_identity") or novelty.get("nearest_identity") or 0.0, 4),
                    "exact_match": bool(novelty.get("exact_match")),
                    "source_databases": novelty.get("ampdb_source_databases") or ([novelty.get("nearest_database")] if novelty.get("nearest_database") else []),
                    "evidence_type": "DATABASE_REPORTED",
                    "context_role": "NEAREST_NEIGHBOR_EVIDENCE",
                }
            )
    if not matches and seq:
        try:
            result = get_amp_database_service().sequence_search(seq, mode="identity", identity_threshold=0.85, limit=5, include_sequence=False)
            for row in result.get("matches", []) or []:
                matches.append(
                    {
                        "internal_id": row.get("internal_id"),
                        "name": row.get("name", ""),
                        "identity_percent": row.get("identity_percent"),
                        "coverage_percent": row.get("coverage_percent"),
                        "exact_match": bool(row.get("exact_match")),
                        "dedup_level": row.get("dedup_level"),
                        "source_databases": row.get("source_databases", []),
                        "evidence_type": "DATABASE_REPORTED",
                        "context_role": "NEAREST_NEIGHBOR_EVIDENCE",
                    }
                )
        except Exception as exc:
            return {
                "status": "not_computed",
                "evidence_type": "UNKNOWN",
                "novelty_statement": "Local sequence-neighborhood search failed for this run.",
                "error": str(exc)[:240],
                "matches": [],
            }
    exact = any(row.get("exact_match") for row in matches)
    if exact:
        statement = "An exact match was found in the current local AMP index."
    elif matches:
        statement = "No exact match found in the current local AMP index; nearest-neighbor context is available."
    else:
        statement = "No exact match found in the current local AMP index used by this run."
    reported = []
    for row in evidence_rows[:8]:
        reported.append(
            {
                "source_name": row.get("source_name") or row.get("source") or row.get("source_database") or "local evidence",
                "source_url": row.get("source_url") or row.get("url") or row.get("doi_url") or "",
                "license": row.get("license", "unknown"),
                "retrieved_at": row.get("retrieved_at", ""),
                "provenance": row.get("provenance", row.get("source_id", "")),
                "organism": row.get("organism") or row.get("target_organism") or "",
                "assay_context": row.get("assay_context") or row.get("context") or "",
                "measured_value": row.get("measured_value", ""),
                "unit": row.get("unit", ""),
                "candidate_to_neighbor_differences": row.get("candidate_to_neighbor_differences", ""),
                "claim": row.get("claim") or row.get("summary") or row.get("title") or "",
                "evidence_grade": row.get("evidence_grade", "E4"),
                "evidence_type": "DATABASE_REPORTED",
            }
        )
    return {
        "status": "checked",
        "evidence_type": "DATABASE_REPORTED",
        "context_role": "NEAREST_NEIGHBOR_EVIDENCE",
        "index_version": "local_amp_datahub_current",
        "novelty_statement": statement,
        "matches": matches[:5],
        "reported_context": reported,
        "limitations": ["Novelty means not found in this local index version; it is not a global novelty or patentability claim."],
    }


def build_prediction_records(candidate_id: str, chemistry: dict[str, Any], metrics: dict[str, Any], predictor: dict[str, Any]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    activity = metrics.get("activity", {}) or {}
    safety = metrics.get("safety", {}) or {}
    solagg = metrics.get("solubility_aggregation", {}) or {}
    stability = metrics.get("stability", {}) or {}
    ampselect = metrics.get("ampselect", {}) or {}
    pipeline_model = (metrics.get("uncertainty", {}) or {}).get("model") or "AMP-Select pipeline"
    ignored_chemistry = bool(chemistry.get("incomplete_reasons"))

    def add(task: str, value: Any, label: str, source: str = pipeline_model) -> None:
        if value is None or value == "":
            records.append(
                {
                    "candidate_id": candidate_id,
                    "task": task,
                    "model_id": source,
                    "status": "not_computed",
                    "evidence_type": "UNKNOWN",
                    "display_label": "Not computed",
                    "limitations": ["No configured adapter output was available for this task."],
                }
            )
            return
        records.append(
            {
                "candidate_id": candidate_id,
                "task": task,
                "model_id": source,
                "status": "computed",
                "evidence_type": "PREDICTED",
                "output_value": _round(value, 4),
                "display_label": label,
                "raw_value": value,
                "calibrated_value": None,
                "threshold_version": "not_reported",
                "calibration_dataset": "not_reported",
                "input_projection": "canonical_sequence_only",
                "ignored_chemistry": ignored_chemistry,
                "applicability": "review_only_sequence_model",
                "ood_status": "chemistry_projection_incomplete" if ignored_chemistry else "not_flagged",
                "ood_score": None,
                "uncertainty": "not_calibrated",
                "calibration": ampselect.get("confidence_band") or "not_reported",
                "limitations": ["Model or proxy output only; not measured activity, safety, salt robustness, or formulation behavior."],
            }
        )

    add("amp_likeness_or_activity", activity.get("activity_score") if activity.get("activity_score") is not None else activity.get("amp_probability"), "AMP model signal")
    add("gram_negative_context", activity.get("target_specific_score"), "Target-context model signal")
    add("hemolysis_risk", safety.get("hemolysis_risk"), "Hemolysis model risk")
    add("cytotoxicity_risk", safety.get("toxicity_risk"), "Cytotoxicity model risk")
    add("solubility", solagg.get("solubility_proxy"), "Solubility descriptor signal")
    add("aggregation", solagg.get("aggregation_proxy"), "Aggregation descriptor signal")
    add("stability", stability.get("stability_score") if stability.get("stability_score") is not None else stability.get("protease_vulnerability"), "Stability review signal")
    records.append(
        {
            "candidate_id": candidate_id,
            "task": "salt_robustness",
            "model_id": "paired_salt_assay_adapter",
            "status": "insufficient_evidence",
            "evidence_type": "UNKNOWN",
            "display_label": "Needs salt-context evidence",
            "limitations": ["No paired salt-condition validation is inferred from sequence descriptors."],
        }
    )
    for row in predictor.get("models", []) if isinstance(predictor, dict) else []:
        if not isinstance(row, dict):
            continue
        model_id = _clean_text(row.get("model_name") or row.get("model_id"), "model")
        task = _clean_text(row.get("task") or row.get("prediction_type"), "model output")
        status = _clean_text(row.get("status"), "computed" if row.get("value") not in (None, "") else "not_computed")
        evidence_type = "PREDICTED" if status == "computed" else "UNKNOWN"
        value = row.get("value")
        records.append(
            {
                "candidate_id": candidate_id,
                "task": task,
                "model_id": model_id,
                "model_family": row.get("model_family") or ("external_adapter" if row.get("external_adapter") else "local_predictor"),
                "external_adapter": bool(row.get("external_adapter")),
                "status": status,
                "evidence_type": evidence_type,
                "output_value": _round(value, 4) if not isinstance(value, (dict, list)) else value,
                "display_label": row.get("prediction_type") or task,
                "raw_value": value,
                "calibrated_value": row.get("calibrated_value"),
                "model_version": row.get("version") or row.get("model_version", ""),
                "model_commit": row.get("model_commit", ""),
                "model_artifact_sha256": row.get("model_artifact_sha256", ""),
                "training_data_version": row.get("training_dataset") or row.get("training_data_version", ""),
                "threshold_version": row.get("threshold_version", "not_reported"),
                "input_projection": "canonical_sequence_only",
                "ignored_chemistry": ignored_chemistry,
                "applicability": "external_adapter_review_only" if row.get("external_adapter") else "sequence_model_review_only",
                "ood_status": "out_of_domain" if row.get("out_of_domain") else "chemistry_projection_incomplete" if ignored_chemistry else "not_flagged",
                "ood_score": row.get("ood_score"),
                "uncertainty": row.get("uncertainty", ""),
                "calibration": row.get("calibration_status") or row.get("confidence_interval") or "not_reported",
                "evidence_grade": row.get("evidence_grade", "E4"),
                "source_url": row.get("source_url", ""),
                "warning": row.get("warning", ""),
                "limitations": row.get("limitations")
                or ["Model output only; not measured activity, safety, salt robustness, or formulation behavior."],
            }
        )
    return records


def build_model_applicability(
    chemistry: dict[str, Any],
    prediction_records: list[dict[str, Any]],
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    unsupported = chemistry.get("residue_alphabet") != "standard_amino_acids"
    chemistry_incomplete = bool(chemistry.get("incomplete_reasons"))
    configured_count = len([row for row in prediction_records if row.get("status") == "computed"])
    manifest = state.get("external_model_manifest", {}) if isinstance(state, dict) else {}
    summary = manifest.get("summary", {}) if isinstance(manifest, dict) else {}
    return {
        "overall_status": "unsupported_chemistry" if unsupported else "sequence_only_projection" if chemistry_incomplete else "within_sequence_model_scope",
        "configured_output_count": configured_count,
        "external_model_summary": {
            "configured": summary.get("configured", 0),
            "computed": summary.get("computed", 0),
            "not_configured": summary.get("not_configured", 0),
            "output_count": summary.get("output_count", 0),
            "total": summary.get("total", 0),
        },
        "unsupported_reasons": chemistry.get("incomplete_reasons", []) if unsupported or chemistry_incomplete else [],
        "routing_notes": [
            "Chemistry-dependent metrics are not filled by hidden defaults.",
            "Sequence-only model outputs record ignored chemistry and applicability.",
        ],
    }


def _hemolysis_risk_of(value: Any) -> float | None:
    """The 0-1 hemolysis risk a model output carries, under whichever key it uses.

    Three real producers, three spellings, and only the first was read:

      hc50_random_forest_baseline     {"risk": 0.5308, "hc50_uM": 93.84}
      macrel_amp_classifier_external  {"hemolytic_probability": 0.941, ...}
      hemopi2_hc50_external           {"hc50_uM": 87.943}

    `hemolytic_probability` is one word away from the `hemolysis_probability` this
    function used to look for, so Macrel's opinion was dropped on every candidate in
    every run. With only the baseline's own `risk` left there was never a second model,
    and `build_model_disagreement` answered "not enough independent models" 16 times out
    of 16 on a live batch -- while nine of those candidates, the chosen lead among them,
    carried a Macrel/baseline spread above the HIGH threshold. The guard was not wrong.
    It was blind, and its test fed it a `{"risk": ...}` shape that no real model emits.
    """
    if isinstance(value, dict):
        for key in ("risk", "hemolysis_probability", "hemolytic_probability"):
            if value.get(key) is not None:
                return _bounded_probability(value[key])
        return None
    return _bounded_probability(value)


def _hemolysis_contradictions(rows: list[dict[str, Any]]) -> list[str]:
    """Where an HC50 and a percent-at-concentration series cannot both be true.

    HC50 is the concentration at which half the cells lyse, so a series reporting under
    50% AT OR ABOVE that concentration contradicts it, and over 50% below it likewise.
    No unit conversion and no fitted curve is involved -- it is the definition.

    Live on 2026-10-16 the chosen lead AMP-5ca4ef-012 shipped HC50 93.84 uM beside
    "20.32% at 100 uM", and AMP-5ca4ef-013 shipped HC50 48.58 uM beside "26.2% at
    50 uM". Both pairs reached the researcher's report in the same table, unflagged.
    """
    hc50s = [row["hc50_uM"] for row in rows if row.get("hc50_uM")]
    series = [row["series"] for row in rows if row.get("series")]
    if not hc50s or not series:
        return []
    found: list[str] = []
    for hc50 in hc50s:
        for percent_by_concentration in series:
            for label, percent in percent_by_concentration.items():
                concentration = _concentration_from_label(label)
                if concentration is None or not isinstance(percent, (int, float)):
                    continue
                if concentration >= hc50 and percent < 50:
                    found.append(
                        f"HC50 {hc50:.1f} uM says half the cells lyse at that concentration, "
                        f"but the percent series reports {percent:.1f}% at {concentration:.0f} uM.")
                elif concentration < hc50 and percent > 50:
                    found.append(
                        f"HC50 {hc50:.1f} uM puts half-lysis above {concentration:.0f} uM, "
                        f"but the percent series already reports {percent:.1f}% there.")
    return found[:4]


def _concentration_from_label(label: Any) -> float | None:
    match = re.search(r"(\d+(?:\.\d+)?)", str(label))
    return float(match.group(1)) if match else None


def build_model_disagreement(prediction_records: list[dict[str, Any]]) -> dict[str, Any]:
    hemolysis_rows: list[dict[str, Any]] = []
    shape_rows: list[dict[str, Any]] = []
    for row in prediction_records:
        if not isinstance(row, dict) or row.get("status") != "computed":
            continue
        haystack = " ".join(str(row.get(key) or "") for key in ("task", "display_label", "model_id")).lower()
        if "hemoly" not in haystack:
            continue
        value = row.get("output_value")
        if isinstance(value, dict):
            series = {k: v for k, v in value.items() if str(k).startswith("at_")}
            shape_rows.append({"model_id": row.get("model_id", ""),
                               "hc50_uM": value.get("hc50_uM"),
                               "series": series or None})
        risk = _hemolysis_risk_of(value)
        if risk is None:
            continue
        hemolysis_rows.append({"model_id": row.get("model_id", ""), "risk": risk, "task": row.get("task", "")})
    contradictions = _hemolysis_contradictions(shape_rows)
    if len(hemolysis_rows) < 2:
        base = {
            "status": "not_enough_models",
            "label": "Not enough independent models",
            "evidence_type": "UNKNOWN",
            "task": "hemolysis_risk",
            "model_count": len(hemolysis_rows),
            "interpretation": "Model conflict cannot be assessed until at least two independent applicable outputs are available.",
        }
        if contradictions:
            # One model can still contradict ITSELF across two of its outputs, and that
            # needs saying even when there is no second model to compare it with.
            base.update({
                "status": "MODEL_DISAGREEMENT",
                "label": "Hemolysis outputs contradict each other",
                "evidence_type": "PREDICTED",
                "contradictions": contradictions,
                "interpretation": "Saved hemolysis outputs cannot all be true; do not confirm or reject this candidate from prediction alone.",
                "wetlab_priority": "Measure hemolysis before this candidate is carried forward.",
            })
        return base
    risks = [row["risk"] for row in hemolysis_rows]
    spread = max(risks) - min(risks)
    level = "HIGH" if spread >= 0.35 else "LOW" if spread <= 0.15 else "MODERATE"
    if contradictions:
        level = "HIGH"
    return {
        "status": "MODEL_DISAGREEMENT" if level == "HIGH" else "model_comparison_available",
        "label": f"{level} hemolysis-model disagreement",
        "evidence_type": "PREDICTED",
        "task": "hemolysis_risk",
        "spread": round(spread, 4),
        "models": hemolysis_rows,
        "model_count": len(hemolysis_rows),
        **({"contradictions": contradictions} if contradictions else {}),
        "interpretation": (
            "Safety models disagree; do not confirm or reject this candidate from prediction alone."
            if level == "HIGH"
            else "Independent model outputs do not show a high-conflict hemolysis signal in this run."
        ),
        "wetlab_priority": "Prioritize early safety review when disagreement is HIGH.",
    }


def _attribution_for(source: dict[str, Any] | None) -> dict[str, Any]:
    """Which model produced a summary score, and the one statistic that says if it can rank.

    Identity is read off the record, which carries the producing model in `model_id`. It is
    never re-derived: a record whose `model_id` names a card is attributed to that card, full
    stop. Only a record that names no known model -- `model_id: "AMP-Select pipeline"` is the
    pipeline, not a model -- falls back to matching cards by task word overlap.

    That order matters, and it was the other way round. The search skipped any card without a
    `spearman`, so Macrel -- published, and honest enough to record no held-out figure of ours
    -- was invisible to it, and its AMP probability was attributed to HemoPI2 on the single
    shared word "hemolysis", carrying HemoPI2's +0.42 and R-squared -0.03 with it. A correct
    number under another model's name and statistics is worse than a bare number.

    Why the figure travels at all: the interface showed "general toxicity 0.91 -- Higher
    concern" and 0.91 reads like a probability. Underneath it is a mammalian cytotoxicity IC50
    from this repository's 273-row regressor, whose held-out R-squared is -0.14 -- worse than
    answering with the training mean for every peptide -- while HemoPI2, which is published and
    peer reviewed, reaches this same function and came out looking identical.
    """
    if not isinstance(source, dict):
        return {}
    from amp.tools.model_cards import load_predictor_model_cards

    task = str(source.get("task") or source.get("display_label") or "")
    attribution: dict[str, Any] = {}
    if task:
        attribution["measures"] = task
    cards = load_predictor_model_cards()
    named = str(source.get("model_id") or source.get("model_name") or "")
    if named in cards:
        return {**attribution, **_attribution_from_card(cards[named])}
    words = {word for word in re.split(r"[^a-z0-9]+", task.lower()) if len(word) > 3}
    best = None
    for card in cards.values():
        card_words = {w for w in re.split(r"[^a-z0-9]+", str(card.get("task") or "").lower())
                      if len(w) > 3}
        if not (words & card_words) or (card.get("metrics") or {}).get("spearman") is None:
            continue
        overlap = len(words & card_words)
        if best is None or overlap > best[0]:
            best = (overlap, card)
    if best is None:
        # Named but unquantified is still better than a bare number: say the pipeline produced
        # it and that no held-out figure could be attached.
        name = source.get("model_id") or source.get("model_name")
        if name:
            attribution["model_name"] = str(name)
        attribution["held_out_rank_correlation"] = None
        return attribution
    return {**attribution, **_attribution_from_card(best[1])}


def external_program_facts(card: dict[str, Any]) -> dict[str, Any]:
    """The program name, citation and licence for a card that runs another group's program.

    Two cards describe the same thing two ways: HemoPI2's nests them under an
    `external_program` object, Macrel's carries `citation` and `license` at the top level with
    `external_program` as a bare name. Reading only one shape silently dropped the other's
    citation, and a missing citation made a published model look unpublished -- which is how
    Macrel's AMP probability ended up attributed to HemoPI2. One accessor reads both, and
    `test_every_external_card_states_its_citation_and_licence` holds every card to it.

    Returns `{}` for a card that declares no external program, which is how a local model is
    distinguished from a published one.
    """
    program = card.get("external_program")
    if not program:
        return {}
    nested = program if isinstance(program, dict) else {}
    citation = str(nested.get("citation") or card.get("citation") or "")
    if not citation:
        return {}
    return {
        "program": str(nested.get("name") or (program if isinstance(program, str) else "")),
        "citation": citation,
        "license": str(nested.get("license") or card.get("license") or ""),
    }


def _attribution_from_card(card: dict[str, Any]) -> dict[str, Any]:
    """The model's name, its citation if it has one, and the one statistic that says if it ranks.

    A card with no held-out figure of ours reports that as absence. It does not disqualify the
    card from being named -- which is what the task-overlap search used to do, and why a
    published model with an honestly empty `metrics` had its number attributed to a different
    model that did have one.
    """
    metrics = card.get("metrics") or {}
    attribution: dict[str, Any] = {"model_name": str(card.get("model_name") or "")}
    # Published means another group published the method and we run their program. The citation
    # travels with the number, because "which model and which paper" is the question a reader
    # of a predicted value actually has.
    facts = external_program_facts(card)
    if facts.get("citation"):
        attribution["published_method"] = True
        attribution["citation"] = facts["citation"]
        attribution["program_license"] = facts.get("license", "")
    else:
        attribution["published_method"] = False
    spearman = metrics.get("spearman")
    attribution["held_out_rank_correlation"] = spearman
    if metrics.get("r2") is not None:
        attribution["held_out_r2"] = metrics["r2"]
    if spearman is None:
        # Why there is no figure, rather than a blank. A program we did not train has no
        # held-out split of ours, and inventing one from its publication would be quoting
        # someone else's split as if it were ours.
        attribution["held_out_note"] = str(
            card.get("split_strategy")
            or "No held-out evaluation was run in this deployment for this model.")
    else:
        attribution["ranks_candidates"] = bool(float(spearman) >= 0.25)
    return attribution


def _summary_label(value: Any, kind: str, source: dict[str, Any] | None = None) -> dict[str, Any]:
    """A banded 0-1 score for the summary, carrying which model produced it and how well it ranks.

    It used to carry the number, the band and `evidence_type: PREDICTED` and nothing else. The
    interface showed "general toxicity 0.91 -- Higher concern", and 0.91 reads like a
    probability: a reader had no way to tell whether it rested on HemoPI2, which is published,
    or on this repository's 273-row cytotoxicity regressor, whose held-out R-squared is -0.14 --
    worse than answering with the training mean for every peptide. Both reach this function and
    came out looking identical.

    So the model that produced the number travels with it, together with the one statistic that
    says whether it can order peptides at all. `measures` is separate from the summary key for
    the same reason: the key is general_toxicity_review and the quantity underneath it is a
    mammalian cytotoxicity IC50 squeezed into a bounded risk, which is not the same thing as
    general toxicity and must not be read as it.
    """
    if value is None or value == "":
        return {"label": "Not computed", "status": "not_computed", "evidence_type": "UNKNOWN"}
    attribution = _attribution_for(source)
    if kind == "risk":
        return {"label": _band(value, 0.35, 0.7, invert=True), "status": "review",
                "evidence_type": "PREDICTED", "display_value": _round(value, 3), **attribution}
    if kind == "positive":
        return {"label": _band(value, 0.35, 0.7), "status": "review",
                "evidence_type": "PREDICTED", "display_value": _round(value, 3), **attribution}
    return {"label": str(value), "status": "review", "evidence_type": "HEURISTIC"}


def _prediction_record(prediction_records: list[dict[str, Any]], *needles: str) -> dict[str, Any] | None:
    """The record `_prediction_record_value` took its number from, so the label can name it."""
    lowered = [needle.lower() for needle in needles if needle]
    for row in prediction_records:
        if not isinstance(row, dict) or row.get("status") != "computed":
            continue
        haystack = " ".join(str(row.get(key) or "") for key in
                            ("task", "display_label", "model_id", "model_family")).lower()
        if not lowered or any(needle in haystack for needle in lowered):
            return row
    return None


def _prediction_record_value(prediction_records: list[dict[str, Any]], *needles: str) -> Any:
    lowered_needles = [needle.lower() for needle in needles if needle]
    for row in prediction_records:
        if not isinstance(row, dict) or row.get("status") != "computed":
            continue
        haystack = " ".join(
            str(row.get(key) or "")
            for key in ("task", "display_label", "model_id", "model_family")
        ).lower()
        if lowered_needles and not any(needle in haystack for needle in lowered_needles):
            continue
        value = row.get("output_value")
        if isinstance(value, dict):
            matched_structured_task = any(
                token in needle
                for needle in lowered_needles
                for token in ("tox", "hemolysis", "hemo", "risk", "amp", "activity")
            )
            if any("tox" in needle for needle in lowered_needles):
                bounded = _bounded_probability(value.get("toxicity_probability"))
                if bounded is not None:
                    return bounded
                bounded = _bounded_probability(value.get("toxicity_score"))
                if bounded is not None:
                    return bounded
            if any("hemolysis" in needle or "hemo" in needle for needle in lowered_needles):
                bounded = _bounded_probability(value.get("hemolysis_probability"))
                if bounded is not None:
                    return bounded
            bounded = _bounded_probability(value.get("risk"))
            if bounded is not None:
                return bounded
            if any("amp" in needle or "activity" in needle for needle in lowered_needles) and "amp_probability" in value:
                bounded = _bounded_probability(value.get("amp_probability"))
                if bounded is not None:
                    return bounded
            if matched_structured_task:
                continue
        return value
    return None


def build_evaluation_summary(
    metrics: dict[str, Any],
    database_neighborhood: dict[str, Any],
    prediction_records: list[dict[str, Any]],
    evidence_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    activity = metrics.get("activity", {}) or {}
    safety = metrics.get("safety", {}) or {}
    solagg = metrics.get("solubility_aggregation", {}) or {}
    stability = metrics.get("stability", {}) or {}
    production = metrics.get("production", {}) or {}
    model_count = len([row for row in prediction_records if row.get("status") == "computed"])
    evidence_count = len(evidence_rows)
    coverage_label = "Good context" if evidence_count >= 5 else "Partial context" if evidence_count >= 2 else "Sparse context"
    ood_flag = any(row.get("ood_status") not in {"", None, "not_flagged"} for row in prediction_records)
    amp_value = (
        activity.get("activity_score")
        if activity.get("activity_score") is not None
        else activity.get("amp_probability")
    )
    if amp_value is None:
        amp_value = _prediction_record_value(prediction_records, "amp probability", "amp classification")
    # Named with its source, the same way the hemolysis and cytotoxicity labels are. This
    # label read "Not computed" for every candidate until Macrel was wired in, and when a
    # value finally arrived it would have arrived anonymous: `_summary_label` was the only
    # one of the four called without the record the number came from.
    amp_signal = _summary_label(amp_value, "positive",
                                _prediction_record(prediction_records, "amp probability",
                                                   "amp classification"))
    gram_negative = (
        _summary_label(activity.get("target_specific_score"), "positive")
        if activity.get("target_specific_score") is not None
        else {"label": "Brief target, not measured", "status": "needs_evidence", "evidence_type": "UNKNOWN"}
    )
    hemolysis_value = safety.get("hemolysis_risk")
    if hemolysis_value is None:
        hemolysis_value = _prediction_record_value(prediction_records, "hemolysis")
    hemolysis = _summary_label(hemolysis_value, "risk",
                               _prediction_record(prediction_records, "hemolysis", "hemo"))
    toxicity_value = _prediction_record_value(prediction_records, "toxicity")
    toxicity = _summary_label(toxicity_value, "risk",
                              _prediction_record(prediction_records, "toxicity"))
    salt = {"label": "Needs salt-context evidence", "status": "needs_evidence", "evidence_type": "UNKNOWN"}
    solubility = _summary_label(solagg.get("solubility_proxy"), "positive")
    stability_value = stability.get("stability_score") if stability.get("stability_score") is not None else stability.get("protease_vulnerability")
    if stability_value is None:
        stability_value = _prediction_record_value(prediction_records, "stability score", "stability")
    # "Not computed" reads like a transient failure, and for stability it is a standing one:
    # `collect_labelled_rows("half_life_regressor")` returns 0 rows, so the model named in
    # TRAINED_MODEL_NAMES never trained and has no card. It is a declared evidence gap, the
    # same as salt context above, and it says so rather than looking like something that
    # might fill in on the next run. See docs/measurement_provenance.md section 22 for the
    # published methods checked for this endpoint and why none was adoptable.
    stability_review = (_summary_label(stability_value, "positive") if stability_value is not None
                        else {"label": "No stability model in this deployment",
                              "status": "needs_evidence", "evidence_type": "UNKNOWN",
                              "reason": ("This corpus carries no measured peptide half-life, so the "
                                         "half-life regressor has never trained; and no published "
                                         "half-life method was adoptable offline. Protease-site "
                                         "counts under heuristic_risk_signals are a liability scan, "
                                         "not a half-life.")})
    novelty_review = {
        "label": database_neighborhood.get("novelty_statement", "Not checked"),
        "status": database_neighborhood.get("status", "unknown"),
        "evidence_type": database_neighborhood.get("evidence_type", "UNKNOWN"),
    }
    manufacturability = {
        "label": production.get("synthesis_difficulty") or "Needs review",
        "status": "review",
        "evidence_type": "HEURISTIC",
    }
    return {
        "amp_model_signal": amp_signal,
        "amp_probability_label": amp_signal,
        "gram_negative_activity": gram_negative,
        "hemolysis_review": hemolysis,
        "hemolysis_risk": hemolysis,
        "general_toxicity_review": toxicity,
        "salt_context": salt,
        "salt_robustness": salt,
        "solubility_review": solubility,
        "solubility": solubility,
        "stability_review": stability_review,
        "stability": stability_review,
        "novelty": {
            "label": database_neighborhood.get("novelty_statement", "Not checked"),
            "status": database_neighborhood.get("status", "unknown"),
            "evidence_type": database_neighborhood.get("evidence_type", "UNKNOWN"),
        },
        "novelty_review": novelty_review,
        "manufacturability": manufacturability,
        "manufacturing_review": manufacturability,
        "evidence_coverage": {
            "label": coverage_label,
            "status": "review",
            "count": evidence_count,
            "evidence_type": "DATABASE_REPORTED" if evidence_count else "UNKNOWN",
        },
        "model_agreement": {
            "label": "No model output" if model_count == 0 else "Single model output" if model_count == 1 else f"{model_count} model outputs",
            "status": "not_computed" if model_count == 0 else "limited" if model_count == 1 else "review",
            "evidence_type": "PREDICTED" if model_count else "UNKNOWN",
        },
        "ood_status": {
            "label": "Review chemistry projection" if ood_flag else "No OOD flag recorded",
            "status": "review" if ood_flag else "not_flagged",
            "evidence_type": "PREDICTED" if model_count else "UNKNOWN",
        },
    }


def build_adapter_manifest(state: dict[str, Any] | None = None) -> dict[str, Any]:
    state = state or {}
    pipeline = state.get("ampselect_pipeline_result", {}) if isinstance(state.get("ampselect_pipeline_result"), dict) else {}
    external_manifest = state.get("external_model_manifest", {}) if isinstance(state.get("external_model_manifest"), dict) else {}
    external_adapters = external_manifest.get("adapters", []) if isinstance(external_manifest.get("adapters"), list) else []
    if not external_adapters:
        external_adapters = discover_external_model_adapters().get("adapters", [])
    return {
        "schema": "model_run_manifest_v1",
        "adapters": [
            {
                "model_id": "amp_select_pipeline",
                "status": pipeline.get("status", "not_configured"),
                "role": "local candidate review proxy",
                "input_projection": "canonical_sequence_only",
                "files": pipeline.get("files", {}),
                "limitations": ["Review proxy; does not validate candidate behavior."],
            },
            *external_adapters,
        ],
        "external_model_summary": external_manifest.get("summary", {}),
        "online_model_calls_enabled": bool(external_manifest.get("online_model_calls_enabled", False)),
        "policy": "Unavailable models keep status details such as not_configured or adapter_not_configured and use evidence_type UNKNOWN, never simulated predictions.",
    }


def build_candidate_evidence_dossier(
    *,
    candidate: dict[str, Any],
    metrics: dict[str, Any],
    novelty: dict[str, Any],
    evidence_rows: list[dict[str, Any]],
    predictor: dict[str, Any],
    deterministic_profile: dict[str, Any],
    rule_computed_profile: dict[str, Any],
    risk_flags: list[str],
    hard_block_flags: list[str],
    state: dict[str, Any] | None = None,
) -> dict[str, Any]:
    cid = _clean_text(candidate.get("candidate_id") or metrics.get("candidate_id"), "candidate")
    seq = normalize_sequence(candidate.get("sequence") or candidate.get("sequence_canonical") or "")
    chemistry = build_candidate_chemistry(candidate, seq)
    exact_metrics = build_exact_metrics(seq)
    method_metrics = build_method_dependent_metrics(seq, chemistry)
    chemistry_metrics = build_chemistry_dependent_metrics(chemistry, seq)
    heuristic_risks = build_heuristic_risks(seq, {"risk_flags": risk_flags})
    cleavage_map = build_rule_based_cleavage_map(seq)
    structure_propensity = build_structure_propensity(seq)
    database_neighborhood = build_database_neighborhood(seq, novelty, evidence_rows)

    def method_value(key: str) -> Any:
        item = method_metrics.get(key, {})
        if isinstance(item, dict) and "value" in item:
            return item.get("value")
        return None

    summary_metrics = dict(metrics or {})
    solagg = dict(summary_metrics.get("solubility_aggregation") or {})
    if solagg.get("solubility_proxy") is None:
        solagg["solubility_proxy"] = method_value("solubility_descriptor")
    if solagg.get("aggregation_proxy") is None:
        solagg["aggregation_proxy"] = method_value("aggregation_descriptor")
    summary_metrics["solubility_aggregation"] = solagg

    prediction_records = build_prediction_records(cid, chemistry, summary_metrics, predictor)
    model_applicability = build_model_applicability(chemistry, prediction_records, state)
    model_disagreement = build_model_disagreement(prediction_records)
    evaluation_summary = build_evaluation_summary(summary_metrics, database_neighborhood, prediction_records, evidence_rows)
    evaluation_summary["model_disagreement"] = model_disagreement
    evidence_design_context = (
        (state or {}).get("evidence_design_context")
        if isinstance((state or {}).get("evidence_design_context"), dict)
        else {}
    )
    warnings = []
    if chemistry.get("incomplete_reasons"):
        warnings.append("Chemistry definition incomplete; chemistry-dependent metrics stay UNKNOWN with not-computed status.")
    if hard_block_flags:
        warnings.append("Hard-block review flags are present.")
    if risk_flags:
        warnings.append("Rule/model review flags are present.")
    if evaluation_summary["salt_robustness"]["status"] == "needs_evidence":
        warnings.append("Salt robustness remains an evidence gap.")
    if model_disagreement.get("status") == "MODEL_DISAGREEMENT":
        warnings.append("Model disagreement is high for at least one safety-related task.")
    gaps = [
        "Specific gram-negative organism and assay context are not locked." if not (state or {}).get("target_organisms") else "",
        "Measured hemolysis or cytotoxicity evidence is not attached to this candidate.",
        "Salt-condition activity is not validated by this evaluation.",
        "Formulation compatibility remains a context review, not performance evidence.",
    ]
    if model_disagreement.get("status") == "MODEL_DISAGREEMENT":
        gaps.append("Resolve model disagreement with measured safety evidence before shortlist confidence is raised.")
    gaps = [gap for gap in gaps if gap]
    dossier = {
        "schema": "candidate_evidence_dossier_v1",
        "candidate_id": cid,
        "status": "computational_candidate_not_validated",
        "candidate_chemistry": chemistry,
        "evidence_type_legend": EVIDENCE_TYPE_LEGEND,
        "metric_sections": {
            "calculated_exact": exact_metrics,
            "calculated_method_dependent": method_metrics,
            "chemistry_dependent": chemistry_metrics,
            "heuristic_risk_signals": heuristic_risks,
            "rule_based_cleavage_map": cleavage_map,
            "structure_propensity": structure_propensity,
            "database_neighborhood": database_neighborhood,
            "model_outputs": prediction_records,
        },
        "evaluation_summary": evaluation_summary,
        "model_applicability": model_applicability,
        "model_disagreement": model_disagreement,
        "model_run_manifest": build_adapter_manifest(state),
        "metric_registry": profile_registry_summary(),
        "uncertainty": {
            "chemistry_incomplete": bool(chemistry.get("incomplete_reasons")),
            "model_agreement": evaluation_summary["model_agreement"],
            "model_disagreement": model_disagreement,
            "ood_status": evaluation_summary["ood_status"],
            "deterministic_profile_available": bool(deterministic_profile),
            "rule_computed_profile_available": bool(rule_computed_profile),
        },
        "critical_warnings": warnings,
        "wetlab_evidence_gaps": gaps,
        "design_context_constraints": {
            "summary": evidence_design_context.get("summary", ""),
            "flags": evidence_design_context.get("flags", {}),
            "review_requirements": evidence_design_context.get("review_requirements", []),
            "generation_directives": evidence_design_context.get("generation_directives", {}),
        },
        "exclusion_review": {
            "hard_block_flags": hard_block_flags,
            "risk_flags": risk_flags,
            "excluded_by_ampilot": False,
            "note": "AMPilot does not select a final sequence; human review controls shortlist decisions.",
        },
    }
    payload = {
        "candidate_chemistry": chemistry,
        "candidate_dossier": dossier,
        "evaluation_summary": evaluation_summary,
        "evidence_type_legend": EVIDENCE_TYPE_LEGEND,
        "database_neighborhood": database_neighborhood,
        "prediction_records": prediction_records,
        "model_applicability": model_applicability,
        "model_disagreement": model_disagreement,
        "model_agreement": evaluation_summary["model_agreement"],
        "ood_status": evaluation_summary["ood_status"],
        "critical_warnings": warnings,
        "wetlab_evidence_gaps": gaps,
        "evidence_coverage": evaluation_summary["evidence_coverage"],
    }
    return normalize_evidence_payload(payload)


def build_evaluation_bundle(board_candidates: list[dict[str, Any]], state: dict[str, Any] | None = None) -> dict[str, Any]:
    state = state or {}
    candidate_ids = [str(row.get("candidate_id")) for row in board_candidates if row.get("candidate_id")]
    gaps: dict[str, list[str]] = {}
    exclusions = []
    uncertainty_rows = []
    for row in board_candidates:
        cid = str(row.get("candidate_id") or "")
        gaps[cid] = list(row.get("wetlab_evidence_gaps", []) or [])
        if row.get("hard_block_flags") or row.get("recommended_next_action") == "deprioritize":
            exclusions.append(
                {
                    "candidate_id": cid,
                    "reason": row.get("hard_block_flags") or row.get("risk_flags") or ["deprioritized_for_review"],
                    "evidence_type": "HEURISTIC",
                }
            )
        uncertainty_rows.append(
            {
                "candidate_id": cid,
                "model_agreement": row.get("model_agreement", {}),
                "model_disagreement": row.get("model_disagreement", {}),
                "ood_status": row.get("ood_status", {}),
                "critical_warnings": row.get("critical_warnings", []),
            }
        )
    return normalize_evidence_payload({
        "schema": "evaluation_bundle_v1",
        "candidate_ids": candidate_ids,
        "board_columns": [
            "Candidate",
            "AMP model signal",
            "Gram-negative activity",
            "Hemolysis risk",
            "Salt robustness",
            "Solubility",
            "Stability",
            "Novelty",
            "Manufacturability",
            "Evidence coverage",
            "Model agreement",
            "OOD status",
            "Critical warnings",
        ],
        "candidate_dossier_ids": candidate_ids,
        "metric_registry": profile_registry_summary(),
        "model_run_manifest": build_adapter_manifest(state),
        "uncertainty_report": {
            "schema": "uncertainty_report_v1",
            "rows": uncertainty_rows,
        },
        "exclusion_report": {
            "schema": "exclusion_report_v1",
            "rows": exclusions,
            "note": "Exclusions are review flags unless a human records the decision.",
        },
        "wetlab_evidence_gap_report": {
            "schema": "wetlab_evidence_gap_report_v1",
            "gaps_by_candidate": gaps,
        },
        "sorting_policy": "Default order is not a composite score ranking. Use filters, Pareto views, and human notes for selection.",
    })
