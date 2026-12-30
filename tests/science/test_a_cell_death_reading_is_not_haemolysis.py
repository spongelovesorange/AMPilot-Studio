"""A number that looks like a percentage is not a haemolysis percentage.

The catalogue files every mammalian-cell reading in one `hem` bucket -- a peptide's effect
on a cell at a stated concentration -- and the endpoint survives only in the reading's
label. `"47% 溶血"` is red cells lysed; `"50% 细胞死亡"` is half of an unnamed cell line
dead; `"LC50"` is the dose that killed half of something.

Until 2026-10-15 the percent-lysis task kept all of them, so 211 cell-death readings over
180 peptides trained the model whose number a researcher reads as haemolysis, and were in
the test set the model card's metrics were computed on. The vocabulary that would have
caught it existed twice -- in `censored_bound_rows` and in `tools/measure_censored_hc50.py`
-- which is why the third reader could be written without it.

What a pass establishes: the vocabulary has one home, it classifies every endpoint phrase
in the shipped catalogue, no module reads that bucket without it, and the percent task's
rows are haemolysis readings only.
"""
from __future__ import annotations

import ast
import json
import pathlib
import sqlite3

import pytest

from amp.measure import endpoints
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


def hem_labels() -> list[str]:
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    db = sqlite3.connect(f"file:{CATALOGUE}?mode=ro", uri=True)
    try:
        out = []
        for (detail,) in db.execute("SELECT detail_json FROM peptides WHERE detail_json IS NOT NULL"):
            try:
                readings = (json.loads(detail) or {}).get("hem") or []
            except (ValueError, TypeError):
                continue
            out.extend(str(reading.get("label") or "") for reading in readings)
        return out
    finally:
        db.close()


def test_a_cell_death_percentage_is_not_a_haemolysis_percentage():
    assert endpoints.is_haemolysis_percent("47% 溶血")
    assert endpoints.is_haemolysis_percent("0% 溶血")
    assert not endpoints.is_haemolysis_percent("50% 细胞死亡")
    assert not endpoints.is_haemolysis_percent("92.3% 细胞死亡")
    # The percentage in the label is the reading's value, not part of the endpoint's name.
    assert endpoints.endpoint_phrase("13.9% 细胞死亡") == "细胞死亡"
    assert endpoints.stated_percent("13.9% 细胞死亡") == 13.9


def test_an_interpolated_half_dose_states_fifty_percent_and_says_so():
    """HC50 belongs to the percent task; which readout it came from travels with it."""
    assert endpoints.haemolysis_percent_reading("HC50") == (50.0, endpoints.INTERPOLATED_HALF)
    assert endpoints.haemolysis_percent_reading("HD50") == (50.0, endpoints.INTERPOLATED_HALF)
    assert endpoints.haemolysis_percent_reading("47% 溶血") == (47.0, endpoints.DIRECT_PERCENT)
    # MHC is haemolysis with no stated percentage -- the lowest dose with any detectable
    # lysis, which is a different quantity from the dose that lyses half.
    assert endpoints.haemolysis_percent_reading("MHC") is None
    assert endpoints.classify("MHC") == (endpoints.HAEMOLYSIS, endpoints.CONCENTRATION_MINIMUM)
    for other in ("LC50", "LD50", "IC50", "EC50"):
        assert endpoints.haemolysis_percent_reading(other) is None, other
        assert not endpoints.is_haemolysis_half(other, 50)


def test_the_half_lysis_endpoint_is_fifty_percent_and_not_a_substring():
    """`"50" in label` admitted 50.1-50.9% lysis, which is not the half-lysis endpoint."""
    assert endpoints.is_haemolysis_half("50% 溶血", 50.0)
    assert endpoints.is_haemolysis_half("HC50", 50.0)
    assert not endpoints.is_haemolysis_half("50.4% 溶血", 50.4)
    assert not endpoints.is_haemolysis_half("150% 溶血", 150.0)
    assert not endpoints.is_haemolysis_half("49% 溶血", 49.0)
    assert not endpoints.is_haemolysis_half("50% 细胞死亡", 50.0)


def test_the_vocabulary_classifies_every_reading_in_the_shipped_catalogue():
    """An unclassifiable phrase is a reading whose endpoint nobody has decided."""
    labels = hem_labels()
    assert labels, "the catalogue has no haemolysis readings at all"
    assert endpoints.unknown_phrases(labels) == {}


def test_only_one_module_decides_what_a_haemolysis_reading_is():
    """The vocabulary had two homes and a third reader written without it.

    Every module that reads the catalogue's `hem` bucket has to ask `amp.measure.endpoints`
    which endpoint a reading measures. A module that reads the bucket and does not import
    the vocabulary is either classifying readings by hand again or keeping all of them.
    """
    root = repo_root()
    readers, importers = [], []
    for path in list((root / "backend").rglob("*.py")) + list((root / "tools").rglob("*.py")):
        text = path.read_text(encoding="utf-8")
        if '"hem"' not in text and "'hem'" not in text:
            continue
        relative = str(path.relative_to(root))
        readers.append(relative)
        # Any import of the vocabulary module counts, absolute or relative: inside the
        # package it is `from .endpoints import ...`, outside it is the dotted path.
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and (node.module or "").split(".")[-1] == "endpoints":
                importers.append(relative)
                break
    assert readers, "no module reads the hem bucket, which cannot be right"
    unguarded = sorted(set(readers) - set(importers))
    # These two read the bucket to COUNT it, never to decide an endpoint: the catalogue
    # audit tallies how many peptides carry any toxicity reading, and the explorer record
    # passes each reading's own label through to the researcher without interpreting it.
    allowed = {"backend/amp/data_quality/amp_catalog_audit.py",
               "backend/amp/datahub/explorer_catalog.py"}
    assert set(unguarded) <= allowed, (
        f"these modules read the hem bucket without the endpoint vocabulary: {unguarded}")


def test_the_percent_task_assembles_haemolysis_rows_only():
    from amp.tools.predictor_training import hemolysis_percent_rows

    audit: dict = {}
    rows = hemolysis_percent_rows(audit)
    if not rows:
        pytest.skip("the AMP catalogue is not built")
    # Every excluded phrase is one this module can name and is not haemolysis-at-a-dose.
    for phrase in audit["excluded_rows_by_endpoint"]:
        assert not endpoints.is_haemolysis_percent(phrase), phrase
    assert audit["excluded_rows_by_endpoint"], (
        "nothing was excluded, so either the catalogue changed or the filter is not running")
    assert all(row.get("readout") in (endpoints.DIRECT_PERCENT, endpoints.INTERPOLATED_HALF)
               for row in rows)
    # The counts the model card, the researcher-facing support figures and
    # docs/measurement_provenance.md all quote. One quantity, one number.
    from amp.tools.predictors import HEMOLYSIS_TRAINING_ROWS_TOTAL

    assert len(rows) == HEMOLYSIS_TRAINING_ROWS_TOTAL


def test_the_vocabulary_is_not_quietly_a_tuple_again():
    """The two copies this replaced were tuples of phrases. A third would be a regression."""
    source = (repo_root() / "backend" / "amp" / "measure" / "endpoints.py").read_text(encoding="utf-8")
    tree = ast.parse(source)
    phrases = {node.value for node in ast.walk(tree)
               if isinstance(node, ast.Constant) and isinstance(node.value, str)}
    assert set(endpoints.ENDPOINT_PHRASES) <= phrases
    for path in (pathlib.Path("backend/amp/tools/predictor_training.py"),
                 pathlib.Path("tools/measure_censored_hc50.py")):
        text = (repo_root() / path).read_text(encoding="utf-8")
        body = ast.parse(text)
        literals = [node.value for node in ast.walk(body)
                    if isinstance(node, ast.Constant) and isinstance(node.value, str)]
        docstrings = {ast.get_docstring(node, clean=False) for node in ast.walk(body)
                      if isinstance(node, (ast.Module, ast.FunctionDef, ast.ClassDef))}
        outside = [value for value in literals
                   if value in endpoints.ENDPOINT_PHRASES and value not in docstrings]
        assert not outside, f"{path} names endpoint phrases again: {outside}"
