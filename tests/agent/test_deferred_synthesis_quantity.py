"""An explicit open quantity must survive the generated card and saved report appendix."""
import pytest

from amp.bench.synthesis_order import quantity_is_deferred, synthesis_order
from studio.reports import _synthesis_order_section


@pytest.mark.parametrize("text,expected", [
    ("Leave quantities open in the report", True),
    ("Keep the material budget unset.", True),
    ("订购量暂不确定", True),
    ("Do not leave quantities open.", False),
    ("Don't leave quantities open.", False),
    ("Leave quantities open. Now use 5 mg per candidate.", False),
    ("每条 5 mg。订购量留空", True),
    ("订购量留空。每条 5 mg", False),
    ("Develop chemical synthesis specifications.", False),
])
def test_latest_explicit_quantity_direction(text, expected):
    assert quantity_is_deferred(text) is expected


def test_open_quantity_keeps_identity_and_qc_but_no_stock_or_plate_budget():
    spec = synthesis_order(researcher_said="Leave quantities open in the report",
        sequences=["GANITAKFVYWK"], predicted_mic_um={"GANITAKFVYWK": 10},
        length=12, cysteines=0)
    assert spec.as_dict()["quantity_deferred"] is True
    quantity = next(field for field in spec.fields if field.key == "quantity")
    assert "Unset" in quantity.value_en
    assert not quantity.computed_from_en
    assert "mg" not in quantity.value_en
    candidate = spec.candidates[0]
    assert candidate["mass_da"] > 0 and candidate["acceptance"]
    assert candidate["stock"] is None and candidate["plate_bracket"] is None


def test_no_deferral_keeps_existing_proposed_budget():
    spec = synthesis_order(sequences=["GANITAKFVYWK"])
    assert spec.quantity_deferred is False
    assert spec.candidates[0]["stock"]
    assert "mg gross per candidate" in next(field for field in spec.fields if field.key == "quantity").value_en


@pytest.mark.parametrize("chinese", [True, False])
def test_saved_report_does_not_reintroduce_default_budget(chinese):
    report = _synthesis_order_section(["candidate-1"], chinese=chinese, length=12, cysteines=0,
        said="Leave quantities open in the report", sequences=["GANITAKFVYWK"])
    assert "6.7" not in report
    assert "quantity is sized from" not in report
    assert "订购量按板上最高浓度反推" not in report
    assert ("remain unset" if not chinese else "数量留空") in report
    assert ("Acceptance checklist" if not chinese else "验收清单") in report
