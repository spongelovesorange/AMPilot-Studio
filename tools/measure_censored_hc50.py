"""Should the right-censored haemolysis peptides train the HC50 regressor, and how?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_censored_hc50.py

The catalogue holds peptides whose 50%-haemolysis reading is a BOUND: the assay reached its
highest tested dose without 50% lysis, so the record says ">200 uM" and the `hc50` column is
NULL. They never reach training. Their bounds are systematically higher than the rows that do
train, so they are the SAFE peptides, and discarding them is the one treatment every field
that has studied censoring rejects (Beal 2001; Ahn 2008; Bergstrand & Karlsson 2009).

This script trains nothing into the repository and writes no artifact. It rebuilds the split
over the COMBINED set -- censored rows change the cluster structure, so swapping labels into an
old split would leak (Sidorczuk 2022) -- fits five configurations, and scores each two ways:

  on the uncensored test rows   Spearman / R2 / median fold error   (the shipped view)
  on the censored test rows     bound satisfaction / median shortfall

The second view is the one that cannot be seen today: the shipped test set is uncensored by
construction, which is the haemolytic half, so a model that under-predicts the safety of safe
peptides is scored on a set from which those peptides are absent.

The gate is the paired bootstrap on bound satisfaction. The repository ships a measured gain
only when its 95% interval excludes zero (docs/evaluation.md, the organism-specific MIC
models). That rule was written for a ranking claim; the claim here is directional, so the
interval is computed on the quantity actually claimed.
"""
import sys, math, json, random, sqlite3, statistics, collections
sys.path.insert(0, "backend")
from amp.tools.predictor_training import (collect_labelled_rows, assign_similarity_components,
    _cluster_split, _features, aac_features, _cluster_key, _rank_correlation, PLAUSIBLE)
from amp.measure.endpoints import is_haemolysis_half
from amp.tools.sequence_utils import normalize_sequence
from sklearn.ensemble import RandomForestRegressor

SEEDS = list(range(16))
LOW, HIGH = PLAUSIBLE["hc50_regressor"]
FOREST = dict(n_estimators=80, min_samples_leaf=3, random_state=0, n_jobs=-1)
# A 50%-haemolysis endpoint. "50% cell death", LC50, IC50, LD50 and EC50 are different
# endpoints on different cells and do not belong in a haemolysis label, however similar the
# number looks -- 105 catalogue peptides are censored on one of those and are excluded here.
# The vocabulary lives in amp.measure.endpoints. This file used to keep its own copy of it,
# and so did predictor_training; a definition that exists twice is one the third reader can
# be written without, and the third reader was the percent-lysis task, which kept 211
# cell-death readings. See tools/measure_endpoint_contamination.py.


def seeded_split(rows, seed, test_fraction=0.2):
    """Cluster-disjoint split that actually varies with the seed.

    `predictor_training._cluster_split` takes no seed: it orders clusters by a stable hash and
    fills the test side from the front, so it returns the SAME split every time. That is right
    for reproducing a shipped artifact and wrong for estimating how a gain generalises -- over
    "seeds" it varies the forest only, and the spread it reports is forest noise, which is far
    narrower than split noise. Every interval measured that way understates uncertainty.
    """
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


def censored_rows(exclude: set[str]) -> list[dict]:
    """Right-censored 50%-haemolysis peptides, under the filters the trained rows pass."""
    from runtime.project_paths import repo_root
    path = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True); db.row_factory = sqlite3.Row
    out, seen = [], set()
    try:
        for row in db.execute("SELECT accession,sequence,hc50,detail_json FROM peptides "
                              "WHERE wet=1 AND sequence IS NOT NULL AND detail_json IS NOT NULL"):
            if row["hc50"] is not None:
                continue
            sequence = normalize_sequence(str(row["sequence"] or ""))
            if (len(sequence) < 5 or len(sequence) > 80 or sequence in seen or sequence in exclude
                    or set(sequence) - set("ACDEFGHIKLMNPQRSTVWY")):
                continue
            try:
                readings = (json.loads(row["detail_json"]) or {}).get("hem") or []
            except (ValueError, TypeError):
                continue
            bounds = []
            for reading in readings:
                if str(reading.get("cen") or "").strip() != ">" or not reading.get("uM"):
                    continue
                if not is_haemolysis_half(reading.get("label"), reading.get("pct")):
                    continue
                value = float(reading["uM"])
                if LOW <= value <= HIGH:
                    bounds.append(value)
            if not bounds:
                continue
            seen.add(sequence)
            # The tightest bound is the only one every reading agrees with.
            out.append({"candidate_id": row["accession"], "bound": min(bounds),
                        "features": _features(sequence) + aac_features(sequence),
                        "label": None, "cluster_key": _cluster_key(sequence),
                        "_sequence": sequence})
    finally:
        db.close()
    return out


def fit(train, seed, scheme, k=1.0):
    """Returns a fitted forest. `train` carries uncensored rows and, bar scheme A, bounds."""
    rows = [r for r in train if r["label"] is not None]
    cens = [r for r in train if r["label"] is None]
    x = [r["features"] for r in rows]; y = [math.log10(r["label"]) for r in rows]
    if scheme != "A" and cens:
        if scheme == "Bshuf":
            drawn = [math.log10(r["bound"]) for r in cens]
            random.Random(seed).shuffle(drawn)
            x += [r["features"] for r in cens]; y += drawn
        elif scheme == "Bconst":
            # Every censored row gets ONE value. If this matches B, the per-row bound carries
            # nothing and all that was learned is a binary "this peptide did not lyse".
            constant = math.log10(statistics.median([r["bound"] for r in cens]))
            x += [r["features"] for r in cens]; y += [constant] * len(cens)
        elif scheme == "boundk":
            x += [r["features"] for r in cens]
            y += [math.log10(r["bound"] * k) for r in cens]
        else:                                            # B, and EM's initialisation
            x += [r["features"] for r in cens]
            y += [math.log10(r["bound"]) for r in cens]
    model = RandomForestRegressor(**{**FOREST, "random_state": seed}).fit(x, y)
    if scheme != "EM" or not cens:
        return model
    # Buckley-James style self-consistency: the bound is a lower bound, so an imputed value
    # is never allowed below it, and never pinned to it either.
    n_uncensored, cx = len(rows), [r["features"] for r in cens]
    floors = [math.log10(r["bound"]) for r in cens]
    for _ in range(10):
        imputed = [max(f, p) for f, p in zip(floors, model.predict(cx))]
        if imputed == y[n_uncensored:]:
            break
        y = y[:n_uncensored] + imputed
        model = RandomForestRegressor(**{**FOREST, "random_state": seed}).fit(x, y)
    return model


def score(model, test):
    """The shipped view on uncensored rows, and the directional view on censored ones."""
    out = {}
    plain = [r for r in test if r["label"] is not None]
    if plain:
        truth = [r["label"] for r in plain]
        pred = [10.0 ** v for v in model.predict([r["features"] for r in plain])]
        out["spearman"] = _rank_correlation(truth, pred)
        mean = statistics.fmean(truth)
        ss_res = sum((t - p) ** 2 for t, p in zip(truth, pred))
        ss_tot = sum((t - mean) ** 2 for t in truth)
        out["r2"] = 1.0 - ss_res / ss_tot if ss_tot else float("nan")
        out["fold"] = statistics.median([max(t, p) / max(min(t, p), 1e-9) for t, p in zip(truth, pred)])
    cens = [r for r in test if r["label"] is None]
    if cens:
        pred = [10.0 ** v for v in model.predict([r["features"] for r in cens])]
        ok = [bool(p >= r["bound"]) for p, r in zip(pred, cens)]
        short = [r["bound"] / p for p, r in zip(pred, cens) if p < r["bound"]]
        out["satisfied"] = statistics.fmean([1.0 if v else 0.0 for v in ok])
        out["shortfall"] = statistics.median(short) if short else 1.0
        out["per_peptide"] = ok
        # The decisive one. If the per-row bound VALUES carry information this model can use,
        # its predictions must order the censored peptides by their bounds. A scheme that was
        # given one constant for every censored row knows nothing about individual bounds, so
        # it is the floor this has to clear.
        out["bound_rho"] = _rank_correlation([r["bound"] for r in cens], pred)
    return out


def main():
    trained = collect_labelled_rows("hc50_regressor")
    for row in trained:                      # the shipped recipe: 14 scalars + 20 AAC
        row["features"] = row["features"] + aac_features(row["_sequence"])
        row["bound"] = None
    cens = censored_rows({r["_sequence"] for r in trained})
    print(f"uncensored rows {len(trained)}   censored rows {len(cens)}   "
          f"censored fraction {len(cens)/(len(trained)+len(cens)):.3f}")
    print(f"median label {statistics.median([r['label'] for r in trained]):.1f} uM   "
          f"median bound {statistics.median([r['bound'] for r in cens]):.1f} uM")
    print("bound strata: " + "  ".join(
        f"{b}:{n}" for b, n in sorted(collections.Counter(r["bound"] for r in cens).most_common(6))))

    schemes = ["A", "B", "EM", "boundk", "Bconst", "Bshuf"]
    runs = {s: [] for s in schemes}
    paired = {s: [] for s in schemes}        # per seed: list of (A_ok, scheme_ok) per peptide
    for seed in SEEDS:
        rows = trained + cens
        assign_similarity_components(rows, threshold=.8)
        train, test = seeded_split(rows, seed, test_fraction=0.2)
        if not [r for r in test if r["label"] is None]:
            continue
        # k for bound x k is chosen inside TRAIN, never on test.
        inner_train, inner_valid = seeded_split(train, seed + 9000, test_fraction=0.25)
        best_k, best = 1.0, -1.0
        for k in (1.0, 1.5, 2.0, 3.0):
            got = score(fit(inner_train, seed, "boundk", k), inner_valid).get("satisfied", 0.0)
            if got > best:
                best_k, best = k, got
        base = score(fit(train, seed, "A"), test)
        for s in schemes:
            got = base if s == "A" else score(fit(train, seed, s, best_k), test)
            runs[s].append(got)
            if "per_peptide" in got and "per_peptide" in base:
                paired[s].append(list(zip(base["per_peptide"], got["per_peptide"])))
        print(f"  seed {seed:2d}  n_test_cens {len(base.get('per_peptide', []))}  k={best_k}")

    print(f"\n{'scheme':8s} {'spearman':>9s} {'R2':>8s} {'fold':>7s} {'bound ok':>9s} {'shortfall':>10s} {'rho(pred,bound)':>16s}")
    for s in schemes:
        g = runs[s]
        print(f"{s:8s} {statistics.fmean([x['spearman'] for x in g]):9.4f} "
              f"{statistics.fmean([x['r2'] for x in g]):8.4f} "
              f"{statistics.fmean([x['fold'] for x in g]):7.3f} "
              f"{statistics.fmean([x['satisfied'] for x in g]):8.1%} "
              f"{statistics.fmean([x['shortfall'] for x in g]):9.2f}x"
              f"{statistics.fmean([x['bound_rho'] for x in g]):16.4f}")

    # Paired contrasts on the UNCENSORED test rows -- the only genuine measured
    # concentrations in this experiment. Per-seed deltas, as the organism rule is stated.
    print("\npaired per-seed contrasts on uncensored-row Spearman (16 splits):")
    def contrast(hi, lo, field):
        d = [a[field] - b[field] for a, b in zip(runs[hi], runs[lo])]
        draws = sorted(statistics.fmean([d[rng2.randrange(len(d))] for _ in range(len(d))])
                       for _ in range(4000))
        lo_ci, hi_ci = draws[int(.025 * len(draws))], draws[int(.975 * len(draws))]
        print(f"  {hi:>7s} - {lo:<7s} {field:<9s} {statistics.fmean(d):+.4f}  "
              f"95% CI [{lo_ci:+.4f}, {hi_ci:+.4f}]  excludes zero: "
              f"{'YES' if lo_ci > 0 or hi_ci < 0 else 'no':3s}  positive in "
              f"{sum(1 for v in d if v > 0)}/{len(d)}")
    rng2 = random.Random(777)
    for field in ("spearman", "fold", "r2", "bound_rho"):
        for hi, lo in (("B", "A"), ("EM", "A"), ("Bconst", "A"), ("boundk", "A"),
                       ("B", "Bconst"), ("EM", "Bconst"), ("B", "Bshuf"), ("EM", "B")):
            contrast(hi, lo, field)
        print()

    # The gate. Cluster bootstrap inside each seed, averaged over seeds, percentile interval.
    print("\npaired bootstrap of the bound-satisfaction gain over A (2000 draws):")
    rng = random.Random(12345)
    for s in schemes:
        if s == "A" or not paired[s]:
            continue
        point = statistics.fmean([statistics.fmean([b - a for a, b in per]) for per in paired[s]])
        draws = []
        for _ in range(2000):
            per_seed = []
            for per in paired[s]:
                pick = [per[rng.randrange(len(per))] for _ in range(len(per))]
                per_seed.append(statistics.fmean([b - a for a, b in pick]))
            draws.append(statistics.fmean(per_seed))
        draws.sort()
        lo, hi = draws[int(.025 * len(draws))], draws[int(.975 * len(draws))]
        wins = sum(1 for per in paired[s]
                   if statistics.fmean([b - a for a, b in per]) > 0)
        print(f"  {s:7s} {point:+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]  "
              f"excludes zero: {'YES' if lo > 0 else 'no':3s}  positive in {wins}/{len(paired[s])} seeds")


if __name__ == "__main__":
    main()
