"""What the observation table holds, and that it loses nothing the shipped labels had.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_observation_coverage.py

`amp.measure.observations` keeps one row per reading. The trained baselines keep one number
per peptide: the lowest MIC against any organism, every censored reading discarded. This
script reports what the difference is, and checks the two against each other -- the per-peptide
minimum over the table's exact and interval rows has to reproduce the shipped label set
exactly, peptide for peptide and value for value, or the table has changed something it was
only supposed to refine.

It writes no artifact and trains nothing.
"""
import collections
import json
import sys

sys.path.insert(0, "backend")

from amp.measure.observations import (EXACT, HAEMOLYSIS_PERCENT, INTERVAL, MIC,
                                      WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR,
                                      coverage, load_observations)
from amp.tools.predictor_training import catalog_records, collect_labelled_rows


def table(title: str, rows: list[tuple[str, object]]) -> None:
    print(f"\n=== {title} ===")
    width = max((len(str(name)) for name, _ in rows), default=0)
    for name, value in rows:
        print(f"  {str(name):<{width}}  {value}")


def main() -> None:
    for endpoint in (MIC, HAEMOLYSIS_PERCENT):
        for status in (WET_LAB_MEASURED, WET_LAB_MEASURED_OR_UNCLEAR):
            dropped = collections.Counter()
            observations = load_observations(endpoint, wet_lab_status=status, counts=dropped)
            if not observations:
                print(f"\n{endpoint} / {status}: the catalogue is not built")
                continue
            report = coverage(observations, dropped=dropped)
            print(f"\n################ {endpoint} / wet-lab status: {status} ################")
            table("rows", [
                ("observations", report.observations),
                ("peptides", report.peptides),
                ("targets (organism|strain)", report.targets),
                ("organisms", report.organisms),
                ("unit conversion applied", f"{report.converted} "
                 f"({report.converted / report.observations:.1%})"),
                ("molecular form incomplete", report.incomplete_molecular_form),
            ])
            table("observation channel", [
                (channel, f"{count:6d}  {count / report.observations:6.2%}")
                for channel, count in report.by_channel.items()])
            table("reported unit", list(report.by_unit.items())[:8])
            table("organism class", list(report.by_organism_class.items()))
            table("studies (a peptide's record citing exactly one paper)", [
                ("studies", report.studies),
                ("peptides with a study", report.peptides_with_a_study),
                ("observations with a study", report.observations_with_a_study),
                ("studies with >= 6 peptides", report.studies_with_at_least_six_peptides),
            ])
            table("dropped, with the reason", list(report.dropped.items()))

            by_study = collections.Counter(o.study_key for o in observations if o.study_key)
            peptides = collections.defaultdict(set)
            targets = collections.defaultdict(set)
            censored = collections.Counter()
            for observation in observations:
                if observation.study_key:
                    peptides[observation.study_key].add(observation.peptide_id)
                    targets[observation.study_key].add(observation.target_key)
                    censored[observation.study_key] += observation.is_censored
            biggest = sorted(by_study, key=lambda key: -len(peptides[key]))[:12]
            print(f"\n=== the twelve largest studies ===")
            print(f"  {'paper':<18}{'peptides':>9}{'readings':>9}{'censored':>9}{'targets':>9}")
            for key in biggest:
                print(f"  {key:<18}{len(peptides[key]):>9}{by_study[key]:>9}"
                      f"{censored[key]:>9}{len(targets[key]):>9}")

            if endpoint == MIC and status == WET_LAB_MEASURED:
                print("\n=== against the shipped MIC labels ===")
                shipped = {row["_sequence"]: row["label"] for row in
                           collect_labelled_rows("mic_regressor", catalog_records("mic_regressor"))}
                rebuilt: dict[str, list[float]] = {}
                for observation in observations:
                    if observation.channel in (EXACT, INTERVAL):
                        rebuilt.setdefault(observation.sequence, []).append(observation.low_um)
                minima = {sequence: min(values) for sequence, values in rebuilt.items()}
                only_shipped = set(shipped) - set(minima)
                only_table = set(minima) - set(shipped)
                differing = [sequence for sequence in set(shipped) & set(minima)
                             if abs(shipped[sequence] - minima[sequence]) > 1e-9]
                print(f"  shipped labels {len(shipped)}   table minima {len(minima)}")
                print(f"  peptides only in the shipped labels : {len(only_shipped)}")
                print(f"  peptides only in the table          : {len(only_table)}")
                print(f"  minima that differ                  : {len(differing)}")
                if only_shipped or only_table or differing:
                    raise SystemExit("FAIL: the observation table is not a refinement of the "
                                     "shipped labels; one of them has changed what it keeps")
                print(f"  the table holds {report.observations / len(shipped):.1f}x the rows "
                      f"the labels do, and {sum(1 for o in observations if o.is_censored)} "
                      "readings the labels cannot represent at all")

    print("\n" + json.dumps({"note": "coverage() is the one definition of these counts; the "
                             "science test reads the same function."}, indent=2))


if __name__ == "__main__":
    main()
