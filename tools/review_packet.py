#!/usr/bin/env python3
"""Everything an independent reviewer needs to check this project, in one command.

    python tools/review_packet.py
    python tools/review_packet.py --json packet.json

The review this is for asked for a final check of "data membership, frozen configuration,
metrics and artifact hashes" before any final evaluation. That check is worth more if it does
not depend on the person being checked assembling the evidence by hand each time, so this
assembles it: five sections, each of which either reconciles or names what does not.

What it does NOT do is pass judgement. It prints facts and the one-line question each fact
answers. A reviewer reads it; the script does not grade the project.

It reads no measurement value and opens no sealed reading. Section 1 works on identities
(observation ids, peptide sequences, component ids) exactly as
tools/audit_sealed_membership.py does, for the same reason: an audit of an exposure must not
become one.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "amp")]


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def membership() -> dict:
    """Section 1 -- which rows are where, and what has been looked at."""
    from amp.measure.observations import MIC, load_observations
    from amp.measure.splits import (CONFIRMATION, FROZEN_SEED, REGIONS,
                                    SIMILARITY_THRESHOLD, three_way)

    catalogue = ROOT / "data" / "amp_database" / "explorer" / "catalog.sqlite"
    if not catalogue.exists():
        return {"available": False,
                "reason": "the catalogue is not built; run tools/import_explorer_catalog.py"}
    observations = load_observations(MIC)
    frozen = three_way(observations, seed=FROZEN_SEED, threshold=SIMILARITY_THRESHOLD)
    out = {
        "available": True,
        "frozen_seed": FROZEN_SEED,
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "region_digest": frozen.region_digest,
        "counts": {region: dict(frozen.counts[region]) for region in REGIONS},
        "families": frozen.families,
        "components": frozen.components,
        "largest_component_share": round(frozen.largest_component_share, 4),
    }
    sealed = {o.observation_id for o in observations
              if frozen.region_of_peptide.get(o.sequence) == CONFIRMATION}
    out["sealed_observations"] = len(sealed)
    out["question"] = ("Do these digests match the ones every reported measurement was run "
                       "under, and is the confirmation region still what it claims to be? "
                       "tools/audit_sealed_membership.py --as-run answers the second: it is "
                       "not, and docs/claims_and_limits.md records that as REFUTED.")
    return out


def frozen_configuration() -> dict:
    """Section 2 -- the choices that are supposed to be frozen, and where they are written."""
    from amp.measure.baselines import TREATMENTS
    from amp.measure.observations import WET_LAB_MEASURED
    from amp.measure.splits import (DEFAULT_FRACTIONS, FROZEN_SEED, MANIFEST_SCHEMA,
                                    SIMILARITY_THRESHOLD)
    return {
        "partition_seed": FROZEN_SEED,
        "fractions": DEFAULT_FRACTIONS,
        "similarity_threshold": SIMILARITY_THRESHOLD,
        "manifest_schema": MANIFEST_SCHEMA,
        "default_tier": WET_LAB_MEASURED,
        "treatments": list(TREATMENTS),
        "question": ("Is every one of these the value the reported numbers were measured "
                     "under? A changed seed, threshold OR tier re-partitions the table, and "
                     "amp.measure.splits.resplit_within confines such a re-draw to the "
                     "frozen development pool for that reason."),
    }


def artifacts() -> dict:
    """Section 3 -- every card's artifact: present, hashed, and reconciled with the manifest."""
    assets = json.loads((ROOT / "ops" / "assets.json").read_text(encoding="utf-8"))
    listed = {entry["path"]: entry for group in assets["groups"].values()
              for entry in group.get("files", [])}
    rows = []
    for path in sorted((ROOT / "backend/amp/data/model_cards").glob("*.json")):
        card = json.loads(path.read_text(encoding="utf-8"))
        artifact = str(card.get("model_artifact") or "")
        record = {"card": path.name, "artifact": artifact,
                  "external_program": card.get("external_program") or None,
                  "built_by": card.get("built_by") or None}
        target = ROOT / artifact if artifact else None
        if not artifact:
            # Not every card describes a file. organism_model_decisions and
            # predictor_ensemble_proxy record decisions and a proxy, and the first version of
            # this script reported both as "nothing says how to obtain it" -- a reviewer sent
            # to chase two files that do not exist is worse served than one sent nowhere.
            record["status"] = "no artifact: this card records decisions, not a file"
        elif card.get("external_program"):
            record["status"] = "external program, obtained separately"
        elif target is not None and target.exists():
            record["status"] = "present"
            record["sha256"] = _sha256(target)
            record["bytes"] = target.stat().st_size
            entry = listed.get(artifact)
            if entry:
                same = entry.get("sha256") == record["sha256"]
                record["matches_assets_json"] = same
                if not same:
                    # Expected after a retrain and before the re-upload, and NOT a defect:
                    # ops/assets.json describes the published archive on purpose, because
                    # listing a file the archive does not have breaks the fetch for every
                    # model sorting after it. README.md has the standing list. What a
                    # reviewer needs is the consequence, which is why this is spelled out.
                    record["divergence"] = (
                        "the file on disk is NOT the file ops/assets.json pins, so a "
                        "reviewer who runs ops/fetch_assets.py gets a different artifact "
                        "from the one this card's numbers were measured on. fetch reports "
                        "`differs` and does not overwrite. Resolved only by re-publishing "
                        "the archive, which is the project owner's Zenodo account.")
            elif card.get("built_by"):
                record["matches_assets_json"] = "not listed; rebuilt by the named script"
            else:
                record["matches_assets_json"] = "not listed and no build script named"
        else:
            record["status"] = "absent"
            record["obtainable"] = ("listed in ops/assets.json" if artifact in listed
                                    else (f"rebuilt by {card['built_by']}"
                                          if card.get("built_by") else "NOTHING SAYS HOW"))
        rows.append(record)
    return {"cards": rows,
            "question": ("For each card: is the file the reviewer can obtain the file the "
                          "numbers were measured on? A sha256 that disagrees with "
                          "ops/assets.json means the archive and the repository have "
                          "diverged, which has happened here before.")}


def claims() -> dict:
    """Section 4 -- what is claimed, at what status, and what is NOT claimed."""
    from amp.evaluation.claims_and_limits import CLAIMS, STATUSES
    by_status: dict[str, list[str]] = {status: [] for status in STATUSES}
    for claim in CLAIMS:
        by_status[claim.status].append(claim.key)
    return {
        "total": len(CLAIMS),
        "by_status": {k: v for k, v in by_status.items() if v},
        "rendered": "docs/claims_and_limits.md",
        "question": ("Does every `measured` row name a script and a number, and does every "
                     "row's boundary say what a reader should not conclude? "
                     "`python tools/build_claims_and_limits.py --check` proves the rendered "
                     "document has not drifted from the register."),
    }


def regions_of_every_number() -> dict:
    """Section 5 -- the one sentence a reviewer should not have to hunt for."""
    return {
        "every_reported_number_is_from": "the development region",
        "why": ("The confirmation region was spent: a re-split under a changed seed, "
                "threshold or tier reassigned its members into regions that were then "
                "trained and scored on, five times, leaving 712 of 22,202 observations "
                "(3.2%) and 2 studies never exposed. Two studies cannot support a "
                "leave-one-study-out confirmation."),
        "wet_lab": "None. No figure in this project is this team's own bench measurement.",
        "question": ("Is any number anywhere in the submission presented as a confirmation "
                     "result or as a wet-lab result? Neither exists."),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--json", dest="json_path", default="",
                        help="also write the packet to this path")
    args = parser.parse_args()

    packet = {
        "1_data_membership": membership(),
        "2_frozen_configuration": frozen_configuration(),
        "3_artifacts": artifacts(),
        "4_claims": claims(),
        "5_what_region_every_number_is_from": regions_of_every_number(),
    }

    for name, section in packet.items():
        print(f"\n=== {name.replace('_', ' ')} ===")
        question = section.pop("question", "")
        print(json.dumps(section, indent=1, ensure_ascii=False))
        if question:
            print(f"\n  REVIEWER QUESTION: {question}")
        section["question"] = question

    absent = [row for row in packet["3_artifacts"]["cards"]
              if row.get("obtainable") == "NOTHING SAYS HOW"]
    mismatched = [row for row in packet["3_artifacts"]["cards"]
                  if row.get("matches_assets_json") is False]
    print("\n=== reconciliation ===")
    print(f"  cards whose artifact nothing can obtain: {len(absent)}  "
          f"(any of these is a defect)")
    for row in absent:
        print(f"    {row['card']} -> {row['artifact']}")
    print(f"  artifacts on disk that differ from ops/assets.json: {len(mismatched)}  "
          f"(expected between a retrain and a re-upload; see README.md)")
    for row in mismatched:
        print(f"    {row['card']} -> {row['artifact']}")
        print(f"      {row['divergence']}")

    if args.json_path:
        Path(args.json_path).write_text(json.dumps(packet, indent=1, ensure_ascii=False),
                                        encoding="utf-8")
        print(f"  wrote {args.json_path}")
    # Non-zero for a card nothing can obtain, which is a defect. A disk/manifest divergence
    # is not: it is the documented state between a retrain and a re-upload, and a script that
    # failed on it would be red for a reason the README already explains.
    return 1 if absent else 0


if __name__ == "__main__":
    raise SystemExit(main())
