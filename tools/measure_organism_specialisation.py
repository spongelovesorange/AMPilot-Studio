"""Does an organism-specific MIC model beat the pooled one, measured over splits that vary?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_organism_specialisation.py

docs/evaluation.md states that of nine organism or class endpoints the specialist won eight,
"but the interval excluded zero for four, and those four are the only ones served". That
sentence decides which model a researcher gets. It was measured with `_cluster_split`, which
takes no seed and returns one partition every call, so its intervals were forest noise and its
point estimates were one draw.

This script is the evidence for changing that list. Two protocols, both reported:

  frozen   the repository's own partition, forest seeds varied -- what the published rule
           measured, rerun on today's models
  varying  16 cluster-disjoint partitions that actually differ, paired per split

Leakage is the thing to get right. Every specialist sequence is also a pooled row, so a pooled
arm trained on everything has seen the specialist's test peptides. One similarity clustering is
built over all 9,335 pooled sequences and shared by both arms; for each endpoint and split, the
pooled arm drops EVERY pooled row whose cluster is held out for that endpoint -- not merely the
identical sequences. Both arms are then scored on the same organism-specific held-out rows
against the same organism-specific truth.
"""
import json, math, os, pathlib, random, statistics, sys

sys.path.insert(0, "backend")
sys.path.insert(0, "tools")
from amp.tools.predictor_training import (ORGANISM_CLASS_MIC_MODELS, ORGANISM_MIC_MODELS,
    assign_similarity_components, catalog_class_records, catalog_records, _cluster_key,
    _cluster_split, collect_labelled_rows, _rank_correlation, aac_features)
from measure_censored_hc50 import seeded_split
from sklearn.ensemble import RandomForestRegressor

SEEDS = list(range(16))
FOREST_SEEDS = list(range(12))
# A scratch cache for the pooled clustering, which is the slow step. This was an absolute
# path into one machine's temp directory, which made the script unrunnable anywhere else AND
# published that machine's account name in a tracked file. Relative to the repository, and
# overridable, so it works on a clone and leaks nothing.
CACHE = pathlib.Path(os.environ.get(
    "AMPILOT_MEASURE_CACHE",
    pathlib.Path(__file__).resolve().parents[1] / ".measure-cache" / "pooled_clusters.json"))
# Every endpoint the published table covers, served or not.
ENDPOINTS = [
    ("E. coli", "species", "escherichia coli"),
    ("K. pneumoniae", "species", "klebsiella pneumoniae"),
    ("S. epidermidis", "species", "staphylococcus epidermidis"),
    ("S. aureus", "species", "staphylococcus aureus"),
    ("P. aeruginosa", "species", "pseudomonas aeruginosa"),
    ("A. baumannii", "species", "acinetobacter baumannii"),
    ("Gram-negative", "class", "gram_negative"),
    ("Gram-positive", "class", "gram_positive"),
    ("Fungi", "class", "fungus"),
]
SERVED = ({f"{m['slug']}" for m in ORGANISM_MIC_MODELS.values()}
          | {m["slug"] for m in ORGANISM_CLASS_MIC_MODELS.values()})


def featurise(rows):
    for row in rows:
        row["features"] = list(row["features"]) + aac_features(row["_sequence"])
    return rows


def forest(seed):
    return RandomForestRegressor(n_estimators=80, min_samples_leaf=3, max_features="sqrt",
                                 random_state=seed, n_jobs=-1)


def fit_score(train, test_x, truth, seed):
    model = forest(seed).fit([r["features"] for r in train],
                             [math.log10(r["label"]) for r in train])
    return _rank_correlation(truth, [10.0 ** float(v) for v in model.predict(test_x)])


def main():
    pooled = featurise(collect_labelled_rows("mic_regressor"))
    print(f"pooled rows {len(pooled)}")
    # One clustering over the pooled set, shared by both arms. O(n^2) in RapidFuzz, so cached.
    if CACHE.exists():
        mapping = json.loads(CACHE.read_text())
        for row in pooled:
            row["cluster_key"] = mapping[row["_sequence"]]
        print(f"clusters {len({r['cluster_key'] for r in pooled})} (cached)")
    else:
        assign_similarity_components(pooled, threshold=.8)
        CACHE.parent.mkdir(parents=True, exist_ok=True)
        CACHE.write_text(json.dumps({r["_sequence"]: r["cluster_key"] for r in pooled}))
        print(f"clusters {len({r['cluster_key'] for r in pooled})} (computed and cached)")
    cluster_of = {r["_sequence"]: r["cluster_key"] for r in pooled}

    emitted = {}
    print(f"\n{'endpoint':16s} {'served':>7s} {'rows':>6s} {'frozen':>9s} "
          f"{'varying':>9s} {'95% CI':>22s} {'+ve':>6s} {'sd':>7s}")
    verdicts = {}
    for name, kind, key in ENDPOINTS:
        records = (catalog_records("mic_regressor", key) if kind == "species"
                   else catalog_class_records(key))
        rows = featurise(collect_labelled_rows("mic_regressor", records))
        if len(rows) < 150:
            print(f"{name:16s} too few rows ({len(rows)})")
            continue
        for row in rows:
            row["cluster_key"] = cluster_of.get(row["_sequence"]) or _cluster_key(row["_sequence"])
        slug = key if kind == "class" else key.replace(" ", "_")

        def one(train_rows, test_rows, seed):
            """(specialist rho, pooled rho) on the same held-out rows, pooled arm de-leaked."""
            held = {r["cluster_key"] for r in test_rows}
            clean = [r for r in pooled if r["cluster_key"] not in held]
            test_x = [r["features"] for r in test_rows]
            truth = [float(r["label"]) for r in test_rows]
            return (fit_score(train_rows, test_x, truth, seed),
                    fit_score(clean, test_x, truth, seed))

        frozen_train, frozen_test = _cluster_split(rows)
        frozen_pairs = [one(frozen_train, frozen_test, seed) for seed in FOREST_SEEDS]
        frozen = statistics.fmean([a - b for a, b in frozen_pairs])
        deltas, specialist_rho, pooled_rho, held_out = [], [], [], []
        for seed in SEEDS:
            train_rows, test_rows = seeded_split(rows, seed, 0.2)
            spec, pool = one(train_rows, test_rows, seed)
            deltas.append(spec - pool)
            specialist_rho.append(spec)
            pooled_rho.append(pool)
            held_out.append(len(test_rows))
        rng = random.Random(31337)
        draws = sorted(statistics.fmean([deltas[rng.randrange(len(deltas))]
                                         for _ in range(len(deltas))]) for _ in range(5000))
        lo, hi = draws[125], draws[4874]
        verdicts[name] = (slug in SERVED, statistics.fmean(deltas), lo, hi,
                          sum(1 for d in deltas if d > 0), frozen)
        emitted[key] = {
            "rows": len(rows),
            "held_out_readings": int(statistics.median(held_out)),
            "rank_correlation": round(statistics.fmean(specialist_rho), 4),
            "pooled_rank_correlation": round(statistics.fmean(pooled_rho), 4),
            "measured_gain_in_rank_correlation": round(statistics.fmean(deltas), 4),
            "gain_ci95": [round(lo, 4), round(hi, 4)],
            "splits_positive": f"{sum(1 for d in deltas if d > 0)}/{len(SEEDS)}",
            "gain_on_the_frozen_partition": round(frozen, 4),
            "per_split_sd": round(statistics.stdev(deltas), 4),
        }
        print(f"{name:16s} {'yes' if slug in SERVED else 'no':>7s} {len(rows):6d} "
              f"{frozen:+9.4f} {statistics.fmean(deltas):+9.4f} "
              f"[{lo:+.4f}, {hi:+.4f}] {sum(1 for d in deltas if d > 0):4d}/16 "
              f"{statistics.stdev(deltas):7.4f}")

    print("\nunder the varying-split mean interval, excluding zero:")
    for name, (served, mean, lo, hi, pos, frozen) in verdicts.items():
        if lo > 0 and not served:
            print(f"  {name}: qualifies and is NOT served ({mean:+.4f} [{lo:+.4f}, {hi:+.4f}], {pos}/16)")
        elif lo <= 0 <= hi and served:
            print(f"  {name}: is served and no longer excludes zero ({mean:+.4f} [{lo:+.4f}, {hi:+.4f}], {pos}/16)")
        elif hi < 0:
            print(f"  {name}: pooled is better ({mean:+.4f} [{lo:+.4f}, {hi:+.4f}], {pos}/16)")

    out = pathlib.Path(CACHE.parent / "organism_specialisation.json")
    out.write_text(json.dumps(emitted, indent=1, sort_keys=True))
    print(f"\nfigures written to {out}")
    print("`--write` applies them to backend/amp/data/model_cards/organism_model_decisions.json")
    if "--write" in sys.argv:
        card = pathlib.Path("backend/amp/data/model_cards/organism_model_decisions.json")
        decisions = json.loads(card.read_text(encoding="utf-8"))
        for entry in decisions["decisions"]:
            target = entry["target"]
            lookup = target if target in emitted else target
            if lookup not in emitted:
                continue
            previous = entry.get("measurement") or {}
            merged = dict(previous)
            merged.update(emitted[lookup])
            merged.setdefault("previous_gain_2026_09_28",
                              previous.get("measured_gain_in_rank_correlation"))
            merged.setdefault("previous_gain_ci95_2026_09_28", previous.get("gain_ci95"))
            entry["measurement"] = merged
        card.write_text(json.dumps(decisions, ensure_ascii=False, indent=1) + "\n",
                        encoding="utf-8")
        print("applied.")


if __name__ == "__main__":
    main()
