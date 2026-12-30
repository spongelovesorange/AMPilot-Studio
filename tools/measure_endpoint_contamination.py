"""What did training a haemolysis model on cell-death readings cost?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_endpoint_contamination.py

The catalogue files every mammalian-cell reading in one `hem` bucket, and the endpoint
survives only in the reading's label. Until 2026-10-15 the percent-lysis task kept all of
them, so 211 cell-death readings over 180 peptides trained and were scored as haemolysis.

This script trains nothing into the repository and writes no artifact. It does four things:

  1. Prints the endpoint vocabulary over every reading in the catalogue, and fails if a
     phrase arrives that `amp.measure.endpoints` cannot classify.
  2. Rebuilds the entry conditions and reports what the filter removes, cross-checked
     against the rows production actually assembles.
  3. Measures the TRAINING effect: same held-out haemolysis rows, trained with and without
     the cell-death rows. This is the question "did the contamination make the model worse".
  4. Measures the EVALUATION effect: the clean model scored on a clean test set, and on the
     test set the old path used, which had cell-death rows in it. This is the question "how
     much of the published metric was measuring the wrong endpoint", and it is the one that
     bears on the model card -- a number can be reported honestly and still be the average
     of two endpoints.

Both effects are paired over 16 cluster-disjoint splits that vary (`seeded_split`, not
`_cluster_split`, which takes no seed and would report forest noise as split noise).
"""
import collections
import json
import math
import random
import sqlite3
import statistics
import sys

sys.path.insert(0, "backend")

from amp.measure.endpoints import (ENDPOINT_PHRASES, endpoint_phrase,
                                   haemolysis_percent_reading, unknown_phrases)
from amp.tools.predictor_training import (_cluster_key, _features, _rank_correlation,
                                          assign_similarity_components,
                                          hemolysis_percent_rows)
from amp.tools.sequence_utils import normalize_sequence
from runtime.project_paths import repo_root
from sklearn.ensemble import RandomForestRegressor

SEEDS = list(range(16))
# The shipped hemolysis_percent recipe: linear target, no AAC, max_features='sqrt'.
FOREST = dict(n_estimators=80, min_samples_leaf=3, max_features="sqrt", random_state=0, n_jobs=-1)
ALPHABET = set("ACDEFGHIKLMNPQRSTVWY")


def catalogue():
    path = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    try:
        return db.execute("SELECT accession,sequence,wet,detail_json FROM peptides "
                          "WHERE detail_json IS NOT NULL").fetchall()
    finally:
        db.close()


def readings(rows):
    for row in rows:
        try:
            detail = json.loads(row["detail_json"]) or {}
        except (ValueError, TypeError):
            continue
        for reading in (detail.get("hem") or []):
            yield row, reading


def rebuild(rows):
    """Every row the old entry conditions kept, tagged with the endpoint it measures.

    Mirrors `hemolysis_percent_rows` deliberately: production no longer assembles the
    contaminated set, so the comparison has to be built here. The clean half is asserted
    equal to production's own list below, which is what keeps the two from drifting.
    """
    kept, other = [], []
    for row, reading in readings(rows):
        if row["wet"] != 1 or not row["sequence"]:
            continue
        sequence = normalize_sequence(str(row["sequence"] or ""))
        if len(sequence) < 5 or len(sequence) > 80 or set(sequence) - ALPHABET:
            continue
        percent, concentration = reading.get("pct"), reading.get("uM")
        if percent is None or concentration is None or str(reading.get("cen") or "").strip():
            continue
        percent, concentration = float(percent), float(concentration)
        if not (0.0 <= percent <= 100.0) or not (0.01 <= concentration <= 2000.0):
            continue
        stated = haemolysis_percent_reading(reading.get("label"), percent)
        out = {
            "candidate_id": f"{row['accession']}@{concentration:g}",
            "features": _features(sequence) + [math.log10(concentration), concentration],
            "label": stated[0] if stated else percent,
            "readout": stated[1] if stated else "",
            "endpoint": endpoint_phrase(reading.get("label")) or "<no label>",
            "cluster_key": _cluster_key(sequence),
            "_sequence": sequence,
        }
        (kept if stated else other).append(out)
    return kept, other


def seeded_split(rows, seed, test_fraction=0.2):
    """Cluster-disjoint split that varies with the seed. See measure_censored_hc50.py."""
    clusters = {}
    for row in rows:
        clusters.setdefault(str(row.get("cluster_key") or "unknown"), []).append(row)
    keys = sorted(clusters)
    random.Random(seed).shuffle(keys)
    target = max(1, int(len(rows) * test_fraction))
    train, test = [], []
    for key in keys:
        (test if len(test) < target else train).extend(clusters[key])
    return train, test


def fit(rows, seed):
    model = RandomForestRegressor(**{**FOREST, "random_state": seed})
    model.fit([r["features"] for r in rows], [r["label"] for r in rows])
    return model


def score(model, rows):
    truth = [r["label"] for r in rows]
    predicted = [float(v) for v in model.predict([r["features"] for r in rows])]
    return {
        "spearman": _rank_correlation(truth, predicted),
        "mae": statistics.fmean(abs(t - p) for t, p in zip(truth, predicted)),
    }


def contrast(deltas, name, rng):
    draws = sorted(statistics.fmean([deltas[rng.randrange(len(deltas))] for _ in deltas])
                   for _ in range(4000))
    lo, hi = draws[int(.025 * len(draws))], draws[int(.975 * len(draws))]
    print(f"  {name:<46s} {statistics.fmean(deltas):+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  "
          f"excludes zero: {'YES' if lo > 0 or hi < 0 else 'no':3s}  "
          f"positive in {sum(1 for d in deltas if d > 0)}/{len(deltas)}")


def main():
    rows = catalogue()

    print("=== 1. the endpoint vocabulary, over every reading in the catalogue ===")
    phrases = collections.Counter(endpoint_phrase(r.get("label")) for _, r in readings(rows))
    total = sum(phrases.values())
    for phrase, count in phrases.most_common():
        measures, statistic = ENDPOINT_PHRASES.get(phrase, ("UNCLASSIFIED", "UNCLASSIFIED"))
        print(f"  {count:6d}  {phrase:<10s} {measures:<12s} {statistic}")
    print(f"  {total:6d}  readings, {len(phrases)} phrases")
    unknown = unknown_phrases([r.get("label") for _, r in readings(rows)])
    if unknown:
        raise SystemExit(f"FAIL: the vocabulary cannot classify {unknown}; these readings have "
                         "no decided endpoint and must not reach a label")
    print("  every phrase is classified")

    print("\n=== 2. what the entry conditions keep ===")
    kept, other = rebuild(rows)
    production = hemolysis_percent_rows()
    assert len(kept) == len(production), (
        f"this script rebuilds {len(kept)} haemolysis rows, production assembles "
        f"{len(production)}; the two have drifted apart")
    assert sorted(r["candidate_id"] for r in kept) == sorted(
        r["candidate_id"] for r in production), "same count, different rows"
    by_endpoint = collections.Counter(r["endpoint"] for r in other)
    by_readout = collections.Counter(r["readout"] for r in kept)
    print(f"  rows under the old entry conditions : {len(kept) + len(other)}")
    print(f"  haemolysis rows kept               : {len(kept)}  "
          + "  ".join(f"{k}:{v}" for k, v in sorted(by_readout.items())))
    print(f"  other-endpoint rows removed        : {len(other)}  "
          + "  ".join(f"{k}:{v}" for k, v in by_endpoint.most_common()))
    print(f"  peptides carrying a removed row    : {len({r['_sequence'] for r in other})}")
    print(f"  peptides left with no row at all   : "
          f"{len({r['_sequence'] for r in other} - {r['_sequence'] for r in kept})}")

    print("\n=== 3 and 4. training effect and evaluation effect, 16 splits ===")
    both = kept + other
    assign_similarity_components(both, threshold=.8)
    training, evaluation = [], []
    for seed in SEEDS:
        train, test = seeded_split(both, seed, test_fraction=0.2)
        clean_train = [r for r in train if r["readout"]]
        dirty_train = [r for r in train if not r["readout"]]
        clean_test = [r for r in test if r["readout"]]
        dirty_test = [r for r in test if not r["readout"]]
        if not clean_test or not dirty_test or not dirty_train:
            print(f"  seed {seed:2d}  skipped: no contaminated rows on one side")
            continue
        clean_model = fit(clean_train, seed)
        dirty_model = fit(clean_train + dirty_train, seed)
        # 3. same held-out haemolysis rows, one model trained on the contamination.
        a, b = score(clean_model, clean_test), score(dirty_model, clean_test)
        training.append({k: a[k] - b[k] for k in a})
        # 4. one model, the clean test set against the test set the old path reported on.
        c = score(clean_model, clean_test + dirty_test)
        evaluation.append({k: a[k] - c[k] for k in a})
        print(f"  seed {seed:2d}  test rows {len(clean_test):4d} clean + {len(dirty_test):3d} "
              f"cell-death   spearman clean-trained {a['spearman']:+.4f}  "
              f"contaminated-trained {b['spearman']:+.4f}  reported-on-mixed {c['spearman']:+.4f}")

    rng = random.Random(4242)
    print("\n3. TRAINING effect, scored on haemolysis rows only "
          "(positive = the clean model is better):")
    for field in ("spearman", "mae"):
        contrast([d[field] for d in training], f"clean-trained - contaminated-trained, {field}", rng)
    print("\n4. EVALUATION effect, one clean model "
          "(positive = the mixed test set scored it lower):")
    for field in ("spearman", "mae"):
        contrast([d[field] for d in evaluation], f"haemolysis-only - mixed test set, {field}", rng)
    print("\nMAE is in percentage points and lower is better, so a positive MAE delta means "
          "the\nfirst term was WORSE on that scale. Read the sign against the metric, not "
          "against the\nword 'positive'.")


if __name__ == "__main__":
    main()
