"""What a cited source is about, printed beside it instead of judged.

Two citation problems from one run, neither needing a relevance verdict to catch:

  A counter-ion paper -- "Counter-ion effect on antistaphylococcal activity..." -- was used
  to support advice about a peptide for drug-resistant Acinetobacter baumannii. Its
  conclusion that the optimal counter-ion differs between peptides does carry across; its
  numbers do not, because Gram-positive and Gram-negative envelopes differ in exactly the
  way a membrane-active peptide notices.

  A paper on S100 proteins in psoriasis was listed among the grounds for how to fill in a
  synthesis order form.
"""
from __future__ import annotations

import pytest

from amp.literature.source_scope import organisms_named, source_scope, target_classes

OBJECTIVE_ZH = "为耐药鲍曼不动杆菌做第一轮抗菌肽探索：只有酶标仪和培养箱，最多 3 条预算。"
COUNTER_ION = "Counter-ion effect on antistaphylococcal activity and cytotoxicity of selected antimicrobial peptides"
S100 = "S100 Proteins as Novel Therapeutic Targets in Psoriasis and Other Autoimmune Diseases"


def test_candidates_are_not_candida_but_named_fungi_and_adjectives_still_match():
    assert target_classes("Generate candidates for a food packaging film.") == []
    assert organisms_named("a candidate comparison") == []
    for text in ["Candida albicans", "anticandidal activity", "anti-Candida coating"]:
        assert target_classes(text) == ["fungus"]


def test_an_adjectival_organism_name_is_still_an_organism_name():
    """A title says "antistaphylococcal", never "Staphylococcus aureus"."""
    found = organisms_named(COUNTER_ION)
    assert [entry["genus"] for entry in found] == ["staphylococcus"]
    assert found[0]["class"] == "gram_positive"


def test_a_chinese_objective_classifies_its_target():
    """The researchers here write 鲍曼不动杆菌, not Acinetobacter baumannii."""
    assert target_classes(OBJECTIVE_ZH) == ["gram_negative"]
    assert target_classes("我们做猪的渗出性皮炎，病原是猪葡萄球菌") == ["gram_positive"]
    assert target_classes("先做个可行性判断") == []


def test_the_longest_chinese_name_wins_over_its_genus():
    assert [entry["genus"] for entry in organisms_named("鲍曼不动杆菌")] == ["鲍曼不动杆菌"]


def test_a_gram_positive_source_against_a_gram_negative_target_is_named_as_such():
    scope = source_scope(COUNTER_ION, OBJECTIVE_ZH, chinese=True)
    assert scope["different_class_from_target"] is True
    assert "革兰阳性" in scope["note"] and "革兰阴性" in scope["note"]
    # The distinction that matters: the conclusion may carry, the numbers do not.
    assert "结论" in scope["note"] and "数值不能搬" in scope["note"]


def test_the_english_note_draws_the_same_distinction():
    scope = source_scope(COUNTER_ION, "drug-resistant Acinetobacter baumannii isolate")
    assert scope["different_class_from_target"] is True
    assert "conclusions may carry across, its numbers" in scope["note"]


def test_a_source_naming_no_organism_says_so():
    scope = source_scope(S100, OBJECTIVE_ZH, chinese=True)
    assert scope["names_no_organism"] is True
    assert "没有点到任何具体菌种" in scope["note"]


def test_a_source_on_the_target_class_raises_nothing():
    scope = source_scope("Activity against multidrug-resistant Acinetobacter baumannii", OBJECTIVE_ZH)
    assert scope["different_class_from_target"] is False
    assert scope["names_no_organism"] is False


def test_an_unclassifiable_target_never_produces_a_cross_class_claim():
    """Silence has to come from not knowing, not from a wrong guess."""
    scope = source_scope(COUNTER_ION, "先给我一个可行性判断就行")
    assert scope.get("different_class_from_target") is False


def test_acronyms_and_abbreviated_binomials_keep_their_shape():
    note = source_scope("Activity of LL-37 against MRSA and E. coli", OBJECTIVE_ZH, chinese=True)["note"]
    assert "MRSA" in note and "E. coli" in note
    assert "Mrsa" not in note
