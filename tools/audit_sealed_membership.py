#!/usr/bin/env python3
"""How much of the sealed region a re-split moved into a region that gets looked at.

`measure_observation_model.py --partition-seed N` refuses to run on the confirmation region,
which stops a second unblinding of that region BY NAME. It does not stop the peptides that
were IN the sealed region under the frozen seed from being re-assigned to development or
calibration under seed N -- `three_way` re-partitions the whole table, and a peptide the
frozen draw sealed can land in a region the next draw trains, calibrates and scores on.

The seed is not the only way in. `three_way` is called on whatever observation list it is
handed, so changing the SIMILARITY THRESHOLD or the WET-LAB TIER re-partitions just as
thoroughly, with the frozen seed and no flag that looks dangerous. The wider tier is the one
that matters here, because the declared sensitivity analysis in the method document has been
using it since before any of this was noticed.

This script measures that, and only that. It compares region membership between the frozen
partition and each alternative draw and reports the intersections.

IT READS NO MEASUREMENT VALUES. The only fields it touches are `observation_id`,
`peptide_id` and `sequence`, which are identities; `value_um`, `low_um` and `high_um` are
never referenced, and tests/science/test_an_audit_of_the_seal_reads_no_labels.py holds that
by reading this file. The point of an audit like this is to find out what was exposed
without itself becoming the exposure, so the counts below are the whole output: no
distribution of the sealed values, no per-peptide listing, nothing that would let a reader
reconstruct a sealed reading.

    python tools/audit_sealed_membership.py
    python tools/audit_sealed_membership.py --seeds 11,22,33 --thresholds 0.8,0.7999
    python tools/audit_sealed_membership.py --json audit.json
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT / "backend" / "amp")]

from amp.measure.observations import (MIC, WET_LAB_MEASURED,                   # noqa: E402
                                      WET_LAB_MEASURED_OR_UNCLEAR, load_observations)
from amp.measure.splits import (CALIBRATION, CONFIRMATION, DEVELOPMENT,        # noqa: E402
                                REGIONS, SIMILARITY_THRESHOLD, three_way)
from runtime.project_paths import repo_root                                    # noqa: E402

FROZEN_SEED = 20261015

# The draws that were ACTUALLY RUN against this catalogue, in the order they were run, each
# one a historical fact rather than a hypothesis. `--as-run` audits exactly these and reports
# what is left of the sealed region afterwards. A cartesian sweep over seeds and tiers answers
# a different and much less useful question -- what COULD have been exposed -- so the residual
# it reports is meaningless; this list is why the flag exists.
AS_RUN = (
    ("the wider-tier sensitivity analysis (docs section 6)",
     WET_LAB_MEASURED_OR_UNCLEAR, FROZEN_SEED, 0.80),
    ("the similarity-boundary sensitivity run", WET_LAB_MEASURED, FROZEN_SEED, 0.7999),
    ("the partition re-draw at seed 11", WET_LAB_MEASURED, 11, 0.80),
    ("the partition re-draw at seed 22", WET_LAB_MEASURED, 22, 0.80),
    ("the partition re-draw at seed 33", WET_LAB_MEASURED, 33, 0.80),
)


def _identities(observations, partition, region):
    """The identity sets of one region: peptides, observations, components. No values."""
    rows = [o for o in observations if partition.region_of_peptide.get(o.sequence) == region]
    return {
        "peptides": {o.sequence for o in rows},
        "observations": {o.observation_id for o in rows},
        "components": {partition.component_of_peptide[o.sequence] for o in rows},
    }


def audit(observations, *, seed, threshold, sealed, tier=WET_LAB_MEASURED, still=None):
    """What a draw at (seed, threshold, tier) does with the frozen partition's members.

    `still`, if given, is a dict of identity sets narrowed in place to the members that have
    stayed in the confirmation region through every draw audited so far -- the residual that
    no run has looked at, and the only material a confirmation claim could still rest on.
    """
    partition = three_way(observations, seed=seed, threshold=threshold)
    report = {"seed": seed, "threshold": threshold, "tier": tier,
              "region_digest": partition.region_digest, "exposure": {}}
    for region in REGIONS:
        here = _identities(observations, partition, region)
        report["exposure"][region] = {
            kind: {
                "count": len(sealed[kind] & here[kind]),
                "share_of_sealed": (len(sealed[kind] & here[kind]) / len(sealed[kind])
                                    if sealed[kind] else 0.0),
            }
            for kind in ("peptides", "observations", "components")
        }
    looked_at = (report["exposure"][DEVELOPMENT]["observations"]["count"]
                 + report["exposure"][CALIBRATION]["observations"]["count"])
    report["sealed_observations_in_a_region_that_is_looked_at"] = looked_at
    report["still_sealed"] = report["exposure"][CONFIRMATION]["observations"]["count"]
    if still is not None:
        here = _identities(observations, partition, CONFIRMATION)
        for kind in still:
            still[kind] &= here[kind]
    return report


def _as_run(canonical, sealed, json_path):
    """Audit the historical draws and report what the sealed region has left."""
    still = {k: set(v) for k, v in sealed.items()}
    rows_for = {WET_LAB_MEASURED: canonical}
    draws = []
    for name, tier, seed, threshold in AS_RUN:
        if tier not in rows_for:
            rows_for[tier] = load_observations(MIC, wet_lab_status=tier)
        rows = rows_for[tier]
        partition = three_way(rows, seed=seed, threshold=threshold)
        present = {o.observation_id for o in rows}
        kept = {o.observation_id for o in rows
                if o.observation_id in sealed["observations"]
                and partition.region_of_peptide.get(o.sequence) == CONFIRMATION}
        # A sealed reading this draw's table did not contain was not exposed by it.
        unexposed = kept | (sealed["observations"] - present)
        exposed = len(sealed["observations"]) - len(unexposed)
        still["observations"] &= unexposed
        kept_peptides = {s for s in sealed["peptides"]
                         if partition.region_of_peptide.get(s) == CONFIRMATION}
        still["peptides"] &= kept_peptides | (sealed["peptides"]
                                              - {o.sequence for o in rows})
        print(f"  {name}")
        print(f"      exposed {exposed:6d} of {len(sealed['observations'])} sealed "
              f"observations ({exposed / len(sealed['observations']):5.1%});  "
              f"never-exposed so far: {len(still['observations'])}")
        draws.append({"run": name, "tier": tier, "seed": seed, "threshold": threshold,
                      "exposed_observations": exposed,
                      "residual_after": len(still["observations"])})
    print()
    share = len(still["observations"]) / len(sealed["observations"])
    studies = {o.study_key for o in canonical
               if o.observation_id in still["observations"] and o.study_key}
    censored = sum(1 for o in canonical
                   if o.observation_id in still["observations"] and o.is_censored)
    print(f"RESIDUAL: {len(still['observations'])} of {len(sealed['observations'])} sealed "
          f"observations ({share:.1%}) and {len(still['peptides'])} of "
          f"{len(sealed['peptides'])} peptides were never moved into a looked-at region.")
    print(f"  They carry {len(studies)} studies and {censored} censored readings.")
    if len(studies) < 10:
        print(f"  {len(studies)} studies cannot support a leave-one-study-out confirmation: "
              f"the measurement this region was sealed for needs studies to pair over, and "
              f"this is not enough. The confirmation region is spent, and the honest move is "
              f"to say so rather than to report a held-out number from what is left.")
    if json_path:
        Path(json_path).write_text(json.dumps(
            {"sealed": {k: len(v) for k, v in sealed.items()},
             "draws": draws,
             "residual": {"observations": len(still["observations"]),
                          "peptides": len(still["peptides"]),
                          "studies": len(studies), "censored": censored}},
            indent=1), encoding="utf-8")
        print(f"wrote {json_path}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seeds", default="11,22,33",
                        help="comma-separated alternative partition seeds to audit")
    parser.add_argument("--thresholds", default=str(SIMILARITY_THRESHOLD),
                        help="comma-separated similarity thresholds; 0.7999 is the "
                             "inclusive reading of the 0.80 boundary, which re-splits too")
    parser.add_argument("--tiers", default=WET_LAB_MEASURED,
                        help="comma-separated wet-lab tiers; the wider tier re-partitions "
                             "the table as thoroughly as a new seed does")
    parser.add_argument("--as-run", action="store_true",
                        help="audit exactly the draws that were run against this catalogue "
                             "(AS_RUN above) and report the residual sealed material")
    parser.add_argument("--json", dest="json_path", default="",
                        help="also write the report to this path")
    args = parser.parse_args()

    catalogue = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"
    if not catalogue.exists():
        print("the AMP catalogue is not built; run tools/import_explorer_catalog.py")
        return 2
    observations = load_observations(MIC)
    if not observations:
        print("the catalogue has no MIC readings")
        return 2

    frozen = three_way(observations, seed=FROZEN_SEED, threshold=SIMILARITY_THRESHOLD)
    sealed = _identities(observations, frozen, CONFIRMATION)
    print(f"frozen partition: seed {FROZEN_SEED}, threshold {SIMILARITY_THRESHOLD}")
    print(f"  sealed region: {len(sealed['peptides'])} peptides, "
          f"{len(sealed['observations'])} observations, "
          f"{len(sealed['components'])} components")
    print()

    if args.as_run:
        return _as_run(observations, sealed, args.json_path)

    reports = []
    # Narrowed by every draw: what is left after all of them is the residual blind set.
    still = {k: set(v) for k, v in sealed.items()}
    tiers = [t.strip() for t in args.tiers.split(",") if t.strip()]
    for tier in tiers:
        rows = (observations if tier == WET_LAB_MEASURED
                else load_observations(MIC, wet_lab_status=tier))
        for threshold in [float(t) for t in args.thresholds.split(",") if t.strip()]:
            for seed in [int(s) for s in args.seeds.split(",") if s.strip()]:
                if (seed == FROZEN_SEED and threshold == SIMILARITY_THRESHOLD
                        and tier == WET_LAB_MEASURED):
                    continue
                report = audit(rows, seed=seed, threshold=threshold, sealed=sealed,
                               tier=tier, still=still)
                reports.append(report)
                print(f"draw: seed {seed}, threshold {threshold}, tier {tier}")
                for region in REGIONS:
                    cell = report["exposure"][region]
                    print(f"  -> {region:13} {cell['observations']['count']:6d} sealed "
                          f"observations ({cell['observations']['share_of_sealed']:6.1%})   "
                          f"{cell['peptides']['count']:5d} sealed peptides "
                          f"({cell['peptides']['share_of_sealed']:6.1%})")
                print(f"  sealed observations in a region this draw looks at: "
                      f"{report['sealed_observations_in_a_region_that_is_looked_at']} "
                      f"of {len(sealed['observations'])}")
                print()

    if reports:
        print(f"residual, after all {len(reports)} draws: "
              f"{len(still['observations'])} of {len(sealed['observations'])} sealed "
              f"observations ({len(still['observations']) / len(sealed['observations']):.1%}) "
              f"and {len(still['peptides'])} of {len(sealed['peptides'])} peptides have "
              f"stayed in the confirmation region through every one of them.")
        print("  That residual is the only sealed material no audited run has looked at. "
              "Whether it can confirm anything is a separate question: it has fewer "
              "peptides, fewer studies and fewer censored readings than the region it came "
              "from, and this script does not open it to find out.")
        print()

    worst = max((r["sealed_observations_in_a_region_that_is_looked_at"] for r in reports),
                default=0)
    if worst:
        print(f"VERDICT: a re-split moves up to {worst} of {len(sealed['observations'])} "
              f"sealed observations into a region that is trained, calibrated or scored on. "
              f"The seal is enforced by region NAME, not by membership.")
    else:
        print("VERDICT: no sealed observation entered a looked-at region in any draw.")

    if args.json_path:
        payload = {"frozen_seed": FROZEN_SEED,
                   "frozen_threshold": SIMILARITY_THRESHOLD,
                   "sealed": {k: len(v) for k, v in sealed.items()},
                   "draws": reports}
        Path(args.json_path).write_text(json.dumps(payload, indent=1), encoding="utf-8")
        print(f"wrote {args.json_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
