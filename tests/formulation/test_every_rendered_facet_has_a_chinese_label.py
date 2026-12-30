"""A facet the backend can tag must have a Chinese name wherever it is rendered.

`concernLabel` in FormulationCard.vue had eight of the sixteen axes
`literature_expander.CONCERN_PATTERNS` can tag a paper with, and its fallback is
`concern.replace(/_/g, ' ')` -- which produces "carrier compatibility", "biofilm context",
"cytotoxicity context". That reads like English someone chose, not like a missing
translation, so one column of a Chinese formulation card came out

    释放 · 基质结合 · 表面吸附 · 稳定性 · carrier compatibility · biofilm context

and no test, typecheck or lint had anything to say about it. The same eight-of-sixteen
gap was in `precedent._summary`, which joins the axis names into a Chinese sentence:
"涉及 surface adsorption、matrix binding".

The vocabulary lives in one place now. These keep the two renderers pinned to it, so a
seventeenth axis added to CONCERN_PATTERNS fails here instead of appearing untranslated in
a researcher's card.
"""
import pathlib
import re

import pytest

from amp.formulation.literature_expander import CONCERN_PATTERNS
from runtime.deliverable_language import FORMULATION_CONCERN_ZH, concern_label

CARD = (pathlib.Path(__file__).resolve().parents[2]
        / "frontend" / "studio" / "components" / "FormulationCard.vue")


def _table(branch):
    """The keys of one branch of concernLabel's ternary, read out of the component."""
    source = CARD.read_text(encoding="utf-8")
    body = source[source.index("const concernLabel"):]
    body = body[:body.index("return table[concern]")]
    marker = "? {" if branch == "zh" else ": {"
    start = body.index(marker) + len(marker)
    table = body[start:body.index("}", start)]
    return {key: value.strip("' ") for key, value in re.findall(r"([A-Za-z_]+):\s*('[^']*')", table)}


def test_the_python_vocabulary_covers_every_axis_the_tagger_can_emit():
    assert set(FORMULATION_CONCERN_ZH) == set(CONCERN_PATTERNS)


@pytest.mark.parametrize("branch", ["zh", "en"])
def test_the_card_covers_every_axis_the_tagger_can_emit(branch):
    missing = sorted(set(CONCERN_PATTERNS) - set(_table(branch)))
    assert not missing, (
        f"FormulationCard.vue's {branch} table has no label for {missing}; the fallback "
        f"renders the key with its underscores removed, which reads as English on purpose")


def test_the_card_and_the_server_agree_on_the_chinese():
    """Two renderers, one vocabulary. A card chip and the sentence under it name the same
    axis, and they are written in different files in different languages."""
    assert _table("zh") == FORMULATION_CONCERN_ZH


def test_no_chinese_label_is_left_as_the_english_key():
    """A key added to the table with its own name as the translation satisfies every
    count above and is still untranslated on the screen."""
    untranslated = [key for key, label in FORMULATION_CONCERN_ZH.items()
                    if label == key or label == key.replace("_", " ")]
    assert untranslated == [], (
        f"{untranslated} carry the English key as their Chinese label, so they read in "
        f"Chinese exactly as they did untranslated")


def test_an_unknown_axis_still_renders_rather_than_vanishing():
    assert concern_label("something_new", chinese=True) == "something new"
    assert concern_label("surface_adsorption", chinese=True) == "表面吸附"
    assert concern_label("surface_adsorption", chinese=False) == "surface adsorption"
