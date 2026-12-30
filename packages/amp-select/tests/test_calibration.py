from __future__ import annotations

import pandas as pd
import unittest
from scripts.calibrate_policy import compute_policy_utility, expand_search_space
from scripts.calibrate_scoring import classification_utility


class CalibrationScriptTestCase(unittest.TestCase):
    def test_expand_search_space_cartesian_product(self) -> None:
        search_space = {
            "weights.safety": [0.25, 0.30],
            "selection.strategy": ["balanced", "conservative"],
        }
        candidates = expand_search_space(search_space)
        self.assertEqual(len(candidates), 4)
        self.assertIn({"weights.safety": 0.25, "selection.strategy": "balanced"}, candidates)
        self.assertIn({"weights.safety": 0.30, "selection.strategy": "conservative"}, candidates)

    def test_compute_policy_utility_penalizes_risky_leakage(self) -> None:
        topk_values = [12, 24]
        objective = {
            "topk_weights": {"12": 0.6, "24": 0.4},
            "coefficients": {
                "hit_rate": 1.0,
                "high_risk_fraction": 1.0,
                "mean_nearest_identity": 0.3,
                "cluster_fraction": 0.2,
                "garbage_fraction": 1.0,
                "risky_high_activity_fraction": 0.8,
                "novel_weird_fraction": 0.6,
                "exact_known_fraction": 0.2,
            },
        }
        good_metrics = {
            "topk": {
                "12": {
                    "topk_hit_rate": 0.60,
                    "topk_high_risk_fraction": 0.08,
                    "topk_cluster_count": 12,
                    "topk_mean_nearest_identity": 0.35,
                },
                "24": {
                    "topk_hit_rate": 0.55,
                    "topk_high_risk_fraction": 0.12,
                    "topk_cluster_count": 22,
                    "topk_mean_nearest_identity": 0.40,
                },
            }
        }
        bad_metrics = {
            "topk": {
                "12": {
                    "topk_hit_rate": 0.60,
                    "topk_high_risk_fraction": 0.25,
                    "topk_cluster_count": 9,
                    "topk_mean_nearest_identity": 0.55,
                },
                "24": {
                    "topk_hit_rate": 0.55,
                    "topk_high_risk_fraction": 0.25,
                    "topk_cluster_count": 17,
                    "topk_mean_nearest_identity": 0.58,
                },
            }
        }
        good_ranked = pd.DataFrame(
            {
                "archetype": ["balanced_good"] * 18 + ["safe_but_weaker"] * 6,
            }
        )
        bad_ranked = pd.DataFrame(
            {
                "archetype": ["balanced_good"] * 10
                + ["risky_high_activity"] * 7
                + ["novel_weird"] * 4
                + ["garbage"] * 3,
            }
        )
        good_utility, _ = compute_policy_utility(good_metrics, good_ranked, topk_values, objective)
        bad_utility, _ = compute_policy_utility(bad_metrics, bad_ranked, topk_values, objective)
        self.assertGreater(good_utility, bad_utility)


class ScoringCalibrationTestCase(unittest.TestCase):
    def test_classification_utility_rewards_stronger_amp_separation(self) -> None:
        objective = {
            "tier_enrichment_cap": 2.0,
            "coefficients": {
                "auroc": 0.35,
                "auprc": 0.35,
                "top5_precision": 0.15,
                "top10_precision": 0.10,
                "tier_enrichment": 0.05,
            },
        }
        stronger = {
            "auroc": 0.95,
            "auprc": 0.93,
            "tier_enrichment": 1.6,
            "topk": {
                "5": {"topk_amp_precision": 1.0},
                "10": {"topk_amp_precision": 0.8},
            },
        }
        weaker = {
            "auroc": 0.82,
            "auprc": 0.78,
            "tier_enrichment": 1.1,
            "topk": {
                "5": {"topk_amp_precision": 0.8},
                "10": {"topk_amp_precision": 0.6},
            },
        }
        stronger_utility, _ = classification_utility(stronger, objective)
        weaker_utility, _ = classification_utility(weaker, objective)
        self.assertGreater(stronger_utility, weaker_utility)
