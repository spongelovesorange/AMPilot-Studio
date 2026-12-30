"""Fit and ship the bundle the measurement-planning endpoint serves.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/scripts/train_measurement_model.py

One artifact and one card. The artifact holds the per-reading base model, the study basis,
the prior and the planning bounds; the card holds what each of them was fitted on and what
the method was measured to do. Each piece is fitted on the region it belongs to and on no
other:

    base model        development region readings
    predictive scale  calibration region, which the base model never saw
    study basis       development region peptides (the standardisation of charge and GRAVY)
    prior scales      calibration region, per-study fits
    planning bounds   development region, per organism

The confirmation region is not touched here, by construction: it is the sealed region and
this script never selects it.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from amp.measure.adaptation import StudyBasis, fit_prior
from amp.measure.baselines import PER_READING_DROPPED, TREATMENTS, fit_baseline
from amp.measure.observations import (MIC, WET_LAB_MEASURED, coverage, load_observations)
from amp.measure.oracle import planning_bounds
from amp.measure.service import BUNDLE_NAME
from amp.measure.splits import CALIBRATION, DEVELOPMENT, three_way
from runtime.project_paths import repo_root

CARD_NAME = "measure_study_model.json"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--bundle-only", action="store_true",
                        help="write the artifact and leave the committed card alone. The "
                             "card records artifact_bytes and fitted_at, and the joblib is "
                             "not byte-reproducible (two builds of the same data differed by "
                             "23 bytes), so a CI job that rebuilds the bundle to run the "
                             "endpoint tests would otherwise dirty a tracked file and make "
                             "the card describe its own rebuild rather than the shipped one")
    parser.add_argument("--base", default=PER_READING_DROPPED, choices=list(TREATMENTS))
    parser.add_argument("--dimensions", default="1,2,3",
                        help="every study basis to carry; the last is the default")
    args = parser.parse_args()

    started = time.time()
    root = repo_root()
    output = Path(args.output_dir) if args.output_dir else root / "backend" / "amp" / "data" / "trained_models"
    cards = root / "backend" / "amp" / "data" / "model_cards"
    output.mkdir(parents=True, exist_ok=True)
    cards.mkdir(parents=True, exist_ok=True)

    observations = load_observations(MIC, wet_lab_status=WET_LAB_MEASURED)
    if not observations:
        raise SystemExit("the AMP catalogue is not built; nothing to fit")
    partition = three_way(observations)
    development = partition.select(observations, DEVELOPMENT)
    calibration = partition.select(observations, CALIBRATION)
    base = fit_baseline(args.base, development).calibrate(calibration)
    dimensions = [int(value) for value in args.dimensions.split(",")]
    bases = {}
    for dimension in dimensions:
        basis = StudyBasis.fit(development, dimension)
        bases[dimension] = (basis, fit_prior(calibration, base, basis))
    default_dimension = dimensions[-1]
    basis, prior = bases[default_dimension]
    bounds = planning_bounds(development)
    report = coverage(observations)

    manifest = {
        "schema": "amp_measurement_bundle_v1",
        "fitted_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "catalogue_payload_sha256": report.catalogue_payload_sha256,
        "split": partition.manifest(catalogue_digest=report.catalogue_payload_sha256),
        "base_treatment": args.base,
        "base_training_readings": base.train_rows,
        "base_calibration_readings": base.calibration_rows,
        "base_predictive_sd_log2": round(base.sd, 4),
        "study_basis_dimensions": dimensions,
        "default_study_basis_dimension": default_dimension,
        "study_offset_prior_sd_log2": round(prior.intercept_sd, 4),
        "study_slope_prior_sd_log2": round(prior.slope_sd, 4),
        "within_study_sigma_log2": round(prior.sigma, 4),
        "repeat_measurement_sigma_log2": round(prior.repeat_sigma, 4),
        "prior_studies": prior.studies_used,
        "planning_bound_keys": len(bounds),
        "contrast_rank_by_dimension": {
            str(dimension): bases[dimension][0].effective_rank(
                sorted({o.sequence for o in development})[:600])
            for dimension in dimensions},
    }

    import joblib

    path = output / BUNDLE_NAME
    joblib.dump({"base": base, "bases": bases, "basis": basis, "prior": prior,
                 "default_dimension": default_dimension,
                 "planning_bounds": bounds, "manifest": manifest}, path, compress=3)
    size = path.stat().st_size

    card = {
        "model_name": "measure_study_model",
        "version": "v1.0",
        "task": ("MIC per reading, with a per-study adaptation and a measurement-planning "
                 "rule over it"),
        "model_artifact": str((root / "backend" / "amp" / "data" / "trained_models" / BUNDLE_NAME
                               ).relative_to(root)),
        # How to obtain it. The ten regressors are fetched from the published archive; this
        # one is not in that archive yet and is rebuilt from the catalogue in about a minute,
        # so the card says which script does it rather than naming a file nobody can get.
        "built_by": "tools/scripts/train_measurement_model.py",
        "artifact_bytes": size,
        "training_dataset": "ampilot_explorer_catalog observation table, wet-lab tier",
        "observation_channels": report.by_channel,
        "what_each_piece_was_fitted_on": {
            "base_model": f"{DEVELOPMENT} region, {base.train_rows} readings",
            "predictive_scale": f"{CALIBRATION} region, {base.calibration_rows} readings, "
                                "which the base model never saw",
            "study_basis": f"{DEVELOPMENT} region peptides",
            "prior_scales": f"{CALIBRATION} region, {prior.studies_used} studies",
            "planning_bounds": f"{DEVELOPMENT} region, {len(bounds)} organism keys",
            "confirmation_region": "not touched by this script",
        },
        "manifest": manifest,
        "measured": {
            "where": "docs/measurement_decision_method.md",
            # RE-MEASURED 2026-10-15. The figures this block carried until then came from a
            # harness with two defects: it fitted the base model on the whole development
            # region and then evaluated studies drawn from it, and its three arms were not
            # computing the same probability -- the two controls asked about the NEXT READING
            # while the Bayesian arm summed posterior weight over LATENT MEANS, through a
            # 10-node grid that admits one probability inside the undetermined band. The old
            # values (probability error 0.2702 -> 0.1584, undetermined 0.5850 -> 0.1443,
            # gains -0.1192 and -0.4494 in 27 and 30 of 30) are kept here as what they were,
            # because a card that silently acquires better numbers is worse than one that
            # shows its own correction.
            "h2_threshold_probability_error": {
                "no_adaptation": 0.4244, "plug_in_offset_k5": 0.3683, "bayes_r1_k5": 0.3687,
                "paired_gain_over_plug_in": 0.0004, "ci95": [-0.0114, 0.0116],
                "ci95_resampling_unit": "study", "component_ci95": [-0.0086, 0.0070],
                "studies": 30, "improved_in": 17,
                "withdrawn_predecessor": {
                    "no_adaptation": 0.2702, "plug_in_offset_k5": 0.2776,
                    "bayes_r1_k5": 0.1584, "paired_gain_over_plug_in": -0.1192,
                    "why": "base model fitted on the region it evaluated; arms measured "
                           "two different random variables",
                },
            },
            "h2_undetermined_share": {
                "no_adaptation": 0.9448, "bayes_r1_k5": 0.7515,
                "plug_in_offset_k5": 0.7016,
                "paired_gain_over_plug_in": 0.0499, "ci95": [-0.0087, 0.1133],
                "ci95_resampling_unit": "study", "component_ci95": [-0.0527, 0.1047],
                "studies": 30, "improved_in": 12,
                "note": "Against an 8 uM threshold with a single-reading predictive sd near "
                        "1.9 log2, MOST candidates cannot be called at all. The adapted arm "
                        "has not established a difference from plug-in on this metric or "
                        "probability error; its log-score contrast is reported separately.",
                "withdrawn_predecessor": {
                    "no_adaptation": 0.5850, "bayes_r1_k5": 0.1443,
                    "paired_gain_over_plug_in": -0.4494,
                    "why": "the 0.1443 was read off a 10-node grid for a quantity it could "
                           "not resolve, and the arms did not share an event",
                },
            },
            "h2_log_score": {
                "no_adaptation": -2.2012, "plug_in_offset_k5": -2.1010,
                "bayes_r1_k5": -2.0624,
                "paired_gain_over_plug_in": 0.0386, "ci95": [0.0064, 0.0706],
                "ci95_resampling_unit": "study", "component_ci95": [0.0131, 0.0605],
                "studies": 30, "improved_in": 23,
                "why": "the proper score, and the one metric on which the adaptation does "
                       "beat the plug-in after the fold isolation and the unified event",
            },
            "ranking_loss_under_an_offset_correction": {
                "delta": 0.0, "ci95": [0.0, 0.0], "studies": 30,
                "why": "a common intercept is zero in every ranking contrast",
            },
        },
        "evidence_grade": "E4",
        "limitations": [
            "A reference reading cannot improve a ranking; it improves an absolute threshold "
            "question. Measured at exactly 0.0000 over 30 held-out studies.",
            "The earlier r=1/2/3 accuracy comparison is withdrawn. Prediction defaults "
            "to r=1; planning uses r=3 to retain sequence-dependent contrasts. These are "
            "implementation choices, not a demonstrated optimal dimension.",
            "The study basis has an intercept and two molecular directions. It does not "
            "extrapolate to an organism nobody has measured.",
            "The declared evaluation target is log2 MIC truncated at a study's own top tested "
            "dose; it is not a latent mean and not a clinical outcome.",
            "Fitted on literature readings whose assay conditions are heterogeneous and not "
            "interchangeable.",
        ],
    }
    if args.bundle_only:
        print(f"--bundle-only: {CARD_NAME} left as committed")
    else:
        (cards / CARD_NAME).write_text(json.dumps(card, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(json.dumps({"artifact": str(path), "bytes": size, "seconds": round(time.time() - started, 1),
                      "manifest": manifest}, indent=2))


if __name__ == "__main__":
    main()
