from __future__ import annotations

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import yaml

from .eval.portfolio_metrics import compute_portfolio_metrics
from .eval.rag_eval import evaluate_evidence_bundle
from .evidence import build_pipeline_evidence_bundle
from .formulation_features import formulation_red_flags, sequence_proxy_features
from .provenance import build_run_manifest, write_run_manifest
from .reporting import write_human_review_packet
from .schema import SchemaValidationError, validate_config_schema, validate_input_table, validate_reference_table

AMINO_ACIDS = set("ACDEFGHIKLMNPQRSTVWY")
HYDROPHOBIC_RESIDUES = set("AVILMFWYC")
AROMATIC_RESIDUES = set("FWY")

KYTE_DOOLITTLE = {
    "A": 1.8,
    "C": 2.5,
    "D": -3.5,
    "E": -3.5,
    "F": 2.8,
    "G": -0.4,
    "H": -3.2,
    "I": 4.5,
    "K": -3.9,
    "L": 3.8,
    "M": 1.9,
    "N": -3.5,
    "P": -1.6,
    "Q": -3.5,
    "R": -4.5,
    "S": -0.8,
    "T": -0.7,
    "V": 4.2,
    "W": -0.9,
    "Y": -1.3,
}

EISENBERG = {
    "A": 0.25,
    "C": 0.04,
    "D": -0.72,
    "E": -0.62,
    "F": 1.19,
    "G": 0.16,
    "H": -0.40,
    "I": 0.73,
    "K": -1.10,
    "L": 0.53,
    "M": 0.26,
    "N": -0.64,
    "P": -0.07,
    "Q": -0.69,
    "R": -1.80,
    "S": -0.26,
    "T": -0.18,
    "V": 0.54,
    "W": 0.37,
    "Y": 0.02,
}

PKA = {
    "Cterm": 2.34,
    "Nterm": 9.69,
    "C": 8.33,
    "D": 3.86,
    "E": 4.25,
    "H": 6.00,
    "K": 10.50,
    "R": 12.40,
    "Y": 10.07,
}

REASON_CODE_MAP = {
    "empty_sequence": "FAIL_EMPTY_SEQUENCE",
    "invalid_residues": "FAIL_INVALID_RESIDUES",
    "length_out_of_range": "FAIL_LENGTH",
    "charge_out_of_range": "FAIL_CHARGE_RANGE",
    "long_identical_run": "FAIL_REPEAT_RUN",
    "extreme_gravy": "FAIL_EXTREME_GRAVY",
    "extreme_hydrophobicity": "FAIL_EXTREME_HYDROPHOBICITY",
    "high_aggregation_proxy": "FAIL_AGGREGATION_PROXY",
    "low_complexity": "FAIL_LOW_COMPLEXITY",
    "duplicate_input_sequence": "FAIL_DUPLICATE_SEQUENCE",
    "exact_reference_match": "FAIL_EXACT_REFERENCE_MATCH",
    "high_hemolysis_risk": "RISK_HEMOLYSIS",
    "high_toxicity_risk": "RISK_TOXICITY",
    "high_aggregation_risk": "RISK_AGGREGATION",
    "protease_fragile": "RISK_PROTEASE_FRAGILE",
    "known_sequence_near_duplicate": "RISK_KNOWN_NEAR_DUPLICATE",
}

BUCKET_LABELS = {
    "balanced": "Balanced",
    "safety_first": "Safety-First",
    "novelty_first": "Novelty-First",
    "diversity_representative": "Diversity-Representative",
}

STRATEGY_ALIASES = {
    "strict": "conservative",
    "conservative": "conservative",
    "balanced": "balanced",
    "explore": "exploratory",
    "exploratory": "exploratory",
}


def clamp01(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def split_semicolon_codes(raw_value: Any) -> list[str]:
    if raw_value is None or (isinstance(raw_value, float) and math.isnan(raw_value)):
        return []
    text = str(raw_value).strip()
    if not text:
        return []
    return [item.strip() for item in text.split(";") if item.strip()]


def normalize_reason_token(token: str) -> str:
    token = token.strip()
    if token.startswith("invalid_residues"):
        return REASON_CODE_MAP["invalid_residues"]
    return REASON_CODE_MAP.get(token, token.upper())


def serialize_codes(codes: list[str]) -> str:
    unique_codes: list[str] = []
    seen: set[str] = set()
    for code in codes:
        if code and code not in seen:
            seen.add(code)
            unique_codes.append(code)
    return ";".join(unique_codes)


def sigmoid(value: float, midpoint: float = 0.0, slope: float = 1.0) -> float:
    return 1.0 / (1.0 + math.exp(-(value - midpoint) * slope))


def triangular_score(value: float, lower: float, peak_low: float, peak_high: float, upper: float) -> float:
    if value <= lower or value >= upper:
        return 0.0
    if peak_low <= value <= peak_high:
        return 1.0
    if value < peak_low:
        return (value - lower) / max(peak_low - lower, 1e-6)
    return (upper - value) / max(upper - peak_high, 1e-6)


def load_config(config_path: str | Path | None = None) -> dict[str, Any]:
    if config_path is None:
        config_path = Path(__file__).resolve().parent.parent / "configs" / "default_scoring.yaml"
    path = Path(config_path)
    if not path.exists():
        raise SchemaValidationError(f"Config file does not exist: {path}.")
    with path.open("r", encoding="utf-8") as handle:
        config = yaml.safe_load(handle)
    return validate_config_schema(config)


def normalize_sequence(sequence: Any) -> str:
    if pd.isna(sequence):
        return ""
    return "".join(str(sequence).upper().split())


def validate_sequence(sequence: str) -> list[str]:
    issues: list[str] = []
    if not sequence:
        issues.append("empty_sequence")
        return issues
    invalid = sorted(set(sequence) - AMINO_ACIDS)
    if invalid:
        issues.append(f"invalid_residues:{''.join(invalid)}")
    return issues


def acid_charge(count: int, pka: float, ph: float) -> float:
    return count / (1.0 + (10 ** (pka - ph)))


def basic_charge(count: int, pka: float, ph: float) -> float:
    return count / (1.0 + (10 ** (ph - pka)))


def net_charge_at_ph(sequence: str, ph: float = 7.4) -> float:
    counts = Counter(sequence)
    positive = basic_charge(1, PKA["Nterm"], ph)
    positive += basic_charge(counts["K"], PKA["K"], ph)
    positive += basic_charge(counts["R"], PKA["R"], ph)
    positive += basic_charge(counts["H"], PKA["H"], ph)

    negative = acid_charge(1, PKA["Cterm"], ph)
    negative += acid_charge(counts["D"], PKA["D"], ph)
    negative += acid_charge(counts["E"], PKA["E"], ph)
    negative += acid_charge(counts["C"], PKA["C"], ph)
    negative += acid_charge(counts["Y"], PKA["Y"], ph)
    return positive - negative


def estimate_pi(sequence: str) -> float:
    low = 0.0
    high = 14.0
    for _ in range(60):
        mid = (low + high) / 2
        charge = net_charge_at_ph(sequence, mid)
        if charge > 0:
            low = mid
        else:
            high = mid
    return round((low + high) / 2, 2)


def hydrophobic_moment(sequence: str, angle_degrees: float = 100.0) -> float:
    if not sequence:
        return 0.0
    angle = math.radians(angle_degrees)
    x = 0.0
    y = 0.0
    for idx, residue in enumerate(sequence):
        hydropathy = EISENBERG.get(residue, 0.0)
        theta = idx * angle
        x += hydropathy * math.cos(theta)
        y += hydropathy * math.sin(theta)
    magnitude = math.sqrt(x * x + y * y) / len(sequence)
    return round(max(0.0, magnitude), 4)


def low_complexity_score(sequence: str) -> float:
    if not sequence:
        return 1.0
    counts = Counter(sequence)
    probabilities = [count / len(sequence) for count in counts.values()]
    entropy = -sum(p * math.log2(p) for p in probabilities)
    max_entropy = math.log2(min(len(sequence), len(AMINO_ACIDS)))
    if max_entropy == 0:
        return 1.0
    normalized_entropy = entropy / max_entropy
    return round(1.0 - normalized_entropy, 4)


def longest_identical_run(sequence: str) -> int:
    if not sequence:
        return 0
    best = 1
    current = 1
    for prev, curr in zip(sequence, sequence[1:]):
        if prev == curr:
            current += 1
            best = max(best, current)
        else:
            current = 1
    return best


def feature_vector(sequence: str) -> dict[str, Any]:
    counts = Counter(sequence)
    length = len(sequence)
    charge = round(net_charge_at_ph(sequence, 7.4), 2)
    hydrophobic_count = sum(counts[r] for r in HYDROPHOBIC_RESIDUES)
    aromatic_count = sum(counts[r] for r in AROMATIC_RESIDUES)
    hydrophobic_ratio = hydrophobic_count / length if length else 0.0
    aromatic_ratio = aromatic_count / length if length else 0.0
    gravy = sum(KYTE_DOOLITTLE[r] for r in sequence) / length if length else 0.0
    lys_arg_total = counts["K"] + counts["R"]
    lys_arg_ratio = counts["K"] / lys_arg_total if lys_arg_total else 0.5
    max_run = longest_identical_run(sequence)
    repeat_score = max_run / length if length else 0.0
    low_complexity = low_complexity_score(sequence)
    hydro_moment = hydrophobic_moment(sequence)
    solubility = clamp01(
        0.60
        + 0.18 * sigmoid(charge, midpoint=3.0, slope=0.7)
        - 0.28 * sigmoid(gravy, midpoint=0.4, slope=2.0)
        - 0.20 * aromatic_ratio
        - 0.22 * repeat_score
    )
    aggregation = clamp01(
        0.18
        + 0.40 * sigmoid(hydrophobic_ratio, midpoint=0.55, slope=10.0)
        + 0.20 * sigmoid(gravy, midpoint=0.45, slope=3.0)
        + 0.20 * aromatic_ratio
        + 0.15 * repeat_score
        + 0.10 * low_complexity
    )
    return {
        "length": length,
        "net_charge": charge,
        "pI": estimate_pi(sequence) if sequence else np.nan,
        "gravy": round(gravy, 4),
        "hydrophobic_ratio": round(hydrophobic_ratio, 4),
        "aromatic_ratio": round(aromatic_ratio, 4),
        "lys_arg_ratio": round(lys_arg_ratio, 4),
        "hydrophobic_moment": hydro_moment,
        "repeat_score": round(repeat_score, 4),
        "low_complexity_score": round(low_complexity, 4),
        "solubility_proxy": round(solubility, 4),
        "aggregation_proxy": round(aggregation, 4),
        "max_identical_run": max_run,
        "basic_physchem_profile": (
            f"L={length};Q={charge:.1f};GRAVY={gravy:.2f};"
            f"Hydro={hydrophobic_ratio:.2f};uH={hydro_moment:.2f}"
        ),
    }


def parse_reference_library(reference_path: str | Path | None) -> pd.DataFrame:
    if not reference_path:
        return pd.DataFrame(columns=["label", "sequence", "source"])
    ref_df = pd.read_csv(reference_path)
    ref_df = validate_reference_table(ref_df, reference_path)
    if "sequence" not in ref_df.columns:
        raise ValueError("Reference CSV must contain a 'sequence' column.")
    if "label" not in ref_df.columns:
        if "seq_id" in ref_df.columns:
            ref_df["label"] = ref_df["seq_id"]
        else:
            ref_df["label"] = [f"ref_{i+1}" for i in range(len(ref_df))]
    if "source" not in ref_df.columns:
        ref_df["source"] = "generic"
    ref_df["sequence"] = ref_df["sequence"].map(normalize_sequence)
    ref_df["source"] = ref_df["source"].fillna("generic").astype(str)
    return ref_df[["label", "sequence", "source"]].copy()


def levenshtein_distance(seq_a: str, seq_b: str) -> int:
    if seq_a == seq_b:
        return 0
    if not seq_a:
        return len(seq_b)
    if not seq_b:
        return len(seq_a)
    prev = list(range(len(seq_b) + 1))
    for i, char_a in enumerate(seq_a, start=1):
        curr = [i]
        for j, char_b in enumerate(seq_b, start=1):
            insert = curr[j - 1] + 1
            delete = prev[j] + 1
            substitute = prev[j - 1] + (0 if char_a == char_b else 1)
            curr.append(min(insert, delete, substitute))
        prev = curr
    return prev[-1]


def normalized_identity(seq_a: str, seq_b: str) -> float:
    if not seq_a and not seq_b:
        return 1.0
    distance = levenshtein_distance(seq_a, seq_b)
    return max(0.0, 1.0 - distance / max(len(seq_a), len(seq_b)))


def exact_reference_matches(reference_df: pd.DataFrame) -> set[str]:
    return set(reference_df["sequence"]) if not reference_df.empty else set()


def reference_match_detected(sequence: str, reference_df: pd.DataFrame, config: dict[str, Any], reference_sequences: set[str]) -> bool:
    handling = config.get("reference_handling", {})
    if not handling.get("drop_exact_reference_match", True):
        return False
    threshold = float(handling.get("exact_match_identity", 1.0))
    if threshold >= 1.0:
        return sequence in reference_sequences
    if reference_df.empty:
        return False
    best_identity = 0.0
    for _, ref in reference_df.iterrows():
        best_identity = max(best_identity, normalized_identity(sequence, ref["sequence"]))
        if best_identity >= threshold:
            return True
    return False


def activity_components(row: pd.Series) -> dict[str, Any]:
    length_score = triangular_score(row["length"], 6, 10, 30, 40)
    charge_score = triangular_score(row["net_charge"], -1, 2, 7, 11)
    hydrophobic_score = triangular_score(row["hydrophobic_ratio"], 0.15, 0.30, 0.60, 0.82)
    moment_score = triangular_score(row["hydrophobic_moment"], 0.02, 0.15, 0.75, 1.10)
    amp_like = clamp01(
        0.28 * length_score
        + 0.30 * charge_score
        + 0.24 * hydrophobic_score
        + 0.18 * moment_score
    )

    target_task = str(row.get("target_task", "") or "").strip().lower()
    target_specific = amp_like
    subtype = target_task or "broad-spectrum-like"
    if "gram-" in target_task or "broad" in target_task:
        target_specific = clamp01(
            0.45 * amp_like
            + 0.30 * triangular_score(row["net_charge"], 1, 4, 8, 11)
            + 0.25 * triangular_score(row["hydrophobic_ratio"], 0.20, 0.30, 0.55, 0.75)
        )
    elif "gram+" in target_task or "mrsa" in target_task:
        target_specific = clamp01(
            0.45 * amp_like
            + 0.30 * triangular_score(row["hydrophobic_ratio"], 0.20, 0.35, 0.65, 0.80)
            + 0.25 * triangular_score(row["aromatic_ratio"], 0.00, 0.05, 0.18, 0.32)
        )
    elif "biofilm" in target_task:
        target_specific = clamp01(
            0.50 * amp_like
            + 0.35 * triangular_score(row["net_charge"], 0, 4, 9, 12)
            + 0.15 * triangular_score(row["hydrophobic_moment"], 0.03, 0.18, 0.85, 1.20)
        )

    mic_proxy = clamp01(
        0.35 * length_score
        + 0.35 * triangular_score(row["net_charge"], 0, 2, 6, 10)
        + 0.30 * triangular_score(row["gravy"], -2.0, -0.8, 0.4, 1.2)
    )
    config = row.get("_config", {})
    blend_cfg = config.get("activity_model", {}).get("blend", {}) if isinstance(config, dict) else {}
    amp_weight = float(blend_cfg.get("amp_likeness", 0.55))
    target_weight = float(blend_cfg.get("target_specific", 0.30))
    mic_weight = float(blend_cfg.get("mic_proxy", 0.15))
    weight_sum = max(amp_weight + target_weight + mic_weight, 1e-6)
    final_activity = clamp01(
        (amp_weight / weight_sum) * amp_like
        + (target_weight / weight_sum) * target_specific
        + (mic_weight / weight_sum) * mic_proxy
    )
    return {
        "amp_likeness_score": round(amp_like, 4),
        "target_specific_score": round(target_specific, 4),
        "mic_proxy": round(mic_proxy, 4),
        "activity_subtype": subtype,
        "activity_score": round(final_activity, 4),
    }


def safety_components(row: pd.Series) -> dict[str, float]:
    hemolysis = clamp01(
        0.15
        + 0.38 * sigmoid(row["hydrophobic_ratio"], midpoint=0.55, slope=11.0)
        + 0.20 * sigmoid(row["gravy"], midpoint=0.45, slope=3.2)
        + 0.17 * row["aromatic_ratio"]
        + 0.14 * sigmoid(row["length"], midpoint=24.0, slope=0.25)
    )
    toxicity = clamp01(
        0.12
        + 0.24 * sigmoid(row["net_charge"], midpoint=7.0, slope=0.9)
        + 0.24 * sigmoid(row["hydrophobic_ratio"], midpoint=0.60, slope=10.0)
        + 0.18 * row["aggregation_proxy"]
        + 0.12 * row["repeat_score"]
    )
    safety = clamp01(1.0 - (0.6 * hemolysis + 0.4 * toxicity))
    return {
        "hemolysis_risk": round(hemolysis, 4),
        "toxicity_risk": round(toxicity, 4),
        "safety_score": round(safety, 4),
    }


def compute_selectivity_proxy(row: pd.Series) -> float:
    pseudo_hc = 0.10 + float(row["safety_score"])
    pseudo_mic = 0.10 + (1.0 - float(row["mic_proxy"]))
    pseudo_si = pseudo_hc / max(pseudo_mic, 1e-6)
    return round(clamp01((pseudo_si - 1.0) / 9.0), 4)


def scan_protease_sites(sequence: str) -> dict[str, Any]:
    counts = defaultdict(int)
    for i, residue in enumerate(sequence[:-1]):
        nxt = sequence[i + 1]
        if residue in {"K", "R"} and nxt != "P":
            counts["trypsin_like"] += 1
        if residue in {"F", "W", "Y"} and nxt != "P":
            counts["chymotrypsin_like"] += 1
        if residue in {"D", "E"}:
            counts["acidic_labile"] += 1
    counts["n_term_basic"] = 1 if sequence[:1] in {"K", "R"} else 0
    site_summary = "|".join(f"{key}:{value}" for key, value in sorted(counts.items()))
    trypsin_density = counts["trypsin_like"] / max(len(sequence), 1)
    chymotrypsin_density = counts["chymotrypsin_like"] / max(len(sequence), 1)
    acid_density = counts["acidic_labile"] / max(len(sequence), 1)
    vulnerability = clamp01(
        0.10
        + 0.60 * trypsin_density
        + 0.22 * chymotrypsin_density
        + 0.08 * acid_density
        + 0.05 * counts["n_term_basic"]
    )
    return {
        "protease_sites": site_summary,
        "protease_vulnerability": round(vulnerability, 4),
    }


def n_end_stability_bonus(sequence: str) -> float:
    if not sequence:
        return 0.0
    residue = sequence[0]
    if residue in {"A", "G", "S", "T", "V", "M"}:
        return 0.85
    if residue in {"C", "N", "Q", "L", "I", "F", "Y", "W"}:
        return 0.55
    return 0.35


def stability_components(row: pd.Series) -> dict[str, float]:
    half_life = clamp01(
        0.45 * n_end_stability_bonus(row["sequence"])
        + 0.35 * (1.0 - row["protease_vulnerability"])
        + 0.20 * (1.0 - row["low_complexity_score"])
    )
    stability = clamp01(
        0.55 * (1.0 - row["protease_vulnerability"])
        + 0.35 * half_life
        + 0.10 * (1.0 - row["repeat_score"])
    )
    return {
        "half_life_proxy": round(half_life, 4),
        "stability_score": round(stability, 4),
    }


def developability_score(row: pd.Series) -> float:
    return round(clamp01(0.55 * row["solubility_proxy"] + 0.45 * (1.0 - row["aggregation_proxy"])), 4)


def fast_filter(
    row: pd.Series,
    config: dict[str, Any],
    seen_sequences: set[str],
    reference_df: pd.DataFrame,
    reference_sequences: set[str],
) -> tuple[int, str]:
    reasons: list[str] = []
    filters = config["filters"]
    if row["validation_issues"]:
        reasons.extend(row["validation_issues"])
    if row["length"] < filters["min_length"] or row["length"] > filters["max_length"]:
        reasons.append("length_out_of_range")
    if row["net_charge"] < filters["allow_charge_min"] or row["net_charge"] > filters["allow_charge_max"]:
        reasons.append("charge_out_of_range")
    if row["max_identical_run"] > filters["max_identical_run"]:
        reasons.append("long_identical_run")
    if row["gravy"] > filters["max_gravy"]:
        reasons.append("extreme_gravy")
    if row["hydrophobic_ratio"] > filters["max_hydrophobic_ratio"]:
        reasons.append("extreme_hydrophobicity")
    if row["aggregation_proxy"] > filters["max_aggregation_proxy"]:
        reasons.append("high_aggregation_proxy")
    if row["low_complexity_score"] > filters["max_low_complexity"]:
        reasons.append("low_complexity")
    if row["sequence"] in seen_sequences:
        reasons.append("duplicate_input_sequence")
    if reference_match_detected(row["sequence"], reference_df, config, reference_sequences):
        reasons.append("exact_reference_match")
    return (0 if reasons else 1, ";".join(reasons))


def add_novelty_annotations(df: pd.DataFrame, reference_df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
    apd_names = {name.lower() for name in config["references"].get("apd_source_names", [])}
    dbaasp_names = {name.lower() for name in config["references"].get("dbaasp_source_names", [])}

    apd_refs = reference_df[reference_df["source"].str.lower().isin(apd_names)] if not reference_df.empty else pd.DataFrame()
    dbaasp_refs = reference_df[reference_df["source"].str.lower().isin(dbaasp_names)] if not reference_df.empty else pd.DataFrame()
    generic_refs = reference_df if not reference_df.empty else pd.DataFrame()

    internal_sequences = df["sequence"].tolist()
    nearest_apd_hits = []
    nearest_dbaasp_hits = []
    nearest_identities = []
    novelty_scores = []

    for idx, sequence in enumerate(internal_sequences):
        best_identity = 0.0
        best_apd_identity = 0.0
        best_apd_label = ""
        best_dbaasp_identity = 0.0
        best_dbaasp_label = ""

        if not apd_refs.empty:
            for _, ref in apd_refs.iterrows():
                identity = normalized_identity(sequence, ref["sequence"])
                if identity > best_apd_identity:
                    best_apd_identity = identity
                    best_apd_label = str(ref["label"])

        if not dbaasp_refs.empty:
            for _, ref in dbaasp_refs.iterrows():
                identity = normalized_identity(sequence, ref["sequence"])
                if identity > best_dbaasp_identity:
                    best_dbaasp_identity = identity
                    best_dbaasp_label = str(ref["label"])

        if not generic_refs.empty:
            for _, ref in generic_refs.iterrows():
                best_identity = max(best_identity, normalized_identity(sequence, ref["sequence"]))
        else:
            best_identity = max(best_apd_identity, best_dbaasp_identity)

        if not reference_df.empty:
            novelty = clamp01(1.0 - best_identity)
        else:
            internal_best = 0.0
            for other_idx, other_sequence in enumerate(internal_sequences):
                if idx == other_idx:
                    continue
                internal_best = max(internal_best, normalized_identity(sequence, other_sequence))
            novelty = clamp01(0.50 + 0.50 * (1.0 - internal_best))

        nearest_apd_hits.append(best_apd_label)
        nearest_dbaasp_hits.append(best_dbaasp_label)
        nearest_identities.append(round(best_identity, 4))
        novelty_scores.append(round(novelty, 4))

    df["nearest_apd_hit"] = nearest_apd_hits
    df["nearest_dbaasp_hit"] = nearest_dbaasp_hits
    df["nearest_identity"] = nearest_identities
    df["novelty_score"] = novelty_scores
    return df


def apply_novelty_confidence_adjustment(df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
    settings = config.get("novelty_confidence", {})
    if not settings.get("enabled", False):
        df["novelty_confidence_factor"] = 1.0
        df["novelty_confidence_penalty"] = 0.0
        df["novelty_adjusted_score"] = df["novelty_score"]
        return df

    activation_threshold = float(settings.get("activation_threshold", 0.70))
    min_activity_score = float(settings.get("min_activity_score", 0.78))
    min_safety_score = float(settings.get("min_safety_score", 0.66))
    min_stability_score = float(settings.get("min_stability_score", 0.55))
    min_selectivity_proxy = float(settings.get("min_selectivity_proxy", 0.22))
    consistency_midpoint = float(settings.get("consistency_midpoint", 0.18))
    max_penalty = float(settings.get("max_penalty", 0.35))

    factors: list[float] = []
    penalties: list[float] = []
    adjusted_scores: list[float] = []

    for _, row in df.iterrows():
        novelty = float(row["novelty_score"])
        if novelty < activation_threshold:
            factors.append(1.0)
            penalties.append(0.0)
            adjusted_scores.append(round(novelty, 4))
            continue

        novelty_pressure = clamp01((novelty - activation_threshold) / max(1.0 - activation_threshold, 1e-6))
        inconsistency_risk = sigmoid(float(row["consistency_penalty"]), midpoint=consistency_midpoint, slope=12.0)
        activity_gap = clamp01((min_activity_score - float(row["activity_score"])) / max(min_activity_score, 1e-6))
        safety_gap = clamp01((min_safety_score - float(row["safety_score"])) / max(min_safety_score, 1e-6))
        stability_gap = clamp01((min_stability_score - float(row["stability_score"])) / max(min_stability_score, 1e-6))
        selectivity_gap = clamp01((min_selectivity_proxy - float(row["selectivity_proxy"])) / max(min_selectivity_proxy, 1e-6))
        ood_risk = clamp01(
            0.35 * inconsistency_risk
            + 0.20 * activity_gap
            + 0.20 * safety_gap
            + 0.15 * stability_gap
            + 0.10 * selectivity_gap
        )
        penalty = clamp01(max_penalty * novelty_pressure * ood_risk)
        factor = clamp01(1.0 - penalty)
        factors.append(round(factor, 4))
        penalties.append(round(penalty, 4))
        adjusted_scores.append(round(clamp01(novelty * factor), 4))

    df["novelty_confidence_factor"] = factors
    df["novelty_confidence_penalty"] = penalties
    df["novelty_adjusted_score"] = adjusted_scores
    return df


def pareto_front_mask(df: pd.DataFrame, objective_columns: list[str]) -> list[int]:
    values = df[objective_columns].to_numpy(dtype=float)
    mask = np.ones(len(values), dtype=bool)
    for i, current in enumerate(values):
        if not mask[i]:
            continue
        for j, other in enumerate(values):
            if i == j:
                continue
            if np.all(other >= current) and np.any(other > current):
                mask[i] = False
                break
    return mask.astype(int).tolist()


def compute_consistency_penalty(row: pd.Series) -> float:
    components = np.array(
        [
            row["activity_score"],
            row["safety_score"],
            row["stability_score"],
            row["developability_score"],
            row["novelty_score"],
        ],
        dtype=float,
    )
    disagreement = float(np.std(components))
    activity_safety_conflict = max(0.0, row["activity_score"] - row["safety_score"])
    activity_stability_conflict = max(0.0, row["activity_score"] - row["stability_score"])
    return round(clamp01(0.55 * disagreement + 0.25 * activity_safety_conflict + 0.20 * activity_stability_conflict), 4)


def selection_floor_details(row: pd.Series, config: dict[str, Any]) -> tuple[int, str]:
    if row["tier"] not in {"Tier 1", "Tier 2"}:
        return 1, ""
    floor_cfg = config["selection"].get("bucket_threshold_floor", {})
    if not floor_cfg.get("enabled", False):
        return 1, ""

    reasons: list[str] = []
    if float(row["total_score"]) < float(floor_cfg.get("min_total_score", 0.0)):
        reasons.append("FLOOR_TOTAL_SCORE")
    if float(row["activity_score"]) < float(floor_cfg.get("min_activity_score", 0.0)):
        reasons.append("FLOOR_ACTIVITY")
    if float(row["safety_score"]) < float(floor_cfg.get("min_safety_score", 0.0)):
        reasons.append("FLOOR_SAFETY")
    if float(row["stability_score"]) < float(floor_cfg.get("min_stability_score", 0.0)):
        reasons.append("FLOOR_STABILITY")
    if float(row["developability_score"]) < float(floor_cfg.get("min_developability_score", 0.0)):
        reasons.append("FLOOR_DEVELOPABILITY")
    if float(row.get("selectivity_proxy", 0.0)) < float(floor_cfg.get("min_selectivity_proxy", 0.0)):
        reasons.append("FLOOR_SELECTIVITY")
    return (0 if reasons else 1, serialize_codes(reasons))


def assign_red_flags(row: pd.Series, config: dict[str, Any]) -> str:
    thresholds = config["red_flags"]
    flags: list[str] = []
    if row["hemolysis_risk"] >= thresholds["hemolysis_risk"]:
        flags.append("high_hemolysis_risk")
    if row["toxicity_risk"] >= thresholds["toxicity_risk"]:
        flags.append("high_toxicity_risk")
    if row["aggregation_proxy"] >= thresholds["aggregation_risk"]:
        flags.append("high_aggregation_risk")
    if row["protease_vulnerability"] >= thresholds["protease_vulnerability"]:
        flags.append("protease_fragile")
    if row["nearest_identity"] >= thresholds["novelty_identity"]:
        flags.append("known_sequence_near_duplicate")
    return ";".join(flags)


def formulation_review_flags_for_row(row: pd.Series) -> str:
    """Return formulation review flags without affecting AMP-Select ranking gates."""
    flags: list[str] = []
    seen: set[str] = set()
    for flag in formulation_red_flags(row):
        if flag.lower() not in seen:
            seen.add(flag.lower())
            flags.append(flag)
    return ";".join(flags)


def has_major_red_flag(flags: str) -> bool:
    return bool(flags)


def assign_tier(row: pd.Series, config: dict[str, Any]) -> str:
    selection = config["selection"]
    if int(row["pass_fast_filter"]) == 0:
        return "Tier 0"
    if (
        row["activity_score"] >= selection["min_activity_for_selection"]
        and row["safety_score"] >= selection["min_safety_for_tier1"]
        and row["stability_score"] >= selection["min_stability_for_tier1"]
        and int(row["pareto_front"]) == 1
        and not has_major_red_flag(row["red_flags"])
    ):
        return "Tier 1"
    if row["total_score"] >= selection["min_total_for_tier2"] and not row["validation_issues"]:
        return "Tier 2"
    return "Tier 3"


def reason_codes_from_text(raw_value: Any) -> str:
    return serialize_codes([normalize_reason_token(token) for token in split_semicolon_codes(raw_value)])


def recommend_action(row: pd.Series) -> str:
    if row["tier"] == "Tier 1":
        return "Prioritize for Round 1 Wet-Lab Review"
    if row["tier"] == "Tier 2":
        return "Review for Conditional Inclusion"
    if row["tier"] == "Tier 3":
        return "Hold as Exploratory Backup"
    return "Do Not Prioritize"


def assign_decision_reason_codes(row: pd.Series) -> str:
    codes: list[str] = []
    if int(row["pass_fast_filter"]) == 0:
        codes.extend(split_semicolon_codes(row["fast_filter_reason_codes"]))
    else:
        if row["activity_score"] >= 0.85:
            codes.append("PASS_ACTIVITY_STRONG")
        elif row["activity_score"] >= 0.65:
            codes.append("PASS_ACTIVITY_SUPPORT")
        else:
            codes.append("WEAK_ACTIVITY_SIGNAL")

        if row["safety_score"] >= 0.70:
            codes.append("PASS_SAFETY_SUPPORT")
        elif row["safety_score"] < 0.55:
            codes.append("WATCH_SAFETY")

        if row.get("selectivity_proxy", 0.0) >= 0.33:
            codes.append("PASS_SELECTIVITY_SUPPORT")
        elif row.get("selectivity_proxy", 0.0) < 0.15:
            codes.append("WATCH_SELECTIVITY")

        if row["stability_score"] >= 0.60:
            codes.append("PASS_STABILITY_SUPPORT")
        elif row["stability_score"] < 0.45:
            codes.append("WATCH_STABILITY")

        if row["developability_score"] >= 0.60:
            codes.append("PASS_DEVELOPABILITY_SUPPORT")
        elif row["developability_score"] < 0.45:
            codes.append("WATCH_DEVELOPABILITY")

        if row.get("novelty_adjusted_score", row["novelty_score"]) >= 0.70:
            codes.append("PASS_NOVELTY_SUPPORT")
        elif row["nearest_identity"] >= 0.90:
            codes.append("LOW_NOVELTY")
        if row.get("novelty_confidence_factor", 1.0) < 0.85:
            codes.append("WATCH_NOVELTY_OOD")

        if int(row["pareto_front"]) == 1:
            codes.append("PARETO_SUPPORTED")
        if row["tier"] == "Tier 1":
            codes.append("SELECT_TIER_1_READY")
        elif row["tier"] == "Tier 2":
            codes.append("SELECT_TIER_2_REVIEW")
        elif row["tier"] == "Tier 3":
            codes.append("HOLD_TIER_3_EXPLORATORY")
        if int(row.get("selection_floor_pass", 1)) == 0:
            codes.append("HOLD_SELECTION_FLOOR")
            codes.extend(split_semicolon_codes(row.get("selection_floor_reason_codes", "")))

    codes.extend(split_semicolon_codes(row["red_flag_codes"]))
    return serialize_codes(codes)


def decision_explanation(row: pd.Series) -> str:
    if row["tier"] == "Tier 0":
        reasons = split_semicolon_codes(row["fast_filter_reason"])
        joined = ", ".join(reasons) if reasons else "fast filter failure"
        return f"Rejected at fast filter because of {joined}."
    strengths: list[str] = []
    risks: list[str] = []
    if row["activity_score"] >= 0.85:
        strengths.append("strong activity proxy")
    elif row["activity_score"] >= 0.65:
        strengths.append("usable activity proxy")
    if row["safety_score"] >= 0.70:
        strengths.append("favorable safety proxy")
    if row["stability_score"] >= 0.60:
        strengths.append("acceptable stability proxy")
    if row.get("novelty_adjusted_score", row["novelty_score"]) >= 0.70:
        strengths.append("novel relative to references")
    if row.get("selectivity_proxy", 0.0) >= 0.33:
        strengths.append("acceptable selectivity margin")
    if row["cluster_rank"] == 1 and row["cluster_size"] > 1:
        strengths.append("top representative of its cluster")

    if row["safety_score"] < 0.55:
        risks.append("safety needs review")
    if row["stability_score"] < 0.45:
        risks.append("stability needs review")
    if row["developability_score"] < 0.45:
        risks.append("developability needs review")
    if row.get("selectivity_proxy", 0.0) < 0.15:
        risks.append("selectivity margin is weak")
    if row.get("novelty_confidence_factor", 1.0) < 0.85:
        risks.append("novelty confidence is reduced")
    if int(row.get("selection_floor_pass", 1)) == 0:
        risks.append("fails budget floor gate")
    if row["red_flags"]:
        risks.append("explicit red flags present")

    strengths_text = ", ".join(strengths) if strengths else "mixed support"
    risks_text = ", ".join(risks) if risks else "no dominant blocker"
    return f"{strengths_text}; {risks_text}."


def selection_budget(config: dict[str, Any]) -> int:
    return int(config["selection"]["candidate_batch_size"])


def normalize_selection_strategy(raw_value: Any) -> str:
    value = str(raw_value).strip().lower()
    if not value:
        return "balanced"
    return STRATEGY_ALIASES.get(value, value)


def selection_strategy(config: dict[str, Any]) -> str:
    return normalize_selection_strategy(config["selection"].get("strategy", "balanced"))


def selection_mode(config: dict[str, Any]) -> str:
    return str(config["selection"].get("mode", "bucketed")).strip().lower() or "bucketed"


def selection_eligibility_mask(df: pd.DataFrame, config: dict[str, Any]) -> pd.Series:
    selection_cfg = config["selection"]
    min_safety_for_selection = float(selection_cfg.get("min_safety_for_selection", 0.0))
    min_stability_for_selection = float(selection_cfg.get("min_stability_for_selection", 0.0))
    min_developability_for_selection = float(selection_cfg.get("min_developability_for_selection", 0.0))
    min_selectivity_for_selection = float(selection_cfg.get("min_selectivity_for_selection", 0.0))
    return (
        (df["tier"].isin(["Tier 1", "Tier 2"]))
        & (df["activity_score"] >= selection_cfg["min_activity_for_selection"])
        & (df["safety_score"] >= min_safety_for_selection)
        & (df["stability_score"] >= min_stability_for_selection)
        & (df["developability_score"] >= min_developability_for_selection)
        & (df["selectivity_proxy"] >= min_selectivity_for_selection)
        & (df["selection_floor_pass"] == 1)
    )


def compute_bucket_quotas(config: dict[str, Any]) -> dict[str, int]:
    selection = config["selection"]
    strategy = selection_strategy(config)
    batch_size = selection_budget(config)
    ratio_table = selection.get("strategy_ratios", {})
    if strategy not in ratio_table:
        legacy = selection.get("bucket_quotas", {})
        return {key: int(value) for key, value in legacy.items()}

    ratios = ratio_table[strategy]
    keys = list(BUCKET_LABELS.keys())
    exact = {key: float(ratios.get(key, 0.0)) * batch_size for key in keys}
    quotas = {key: int(math.floor(exact[key])) for key in keys}
    assigned = sum(quotas.values())

    positive_keys = [key for key in keys if float(ratios.get(key, 0.0)) > 0]
    if batch_size >= len(positive_keys):
        for key in positive_keys:
            if quotas[key] == 0:
                quotas[key] = 1
        assigned = sum(quotas.values())

    if assigned > batch_size:
        removable = sorted(keys, key=lambda key: (quotas[key], exact[key] - quotas[key]), reverse=True)
        while assigned > batch_size and removable:
            key = removable[0]
            if quotas[key] > 0:
                quotas[key] -= 1
                assigned -= 1
            else:
                removable.pop(0)

    if assigned < batch_size:
        fractional_order = sorted(keys, key=lambda key: exact[key] - math.floor(exact[key]), reverse=True)
        idx = 0
        while assigned < batch_size and fractional_order:
            key = fractional_order[idx % len(fractional_order)]
            quotas[key] += 1
            assigned += 1
            idx += 1
    return quotas


def build_cluster_selection_limits(eligible: pd.DataFrame, config: dict[str, Any], budget: int) -> dict[str, int]:
    quota_cfg = config["selection"].get("cluster_quota", {})
    if not quota_cfg.get("enabled", False):
        return {cluster_id: budget for cluster_id in eligible["cluster_id"].unique()}

    default_max = max(1, int(quota_cfg.get("default_max_per_cluster", 1)))
    high_max = max(default_max, int(quota_cfg.get("high_confidence_max_per_cluster", default_max)))
    min_total = float(quota_cfg.get("high_confidence_total_score", 0.76))
    min_activity = float(quota_cfg.get("high_confidence_activity_score", 0.82))
    min_safety = float(quota_cfg.get("high_confidence_safety_score", 0.68))
    min_selectivity = float(quota_cfg.get("high_confidence_selectivity_proxy", 0.22))

    representatives = (
        eligible.sort_values(["cluster_rank", "total_score"], ascending=[True, False])
        .drop_duplicates(subset=["cluster_id"], keep="first")
    )
    limits: dict[str, int] = {}
    for _, row in representatives.iterrows():
        limit = default_max
        if (
            int(row["cluster_size"]) > 1
            and float(row["total_score"]) >= min_total
            and float(row["activity_score"]) >= min_activity
            and float(row["safety_score"]) >= min_safety
            and float(row.get("selectivity_proxy", 0.0)) >= min_selectivity
        ):
            limit = high_max
        limits[str(row["cluster_id"])] = min(int(row["cluster_size"]), limit)
    return limits


def cluster_sequences(df: pd.DataFrame, threshold: float) -> pd.DataFrame:
    representatives: list[tuple[str, str]] = []
    cluster_assignments: list[str] = []
    cluster_members: dict[str, list[int]] = defaultdict(list)

    ordered_indices = df.sort_values("total_score", ascending=False).index.tolist()
    assigned = {}

    for idx in ordered_indices:
        sequence = df.at[idx, "sequence"]
        assigned_cluster = None
        for cluster_id, rep_sequence in representatives:
            if normalized_identity(sequence, rep_sequence) >= threshold:
                assigned_cluster = cluster_id
                break
        if assigned_cluster is None:
            assigned_cluster = f"cluster_{len(representatives) + 1:03d}"
            representatives.append((assigned_cluster, sequence))
        assigned[idx] = assigned_cluster
        cluster_members[assigned_cluster].append(idx)

    for idx in df.index:
        cluster_assignments.append(assigned[idx])

    df["cluster_id"] = cluster_assignments
    rank_values = []
    size_values = []
    for cluster_id, group in df.groupby("cluster_id"):
        sorted_group = group.sort_values("total_score", ascending=False)
        for rank, idx in enumerate(sorted_group.index, start=1):
            rank_values.append((idx, rank))
            size_values.append((idx, len(sorted_group)))
    rank_map = dict(rank_values)
    size_map = dict(size_values)
    df["cluster_rank"] = df.index.map(rank_map)
    df["cluster_size"] = df.index.map(size_map)
    return df


def select_candidates(df: pd.DataFrame, config: dict[str, Any]) -> pd.DataFrame:
    quotas = compute_bucket_quotas(config)
    strategy = selection_strategy(config)
    mode = selection_mode(config)
    budget = selection_budget(config)
    selection_cfg = config["selection"]
    enable_cluster_diversity = bool(selection_cfg.get("enable_cluster_diversity", True))
    eligible = df[selection_eligibility_mask(df, config)].copy()
    eligible = eligible.sort_values("total_score", ascending=False)

    if mode == "score_only":
        cards = eligible.head(budget).copy().reset_index(drop=True)
        cards["recommended_bucket"] = "Score-Only"
        cards["selection_reason_codes"] = "SELECT_SCORE_ONLY"
        cards["selection_strategy"] = strategy
        cards["selection_budget"] = budget
        cards["recommended_priority"] = [f"P{i+1:02d}" for i in range(len(cards))]
        cards["should_enter_round1"] = np.where(cards["tier"] == "Tier 1", "Yes", "Maybe")
        cards["major_risk"] = cards["red_flags"].replace("", "No dominant risk")
        return cards

    selected_indices: list[int] = []
    bucket_map: dict[int, str] = {}
    reason_map: dict[int, list[str]] = {}
    cluster_counts: defaultdict[str, int] = defaultdict(int)
    cluster_limits = (
        build_cluster_selection_limits(eligible, config, budget)
        if enable_cluster_diversity
        else {cluster_id: budget for cluster_id in eligible["cluster_id"].unique()}
    )

    def add_bucket(bucket_name: str, candidate_df: pd.DataFrame, limit: int, selection_code: str) -> None:
        for idx in candidate_df.index:
            if len([x for x in bucket_map.values() if x == bucket_name]) >= limit:
                break
            if idx in selected_indices:
                continue
            cluster_id = str(candidate_df.at[idx, "cluster_id"])
            if cluster_counts[cluster_id] >= cluster_limits.get(cluster_id, budget):
                continue
            selected_indices.append(idx)
            bucket_map[idx] = bucket_name
            reason_map[idx] = [selection_code]
            cluster_counts[cluster_id] += 1

    balanced_pool = eligible[eligible["red_flags"] == ""]
    balanced = balanced_pool.sort_values(
        ["total_score", "activity_score", "safety_score", "stability_score"], ascending=False
    )
    safety = balanced_pool.sort_values(
        ["selectivity_proxy", "safety_score", "stability_score", "activity_score", "total_score"], ascending=False
    )
    novelty = balanced_pool.sort_values(
        ["novelty_adjusted_score", "activity_score", "safety_score", "developability_score", "total_score"],
        ascending=False,
    )
    if enable_cluster_diversity:
        diversity = (
            eligible.sort_values(["cluster_rank", "total_score"], ascending=[True, False])
            .drop_duplicates(subset=["cluster_id"], keep="first")
            .sort_values("total_score", ascending=False)
        )
    else:
        diversity = eligible.sort_values(["total_score", "activity_score"], ascending=[False, False])

    bucket_rankings = {
        "balanced": balanced,
        "safety_first": safety,
        "novelty_first": novelty,
        "diversity_representative": diversity,
    }
    strategy_orders = {
        "conservative": ["safety_first", "balanced", "diversity_representative", "novelty_first"],
        "balanced": ["balanced", "safety_first", "novelty_first", "diversity_representative"],
        "exploratory": ["novelty_first", "diversity_representative", "balanced", "safety_first"],
    }
    selection_code_map = {
        "balanced": "SELECT_BALANCED_PORTFOLIO",
        "safety_first": "SELECT_SAFETY_FIRST",
        "novelty_first": "SELECT_NOVELTY_EXPLORATION",
        "diversity_representative": "SELECT_CLUSTER_REPRESENTATIVE",
    }
    for bucket_key in strategy_orders.get(strategy, strategy_orders["balanced"]):
        add_bucket(
            BUCKET_LABELS[bucket_key],
            bucket_rankings[bucket_key],
            quotas.get(bucket_key, 0),
            selection_code_map[bucket_key],
        )

    final_count = budget
    fallback = eligible.sort_values("total_score", ascending=False)
    for idx in fallback.index:
        if len(selected_indices) >= final_count:
            break
        if idx in selected_indices:
            continue
        cluster_id = str(fallback.at[idx, "cluster_id"])
        if cluster_counts[cluster_id] >= cluster_limits.get(cluster_id, budget):
            continue
        selected_indices.append(idx)
        bucket_map[idx] = "Balanced"
        reason_map[idx] = ["SELECT_BALANCED_PORTFOLIO", "SELECT_FALLBACK_BY_SCORE"]
        cluster_counts[cluster_id] += 1

    cards = eligible.loc[selected_indices].copy()
    cards["recommended_bucket"] = cards.index.map(bucket_map)
    cards["selection_reason_codes"] = cards.index.map(lambda idx: serialize_codes(reason_map.get(idx, [])))
    cards["selection_strategy"] = strategy
    cards["selection_budget"] = budget
    cards = cards.sort_values(["recommended_bucket", "total_score"], ascending=[True, False]).reset_index(drop=True)
    cards["recommended_priority"] = [f"P{i+1:02d}" for i in range(len(cards))]
    cards["should_enter_round1"] = np.where(cards["tier"] == "Tier 1", "Yes", "Maybe")
    cards["major_risk"] = cards["red_flags"].replace("", "No dominant risk")
    return cards


def wetlab_note(row: pd.Series) -> str:
    strengths: list[str] = []
    risks: list[str] = []
    if row["activity_score"] >= 0.65:
        strengths.append("activity-supported")
    if row["safety_score"] >= 0.70:
        strengths.append("safety-favorable")
    if row["stability_score"] >= 0.60:
        strengths.append("stability-favorable")
    if row.get("novelty_adjusted_score", row["novelty_score"]) >= 0.70:
        strengths.append("novel")
    if row.get("selectivity_proxy", 0.0) >= 0.33:
        strengths.append("selectivity-favorable")

    if row["hemolysis_risk"] >= 0.65:
        risks.append("watch hemolysis")
    if row["toxicity_risk"] >= 0.65:
        risks.append("watch mammalian toxicity")
    if row["aggregation_proxy"] >= 0.70:
        risks.append("watch aggregation")
    if row["protease_vulnerability"] >= 0.70:
        risks.append("watch protease fragility")
    if row.get("selectivity_proxy", 0.0) < 0.15:
        risks.append("watch selectivity margin")
    if row.get("novelty_confidence_factor", 1.0) < 0.85:
        risks.append("novelty needs confirmation")

    left = ", ".join(strengths) if strengths else "mixed profile"
    right = ", ".join(risks) if risks else "no dominant red flag"
    return f"{left}; {right}"


def serialize_seq_ids(seq_ids: list[str], max_items: int | None = None) -> str:
    items = [str(seq_id) for seq_id in seq_ids if str(seq_id).strip()]
    if max_items is not None:
        items = items[:max_items]
    return ",".join(items)


def confidence_band(row: pd.Series) -> str:
    if (
        row["tier"] == "Tier 1"
        and row["activity_score"] >= 0.80
        and row["safety_score"] >= 0.70
        and row["stability_score"] >= 0.60
        and row["developability_score"] >= 0.55
        and row.get("novelty_confidence_factor", 1.0) >= 0.90
        and row["consistency_penalty"] <= 0.18
        and row["red_flags"] == ""
    ):
        return "High"
    if (
        row["tier"] in {"Tier 1", "Tier 2"}
        and row["activity_score"] >= 0.60
        and row["safety_score"] >= 0.55
        and row["consistency_penalty"] <= 0.28
    ):
        return "Medium"
    return "Low"


def top_counter_entries(counter: Counter[str], limit: int = 5) -> list[dict[str, Any]]:
    return [{"code": code, "count": int(count)} for code, count in counter.most_common(limit)]


def join_reason_text(codes: list[str]) -> str:
    if not codes:
        return ""
    text_map = {
        "BLOCK_MIN_ACTIVITY": "activity gate not met",
        "BLOCK_MIN_SAFETY": "safety gate not met",
        "BLOCK_MIN_STABILITY": "stability gate not met",
        "BLOCK_MIN_DEVELOPABILITY": "developability gate not met",
        "BLOCK_MIN_SELECTIVITY": "selectivity gate not met",
        "BLOCK_SELECTION_FLOOR": "global selection floor not met",
        "BLOCK_CLUSTER_QUOTA": "cluster quota already filled",
        "BLOCK_BUDGET_LIMIT": "budget allocated to higher-priority candidates",
        "BACKUP_NOT_IN_PORTFOLIO": "kept as backup rather than selected",
        "HOLD_TIER_3_EXPLORATORY": "below actionable tier",
        "FAIL_FAST_FILTER": "failed fast filter",
    }
    phrases = [text_map.get(code, code.lower()) for code in codes]
    return ", ".join(phrases)


def build_decision_cockpit_outputs(
    df: pd.DataFrame,
    config: dict[str, Any],
) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, dict[str, Any]]:
    annotated = df.copy()
    budget = selection_budget(config)
    strategy = selection_strategy(config)
    mode = selection_mode(config)
    selected_mask = annotated["recommended_bucket"] != "Not Selected"
    eligible_mask = selection_eligibility_mask(annotated, config)
    selected_eligible = annotated.loc[eligible_mask & selected_mask].copy()
    cluster_limits = (
        build_cluster_selection_limits(selected_eligible if not selected_eligible.empty else annotated.loc[eligible_mask].copy(), config, budget)
        if bool(config["selection"].get("enable_cluster_diversity", True))
        else {str(cluster_id): budget for cluster_id in annotated.loc[eligible_mask, "cluster_id"].astype(str).unique()}
    )

    selected_by_cluster = (
        selected_eligible.groupby("cluster_id")["seq_id"].apply(list).to_dict()
        if not selected_eligible.empty
        else {}
    )
    cluster_counts = {str(cluster_id): len(seq_ids) for cluster_id, seq_ids in selected_by_cluster.items()}
    eligible_nonselected = annotated.loc[eligible_mask & ~selected_mask].sort_values(
        ["tier", "total_score", "activity_score", "safety_score"],
        ascending=[True, False, False, False],
    ).copy()
    if not eligible_nonselected.empty:
        eligible_nonselected["backup_priority_rank"] = range(1, len(eligible_nonselected) + 1)
    backup_rank_map = dict(zip(eligible_nonselected["seq_id"], eligible_nonselected.get("backup_priority_rank", pd.Series(dtype=int))))

    cluster_summary_rows: list[dict[str, Any]] = []
    backup_rows: list[dict[str, Any]] = []
    anchor_map: dict[str, str] = {}
    selected_ids_map: dict[str, list[str]] = {}
    backup_ids_map: dict[str, list[str]] = {}
    cluster_role_map: dict[str, str] = {}
    local_rank_note_map: dict[str, str] = {}
    replacement_map: dict[str, str] = {}

    for cluster_id, group in annotated.groupby("cluster_id"):
        ordered = group.sort_values(["cluster_rank", "total_score"], ascending=[True, False]).copy()
        anchor_seq_id = str(ordered.iloc[0]["seq_id"])
        selected_ids = [str(seq_id) for seq_id in ordered.loc[ordered["recommended_bucket"] != "Not Selected", "seq_id"].tolist()]
        backup_ids = [str(seq_id) for seq_id in ordered.loc[(eligible_mask.loc[ordered.index]) & (ordered["recommended_bucket"] == "Not Selected"), "seq_id"].tolist()]
        anchor_map.update({str(seq_id): anchor_seq_id for seq_id in ordered["seq_id"]})
        selected_ids_map.update({str(seq_id): selected_ids for seq_id in ordered["seq_id"]})
        backup_ids_map.update({str(seq_id): backup_ids for seq_id in ordered["seq_id"]})

        next_cluster_backup = backup_ids[0] if backup_ids else ""
        for idx, row in ordered.iterrows():
            seq_id = str(row["seq_id"])
            cluster_rank = int(row["cluster_rank"])
            if row["recommended_bucket"] != "Not Selected":
                if cluster_rank == 1:
                    cluster_role_map[seq_id] = "Cluster anchor"
                    local_rank_note_map[seq_id] = "Top-scoring representative for this scaffold."
                else:
                    cluster_role_map[seq_id] = "Local analog"
                    local_rank_note_map[seq_id] = f"Retained as local analog #{cluster_rank} behind {anchor_seq_id}."
                replacement_map[seq_id] = next_cluster_backup or "No same-cluster backup currently passes selection gates."
            else:
                if cluster_rank == 1:
                    cluster_role_map[seq_id] = "Cluster backup anchor"
                    local_rank_note_map[seq_id] = "Top scaffold representative, but not admitted under the current portfolio."
                else:
                    cluster_role_map[seq_id] = "Outranked cluster member"
                    local_rank_note_map[seq_id] = f"Outranked within scaffold by {anchor_seq_id}."
                replacement_map[seq_id] = ""

        representative = ordered.iloc[0]
        cluster_action = "Prioritize"
        if not selected_ids:
            cluster_action = "Backup"
        if not any(eligible_mask.loc[ordered.index]):
            cluster_action = "Do not prioritize"
        cluster_summary_rows.append(
            {
                "cluster_id": cluster_id,
                "cluster_size": int(representative["cluster_size"]),
                "selected_count": int(len(selected_ids)),
                "eligible_backup_count": int(len(backup_ids)),
                "cluster_limit": int(cluster_limits.get(str(cluster_id), budget)),
                "representative_seq_id": anchor_seq_id,
                "representative_bucket": str(representative["recommended_bucket"]),
                "representative_confidence_band": confidence_band(representative),
                "representative_total_score": float(representative["total_score"]),
                "representative_activity_score": float(representative["activity_score"]),
                "representative_safety_score": float(representative["safety_score"]),
                "representative_selectivity_proxy": float(representative.get("selectivity_proxy", 0.0)),
                "representative_novelty_adjusted_score": float(representative.get("novelty_adjusted_score", representative["novelty_score"])),
                "selected_seq_ids": serialize_seq_ids(selected_ids),
                "backup_seq_ids": serialize_seq_ids(backup_ids, max_items=5),
                "cluster_action": cluster_action,
                "cluster_summary_note": (
                    f"{cluster_action} scaffold; anchor {anchor_seq_id}; "
                    f"selected {len(selected_ids)} / limit {cluster_limits.get(str(cluster_id), budget)}."
                ),
            }
        )

    not_selected_reason_map: dict[str, str] = {}
    why_not_selected_map: dict[str, str] = {}
    promotion_trigger_map: dict[str, str] = {}
    selection_status_map: dict[str, str] = {}
    confidence_map: dict[str, str] = {}

    selection_cfg = config["selection"]
    min_activity = float(selection_cfg.get("min_activity_for_selection", 0.0))
    min_safety = float(selection_cfg.get("min_safety_for_selection", 0.0))
    min_stability = float(selection_cfg.get("min_stability_for_selection", 0.0))
    min_developability = float(selection_cfg.get("min_developability_for_selection", 0.0))
    min_selectivity = float(selection_cfg.get("min_selectivity_for_selection", 0.0))

    for _, row in annotated.iterrows():
        seq_id = str(row["seq_id"])
        codes: list[str] = []
        confidence_map[seq_id] = confidence_band(row)
        if row["recommended_bucket"] != "Not Selected":
            selection_status_map[seq_id] = "Selected"
            why_not_selected_map[seq_id] = ""
            promotion_trigger_map[seq_id] = "Already in the current wet-lab budget."
            not_selected_reason_map[seq_id] = ""
            continue

        if int(row["pass_fast_filter"]) == 0:
            selection_status_map[seq_id] = "Rejected"
            codes = ["FAIL_FAST_FILTER", *split_semicolon_codes(row["fast_filter_reason_codes"])]
            why_not_selected_map[seq_id] = "Rejected before scoring because the sequence failed fast-filter checks."
            promotion_trigger_map[seq_id] = "Only reconsider if the sequence or input quality issue is corrected."
            not_selected_reason_map[seq_id] = serialize_codes(codes)
            continue

        if row["tier"] == "Tier 3":
            selection_status_map[seq_id] = "Hold"
            codes.append("HOLD_TIER_3_EXPLORATORY")

        if float(row["activity_score"]) < min_activity:
            codes.append("BLOCK_MIN_ACTIVITY")
        if float(row["safety_score"]) < min_safety:
            codes.append("BLOCK_MIN_SAFETY")
        if float(row["stability_score"]) < min_stability:
            codes.append("BLOCK_MIN_STABILITY")
        if float(row["developability_score"]) < min_developability:
            codes.append("BLOCK_MIN_DEVELOPABILITY")
        if float(row.get("selectivity_proxy", 0.0)) < min_selectivity:
            codes.append("BLOCK_MIN_SELECTIVITY")
        if int(row.get("selection_floor_pass", 1)) == 0:
            codes.append("BLOCK_SELECTION_FLOOR")
            codes.extend(split_semicolon_codes(row.get("selection_floor_reason_codes", "")))

        cluster_id = str(row["cluster_id"])
        current_cluster_count = int(cluster_counts.get(cluster_id, 0))
        current_cluster_limit = int(cluster_limits.get(cluster_id, budget))
        if eligible_mask.loc[row.name] and current_cluster_count >= current_cluster_limit and current_cluster_limit > 0:
            codes.append("BLOCK_CLUSTER_QUOTA")

        if eligible_mask.loc[row.name] and not codes:
            codes.append("BACKUP_NOT_IN_PORTFOLIO")
            if int(eligible_nonselected.shape[0]) > 0:
                codes.append("BLOCK_BUDGET_LIMIT")

        not_selected_reason_map[seq_id] = serialize_codes(codes)
        why_not_selected_map[seq_id] = join_reason_text(codes)

        triggers: list[str] = []
        if "BLOCK_MIN_SAFETY" in codes:
            triggers.append(f"would re-enter if updated evidence satisfies the safety gate at {min_safety:.2f}")
        if "BLOCK_MIN_STABILITY" in codes:
            triggers.append(f"would re-enter if updated evidence satisfies the stability gate at {min_stability:.2f}")
        if "BLOCK_MIN_SELECTIVITY" in codes:
            triggers.append(f"would re-enter if updated evidence satisfies the selectivity gate at {min_selectivity:.2f}")
        if "BLOCK_SELECTION_FLOOR" in codes:
            triggers.append("would re-enter if updated evidence satisfies the global bucket floor")
        if "BLOCK_CLUSTER_QUOTA" in codes:
            triggers.append("would re-enter if a same-cluster pick is removed or cluster quota is expanded")
        if "BLOCK_BUDGET_LIMIT" in codes or "BACKUP_NOT_IN_PORTFOLIO" in codes:
            rank_value = backup_rank_map.get(seq_id)
            if rank_value:
                triggers.append(f"current backup rank #{int(rank_value)} if budget expands")
        if not triggers and row["tier"] in {"Tier 1", "Tier 2"}:
            triggers.append("currently below the selected portfolio despite being reviewable")
        if not triggers:
            triggers.append("not currently actionable under the active policy")
        promotion_trigger_map[seq_id] = "; ".join(triggers)

        if eligible_mask.loc[row.name]:
            selection_status_map[seq_id] = "Backup"
        elif row["tier"] in {"Tier 1", "Tier 2"}:
            selection_status_map[seq_id] = "Hold"
        else:
            selection_status_map[seq_id] = "Rejected"

    annotated["selected_for_budget"] = selected_mask.astype(int)
    annotated["selection_status"] = annotated["seq_id"].map(selection_status_map).fillna("Rejected")
    annotated["confidence_band"] = annotated["seq_id"].map(confidence_map).fillna("Low")
    annotated["cluster_anchor_seq_id"] = annotated["seq_id"].map(anchor_map).fillna("")
    annotated["cluster_selected_seq_ids"] = annotated["seq_id"].map(lambda seq_id: serialize_seq_ids(selected_ids_map.get(str(seq_id), [])))
    annotated["cluster_backup_seq_ids"] = annotated["seq_id"].map(lambda seq_id: serialize_seq_ids(backup_ids_map.get(str(seq_id), []), max_items=5))
    annotated["cluster_role"] = annotated["seq_id"].map(cluster_role_map).fillna("")
    annotated["local_rank_explanation"] = annotated["seq_id"].map(local_rank_note_map).fillna("")
    annotated["replacement_if_removed"] = annotated["seq_id"].map(replacement_map).fillna("")
    annotated["not_selected_reason_codes"] = annotated["seq_id"].map(not_selected_reason_map).fillna("")
    annotated["why_not_selected"] = annotated["seq_id"].map(why_not_selected_map).fillna("")
    annotated["promotion_trigger"] = annotated["seq_id"].map(promotion_trigger_map).fillna("")
    annotated["backup_priority_rank"] = annotated["seq_id"].map(lambda seq_id: backup_rank_map.get(str(seq_id), np.nan))

    backup_candidates = annotated.loc[annotated["selection_status"] == "Backup"].copy()
    backup_candidates = backup_candidates.sort_values(
        ["backup_priority_rank", "tier", "total_score"],
        ascending=[True, True, False],
        na_position="last",
    )
    if not backup_candidates.empty:
        backup_rows = backup_candidates.to_dict("records")

    selected_rows = annotated.loc[selected_mask].copy()
    bucket_distribution = {
        bucket: int(count)
        for bucket, count in selected_rows["recommended_bucket"].value_counts().sort_index().items()
    }
    confidence_distribution = {
        band: int(count)
        for band, count in selected_rows["confidence_band"].value_counts().sort_index().items()
    }
    selected_risk_counter: Counter[str] = Counter()
    for value in selected_rows["red_flag_codes"]:
        selected_risk_counter.update(split_semicolon_codes(value))
    blocker_counter: Counter[str] = Counter()
    for value in annotated.loc[annotated["selection_status"] == "Backup", "not_selected_reason_codes"]:
        blocker_counter.update(split_semicolon_codes(value))

    selected_cluster_count = int(selected_rows["cluster_id"].nunique()) if not selected_rows.empty else 0
    actual_selected = int(len(selected_rows))
    batch_summary = {
        "selection_strategy": strategy,
        "selection_mode": mode,
        "requested_budget": int(budget),
        "actual_selected_count": actual_selected,
        "fill_rate": round(actual_selected / max(budget, 1), 3),
        "underfill": bool(actual_selected < budget),
        "underfill_note": (
            "Budget intentionally underfilled because too few candidates passed current selection gates."
            if actual_selected < budget
            else "Budget filled to requested capacity."
        ),
        "selected_cluster_count": selected_cluster_count,
        "bucket_distribution": bucket_distribution,
        "confidence_distribution": confidence_distribution,
        "top_selected_risk_codes": top_counter_entries(selected_risk_counter),
        "top_backup_blockers": top_counter_entries(blocker_counter),
        "top_backup_seq_ids": [str(seq_id) for seq_id in backup_candidates["seq_id"].head(10).tolist()],
    }

    cluster_summary_df = pd.DataFrame(cluster_summary_rows).sort_values(
        ["cluster_action", "representative_total_score"],
        ascending=[True, False],
    )
    backup_df = pd.DataFrame(backup_rows)
    return annotated, cluster_summary_df, backup_df, batch_summary


def ensure_expected_columns(df: pd.DataFrame) -> pd.DataFrame:
    optional_columns = ["generator_name", "generation_round", "parent", "target_task"]
    for column in optional_columns:
        if column not in df.columns:
            df[column] = ""
    return df


def uncertainty_flags_for_row(row: pd.Series) -> str:
    flags: list[str] = []
    if row.get("evidence_grade", "") in {"weak", "limited", "conflicting"}:
        flags.append("EVIDENCE_LIMITED")
    if row.get("nearest_identity", 0.0) in ("", None) or pd.isna(row.get("nearest_identity", np.nan)):
        flags.append("REFERENCE_UNAVAILABLE")
    if float(row.get("novelty_confidence_penalty", 0.0) or 0.0) > 0:
        flags.append("NOVELTY_CONFIDENCE_PENALTY")
    if row.get("red_flag_codes", ""):
        flags.append("RISK_FLAGS_PRESENT")
    if int(row.get("pass_fast_filter", 1) or 1) == 0:
        flags.append("FAST_FILTER_BLOCK")
    if float(row.get("stability_score", 0.0) or 0.0) < 0.45:
        flags.append("STABILITY_REVIEW")
    return serialize_codes(flags)


def human_review_required_for_row(row: pd.Series) -> str:
    if row.get("selected_for_budget", 0) == 1:
        return "Yes"
    if row.get("selection_status", "") in {"Backup", "Hold"}:
        return "Yes"
    if row.get("uncertainty_flags", ""):
        return "Yes"
    return "No"


def evidence_score_for_row(row: pd.Series) -> float:
    grade_map = {
        "moderate": 0.82,
        "limited": 0.62,
        "weak": 0.38,
        "conflicting": 0.22,
    }
    grade = str(row.get("evidence_grade", "weak") or "weak").strip().lower()
    base = grade_map.get(grade, 0.38)
    count_bonus = min(float(row.get("evidence_record_count", 0) or 0), 8.0) * 0.025
    conflict_penalty = min(float(row.get("evidence_conflict_count", 0) or 0), 5.0) * 0.08
    return round(clamp01(base + count_bonus - conflict_penalty), 4)


def uncertainty_score_for_row(row: pd.Series) -> float:
    flags = split_semicolon_codes(row.get("uncertainty_flags", ""))
    flag_penalty = min(len(flags), 6) * 0.085
    consistency = float(row.get("consistency_penalty", 0.0) or 0.0)
    novelty_penalty = float(row.get("novelty_confidence_penalty", 0.0) or 0.0)
    evidence_gap = 1.0 - float(row.get("evidence_score", 0.0) or 0.0)
    risk_penalty = 0.16 if str(row.get("red_flag_codes", "") or "").strip() else 0.0
    fast_filter_penalty = 0.22 if int(row.get("pass_fast_filter", 1) or 1) == 0 else 0.0
    value = 1.0 - (
        0.30 * consistency
        + 0.24 * evidence_gap
        + 0.18 * novelty_penalty
        + flag_penalty
        + risk_penalty
        + fast_filter_penalty
    )
    return round(clamp01(value), 4)


def overall_triage_score_for_row(row: pd.Series) -> float:
    hard_gate = 0.0 if int(row.get("pass_fast_filter", 1) or 1) == 0 else 1.0
    tier_bonus = {"Tier 1": 0.04, "Tier 2": 0.015, "Tier 3": -0.035, "Tier 0": -0.15}.get(
        str(row.get("tier", "")),
        0.0,
    )
    score = (
        0.58 * float(row.get("total_score", 0.0) or 0.0)
        + 0.18 * float(row.get("evidence_score", 0.0) or 0.0)
        + 0.14 * float(row.get("uncertainty_score", 0.0) or 0.0)
        + 0.10 * int(row.get("pareto_front", 0) or 0)
        + tier_bonus
    )
    return round(clamp01(score) * hard_gate, 4)


def run_pipeline(
    input_path: str | Path,
    output_dir: str | Path,
    config_path: str | Path | None = None,
    reference_path: str | Path | None = None,
    selection_budget_override: int | None = None,
    selection_strategy_override: str | None = None,
) -> dict[str, Path]:
    effective_config_path = (
        Path(config_path)
        if config_path is not None
        else Path(__file__).resolve().parent.parent / "configs" / "default_scoring.yaml"
    )
    config = load_config(config_path)
    if selection_budget_override is not None:
        config["selection"]["candidate_batch_size"] = int(selection_budget_override)
    if selection_strategy_override is not None:
        config["selection"]["strategy"] = normalize_selection_strategy(selection_strategy_override)
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    df = pd.read_csv(input_path)
    df = validate_input_table(df, input_path)

    df = ensure_expected_columns(df)
    df["sequence"] = df["sequence"].map(normalize_sequence)
    df["validation_issues"] = df["sequence"].map(validate_sequence)

    reference_df = parse_reference_library(reference_path)
    reference_sequences = exact_reference_matches(reference_df)

    feature_rows: list[dict[str, Any]] = []
    seen_sequences: set[str] = set()

    for _, row in df.iterrows():
        sequence = row["sequence"]
        validation_issues = row["validation_issues"]
        if validation_issues:
            features = {
                "length": len(sequence),
                "net_charge": np.nan,
                "pI": np.nan,
                "gravy": np.nan,
                "hydrophobic_ratio": np.nan,
                "aromatic_ratio": np.nan,
                "lys_arg_ratio": np.nan,
                "hydrophobic_moment": np.nan,
                "repeat_score": np.nan,
                "low_complexity_score": np.nan,
                "solubility_proxy": 0.0,
                "aggregation_proxy": 1.0,
                "max_identical_run": longest_identical_run(sequence),
                "basic_physchem_profile": "invalid_sequence",
            }
        else:
            features = feature_vector(sequence)
        features.update(sequence_proxy_features("" if validation_issues else sequence))
        features["seen_before"] = sequence in seen_sequences
        seen_sequences.add(sequence)
        feature_rows.append(features)

    feature_df = pd.DataFrame(feature_rows)
    df = pd.concat([df.reset_index(drop=True), feature_df.reset_index(drop=True)], axis=1)

    fast_filter_results = [
        fast_filter(
            row,
            config,
            seen_sequences=set(df.loc[: idx - 1, "sequence"]),
            reference_df=reference_df,
            reference_sequences=reference_sequences,
        )
        for idx, row in df.iterrows()
    ]
    df["pass_fast_filter"] = [result[0] for result in fast_filter_results]
    df["fast_filter_reason"] = [result[1] for result in fast_filter_results]
    df["fast_filter_reason_codes"] = df["fast_filter_reason"].map(reason_codes_from_text)

    activity_rows = []
    safety_rows = []
    protease_rows = []
    stability_rows = []
    developability_rows = []
    for _, row in df.iterrows():
        row = row.copy()
        row["_config"] = config
        if row["validation_issues"]:
            activity_rows.append(
                {
                    "amp_likeness_score": 0.0,
                    "target_specific_score": 0.0,
                    "mic_proxy": 0.0,
                    "activity_subtype": "invalid",
                    "activity_score": 0.0,
                }
            )
            safety_rows.append({"hemolysis_risk": 1.0, "toxicity_risk": 1.0, "safety_score": 0.0})
            protease_rows.append({"protease_sites": "", "protease_vulnerability": 1.0})
            stability_rows.append({"half_life_proxy": 0.0, "stability_score": 0.0})
            developability_rows.append({"developability_score": 0.0})
            continue

        activity_rows.append(activity_components(row))
        safety_rows.append(safety_components(row))
        protease = scan_protease_sites(row["sequence"])
        protease_rows.append(protease)
        merged_row = row.copy()
        merged_row["protease_vulnerability"] = protease["protease_vulnerability"]
        stability_rows.append(stability_components(merged_row))
        merged_row["safety_score"] = safety_rows[-1]["safety_score"]
        merged_row["activity_score"] = activity_rows[-1]["activity_score"]
        developability_rows.append({"developability_score": developability_score(row)})

    df = pd.concat(
        [
            df,
            pd.DataFrame(activity_rows),
            pd.DataFrame(safety_rows),
            pd.DataFrame(protease_rows),
            pd.DataFrame(stability_rows),
            pd.DataFrame(developability_rows),
        ],
        axis=1,
    )

    df["selectivity_proxy"] = df.apply(compute_selectivity_proxy, axis=1)
    df = add_novelty_annotations(df, reference_df, config)
    df["consistency_penalty"] = df.apply(compute_consistency_penalty, axis=1)
    df = apply_novelty_confidence_adjustment(df, config)

    weights = config["weights"]
    df["total_score"] = (
        weights["activity"] * df["activity_score"]
        + weights["safety"] * df["safety_score"]
        + weights["stability"] * df["stability_score"]
        + weights["developability"] * df["developability_score"]
        + weights["novelty"] * df["novelty_adjusted_score"]
        - weights["consistency_penalty"] * df["consistency_penalty"]
    ).round(4)

    objective_columns = [
        "activity_score",
        "safety_score",
        "stability_score",
        "developability_score",
        "novelty_adjusted_score",
    ]
    pareto_input = df.copy()
    pareto_input.loc[pareto_input["pass_fast_filter"] == 0, objective_columns] = -1.0
    df["pareto_front"] = pareto_front_mask(pareto_input, objective_columns)
    df["red_flags"] = df.apply(assign_red_flags, axis=1, config=config)
    df["formulation_review_flags"] = df.apply(formulation_review_flags_for_row, axis=1)
    df["red_flag_codes"] = df["red_flags"].map(reason_codes_from_text)
    df["tier"] = df.apply(assign_tier, axis=1, config=config)
    df = cluster_sequences(df, config["clustering"]["identity_threshold"])
    selection_floor_results = [selection_floor_details(row, config) for _, row in df.iterrows()]
    df["selection_floor_pass"] = [result[0] for result in selection_floor_results]
    df["selection_floor_reason_codes"] = [result[1] for result in selection_floor_results]
    df["decision_reason_codes"] = df.apply(assign_decision_reason_codes, axis=1)
    df["decision_explanation"] = df.apply(decision_explanation, axis=1)
    df["recommendation_action"] = df.apply(recommend_action, axis=1)
    df["selection_strategy"] = selection_strategy(config)
    df["selection_budget"] = selection_budget(config)
    df["wetlab_note"] = df.apply(wetlab_note, axis=1)
    df["recommended_bucket"] = "Not Selected"
    df["selection_reason_codes"] = ""
    df["recommended_priority"] = ""

    cards = select_candidates(df, config)
    if not cards.empty:
        bucket_lookup = cards.set_index("seq_id")["recommended_bucket"].to_dict()
        selection_reason_lookup = cards.set_index("seq_id")["selection_reason_codes"].to_dict()
        priority_lookup = cards.set_index("seq_id")["recommended_priority"].to_dict()
        df["recommended_bucket"] = df["seq_id"].map(bucket_lookup).fillna("Not Selected")
        df["selection_reason_codes"] = df["seq_id"].map(selection_reason_lookup).fillna("")
        df["recommended_priority"] = df["seq_id"].map(priority_lookup).fillna("")

    df, cluster_summary_df, backup_df, batch_summary = build_decision_cockpit_outputs(df, config)
    evidence_bundle = build_pipeline_evidence_bundle(
        df,
        input_path=input_path,
        config_path=effective_config_path,
        reference_path=reference_path,
    )
    evidence_summary_map = evidence_bundle.per_candidate_summary()
    df["evidence_record_count"] = df["seq_id"].map(
        lambda seq_id: int(evidence_summary_map.get(str(seq_id), {}).get("evidence_record_count", 0))
    )
    df["evidence_grade"] = df["seq_id"].map(
        lambda seq_id: str(evidence_summary_map.get(str(seq_id), {}).get("evidence_grade", "weak"))
    )
    df["evidence_conflict_count"] = df["seq_id"].map(
        lambda seq_id: int(evidence_summary_map.get(str(seq_id), {}).get("evidence_conflict_count", 0))
    )
    df["uncertainty_flags"] = df.apply(uncertainty_flags_for_row, axis=1)
    df["human_review_required"] = df.apply(human_review_required_for_row, axis=1)
    df["evidence_score"] = df.apply(evidence_score_for_row, axis=1)
    df["uncertainty_score"] = df.apply(uncertainty_score_for_row, axis=1)
    df["overall_triage_score"] = df.apply(overall_triage_score_for_row, axis=1)
    batch_summary["evidence_bundle_summary"] = evidence_bundle.summary()
    evidence_eval = evaluate_evidence_bundle(evidence_bundle, expected_candidate_ids=df["seq_id"].astype(str).tolist())
    batch_summary["evidence_eval"] = evidence_eval
    batch_summary["portfolio_metrics"] = compute_portfolio_metrics(df)
    batch_summary["amp_select_evaluator"] = {
        "score_columns": [
            "activity_score",
            "safety_score",
            "stability_score",
            "developability_score",
            "novelty_adjusted_score",
            "evidence_score",
            "uncertainty_score",
            "consistency_penalty",
            "overall_triage_score",
        ],
        "ranking_policy": [
            "hard safety and quality filters",
            "Pareto front support",
            "diversity-aware clustering",
            "uncertainty and evidence penalties",
            "human constraints and checkpoint review",
        ],
        "overall_triage_score_mean": round(float(df["overall_triage_score"].mean()), 4) if not df.empty else 0.0,
    }
    backup_df = df[df["selection_status"] == "Backup"].copy()
    backup_df = backup_df.sort_values(
        ["backup_priority_rank", "tier", "total_score"],
        ascending=[True, True, False],
        na_position="last",
    )

    cards = df[df["selected_for_budget"] == 1].copy()
    cards = cards.sort_values(["recommended_priority", "total_score"], ascending=[True, False]).reset_index(drop=True)
    cards["should_enter_round1"] = np.where(cards["tier"] == "Tier 1", "Yes", "Maybe")
    cards["major_risk"] = cards["red_flags"].replace("", "No dominant risk")

    ordered_columns = [
        "seq_id",
        "sequence",
        "generator_name",
        "generation_round",
        "parent",
        "target_task",
        "length",
        "net_charge",
        "pI",
        "gravy",
        "hydrophobic_ratio",
        "aromatic_ratio",
        "lys_arg_ratio",
        "hydrophobic_moment",
        "repeat_score",
        "low_complexity_score",
        "solubility_proxy",
        "aggregation_proxy",
        "pass_fast_filter",
        "fast_filter_reason",
        "fast_filter_reason_codes",
        "basic_physchem_profile",
        "amp_likeness_score",
        "target_specific_score",
        "activity_score",
        "activity_subtype",
        "mic_proxy",
        "hemolysis_risk",
        "toxicity_risk",
        "safety_score",
        "selectivity_proxy",
        "protease_sites",
        "protease_vulnerability",
        "half_life_proxy",
        "stability_score",
        "developability_score",
        "nearest_apd_hit",
        "nearest_dbaasp_hit",
        "nearest_identity",
        "novelty_score",
        "novelty_adjusted_score",
        "novelty_confidence_factor",
        "novelty_confidence_penalty",
        "cluster_id",
        "cluster_rank",
        "cluster_size",
        "pareto_front",
        "consistency_penalty",
        "total_score",
        "evidence_score",
        "uncertainty_score",
        "overall_triage_score",
        "tier",
        "red_flags",
        "red_flag_codes",
        "decision_reason_codes",
        "selection_reason_codes",
        "selection_floor_pass",
        "selection_floor_reason_codes",
        "selection_strategy",
        "selection_budget",
        "selected_for_budget",
        "selection_status",
        "confidence_band",
        "recommendation_action",
        "decision_explanation",
        "recommended_bucket",
        "recommended_priority",
        "cluster_anchor_seq_id",
        "cluster_selected_seq_ids",
        "cluster_backup_seq_ids",
        "cluster_role",
        "local_rank_explanation",
        "replacement_if_removed",
        "not_selected_reason_codes",
        "why_not_selected",
        "promotion_trigger",
        "backup_priority_rank",
        "evidence_record_count",
        "evidence_grade",
        "evidence_conflict_count",
        "uncertainty_flags",
        "human_review_required",
        "wetlab_note",
        "validation_issues",
    ]
    formulation_columns = [
        "formulation_hydrophobic_fraction",
        "formulation_charge_proxy",
        "formulation_solubility_proxy",
        "formulation_aggregation_proxy",
        "formulation_charge_interaction_proxy",
        "formulation_surface_adsorption_proxy",
        "formulation_cys_modification_relevance",
        "formulation_delivery_context_uncertainty",
        "formulation_predictor_note",
        "formulation_review_flags",
    ]
    ordered_columns.extend([col for col in formulation_columns if col in df.columns and col not in ordered_columns])

    master_path = output_dir / "sequence_level_master_table.csv"
    cards_path = output_dir / "wetlab_candidate_cards.csv"
    cluster_summary_path = output_dir / "cluster_level_summary.csv"
    backup_candidates_path = output_dir / "top_backup_candidates.csv"
    batch_summary_path = output_dir / "batch_portfolio_summary.json"
    evidence_bundle_path = output_dir / "evidence_bundle.json"
    run_manifest_path = output_dir / "run_manifest.json"
    df[ordered_columns].to_csv(master_path, index=False)

    card_columns = [
        "recommended_priority",
        "seq_id",
        "selection_strategy",
        "selection_budget",
        "recommended_bucket",
        "should_enter_round1",
        "selection_status",
        "confidence_band",
        "recommendation_action",
        "human_review_required",
        "evidence_grade",
        "evidence_record_count",
        "evidence_conflict_count",
        "uncertainty_flags",
        "target_task",
        "decision_reason_codes",
        "selection_reason_codes",
        "activity_score",
        "amp_likeness_score",
        "mic_proxy",
        "hemolysis_risk",
        "toxicity_risk",
        "safety_score",
        "selectivity_proxy",
        "half_life_proxy",
        "protease_vulnerability",
        "stability_score",
        "solubility_proxy",
        "aggregation_proxy",
        "developability_score",
        "length",
        "net_charge",
        "gravy",
        "hydrophobic_moment",
        "nearest_apd_hit",
        "nearest_dbaasp_hit",
        "nearest_identity",
        "novelty_score",
        "novelty_adjusted_score",
        "novelty_confidence_factor",
        "evidence_score",
        "uncertainty_score",
        "consistency_penalty",
        "overall_triage_score",
        "cluster_id",
        "cluster_role",
        "cluster_anchor_seq_id",
        "cluster_selected_seq_ids",
        "cluster_backup_seq_ids",
        "local_rank_explanation",
        "replacement_if_removed",
        "tier",
        "major_risk",
        "decision_explanation",
        "wetlab_note",
    ]
    card_columns.extend([col for col in formulation_columns if col in cards.columns and col not in card_columns])
    cards[card_columns].to_csv(cards_path, index=False)
    backup_export_columns = [
        "backup_priority_rank",
        "seq_id",
        "tier",
        "confidence_band",
        "activity_score",
        "safety_score",
        "selectivity_proxy",
        "stability_score",
        "developability_score",
        "novelty_adjusted_score",
        "evidence_score",
        "uncertainty_score",
        "overall_triage_score",
        "total_score",
        "cluster_id",
        "cluster_role",
        "cluster_anchor_seq_id",
        "why_not_selected",
        "promotion_trigger",
        "not_selected_reason_codes",
        "decision_explanation",
        "evidence_grade",
        "evidence_record_count",
        "uncertainty_flags",
        "human_review_required",
    ]
    if not cluster_summary_df.empty:
        cluster_summary_df.to_csv(cluster_summary_path, index=False)
    else:
        pd.DataFrame(
            columns=[
                "cluster_id",
                "cluster_size",
                "selected_count",
                "eligible_backup_count",
                "cluster_limit",
                "representative_seq_id",
                "representative_bucket",
                "representative_confidence_band",
                "representative_total_score",
                "representative_activity_score",
                "representative_safety_score",
                "representative_selectivity_proxy",
                "representative_novelty_adjusted_score",
                "selected_seq_ids",
                "backup_seq_ids",
                "cluster_action",
                "cluster_summary_note",
            ]
        ).to_csv(cluster_summary_path, index=False)
    if not backup_df.empty:
        backup_df[backup_export_columns].to_csv(backup_candidates_path, index=False)
    else:
        pd.DataFrame(columns=backup_export_columns).to_csv(backup_candidates_path, index=False)
    evidence_bundle.write_json(evidence_bundle_path)

    output_paths = {
        "master_table": master_path,
        "candidate_cards": cards_path,
        "cluster_summary": cluster_summary_path,
        "backup_candidates": backup_candidates_path,
        "batch_summary": batch_summary_path,
        "evidence_bundle": evidence_bundle_path,
    }
    human_review_paths = write_human_review_packet(
        output_dir=output_dir,
        master_df=df,
        cards_df=cards[card_columns].copy(),
        backup_df=backup_df[backup_export_columns].copy() if not backup_df.empty else pd.DataFrame(columns=backup_export_columns),
        batch_summary=batch_summary,
        evidence_eval=evidence_eval,
        output_paths=output_paths,
    )
    output_paths.update(human_review_paths)
    with batch_summary_path.open("w", encoding="utf-8") as handle:
        json.dump(batch_summary, handle, indent=2, ensure_ascii=False)
    manifest = build_run_manifest(
        input_path=input_path,
        output_dir=output_dir,
        config=config,
        config_path=effective_config_path,
        reference_path=reference_path,
        outputs=output_paths,
    )
    write_run_manifest(run_manifest_path, manifest)

    return {
        "master_table": master_path,
        "candidate_cards": cards_path,
        "cluster_summary": cluster_summary_path,
        "backup_candidates": backup_candidates_path,
        "batch_summary": batch_summary_path,
        "evidence_bundle": evidence_bundle_path,
        "human_review_packet_json": human_review_paths["human_review_packet_json"],
        "human_review_packet_md": human_review_paths["human_review_packet_md"],
        "run_manifest": run_manifest_path,
    }
