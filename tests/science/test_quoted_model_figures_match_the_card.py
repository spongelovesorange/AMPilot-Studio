"""A held-out figure quoted in prose has to be the one in the model card.

The cytotoxicity regressor's R-squared has moved three times: -0.785 before the descriptor
corrections, -0.830 after them, and -0.9899 after the hydrophobic-moment fix changed a model
input and the regressors were retrained again. The card was updated every time. The prose was
not: two docstrings and a paragraph of docs/evaluation.md were still quoting -0.830 one retrain
later, and a fourth copy was written from them during this audit -- by reading the wrong twin
out of the repository rather than the card.

A number a reader uses to judge whether to trust a prediction is not decoration, so it gets
the same treatment as the value itself: one source, and a test that the copies agree with it.
"""
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CARD = ROOT / "backend/amp/data/model_cards/cytotoxicity_ic50_regressor_baseline.json"

# Everywhere the cytotoxicity regressor's quality is quoted to a reader, in prose rather than
# read from the card at runtime. Adding a file here is how a new quote gets covered.
QUOTING_FILES = [
    "backend/amp/analysis/candidate_evidence_dossier.py",
    "backend/amp/evaluation/registry.py",
    "frontend/studio/components/ResearchPanel.vue",
    "docs/evaluation.md",
    "docs/measurement_provenance.md",
]

# "R² −0.99", "R-squared is -0.99", "R^2 -0.99" -- the minus may be ASCII or U+2212.
R2_CLAIM = re.compile(r"R(?:²|\^2|-squared)\s*(?:is\s*)?(?:of\s*)?([−-]\s*\d\.\d+)")
# Tight on purpose. At 400 characters the window reached HemoPI2's R-squared -0.025 because the
# word "toxicity" happened to sit in the same paragraph, and a guard that fires on a correct
# number beside an unrelated one teaches you to switch it off.
NEARBY = 110


def card_r2():
    return float(json.loads(CARD.read_text())["metrics"]["r2"])


def test_the_card_is_the_only_place_the_figure_is_computed_from():
    assert CARD.exists()
    metrics = json.loads(CARD.read_text())["metrics"]
    assert "r2" in metrics and "spearman" in metrics


@pytest.mark.parametrize("relative", QUOTING_FILES)
def test_the_cytotoxicity_figures_match_the_model_card(relative):
    """Every R-squared quoted within 110 characters of "cytotox" must round to the card's."""
    text = (ROOT / relative).read_text()
    expected = round(card_r2(), 2)
    lowered = text.lower()
    wrong = []
    for match in R2_CLAIM.finditer(text):
        window = lowered[max(0, match.start() - NEARBY):match.end() + NEARBY]
        if "cytotox" not in window:
            continue
        quoted = float(match.group(1).replace("−", "-").replace(" ", ""))
        if round(quoted, 2) != expected:
            wrong.append((match.group(0).strip(), text[:match.start()].count("\n") + 1))
    assert not wrong, (
        f"{relative} quotes a cytotoxicity R-squared the card does not support "
        f"(card says {expected}): {wrong}")


def test_the_guard_fails_on_the_figure_that_actually_drifted():
    """A guard that cannot fail is the kind of test that held the phantom feature bank up.

    -0.830 is the value three places were still quoting, so the check has to reject it.
    """
    stale = "the cytotoxicity regressor's held-out R-squared is -0.830 here"
    expected = round(card_r2(), 2)
    match = R2_CLAIM.search(stale)
    assert match, "the pattern no longer recognises the form the stale quotes were written in"
    assert round(float(match.group(1).replace("−", "-")), 2) != expected
