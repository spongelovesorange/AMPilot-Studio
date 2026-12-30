"""Export protected split identities and a scoped calibration inventory (no outcome labels)."""
from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import math
import statistics
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from amp.measure.observations import EXACT, MIC, WET_LAB_MEASURED, load_observations
from amp.measure.splits import CALIBRATION, DEVELOPMENT, FROZEN_SEED, resplit_within, three_way
from amp.measure.service import Bundle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    rows = load_observations(MIC, wet_lab_status=WET_LAB_MEASURED)
    frozen = three_way(rows)
    protected = {s for s, region in frozen.region_of_peptide.items() if region != DEVELOPMENT}
    reports = []
    for seed, threshold in [(11, .8), (22, .8), (33, .8), (FROZEN_SEED, .7999)]:
        pool, split, counts = resplit_within(rows, seed=seed, threshold=threshold, canonical=rows)
        assert not ({o.sequence for o in pool} & protected)
        filename = f"protected-{seed}-{threshold}.csv.gz"
        # Archive observation identities and assignment, never measurement values.
        with gzip.open(args.output / filename, "wt", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(["observation_id", "region", "component"])
            writer.writerows((o.observation_id, split.region(o), split.component_of_peptide[o.sequence])
                             for o in sorted(pool, key=lambda o: o.observation_id))
        reports.append({"seed": seed, "threshold": threshold, "protection": counts,
                        "frozen_calibration_or_confirmation_overlap": 0,
                        "manifest": split.manifest(), "membership_file": filename})
    cards = []
    for path in sorted((ROOT / "backend/amp/data/model_cards").glob("*.json")):
        card = json.loads(path.read_text())
        artifact = ROOT / card.get("model_artifact", "__absent__")
        cards.append({"card": path.name, "calibration_status": card.get("calibration_status", "not_declared"),
                      "calibration": card.get("calibration"), "provenance": card.get("validation_provenance"),
                      "artifact": card.get("model_artifact"), "artifact_exists": artifact.is_file(),
                      "artifact_sha256": hashlib.sha256(artifact.read_bytes()).hexdigest() if artifact.is_file() else None})
    bundle = Bundle.load()
    calibration = [o for o in frozen.select(rows, CALIBRATION) if o.channel == EXACT]
    raw = list(map(float, bundle.base.raw(calibration)))
    truth = [math.log2(o.value_um) for o in calibration]
    mx, my = statistics.mean(raw), statistics.mean(truth)
    slope = sum((x-mx)*(y-my) for x, y in zip(raw, truth)) / sum((x-mx)**2 for x in raw)
    intercept = my - slope * mx
    sd = max(1e-3, math.sqrt(statistics.mean((y-intercept-slope*x)**2 for x, y in zip(raw, truth))))
    recomputed = {"slope": slope, "intercept": intercept, "sd": sd}
    assert len(calibration) == bundle.base.calibration_rows
    assert all(math.isclose(value, getattr(bundle.base, key), abs_tol=1e-8)
               for key, value in recomputed.items())
    assert frozen.region_digest == bundle.manifest["split"]["region_observation_digest"]
    payload = {"scope": "Current local assets, metadata and protected split reconstruction; not a new blind evaluation",
               "frozen_split": frozen.manifest(), "protected_redraws": reports, "cards": cards,
               "measurement_bundle": {"independent_affine_recalculation": recomputed,
                                      "matches_installed_scale": True, "sd": bundle.base.sd, "calibration_rows": bundle.base.calibration_rows,
                                      "fit_membership_present": "fit_membership" in bundle.base.notes,
                                      "manifest": bundle.manifest}}
    (args.output / "inventory.json").write_text(json.dumps(payload, indent=2))


if __name__ == "__main__":
    main()
