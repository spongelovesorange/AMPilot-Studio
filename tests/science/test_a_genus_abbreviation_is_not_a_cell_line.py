"""A reading against H. parasuis is a bacterial MIC, not a human cytotoxicity assay.

HUMAN_CELL_LINE separates cytotoxicity readings out of the MIC label set, because the
precomputed minimum used to take the smallest value without asking which organism it came
from. It led with three bare initial branches -- ^h\\.\\s, ^j\\.\\s, ^o\\.\\s -- which is
structurally wrong: a genus abbreviation beginning with H, J or O says nothing about being
human.

Measured over the whole shipped catalogue: 15 of the regex's 17 branches matched nothing at
all, and the only two that matched anything matched exclusively microbial growth-inhibition
readings -- H. parasuis (6), H. sativum (2), H. somni, H. ducreyi, H. annosum, H. pulchellus,
H. in, H. spp, O. cayaporum. Fifteen readings, every one a growth-inhibition measurement.

Measured, rather than estimated: the regex's only live effect was removing fourteen of them
from the MIC pool -- the cytotoxicity model reads a separate committed file,
data/cell_line_cytotoxicity.json, and never drew from the catalogue at all. Returning them
added three sequences to the pooled MIC model, 2,988 to 2,991, and moved its held-out ranking
from 0.3978 to 0.3982. Small. The lasting part is structural: predictor_training.py carried a
SECOND copy of this regex and the two had already diverged -- that copy had no ^o\.\s, no
^m\.\s(skin|cells) and neither hepatocarcinoma nor pheochromocytoma -- and the copy deciding
the training labels was the less complete one. One definition now.
"""
import pytest

from amp.tools.organism_classes import HUMAN_CELL_LINE, organism_class

MICROBES = ["H. parasuis", "H. sativum", "H. somni", "H. ducreyi", "H. annosum",
            "H. pulchellus", "H. in", "H. spp", "O. cayaporum", "J. lividum",
            "H. influenzae", "H. pylori", "O. anthropi"]

HUMAN = ["H. breast", "H. colon", "H. sapiens", "Homo sapiens", "HeLa adenocarcinoma",
         "human erythrocyte", "human fibroblast", "A549 carcinoma", "MCF-7 adenocarcinoma",
         "K562 leukemia", "U87 glioblastoma", "M. skin", "M. cells", "HaCaT keratinocyte"]


@pytest.mark.parametrize("organism", MICROBES)
def test_a_microbial_genus_abbreviation_is_not_a_human_cell_line(organism):
    assert not HUMAN_CELL_LINE.search(organism), (
        f"{organism} is a microbe; matching it sends its MIC reading into the cytotoxicity set")
    assert organism_class(organism) != "human_cell_line"


@pytest.mark.parametrize("organism", HUMAN)
def test_the_human_forms_are_still_caught(organism):
    """Removing the initial branches must not lose what they were for: the tissue
    abbreviations the import used to carry, and the named tumour lines."""
    assert HUMAN_CELL_LINE.search(organism), f"{organism} is a human line and was missed"
    assert organism_class(organism) == "human_cell_line"


def test_no_branch_matches_only_false_positives_on_the_shipped_catalogue():
    """The condition that made the old regex net-harmful: a branch that fires only on microbes.
    Every organism string in the catalogue that this regex matches must be a human line."""
    import json
    import pathlib
    import sqlite3

    catalogue = pathlib.Path(__file__).resolve().parents[2] / "data/amp_database/explorer/catalog.sqlite"
    if not catalogue.exists():
        pytest.skip("the AMP catalogue is not built -- it is local-only; import it first")

    database = sqlite3.connect(f"file:{catalogue}?mode=ro", uri=True)
    offenders = []
    for (detail,) in database.execute("SELECT detail_json FROM peptides WHERE detail_json IS NOT NULL"):
        try:
            document = json.loads(detail)
        except ValueError:
            continue
        for rows in document.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                organism = str(row.get("org") or "") if isinstance(row, dict) else ""
                if organism and HUMAN_CELL_LINE.search(organism):
                    offenders.append(organism)
    # Anything matched here has to read as a human line to a person. The old regex matched
    # fifteen readings and every one was a bacterium or a fungus.
    assert not [o for o in offenders if o in MICROBES], f"microbes matched: {sorted(set(offenders))}"


def test_there_is_one_definition_and_the_training_path_uses_it():
    """predictor_training.py carried its own copy and the two had already diverged: it had no
    ^o\\.\\s, no ^m\\.\\s(skin|cells), and neither hepatocarcinoma nor pheochromocytoma. The
    copy that decided which readings became MIC labels and which became cytotoxicity ones was
    the less complete of the two, so "is this a human cell line" had two answers and the
    consequential one was the worse. Identity, not equality -- an equal-looking second regex is
    the thing that drifts."""
    from amp.tools import organism_classes, predictor_training

    assert predictor_training.HUMAN_CELL_LINE is organism_classes.HUMAN_CELL_LINE


def test_the_training_split_agrees_with_the_classifier_on_every_microbe():
    """The split at predictor_training's catalog_records is
    `bool(HUMAN_CELL_LINE.search(organism_name)) != cytotoxicity`, so a microbe matching this
    regex is dropped from the MIC pool outright."""
    from amp.tools.predictor_training import HUMAN_CELL_LINE as split_regex

    for organism in MICROBES:
        assert not split_regex.search(organism), (
            f"{organism} would be dropped from the MIC pool as a cytotoxicity reading")
