"""Does fitting log10(target) beat fitting raw micromolar? Measured over 10 forest seeds.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_target_space.py

The regressors fit `y_train = [row["label"] for row in train_rows]` -- raw micromolar. MIC over
9,335 rows has median 4 uM, maximum 1000 and mean 28.2, so a squared-error fit in linear space
spends almost all of its loss on a handful of large values. Every published regressor for these
endpoints works in log space.

This script is the evidence behind the table in docs/evaluation.md. It trains nothing into the
repository and writes nothing: it builds the same homology-controlled split the real training
uses, fits both spaces, and prints mean +/- sd over 10 seeds for R2 in the fitted space,
Spearman, and median fold error. Report all three: R2 alone is what hid this.

The seed varies the FOREST and not the split. `_cluster_split` takes no seed -- it orders
clusters by a stable hash and fills the test side from the front -- so all ten runs score the
same partition, and the sd below is forest noise. That is fine for this comparison, where the
effect is an order of magnitude larger than either source of noise, and it is NOT fine for a
small gain: see tools/measure_censored_hc50.py, which carries a seeded split for that reason.
"""
import sys, math, statistics
sys.path.insert(0, "backend")
from amp.tools.predictor_training import (collect_labelled_rows, catalog_records,
    catalog_class_records, assign_similarity_components, _cluster_split,
    _rank_correlation, _regression_metrics)
from sklearn.ensemble import RandomForestRegressor

def fold(truth, pred):
    fe = [max(t, p) / max(min(t, p), 1e-9) for t, p in zip(truth, pred) if t > 0 and p > 0]
    return statistics.median(fe) if fe else float("nan")

def one(rows, seed, space, **rf):
    assign_similarity_components(rows, threshold=.8)
    train, test = _cluster_split(rows, test_fraction=0.2)
    if len(train) < 50 or len(test) < 20: return None
    t = (lambda v: math.log10(v)) if space == "log10" else (lambda v: v)
    inv = (lambda v: 10 ** v) if space == "log10" else (lambda v: v)
    m = RandomForestRegressor(random_state=seed, n_jobs=-1, **rf)
    m.fit([r["features"] for r in train], [t(float(r["label"])) for r in train])
    ps = list(m.predict([r["features"] for r in test]))
    yte = [float(r["label"]) for r in test]
    puM = [inv(v) for v in ps]
    return (_regression_metrics([t(v) for v in yte], ps).get("r2"),
            _rank_correlation(yte, puM), fold(yte, puM))

def report(name, make_rows, rf, label):
    acc = {"raw": [[], [], []], "log10": [[], [], []]}
    for seed in range(10):
        rows = [r for r in make_rows() if float(r["label"]) > 0]
        for space in ("raw", "log10"):
            got = one(list(rows), seed, space, **rf)
            if got is None: continue
            for i, v in enumerate(got):
                acc[space][i].append(v)
    if not acc["log10"][0]: print(f"  {name}: skipped"); return
    ms = lambda xs: (statistics.mean(xs), statistics.stdev(xs) if len(xs) > 1 else 0.0)
    print(f"  {name}  [{label}]")
    for space in ("raw", "log10"):
        (r2, r2sd), (rho, rhosd), (fe, fesd) = (ms(acc[space][0]), ms(acc[space][1]), ms(acc[space][2]))
        print(f"     {space:<6} R2 {r2:>7.4f} +/- {r2sd:.4f}   Spearman {rho:>6.4f} +/- {rhosd:.4f}"
              f"   fold {fe:>5.2f}x +/- {fesd:.2f}")

SHIPPED = {"n_estimators": 300, "min_samples_leaf": 1}   # sklearn-ish default shape
MINE    = {"n_estimators": 400, "min_samples_leaf": 2}
TASKS = [
    ("MIC pooled",        lambda: collect_labelled_rows("mic_regressor")),
    ("MIC E. coli",       lambda: collect_labelled_rows("mic_regressor", catalog_records("mic_regressor", "escherichia coli"))),
    ("HC50",              lambda: collect_labelled_rows("hc50_regressor")),
    ("Cytotoxicity IC50", lambda: collect_labelled_rows("cytotoxicity_ic50_regressor")),
]
print("10 FOREST SEEDS ON ONE SPLIT, mean +/- sd. Only the target space differs per block.")
print()
for rf, label in ((MINE, "n_est=400 leaf=2"), (SHIPPED, "n_est=300 leaf=1")):
    for name, make in TASKS:
        report(name, make, rf, label)
    print()
