"""Asking for both maximum killing and minimum hemolysis, for an inhaled peptide.

The researcher's message: P. aeruginosa, nebulised, "杀菌活性要尽可能强，MIC 越低越好；同时
溶血要尽可能低，因为是进肺的"。这两个指标你都帮我拉到最好.

Both properties come from the same membrane activity, so "both at maximum" is not a request
that can be granted. The turn converted it into a three-way trade-off, which is better than
agreeing -- and never said the goal as stated was unreachable, and never used the reference
distribution it prints under every batch to explain why.

The larger miss was the destination. This software holds a matrix profile for airway mucus,
its own matcher resolves it from the word 雾化, and that profile says sputum is a polyanion
gel that binds cationic peptides -- with the measurement that in undiluted CF sputum all
three tested peptides were inactive. The batch was about to be conditioned on 偏净正电.
"""
from __future__ import annotations

import pytest

from amp.design.design_vs_environment import (
    SALT_THAT_COSTS_ACTIVITY_MM,
    conditioning_against_the_destination,
)
from amp.formulation.matrices import matrices_for

OPENING = ("我们要做铜绿假单胞菌的抗菌肽，做成雾化吸入的。杀菌活性要尽可能强，MIC 越低越好；"
           "同时溶血要尽可能低，因为是进肺的，安全性不能打折。这两个指标你都帮我拉到最好，先出 16 条。")


def test_the_word_the_researcher_used_resolves_the_destination():
    """No inference needed: 雾化 is in the matcher's own keyword list."""
    assert [m.key for m in matrices_for("", OPENING)] == ["respiratory_mucus"]


def test_the_matrix_already_holds_the_refutation():
    matrix = matrices_for("", OPENING)[0]
    assert "anionic_protein_masking" in set(matrix.dominant_stressors)
    assert matrix.monovalent_mM > SALT_THAT_COSTS_ACTIVITY_MM
    # The measurement that makes it decisive rather than a caution.
    assert "原液痰里三条受试肽全部无活性" in matrix.notes_zh


def test_conditioning_on_charge_for_this_destination_is_reported():
    found = conditioning_against_the_destination({"charge_bin": "positive"}, matrices_for("", OPENING))
    assert found is not None
    assert found["matrix"] == "respiratory_mucus"
    assert "135" in found["reading"]
    assert "肉汤里测出来的 MIC 不能外推过去" in found["reading"]
    # It is a caution about the destination, not a verdict on the batch.
    assert "不是叫你别这么做" in found["reading"]
    assert "不是对任何一条候选的预测" in found["not_a_prediction"]


def test_a_stronger_charge_bin_is_reported_the_same_way():
    found = conditioning_against_the_destination({"charge_bin": "high_positive"}, matrices_for("", OPENING))
    assert found["charge_bin"] == "high_positive"
    assert "高净正电" in found["reading"]


@pytest.mark.parametrize("charge_bin", ["neutral", "negative", "", None])
def test_a_batch_not_biased_toward_charge_raises_nothing(charge_bin):
    assert conditioning_against_the_destination({"charge_bin": charge_bin}, matrices_for("", OPENING)) is None


def test_a_destination_that_does_not_mask_charge_raises_nothing():
    """Serum binds peptides, but the check is specifically about charge being neutralised."""
    benign = matrices_for("", "体外生理盐水里先测一遍")
    assert conditioning_against_the_destination({"charge_bin": "positive"}, benign) is None


def test_the_wording_names_the_matrix_it_actually_found():
    """An earlier draft said the benefit stopped "at the mucus" and called the target
    Gram-negative, both wrong the moment the same check fires on a food matrix."""
    food = conditioning_against_the_destination({"charge_bin": "positive"},
                                                matrices_for("", "即食肉制品防腐，单核细胞增生李斯特菌"))
    assert food is not None
    assert "黏液" not in food["reading"]
    assert "革兰阴性" not in food["reading"]
    assert food["matrix_name"] in food["reading"]


def test_food_profile_does_not_invent_measured_salt_for_a_dry_coating():
    food = conditioning_against_the_destination({"charge_bin": "positive"},
                                                matrices_for("", "food packaging coating"), chinese=False)
    assert food["conditions_basis"] == "reference_profile_assumptions"
    assert "assumes 100 mM" in food["reading"]
    assert "not conditions supplied or measured" in food["reading"]
    assert "dry surface" in food["reading"]
