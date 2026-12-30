"""Every figure in a documentation TABLE has to be the one in the model card.

`test_quoted_model_figures_match_the_card.py` guards figures quoted in prose, and it cannot see
these: its pattern requires the literal "R²" within 110 characters of the number, and in a
markdown table the header sits in its own row, arbitrarily far from the cell. So the nine-row
table in docs/measurement_provenance.md §2 was never covered, and on 2026-10-13 **eight of its
nine rows disagreed with the cards** -- including a fourth surviving copy of the cytotoxicity
R² −0.830 that the prose guard was written to kill, and train-row counts from a generation of
models two retrains old. Only the external HemoPI2 row was right, because it never retrains.

A retrain changes every one of these numbers at once. Nothing but a test keeps them together,
and a test that only reads prose is not that test.
"""
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
CARDS = ROOT / "backend/amp/data/model_cards"

# The one mapping from a documented row label to the card that owns its numbers.
PROVENANCE_ROWS = {
    "cytotoxicity IC50": "cytotoxicity_ic50_regressor_baseline.json",
    "MIC, *S. aureus*": "mic_staphylococcus_aureus_regressor_baseline.json",
    "MIC, Gram-positives": "mic_gram_positive_regressor_baseline.json",
    "HemoPI2 HC50 (external)": "hc50_hemopi2_external.json",
    "HC50, local": "hc50_regressor_baseline.json",
    "hemolysis percent": "hemolysis_percent_regressor_baseline.json",
    "MIC, *E. coli*": "mic_escherichia_coli_regressor_baseline.json",
    "MIC, Gram-negatives": "mic_gram_negative_regressor_baseline.json",
    "MIC, *K. pneumoniae*": "mic_klebsiella_pneumoniae_regressor_baseline.json",
    "MIC, pooled": "mic_regressor_baseline.json",
    "MIC, *S. epidermidis*": "mic_staphylococcus_epidermidis_regressor_baseline.json",
}

# (endpoint, a substring of the Model cell) -> card. The endpoint alone is NOT a key: the
# headline table has TWO rows reading "Hemolysis HC50", one for HemoPI2 and one for the local
# baseline. Keying on the endpoint silently dropped one of them, and a mutation check found it
# had dropped the local HC50 row -- the row this change was editing.
EVALUATION_ROWS = {
    ("MIC vs *S. epidermidis*", "local"): "mic_staphylococcus_epidermidis_regressor_baseline.json",
    ("MIC vs Gram-negatives", "local"): "mic_gram_negative_regressor_baseline.json",
    ("MIC vs *E. coli*", "local"): "mic_escherichia_coli_regressor_baseline.json",
    ("MIC vs *K. pneumoniae*", "local"): "mic_klebsiella_pneumoniae_regressor_baseline.json",
    ("Mammalian cytotoxicity", "local"): "cytotoxicity_ic50_regressor_baseline.json",
    ("MIC, pooled", "local"): "mic_regressor_baseline.json",
    ("Hemolysis, % lysis", "local"): "hemolysis_percent_regressor_baseline.json",
    ("Hemolysis HC50", "local"): "hc50_regressor_baseline.json",
    ("Hemolysis HC50", "HemoPI2"): "hc50_hemopi2_external.json",
    ("MIC vs *S. aureus*", "local"): "mic_staphylococcus_aureus_regressor_baseline.json",
    ("MIC vs Gram-positives", "local"): "mic_gram_positive_regressor_baseline.json",
}


# A documented figure must be a correct rounding of the card's value at the decimals shown --
# not one rounding convention's answer. 0.1555 is written "+0.156" by a human and rounds to
# 0.155 under Python's banker's rounding, and both are honest; demanding one of them would make
# this guard fail on a true table.
def rounds_to(documented, exact, decimals):
    return documented is not None and abs(documented - float(exact)) <= 0.5 * 10 ** -decimals + 1e-9


def card(name):
    return json.loads((CARDS / name).read_text(encoding="utf-8"))


def number(cell):
    """A documented cell, as a float. U+2212 MINUS SIGN is a minus; an em dash is no value."""
    text = cell.strip().strip("*").replace("−", "-").replace("×", "").replace(",", "")
    if not text or text in {"—", "-", "--"}:
        return None
    match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def train_rows(cell):
    """The "569 rows" in a Model cell. Specifically that, not the first digits in the string:
    reading any number made "HemoPI2 (external)" report two training rows."""
    match = re.search(r"([\d,]+)\s+rows", cell)
    return float(match.group(1).replace(",", "")) if match else None


def table_rows(path, header_contains):
    """Every data row of the first markdown table whose header holds all of `header_contains`.

    A list, not a dict keyed by the first cell: a table may repeat a row label, and collapsing
    those loses a row without saying so.
    """
    rows, in_table = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            if in_table:
                break
            continue
        cells = [c.strip() for c in stripped.strip("|").split("|")]
        if not in_table:
            if all(token in stripped for token in header_contains):
                in_table = True
            continue
        if set("".join(cells)) <= set("-: "):
            continue
        rows.append(cells)
    return rows


def test_the_provenance_table_matches_every_card():
    table = table_rows(ROOT / "docs/measurement_provenance.md",
                       ["Model", "R²", "Spearman", "Train rows"])
    assert table, "the §2 table was not found; its header changed and this guard went blind"
    rows = {cells[0]: cells for cells in table}
    assert len(rows) == len(table), "the §2 table repeats a row label"
    missing = set(PROVENANCE_ROWS) - set(rows)
    assert not missing, f"documented rows disappeared from the table: {sorted(missing)}"
    wrong = []
    for label, name in PROVENANCE_ROWS.items():
        metrics = card(name)["metrics"]
        _, r2, spearman, train = rows[label][:4]
        for field, documented, exact, decimals in (
                ("R2", number(r2), metrics["r2"], 3),
                ("Spearman", number(spearman), metrics["spearman"], 3),
                ("train rows", number(train), card(name)["train_size"], 0)):
            if not rounds_to(documented, exact, decimals):
                wrong.append(f"{label} {field}: table {documented}, card {exact}")
    assert not wrong, "docs/measurement_provenance.md §2 disagrees with the cards:\n  " + \
                      "\n  ".join(wrong)


@pytest.mark.parametrize("key", sorted(EVALUATION_ROWS))
def test_the_evaluation_headline_table_matches_the_card(key):
    label, model_marker = key
    table = table_rows(ROOT / "docs/evaluation.md",
                       ["Endpoint", "Held-out ranking", "median fold error"])
    matches = [c for c in table if c[0] == label and model_marker.lower() in c[1].lower()]
    assert len(matches) == 1, (
        f"expected exactly one headline row for {label!r} whose model mentions "
        f"{model_marker!r}, found {len(matches)}")
    cells = matches[0]
    data = card(EVALUATION_ROWS[key])
    metrics = data["metrics"]
    # Held-out ranking, the bolded column the table is sorted by.
    assert rounds_to(number(cells[2]), metrics["spearman"], 3), (
        f"{label}: table ranking {cells[2]}, card {metrics['spearman']}")
    # The row count carried in the Model cell.
    documented_rows = train_rows(cells[1])
    if documented_rows is not None:
        assert documented_rows == float(data["train_size"]), (
            f"{label}: table says {documented_rows:.0f} train rows, card says {data['train_size']}")
    # R² in the fitted space, and the fold error, where the task reports them.
    if metrics.get("r2_in_fitted_space") is not None and number(cells[4]) is not None:
        assert rounds_to(number(cells[4]), metrics["r2_in_fitted_space"], 3), (
            f"{label}: table fitted-space R2 {cells[4]}, card {metrics['r2_in_fitted_space']}")
    if metrics.get("median_fold_error_x") is not None and number(cells[5]) is not None:
        assert rounds_to(number(cells[5]), metrics["median_fold_error_x"], 2), (
            f"{label}: table fold error {cells[5]}, card {metrics['median_fold_error_x']}")


def test_the_guard_rejects_the_figures_that_actually_drifted():
    """It has to fail on the real stale values, or it is decoration.

    These are the numbers docs/measurement_provenance.md §2 was carrying: the cytotoxicity R²
    from two retrains earlier, and a train-row count from before the row cap was raised.
    """
    assert number("**−0.830**") == -0.830
    assert number("2991") == 2991.0
    assert number("—") is None
    assert number("2.34×") == 2.34
    cyto = card("cytotoxicity_ic50_regressor_baseline.json")
    assert round(float(cyto["metrics"]["r2"]), 3) != -0.830
    assert float(card("mic_escherichia_coli_regressor_baseline.json")["train_size"]) != 2991.0
