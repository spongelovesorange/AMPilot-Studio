"""What do the right-censored haemolysis peptides buy a classifier at the field's threshold?

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_hemolysis_classifier.py

`tools/measure_censored_hc50.py` establishes that the per-row bound VALUES add nothing to a
regressor over a single constant: B - Bconst on the uncensored rows is -0.0074, 95% CI
[-0.0288, +0.0129]. What those rows do carry is one bit -- the assay reached its top dose
without 50% lysis -- and the honest vehicle for one bit is a classifier.

The threshold is 100 uM, fixed, because that is the field's: HemoPI (Chaudhary 2016) treats
EC50/HC50 <= 100 uM as haemolytic and "rest were considered as non-hemolytic"; HemoPI2
(Rathore 2025) splits its 1,926 rows at the same 100 uM into 891/1,035. It is deliberately NOT
"is HC50 above the highest tested dose", which would learn which dose an experimenter stopped
at -- a submission convention, not chemistry.

A censored row with a bound >= 100 uM is an unambiguous negative: it did not reach 50% lysis
at or above the threshold. A censored row with a bound below 100 uM says nothing about the
100 uM question and is dropped, not guessed.
"""
import sys, math, random, statistics, collections
sys.path.insert(0, "backend")
from amp.tools.predictor_training import (collect_labelled_rows, assign_similarity_components,
    _features, aac_features)
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import roc_auc_score
sys.path.insert(0, "tools")
from measure_censored_hc50 import censored_rows, seeded_split

THRESHOLD = 100.0
SEEDS = list(range(16))


def main():
    trained = collect_labelled_rows("hc50_regressor")
    for row in trained:
        row["features"] = row["features"] + aac_features(row["_sequence"])
        row["y"] = 0 if float(row["label"]) > THRESHOLD else 1      # 1 = haemolytic
        row["from_bound"] = False
    cens = [r for r in censored_rows({r["_sequence"] for r in trained}) if r["bound"] >= THRESHOLD]
    for row in cens:
        row["y"] = 0
        row["from_bound"] = True
    dropped = len(censored_rows({r["_sequence"] for r in trained})) - len(cens)
    base = collections.Counter(r["y"] for r in trained)
    print(f"measured rows {len(trained)}   haemolytic {base[1]}  non-haemolytic {base[0]}")
    print(f"censored rows usable at {THRESHOLD:g} uM: {len(cens)} (all negative); "
          f"dropped for a bound below the threshold: {dropped}")

    with_cens, without = [], []
    for seed in SEEDS:
        rows = trained + cens
        assign_similarity_components(rows, threshold=.8)
        train, test = seeded_split(rows, seed, test_fraction=0.2)
        # Scored only on MEASURED peptides: a row that is a negative because its assay stopped
        # is not independent evidence that the classifier is right about it.
        test = [r for r in test if not r["from_bound"]]
        if len({r["y"] for r in test}) < 2:
            continue
        yt = [r["y"] for r in test]; xt = [r["features"] for r in test]
        for tag, rows_in, sink in (("with", train, with_cens),
                                   ("without", [r for r in train if not r["from_bound"]], without)):
            if len({r["y"] for r in rows_in}) < 2:
                continue
            model = RandomForestClassifier(n_estimators=300, min_samples_leaf=2,
                                           random_state=seed, n_jobs=-1, class_weight="balanced")
            model.fit([r["features"] for r in rows_in], [r["y"] for r in rows_in])
            sink.append(roc_auc_score(yt, model.predict_proba(xt)[:, 1]))

    print(f"\nheld-out ROC-AUC on measured peptides, {len(with_cens)} cluster-disjoint splits")
    print(f"  with the censored rows     {statistics.fmean(with_cens):.4f} "
          f"+/- {statistics.stdev(with_cens):.4f}")
    print(f"  without them               {statistics.fmean(without):.4f} "
          f"+/- {statistics.stdev(without):.4f}")
    delta = [a - b for a, b in zip(with_cens, without)]
    rng = random.Random(4242)
    draws = sorted(statistics.fmean([delta[rng.randrange(len(delta))] for _ in range(len(delta))])
                   for _ in range(4000))
    lo, hi = draws[int(.025 * len(draws))], draws[int(.975 * len(draws))]
    print(f"  paired gain                {statistics.fmean(delta):+.4f}  95% CI [{lo:+.4f}, {hi:+.4f}]"
          f"  excludes zero: {'YES' if lo > 0 else 'no'}  positive in {sum(1 for d in delta if d > 0)}/{len(delta)}")


if __name__ == "__main__":
    main()
