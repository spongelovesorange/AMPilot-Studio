"""The library held the answer and the indication search was the wrong key for it.

A researcher proposed a peptide to replace carbapenems for Acinetobacter baumannii, on the
premise that a membrane-acting drug cannot select for resistance. The answer corrected the
premise well, but clinical_precedent reported one phase 2 trial with no recorded outcome while
the same catalogue held three launched polymyxins: the current last-line therapy for that
organism, a cationic membrane-active peptide, and the one whose resistance spread on a plasmid.
Both halves of the answer were on disk and neither reached the researcher.
"""
import sys, pathlib
import pytest

from amp.datahub.curated_library import get_library
from amp.literature.source_scope import target_classes
from studio.precedent import class_precedent, clinical_precedent

library = get_library()
pytestmark = pytest.mark.skipif(library is None, reason="curated clinical library not installed")


def test_the_launched_gram_negative_peptides_are_found_for_a_gram_negative_target():
    found = class_precedent(library, "耐药鲍曼不动杆菌")["same_organism_class"]
    labels = " ".join(found["drugs"]).casefold()
    assert "colistimethate" in labels
    # Two polymyxin B products, one of which lists only "Bacterial infection" and is reached
    # through its subclass rather than its indications.
    assert labels.count("polymyxin") >= 2
    assert "脂肽(多黏菌素)" in found["subclasses"]


def test_each_organism_class_resolves_to_its_own_launched_drugs():
    gram_positive = " ".join(class_precedent(library, "金黄色葡萄球菌")["same_organism_class"]["drugs"]).casefold()
    assert "daptomycin" in gram_positive and "polymyxin" not in gram_positive
    fungal = " ".join(class_precedent(library, "白色念珠菌")["same_organism_class"]["drugs"]).casefold()
    assert "fungin" in fungal and "polymyxin" not in fungal


def test_an_indication_is_read_as_free_text_not_as_a_single_organism_name():
    """The genus is rarely the first word of an indication, and organism_class only reads the first."""
    assert target_classes("Methicillin-Resistant Staphylococcus Aureus Infection") == ["gram_positive"]
    assert target_classes("Staphylococcal infection") == ["gram_positive"]
    assert target_classes("Pseudomonas infection") == ["gram_negative"]


def test_naming_the_class_outright_is_recognised():
    """A launched lipopeptide's indications read "Gram-positive bacterial infection", which no
    genus lookup can catch."""
    assert target_classes("Gram-positive bacterial infection") == ["gram_positive"]
    assert target_classes("Gram-negative bacterial infection") == ["gram_negative"]
    assert target_classes("gram negative infection") == ["gram_negative"]


def test_the_class_base_rate_counts_the_whole_catalogue():
    """Sixty rows is one page; the base rate is over every peptide the curator kept."""
    found = class_precedent(library, "鲍曼不动杆菌")
    assert found["drugs_in_class"] > 60
    assert found["fates"]["launched"] and found["fates"]["discontinued"]
    # More stopped than launched, and the reading has to say so rather than leading with launches.
    assert found["fates"]["discontinued"] > found["fates"]["launched"]
    assert "base rate" in found["basis"]


def test_a_thin_indication_search_still_carries_the_class_answer():
    found = clinical_precedent("耐药鲍曼不动杆菌感染")
    assert not found["trials_matched"]
    assert found["peptide_class_precedent"]["same_organism_class"]["drugs"]
    # And the tool says not to present the class as unproven because the trial search was empty.
    assert "already launched" in found["required_next_action"]
