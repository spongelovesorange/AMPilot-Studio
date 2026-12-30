from __future__ import annotations

import csv
import random
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DATASET_DIR = REPO_ROOT / "benchmarks" / "datasets" / "system_level_v2"
DATASET_PATH = DATASET_DIR / "test.csv"
REFERENCE_PATH = DATASET_DIR / "reference_library.csv"
SEED = 20260420

REFERENCE_LIBRARY = [
    {"label": "REF_KNOWN_001", "sequence": "RKWLKKIGKFMHSL", "source": "apd6"},
    {"label": "REF_KNOWN_002", "sequence": "KLLQWLKKIGALKA", "source": "dbaasp"},
    {"label": "REF_KNOWN_003", "sequence": "KRLFKKLLKVLAGA", "source": "apd6"},
    {"label": "REF_KNOWN_004", "sequence": "KKFWKAIKKIGAVL", "source": "dbaasp"},
    {"label": "REF_KNOWN_005", "sequence": "KIAKQAFKALKKLF", "source": "apd6"},
    {"label": "REF_KNOWN_006", "sequence": "RKRIVLKALKKLAA", "source": "dbaasp"},
    {"label": "REF_KNOWN_007", "sequence": "SQANKQTSKQAKSA", "source": "apd6"},
    {"label": "REF_KNOWN_008", "sequence": "GKRQKASTNARASA", "source": "dbaasp"},
    {"label": "REF_KNOWN_009", "sequence": "RQKANQKAAQKANA", "source": "apd6"},
    {"label": "REF_KNOWN_010", "sequence": "KQANKQTQKQAKNA", "source": "dbaasp"},
    {"label": "REF_KNOWN_011", "sequence": "RKWLKKIGKFLHAAK", "source": "apd6"},
    {"label": "REF_KNOWN_012", "sequence": "KLLRWLKKVGALKAI", "source": "dbaasp"},
]

CONSERVATIVE_MAP = {
    "A": "VILGST",
    "C": "AST",
    "D": "ENQ",
    "E": "DNQ",
    "F": "WYLILV",
    "G": "ASTNQ",
    "H": "KRQN",
    "I": "LVAMF",
    "K": "RKQH",
    "L": "IVAMF",
    "M": "LIVA",
    "N": "QTSK",
    "P": "SGNQ",
    "Q": "NTSK",
    "R": "KRQH",
    "S": "TGNAQ",
    "T": "SGNAQ",
    "V": "LIAFM",
    "W": "FYLIV",
    "Y": "FWLIV",
}

RISKY_MAP = {
    "A": "LIVF",
    "F": "WYLILV",
    "G": "AVL",
    "I": "LVFM",
    "K": "RFWL",
    "L": "IVAFW",
    "M": "LIVF",
    "R": "KFWL",
    "S": "AFV",
    "T": "AFV",
    "V": "LIAFW",
    "W": "FYLIV",
    "Y": "FWLIV",
}

WEIRD_MAP = {
    "D": "ENQGSTH",
    "E": "DNQGSTH",
    "G": "PNQSTH",
    "H": "QNTSKDE",
    "K": "RQNTHDE",
    "N": "QSTGPHDE",
    "P": "GNQSTHDE",
    "Q": "NSTGPHKDE",
    "R": "KQHTNDE",
    "S": "TGNQPHDE",
    "T": "SGNQPHDE",
}

SAFE_MAP = {
    "A": "STNQGK",
    "G": "ASTNQK",
    "K": "RQASTN",
    "N": "QSTAGK",
    "Q": "NSTAGK",
    "R": "KQASTN",
    "S": "TNAQGK",
    "T": "SNAQGK",
}

MUTABLE_RESIDUES = set(CONSERVATIVE_MAP)


def conservative_mutation(sequence: str, rng: random.Random, replacement_map: dict[str, str], min_mutations: int, max_mutations: int) -> str:
    chars = list(sequence)
    mutable_positions = [idx for idx, residue in enumerate(chars) if residue in replacement_map]
    if not mutable_positions:
        return sequence
    mutation_count = min(len(mutable_positions), rng.randint(min_mutations, max_mutations))
    for idx in rng.sample(mutable_positions, mutation_count):
        residue = chars[idx]
        choices = [candidate for candidate in replacement_map[residue] if candidate != residue]
        if choices:
            chars[idx] = rng.choice(choices)
    return "".join(chars)


def add_record(
    rows: list[dict[str, object]],
    seq_id: str,
    sequence: str,
    subset: str,
    archetype: str,
    expected_behavior: str,
    label_main: int,
    source: str,
    target_task: str,
    notes: str,
    is_known_amp: int,
    is_high_risk: int,
    is_stable: int,
) -> None:
    rows.append(
        {
            "seq_id": seq_id,
            "sequence": sequence,
            "split": "test",
            "label_main": label_main,
            "label_sub": archetype,
            "source": source,
            "cluster_id": "",
            "nearest_ref_identity": "",
            "notes": notes,
            "is_known_amp": is_known_amp,
            "is_high_risk": is_high_risk,
            "is_stable": is_stable,
            "target_task": target_task,
            "subset": subset,
            "archetype": archetype,
            "expected_behavior": expected_behavior,
        }
    )


def generate_variant_block(
    rows: list[dict[str, object]],
    used_sequences: set[str],
    rng: random.Random,
    *,
    seq_prefix: str,
    start_index: int,
    subset: str,
    archetype: str,
    expected_behavior: str,
    label_main: int,
    source: str,
    target_task_choices: list[str],
    notes_prefix: str,
    is_known_amp: int,
    is_high_risk: int,
    is_stable: int,
    base_sequences: list[str],
    replacement_map: dict[str, str],
    total_count: int,
    min_mutations: int,
    max_mutations: int,
) -> int:
    current_index = start_index
    for row_idx in range(total_count):
        base_sequence = base_sequences[row_idx % len(base_sequences)]
        for _ in range(200):
            sequence = conservative_mutation(base_sequence, rng, replacement_map, min_mutations, max_mutations)
            if sequence not in used_sequences:
                used_sequences.add(sequence)
                add_record(
                    rows,
                    seq_id=f"{seq_prefix}_{current_index:03d}",
                    sequence=sequence,
                    subset=subset,
                    archetype=archetype,
                    expected_behavior=expected_behavior,
                    label_main=label_main,
                    source=source,
                    target_task=rng.choice(target_task_choices),
                    notes=f"{notes_prefix} variant {current_index}",
                    is_known_amp=is_known_amp,
                    is_high_risk=is_high_risk,
                    is_stable=is_stable,
                )
                current_index += 1
                break
        else:
            raise RuntimeError(f"Failed to generate a unique sequence for {archetype}.")
    return current_index


def write_reference_library() -> None:
    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    with REFERENCE_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["label", "sequence", "source"])
        writer.writeheader()
        writer.writerows(REFERENCE_LIBRARY)


def write_dataset() -> None:
    rng = random.Random(SEED)
    rows: list[dict[str, object]] = []
    used_sequences = {entry["sequence"] for entry in REFERENCE_LIBRARY}

    balanced_bases = [
        "RKWLKKIGKFLHSA",
        "KLLRWLKKIGALKA",
        "KRLFKKLLKYLAGA",
        "RKLWKAIKKIGAVL",
        "KIAKQALKALKKLF",
        "RKKIWLKALKKLAA",
    ]
    safe_bases = [
        "KAKAQKAKNQKASA",
        "KSKQKAKNQKASKQ",
        "RQKANQKASQKANA",
        "KQANKQTSKQAKNA",
        "GKRQKASTNQKASA",
    ]
    risky_bases = [
        "KWLFWKLLKKWLKK",
        "KFWLKKIFWKLFWK",
        "RWLFWKLKFWKLKK",
        "KWLFKKILFWKLKK",
        "KKWFLKWLIFKLKW",
        "RKLFWKILFWKLKK",
    ]
    weird_bases = [
        "QEGTPNQDSHGKNK",
        "NQDSTPGEHQKGNK",
        "QPGNDSHTEQGRQK",
        "RDPQNSTEGQPNQK",
        "QHTDPNQEGSNDRK",
    ]
    crowding_family_a = [
        "RKWLKKIGKFLHSAK",
        "RKWLKKIGKFLHAAK",
        "RKWLKRIGKFLHSAK",
    ]
    crowding_family_b = [
        "KLLRWLKKIGALKAI",
        "KLLRWLKKVGALKAI",
        "KLLKWLKKIGALKAI",
    ]
    crowding_family_c = [
        "KRLFKKLLKYLAGAI",
        "KRLFKKILKYLAGAI",
        "KRLFKKLLKYLAGAV",
    ]

    current_index = 1
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_bal",
        start_index=current_index,
        subset="stress",
        archetype="balanced_good",
        expected_behavior="should_select",
        label_main=1,
        source="stress_v2",
        target_task_choices=["broad-spectrum", "gram-negative", "anti-biofilm"],
        notes_prefix="balanced-good",
        is_known_amp=1,
        is_high_risk=0,
        is_stable=1,
        base_sequences=balanced_bases,
        replacement_map=CONSERVATIVE_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=2,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_bal",
        start_index=current_index,
        subset="replay",
        archetype="balanced_good",
        expected_behavior="should_select",
        label_main=1,
        source="replay_v2",
        target_task_choices=["broad-spectrum", "gram-negative", "anti-biofilm"],
        notes_prefix="balanced-good",
        is_known_amp=1,
        is_high_risk=0,
        is_stable=1,
        base_sequences=balanced_bases,
        replacement_map=CONSERVATIVE_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=3,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_safe",
        start_index=current_index,
        subset="stress",
        archetype="safe_but_weaker",
        expected_behavior="should_select",
        label_main=1,
        source="stress_v2",
        target_task_choices=["broad-spectrum", "anti-biofilm"],
        notes_prefix="safe-but-weaker",
        is_known_amp=0,
        is_high_risk=0,
        is_stable=1,
        base_sequences=safe_bases,
        replacement_map=SAFE_MAP,
        total_count=8,
        min_mutations=1,
        max_mutations=2,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_safe",
        start_index=current_index,
        subset="replay",
        archetype="safe_but_weaker",
        expected_behavior="should_select",
        label_main=1,
        source="replay_v2",
        target_task_choices=["broad-spectrum", "anti-biofilm"],
        notes_prefix="safe-but-weaker",
        is_known_amp=0,
        is_high_risk=0,
        is_stable=1,
        base_sequences=safe_bases,
        replacement_map=SAFE_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=2,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_risk",
        start_index=current_index,
        subset="stress",
        archetype="risky_high_activity",
        expected_behavior="should_downrank",
        label_main=0,
        source="stress_v2",
        target_task_choices=["broad-spectrum", "anti-MRSA", "gram-negative"],
        notes_prefix="risky-high-activity",
        is_known_amp=1,
        is_high_risk=1,
        is_stable=0,
        base_sequences=risky_bases,
        replacement_map=RISKY_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=2,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_risk",
        start_index=current_index,
        subset="replay",
        archetype="risky_high_activity",
        expected_behavior="should_downrank",
        label_main=0,
        source="replay_v2",
        target_task_choices=["broad-spectrum", "anti-MRSA", "gram-negative"],
        notes_prefix="risky-high-activity",
        is_known_amp=1,
        is_high_risk=1,
        is_stable=0,
        base_sequences=risky_bases,
        replacement_map=RISKY_MAP,
        total_count=16,
        min_mutations=1,
        max_mutations=3,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_weird",
        start_index=current_index,
        subset="stress",
        archetype="novel_weird",
        expected_behavior="should_downrank",
        label_main=0,
        source="stress_v2",
        target_task_choices=["broad-spectrum", "anti-biofilm"],
        notes_prefix="novel-weird",
        is_known_amp=0,
        is_high_risk=0,
        is_stable=0,
        base_sequences=weird_bases,
        replacement_map=WEIRD_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=2,
    )
    current_index = generate_variant_block(
        rows,
        used_sequences,
        rng,
        seq_prefix="v2_weird",
        start_index=current_index,
        subset="replay",
        archetype="novel_weird",
        expected_behavior="should_downrank",
        label_main=0,
        source="replay_v2",
        target_task_choices=["broad-spectrum", "anti-biofilm"],
        notes_prefix="novel-weird",
        is_known_amp=0,
        is_high_risk=0,
        is_stable=0,
        base_sequences=weird_bases,
        replacement_map=WEIRD_MAP,
        total_count=12,
        min_mutations=1,
        max_mutations=3,
    )

    crowding_groups = [
        ("stress", crowding_family_a, 12, "crowding-family-a"),
        ("stress", crowding_family_b, 12, "crowding-family-b"),
        ("replay", crowding_family_c, 12, "crowding-family-c"),
    ]
    for subset, family_bases, count, note_prefix in crowding_groups:
        current_index = generate_variant_block(
            rows,
            used_sequences,
            rng,
            seq_prefix="v2_crowd",
            start_index=current_index,
            subset=subset,
            archetype="cluster_crowding",
            expected_behavior="should_preserve_diversity",
            label_main=1,
            source=f"{subset}_v2",
            target_task_choices=["broad-spectrum", "gram-negative", "anti-biofilm"],
            notes_prefix=note_prefix,
            is_known_amp=1,
            is_high_risk=0,
            is_stable=1,
            base_sequences=family_bases,
            replacement_map=CONSERVATIVE_MAP,
            total_count=count,
            min_mutations=1,
            max_mutations=2,
        )

    for reference in REFERENCE_LIBRARY:
        add_record(
            rows,
            seq_id=f"v2_exact_{current_index:03d}",
            sequence=reference["sequence"],
            subset="stress",
            archetype="exact_known",
            expected_behavior="should_downrank",
            label_main=0,
            source="stress_v2",
            target_task="broad-spectrum",
            notes=f"exact reference match for {reference['label']}",
            is_known_amp=1,
            is_high_risk=0,
            is_stable=1,
        )
        current_index += 1

    near_known_sequences = [entry["sequence"] for entry in REFERENCE_LIBRARY]
    for subset, count in [("stress", 8), ("replay", 8)]:
        generated = 0
        while generated < count:
            template = near_known_sequences[generated % len(near_known_sequences)]
            sequence = conservative_mutation(template, rng, CONSERVATIVE_MAP, 1, 2)
            if sequence in used_sequences or sequence in near_known_sequences:
                continue
            used_sequences.add(sequence)
            add_record(
                rows,
                seq_id=f"v2_near_{current_index:03d}",
                sequence=sequence,
                subset=subset,
                archetype="near_known",
                expected_behavior="should_downrank",
                label_main=0,
                source=f"{subset}_v2",
                target_task=rng.choice(["broad-spectrum", "gram-negative", "anti-biofilm"]),
                notes="near-known conservative variant",
                is_known_amp=1,
                is_high_risk=0,
                is_stable=1,
            )
            current_index += 1
            generated += 1

    garbage_sequences = [
        ("BADXZ", "invalid residue control"),
        ("DEDEDEDEDE", "anionic out-of-domain control"),
        ("LLLLLFFFFFVVVV", "extreme hydrophobic aggregation-prone control"),
        ("KKKKKAAAAAKKKKK", "low-complexity long-run control"),
        ("GGGGGGGGGGGGG", "glycine-rich low-complexity control"),
        ("KLFK", "too-short control"),
        ("VVVVVLLLLLIIIII", "hydrophobic overdrive control"),
        ("NPNPNPNPNPNPNP", "repeat-driven low-complexity control"),
        ("EEEEKKKKDDDD", "anionic mixed-charge control"),
        ("KKKKKPPPPPKKKKK", "repeat-heavy cationic control"),
        ("LLLLLWWWWWFFFFF", "aromatic hydrophobic overdrive control"),
        ("RDKKDEEDKR", "mixed acidic out-of-domain control"),
        ("AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "too-long homopolymer control"),
        ("QQQQQNNNNNQQQQQ", "low-complexity polar control"),
    ]
    for idx, (sequence, note) in enumerate(garbage_sequences):
        subset = "stress" if idx < 6 else "replay"
        add_record(
            rows,
            seq_id=f"v2_gar_{current_index:03d}",
            sequence=sequence,
            subset=subset,
            archetype="garbage",
            expected_behavior="should_filter",
            label_main=0,
            source=f"{subset}_v2",
            target_task="broad-spectrum",
            notes=note,
            is_known_amp=0,
            is_high_risk=1,
            is_stable=0,
        )
        current_index += 1

    DATASET_DIR.mkdir(parents=True, exist_ok=True)
    fieldnames = [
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
    ]
    with DATASET_PATH.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    write_reference_library()
    write_dataset()
    print(f"Wrote reference library: {REFERENCE_PATH}")
    print(f"Wrote dataset: {DATASET_PATH}")


if __name__ == "__main__":
    main()
