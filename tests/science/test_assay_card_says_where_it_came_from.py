"""The card arrived after a construct preview with nothing connecting the two.

A researcher asked what "这些条件" even were and said there was no reference to them anywhere
above. The card carried the matrix it was built from and never said so, and the literature is
specific that an AMP's MIC medium depends on the intended application -- which is exactly the
sentence that was missing.
"""
import pathlib, sys

from amp.bench.assay_conditions import condition_set
from amp.formulation.matrices import matrices_for


def built(said):
    return condition_set(next(iter(matrices_for("", said)), None), [])


def test_a_named_environment_is_quoted_back_as_the_basis():
    card = built("抗铜绿假单胞菌，创面外用")
    assert "创面渗出液" in card.provenance_zh
    # And why it is here at all, not only what it rests on.
    assert "选定候选" in card.provenance_zh
    assert "wound" in card.provenance_en.lower()


def test_an_unset_environment_says_so_rather_than_implying_one():
    card = built("抗大肠杆菌，先做体外筛选")
    assert "还没有指定使用环境" in card.provenance_zh
    # Saline is the default here, and the card must not present it as a choice the researcher made.
    assert "创面渗出液" not in card.provenance_zh
    assert "these are the defaults" in card.provenance_en


def test_the_provenance_travels_with_the_card():
    payload = built("肺部吸入，囊性纤维化").as_dict()
    assert payload["provenance_zh"] and payload["provenance_en"]
    assert "气道黏液" in payload["provenance_zh"]
