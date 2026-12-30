from __future__ import annotations

import argparse
import json
import sys
from inspect import signature
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from amp.tools.predictor_training import train_predictor_baselines


def main() -> None:
    parser = argparse.ArgumentParser(description="Train local AMP predictor baseline models.")
    # Defaults are taken from `train_predictor_baselines` itself rather than restated here.
    # They were restated, and they drifted: the function's cap was raised to 50000 with a
    # comment reading "The cap was discarding roughly half the usable MIC rows and a fifth of
    # the hemolysis readings", and this CLI -- the only caller that ever runs a retrain -- kept
    # passing 5000 and overriding it. So every shipped model was trained on 5000 rows of the
    # 9335 available, and the comment recording the fix sat above a default nothing used.
    # The cap is applied before assign_similarity_components, so it changes the clustering too.
    defaults = {name: parameter.default
                for name, parameter in signature(train_predictor_baselines).parameters.items()}
    parser.add_argument("--output-dir", default=defaults["output_dir"])
    parser.add_argument("--min-rows", type=int, default=defaults["min_rows"])
    parser.add_argument("--max-rows-per-task", type=int, default=defaults["max_rows_per_task"])
    args = parser.parse_args()
    report = train_predictor_baselines(
        output_dir=args.output_dir,
        min_rows=args.min_rows,
        max_rows_per_task=args.max_rows_per_task,
    )
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
