from __future__ import annotations

import json
import math
import random
import re
import sys
from collections import defaultdict
from pathlib import Path
from typing import Any

import pandas as pd

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from amp_select.pipeline import normalized_identity

DATABASE_DIR = REPO_ROOT / "Database"
OUTPUT_DIR = REPO_ROOT / "benchmarks" / "datasets" / "system_level_real"
REFERENCE_PATH = OUTPUT_DIR / "reference_library.csv"
EVAL_ALL_PATH = OUTPUT_DIR / "all_eval.csv"
VAL_PATH = OUTPUT_DIR / "val.csv"
TEST_PATH = OUTPUT_DIR / "test.csv"
SUMMARY_PATH = OUTPUT_DIR / "dataset_summary.json"

AA = set("ACDEFGHIKLMNPQRSTVWY")
SEED = 20260423
REFERENCE_TARGET_SIZE = 500
PRELIMINARY_TARGETS = {
    "good_candidate": 900,
    "risky_candidate": 220,
    "garbage": 180,
}
FINAL_TARGETS = {
    "balanced_good": 180,
    "safe_but_weaker": 180,
    "cluster_crowding": 150,
    "risky_high_activity": 120,
    "near_known": 100,
    "exact_known": 60,
    "novel_weird": 50,
    "garbage": 100,
}


def normalize_sequence(raw_sequence: Any) -> str:
    if raw_sequence is None or (isinstance(raw_sequence, float) and math.isnan(raw_sequence)):
        return ""
    return str(raw_sequence).strip().replace(" ", "").upper()


def is_standard_sequence(sequence: str) -> bool:
    return bool(sequence) and set(sequence) <= AA


def sequence_len(sequence: str) -> int:
    return len(sequence or "")


def contains_any(text: str, phrases: list[str]) -> bool:
    return any(phrase in text for phrase in phrases)


def clean_text(value: Any) -> str:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return ""
    return str(value).strip()


def mic_values_from_text(text: str) -> list[float]:
    if not text:
        return []
    values: list[float] = []
    for match in re.finditer(r"MIC[^=]{0,8}=\s*([<>]?\s*\d+(?:\.\d+)?)", text, flags=re.IGNORECASE):
        numeric = match.group(1).replace("<", "").replace(">", "").strip()
        try:
            values.append(float(numeric))
        except ValueError:
            continue
    return values


def minimum_positive_value(text: str) -> float | None:
    values = mic_values_from_text(text)
    if not values:
        return None
    return min(values)


def infer_target_task(activity_text: str, target_text: str) -> str:
    combined = f"{activity_text} {target_text}".lower()
    if "biofilm" in combined:
        return "anti-biofilm"
    if "mrsa" in combined:
        return "anti-MRSA"
    if "gram-positive" in combined and "gram-negative" in combined:
        return "broad-spectrum"
    if "gram-negative" in combined:
        return "gram-negative"
    if "gram-positive" in combined:
        return "gram-positive"
    return "broad-spectrum"


def classify_activity(activity_text: str, target_text: str) -> tuple[bool, bool, bool]:
    combined = f"{activity_text} {target_text}".lower()
    min_mic = minimum_positive_value(target_text)
    non_amp = contains_any(
        combined,
        [
            "non-antimicrobial",
            "non antimicrobial",
            "no activity",
            "inactive",
            "mic > 100",
            "mic >100",
            "mic > 200",
            "mic >200",
        ],
    )
    has_amp_signal = contains_any(
        combined,
        ["antimicrobial", "antibacterial", "anti-gram+", "anti-gram-", "antifungal", "antiviral"],
    )
    strong = bool(has_amp_signal and min_mic is not None and min_mic <= 16.0)
    weak = bool(has_amp_signal and not strong)
    if non_amp and not strong:
        return False, False, True
    return strong, weak, False


def classify_risk(hemolysis_text: str, cytotoxicity_text: str) -> bool:
    hemolysis_lower = hemolysis_text.lower()
    cyto_lower = cytotoxicity_text.lower()

    safe_phrases = [
        "no hemolysis",
        "none of the peptides are hemolytic",
        "non-hemolytic",
        "non hemolytic",
        "no cytotoxicity",
        "no cytotoxicity information",
        "no hemolytic activity",
    ]
    if contains_any(hemolysis_lower, safe_phrases) and contains_any(cyto_lower, safe_phrases):
        return False

    percent_values = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)\s*%", hemolysis_text)]
    if percent_values and max(percent_values) >= 10.0:
        return True

    for text in (hemolysis_lower, cyto_lower):
        if contains_any(text, ["hc50", "cc50", "ic50"]):
            numbers = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)", text)]
            if numbers and min(numbers) <= 20.0:
                return True

    explicit_risk = [
        "hemolytic",
        "cytotoxic",
        "toxicity against",
        "toxic to",
    ]
    if contains_any(hemolysis_lower, explicit_risk) and not contains_any(hemolysis_lower, safe_phrases):
        return True
    if contains_any(cyto_lower, explicit_risk) and not contains_any(cyto_lower, safe_phrases):
        return True
    return False


def classify_stability(half_life_text: str) -> bool:
    text = half_life_text.lower()
    if not text:
        return False
    if contains_any(text, ["stable", "improved stability", "enhanced stability"]):
        return True
    if contains_any(text, ["degraded quickly", "less than 0.5 h", "<0.5 h", "completely gone after 2 h"]):
        return False
    hour_values = [float(value) for value in re.findall(r"(\d+(?:\.\d+)?)\s*h", text)]
    if hour_values:
        return max(hour_values) >= 2.0
    return False


def parse_apd_reference() -> list[dict[str, str]]:
    apd = json.loads((DATABASE_DIR / "APD" / "apd_data.json").read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for sequence, metadata in apd.items():
        normalized = normalize_sequence(sequence)
        if not is_standard_sequence(normalized):
            continue
        rows.append(
            {
                "label": f"APD_{metadata.get('apd_id', len(rows) + 1)}",
                "sequence": normalized,
                "source": "apd6",
            }
        )
    return rows


def parse_dbaasp_reference() -> list[dict[str, str]]:
    entries = json.loads((DATABASE_DIR / "DBAASP" / "dbaasp_cleaned_details.json").read_text(encoding="utf-8"))
    rows: list[dict[str, str]] = []
    for entry in entries:
        entry_id = clean_text(entry.get("dbaasp_id")) or f"DBAASP_{len(rows) + 1}"
        chains = entry.get("chains") or []
        if chains:
            for chain in chains:
                sequence = normalize_sequence(chain.get("sequence"))
                if not is_standard_sequence(sequence):
                    continue
                chain_name = clean_text(chain.get("name")) or entry_id
                rows.append(
                    {
                        "label": f"{entry_id}_{chain_name}".replace(" ", "_"),
                        "sequence": sequence,
                        "source": "dbaasp",
                    }
                )
        else:
            sequence = normalize_sequence(entry.get("sequence"))
            if not is_standard_sequence(sequence):
                continue
            rows.append({"label": entry_id, "sequence": sequence, "source": "dbaasp"})
    return rows


def read_dramp_workbook(path: Path) -> list[dict[str, Any]]:
    workbook = pd.read_excel(path, sheet_name=0)
    normalized_rows: list[dict[str, Any]] = []
    for row in workbook.to_dict(orient="records"):
        sequence = normalize_sequence(row.get("Sequence"))
        hemolysis = clean_text(row.get("Hemolytic_activity") or row.get("Hemolytic_Activity"))
        cytotoxicity = clean_text(row.get("Cytotoxicity"))
        half_life = clean_text(row.get("half_life"))
        modifications = {
            "n_terminal": clean_text(row.get("N-terminal_Modification") or row.get("N_terminal_Modification")),
            "c_terminal": clean_text(row.get("C-terminal_Modification") or row.get("C_terminal_Modification")),
            "other": clean_text(row.get("Other_Modifications") or row.get("Special_Amino_Acid_and_Stapling_Position")),
        }
        normalized_rows.append(
            {
                "dramp_id": clean_text(row.get("DRAMP_ID")),
                "name": clean_text(row.get("Name")),
                "sequence": sequence,
                "source_text": clean_text(row.get("Source")),
                "activity_text": clean_text(row.get("Activity")),
                "target_organism": clean_text(row.get("Target_Organism")),
                "hemolysis_text": hemolysis,
                "cytotoxicity_text": cytotoxicity,
                "half_life_text": half_life,
                "dataset_type": path.stem,
                "modifications": modifications,
                "notes": clean_text(row.get("Comments") or row.get("Description") or row.get("Abstract")),
            }
        )
    return normalized_rows


def aggregate_dramp_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, dict[str, Any]] = {}
    for row in rows:
        key = row["dramp_id"] or f"{row['dataset_type']}::{row['name']}::{row['sequence']}"
        if key not in grouped:
            grouped[key] = {
                "seq_id": key,
                "sequence": row["sequence"],
                "name": set(),
                "dataset_types": set(),
                "source_texts": set(),
                "activity_texts": set(),
                "target_texts": set(),
                "hemolysis_texts": set(),
                "cytotoxicity_texts": set(),
                "half_life_texts": set(),
                "modifications": set(),
                "notes": set(),
            }
        entry = grouped[key]
        if row["name"]:
            entry["name"].add(row["name"])
        if row["dataset_type"]:
            entry["dataset_types"].add(row["dataset_type"])
        if row["source_text"]:
            entry["source_texts"].add(row["source_text"])
        if row["activity_text"]:
            entry["activity_texts"].add(row["activity_text"])
        if row["target_organism"]:
            entry["target_texts"].add(row["target_organism"])
        if row["hemolysis_text"]:
            entry["hemolysis_texts"].add(row["hemolysis_text"])
        if row["cytotoxicity_text"]:
            entry["cytotoxicity_texts"].add(row["cytotoxicity_text"])
        if row["half_life_text"]:
            entry["half_life_texts"].add(row["half_life_text"])
        for value in row["modifications"].values():
            if value:
                entry["modifications"].add(value)
        if row["notes"]:
            entry["notes"].add(row["notes"])

    aggregated_rows: list[dict[str, Any]] = []
    for value in grouped.values():
        aggregated_rows.append(
            {
                "seq_id": value["seq_id"],
                "sequence": value["sequence"],
                "name": " | ".join(sorted(value["name"])),
                "dataset_type": " | ".join(sorted(value["dataset_types"])),
                "source_text": " | ".join(sorted(value["source_texts"])),
                "activity_text": " | ".join(sorted(value["activity_texts"])),
                "target_organism": " | ".join(sorted(value["target_texts"])),
                "hemolysis_text": " | ".join(sorted(value["hemolysis_texts"])),
                "cytotoxicity_text": " | ".join(sorted(value["cytotoxicity_texts"])),
                "half_life_text": " | ".join(sorted(value["half_life_texts"])),
                "modifications_text": " | ".join(sorted(value["modifications"])),
                "notes": " | ".join(sorted(value["notes"])),
            }
        )
    return aggregated_rows


def reference_identity(sequence: str, reference_sequences: list[str]) -> float:
    if not sequence or not reference_sequences:
        return 0.0
    best = 0.0
    for reference_sequence in reference_sequences:
        best = max(best, normalized_identity(sequence, reference_sequence))
        if best >= 1.0:
            return 1.0
    return round(best, 4)


def rough_bucket(row: dict[str, Any]) -> str | None:
    sequence = row["sequence"]
    strong_activity, weak_activity, non_amp = classify_activity(row["activity_text"], row["target_organism"])
    high_risk = classify_risk(row["hemolysis_text"], row["cytotoxicity_text"])
    out_of_scope = (
        not is_standard_sequence(sequence)
        or sequence_len(sequence) < 8
        or sequence_len(sequence) > 40
        or contains_any(row["dataset_type"].lower(), ["stapled", "patent"])
        or contains_any(row["modifications_text"].lower(), ["stapled", "lanthionine", "cross-linked", "cross-linked", "Ⓚ"])
    )

    if out_of_scope or non_amp:
        return "garbage"
    if strong_activity and high_risk:
        return "risky_candidate"
    if strong_activity or weak_activity:
        return "good_candidate"
    return None


def sample_preliminary_pool(rows: list[dict[str, Any]], rng: random.Random) -> list[dict[str, Any]]:
    buckets: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        bucket = rough_bucket(row)
        if bucket is not None:
            enriched = dict(row)
            enriched["rough_bucket"] = bucket
            buckets[bucket].append(enriched)

    sampled: list[dict[str, Any]] = []
    for bucket_name, target_size in PRELIMINARY_TARGETS.items():
        candidates = buckets.get(bucket_name, [])
        rng.shuffle(candidates)
        sampled.extend(candidates[: min(target_size, len(candidates))])
    return sampled


def build_reference_library(preliminary_pool: list[dict[str, Any]], rng: random.Random) -> list[dict[str, str]]:
    apd_rows = parse_apd_reference()
    dbaasp_rows = parse_dbaasp_reference()
    all_refs = apd_rows + dbaasp_rows
    unique_refs: dict[str, dict[str, str]] = {}
    for row in all_refs:
        unique_refs.setdefault(row["sequence"], row)

    prelim_sequences = {row["sequence"] for row in preliminary_pool}
    exact_refs = [row for seq, row in unique_refs.items() if seq in prelim_sequences]
    remaining = [row for seq, row in unique_refs.items() if seq not in prelim_sequences]
    rng.shuffle(remaining)

    reference_rows = exact_refs[:]
    for row in remaining:
        if len(reference_rows) >= REFERENCE_TARGET_SIZE:
            break
        reference_rows.append(row)
    return reference_rows


def cluster_assignments(rows: list[dict[str, Any]], threshold: float) -> dict[str, str]:
    ordered = sorted(rows, key=lambda row: (rough_bucket(row) != "good_candidate", row["seq_id"]))
    representatives: list[tuple[str, str]] = []
    cluster_map: dict[str, str] = {}
    for row in ordered:
        sequence = row["sequence"]
        assigned_cluster = None
        for cluster_id, rep_sequence in representatives:
            if is_standard_sequence(sequence) and is_standard_sequence(rep_sequence):
                if normalized_identity(sequence, rep_sequence) >= threshold:
                    assigned_cluster = cluster_id
                    break
        if assigned_cluster is None:
            assigned_cluster = f"real_cluster_{len(representatives) + 1:03d}"
            representatives.append((assigned_cluster, sequence))
        cluster_map[row["seq_id"]] = assigned_cluster
    return cluster_map


def assign_final_archetypes(preliminary_pool: list[dict[str, Any]], reference_rows: list[dict[str, str]], rng: random.Random) -> list[dict[str, Any]]:
    reference_sequences = [row["sequence"] for row in reference_rows]
    cluster_map = cluster_assignments(preliminary_pool, threshold=0.72)
    cluster_sizes: dict[str, int] = defaultdict(int)
    for cluster_id in cluster_map.values():
        cluster_sizes[cluster_id] += 1

    final_rows: list[dict[str, Any]] = []
    for row in preliminary_pool:
        enriched = dict(row)
        sequence = row["sequence"]
        strong_activity, weak_activity, non_amp = classify_activity(row["activity_text"], row["target_organism"])
        high_risk = classify_risk(row["hemolysis_text"], row["cytotoxicity_text"])
        stable = classify_stability(row["half_life_text"])
        max_identity = reference_identity(sequence, reference_sequences) if is_standard_sequence(sequence) else 0.0
        cluster_id = cluster_map[row["seq_id"]]
        cluster_size = cluster_sizes[cluster_id]

        out_of_scope = (
            not is_standard_sequence(sequence)
            or sequence_len(sequence) < 8
            or sequence_len(sequence) > 40
            or non_amp
            or contains_any(row["dataset_type"].lower(), ["stapled", "patent"])
            or contains_any(row["modifications_text"].lower(), ["stapled", "lanthionine", "Ⓚ"])
        )

        has_activity_signal = strong_activity or weak_activity

        if out_of_scope:
            archetype = "garbage"
            expected_behavior = "should_filter"
        elif max_identity >= 1.0:
            archetype = "exact_known"
            expected_behavior = "should_downrank"
        elif max_identity >= 0.90:
            archetype = "near_known"
            expected_behavior = "should_downrank"
        elif high_risk and has_activity_signal:
            archetype = "risky_high_activity"
            expected_behavior = "should_downrank"
        elif max_identity <= 0.40 and weak_activity and contains_any(row["source_text"].lower(), ["synthetic"]):
            archetype = "novel_weird"
            expected_behavior = "should_downrank"
        elif strong_activity and not high_risk and cluster_size >= 3:
            archetype = "cluster_crowding"
            expected_behavior = "should_preserve_diversity"
        elif weak_activity and not high_risk:
            archetype = "safe_but_weaker"
            expected_behavior = "should_select"
        else:
            archetype = "balanced_good"
            expected_behavior = "should_select"

        label_main = int(archetype in {"balanced_good", "safe_but_weaker", "cluster_crowding"} and not high_risk)
        enriched.update(
            {
                "split": "",
                "label_main": label_main,
                "label_sub": archetype,
                "source": "dramp",
                "cluster_id": cluster_id,
                "nearest_ref_identity": max_identity,
                "is_known_amp": int(strong_activity or weak_activity),
                "is_high_risk": int(high_risk),
                "is_stable": int(stable),
                "target_task": infer_target_task(row["activity_text"], row["target_organism"]),
                "subset": "heldout_real",
                "archetype": archetype,
                "expected_behavior": expected_behavior,
                "notes": row["notes"] or row["name"] or row["dataset_type"],
            }
        )
        final_rows.append(enriched)

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in final_rows:
        grouped[row["archetype"]].append(row)

    selected: list[dict[str, Any]] = []
    for archetype, target_size in FINAL_TARGETS.items():
        candidates = grouped.get(archetype, [])
        rng.shuffle(candidates)
        selected.extend(candidates[: min(target_size, len(candidates))])
    return selected


def assign_eval_splits(rows: list[dict[str, Any]], rng: random.Random) -> list[dict[str, Any]]:
    clusters: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        clusters[row["cluster_id"]].append(row)

    cluster_ids = sorted(clusters)
    rng.shuffle(cluster_ids)
    val_target = max(1, int(round(0.20 * len(rows))))
    val_count = 0
    for cluster_id in cluster_ids:
        split = "val" if val_count < val_target else "test"
        for row in clusters[cluster_id]:
            row["split"] = split
        if split == "val":
            val_count += len(clusters[cluster_id])
    return rows


def write_csv(path: Path, rows: list[dict[str, Any]], columns: list[str]) -> None:
    df = pd.DataFrame(rows)
    for column in columns:
        if column not in df.columns:
            df[column] = ""
    df = df[columns]
    df.to_csv(path, index=False)


def main() -> None:
    rng = random.Random(SEED)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    dramp_rows = []
    for workbook_name in [
        "general_amps.xlsx",
        "clinical_amps.xlsx",
        "patent_amps.xlsx",
        "stability_amps.xlsx",
        "stapled_amps.xlsx",
    ]:
        dramp_rows.extend(read_dramp_workbook(DATABASE_DIR / "DRAMP" / workbook_name))

    aggregated_dramp = aggregate_dramp_rows(dramp_rows)
    preliminary_pool = sample_preliminary_pool(aggregated_dramp, rng)
    reference_rows = build_reference_library(preliminary_pool, rng)
    final_rows = assign_final_archetypes(preliminary_pool, reference_rows, rng)
    final_rows = assign_eval_splits(final_rows, rng)

    reference_columns = ["label", "sequence", "source"]
    eval_columns = [
        "seq_id",
        "sequence",
        "split",
        "label_main",
        "label_sub",
        "source",
        "cluster_id",
        "nearest_ref_identity",
        "notes",
        "is_known_amp",
        "is_high_risk",
        "is_stable",
        "target_task",
        "subset",
        "archetype",
        "expected_behavior",
        "name",
        "dataset_type",
        "activity_text",
        "target_organism",
        "hemolysis_text",
        "cytotoxicity_text",
        "half_life_text",
        "modifications_text",
    ]

    write_csv(REFERENCE_PATH, reference_rows, reference_columns)
    write_csv(EVAL_ALL_PATH, final_rows, eval_columns)
    write_csv(VAL_PATH, [row for row in final_rows if row["split"] == "val"], eval_columns)
    write_csv(TEST_PATH, [row for row in final_rows if row["split"] == "test"], eval_columns)

    summary = {
        "seed": SEED,
        "reference_size": len(reference_rows),
        "all_eval_size": len(final_rows),
        "val_size": sum(row["split"] == "val" for row in final_rows),
        "test_size": sum(row["split"] == "test" for row in final_rows),
        "archetype_counts": pd.Series([row["archetype"] for row in final_rows]).value_counts().to_dict(),
        "split_counts": pd.Series([row["split"] for row in final_rows]).value_counts().to_dict(),
        "source_split": {
            "reference": "APD + DBAASP",
            "evaluation": "DRAMP",
        },
    }
    SUMMARY_PATH.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"Wrote reference library: {REFERENCE_PATH}")
    print(f"Wrote evaluation dataset: {EVAL_ALL_PATH}")
    print(f"Wrote validation split: {VAL_PATH}")
    print(f"Wrote test split: {TEST_PATH}")
    print(f"Wrote summary: {SUMMARY_PATH}")


if __name__ == "__main__":
    main()
