"""Every shipped regressor was trained on 5000 rows of the 9335 available.

`train_predictor_baselines` caps rows per task, and its default was raised to 50000 with a
comment above it reading: "The cap was discarding roughly half the usable MIC rows and a fifth
of the hemolysis readings. Training on everything the catalogue offers costs a couple of
minutes once."

`tools/scripts/train_predictors.py` is the only caller that ever runs a retrain, and it passed
`--max-rows-per-task` with its own default of **5000**, overriding the function on every run.
So the fix changed the signature and the comment recorded it as done, while the consequential
copy stayed stale -- one rule in two places with the wrong one winning, which is the defect
shape this whole audit kept finding.

Measured cost, paired over 10 seeds with the test rows held fixed and only the capped-out
training rows removed: pooled MIC training rows 2983 -> 5555, Spearman +0.0210
[+0.0110, +0.0310] (9/10), R2 +0.0208, median fold error -0.0988 (0/10 worse); hemolysis
percent Spearman +0.0143 (10/10); MIC vs E. coli neutral. That is roughly twice the gain of
the only hyperparameter change the same audit was willing to adopt, for one integer.

The cap is applied BEFORE assign_similarity_components, so it does not merely subsample --
it changes which similarity components exist and therefore the split itself.

The CLI now reads the function's defaults through `inspect.signature` instead of restating
them, so there is one place for each of them to live.
"""
import ast
import pathlib
from inspect import signature

from amp.tools.predictor_training import train_predictor_baselines

CLI = pathlib.Path(__file__).resolve().parents[2] / "tools" / "scripts" / "train_predictors.py"


def add_argument_calls():
    """Every parser.add_argument(...) in the CLI, as (flag, keywords) pairs."""
    tree = ast.parse(CLI.read_text())
    found = []
    for node in ast.walk(tree):
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                and node.func.attr == "add_argument" and node.args):
            flag = node.args[0].value if isinstance(node.args[0], ast.Constant) else None
            found.append((flag, {k.arg: k.value for k in node.keywords}))
    return found


def test_the_cli_does_not_hardcode_any_default():
    """A literal here is a second copy of a number that lives in the function signature."""
    offenders = []
    for flag, keywords in add_argument_calls():
        default = keywords.get("default")
        if isinstance(default, ast.Constant) and default.value is not None:
            offenders.append((flag, default.value))
    assert not offenders, (
        f"these CLI defaults are restated rather than read from train_predictor_baselines: "
        f"{offenders}. That is how --max-rows-per-task came to override the function with 5000.")


def test_every_cli_default_comes_from_the_function_signature():
    parameters = signature(train_predictor_baselines).parameters
    for flag, keywords in add_argument_calls():
        if flag == "-h":
            continue
        name = str(flag).lstrip("-").replace("-", "_")
        assert name in parameters, f"{flag} has no matching parameter to take its default from"
        assert "default" in keywords, f"{flag} declares no default at all"


def test_the_row_cap_is_the_one_the_comment_describes():
    """The number the function's own comment says it was raised to."""
    assert signature(train_predictor_baselines).parameters["max_rows_per_task"].default == 50000


def test_the_cap_still_exists():
    """It is a ceiling against a future much larger import, not something to delete."""
    source = pathlib.Path(
        __file__).resolve().parents[2] / "backend/amp/tools/predictor_training.py"
    assert "if len(rows) > max_rows_per_task:" in source.read_text()
