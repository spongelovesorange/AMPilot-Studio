"""Comparing two alternatives means naming them, and that is the finding, not the menu.

The live loop, on the production server: a card asked which host to draw the construct in,
offering SHuffle T7(DE3) and BL21(DE3). The decision_context explained that the run had
narrowed to candidate 003, had the 1S backbone, and that SHuffle suits disulfide folding while
BL21 is the conventional control. That paragraph cannot be written without naming both hosts.

A repair blanked it for "repeating the option list", and the check below then refused the call
for having no decision_context. The repair note travelled only on success, so the refusal said
nothing about the deletion. The model rewrote the paragraph four different ways, naming the two
strains each time because they are what it was comparing, and was refused five times in a row
-- five model calls at roughly 125,000 prompt tokens each, inside one turn.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools, _is_thin

HOSTS = [{"label": "SHuffle T7(DE3)", "description": "胞质氧化环境，更贴近二硫键折叠。"},
         {"label": "BL21(DE3)", "description": "常规高表达对照，二硫键要靠体外复性。"}]

FINDING = ("这一轮已经把候选收缩为 003，并查了表达参考与文献：1S 可用于 E. coli 构建预览；"
           "SHuffle T7(DE3) 更贴近二硫键折叠，BL21(DE3) 更像常规对照路线。")

JUST_THE_MENU = "SHuffle T7(DE3) 或 BL21(DE3)。"


def tools(tmp_path, said="设计一批抗 CRKP 的抗菌肽，40-48 aa，带两对二硫键，走大肠杆菌重组表达。"):
    store = StudioStore(tmp_path / "isolated.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, said, "request-id", [])
    store.start(task["id"])
    store.save_item(thread, task["id"], "generation", "Candidate generation", "1 candidate",
                    {"candidates": [{"candidate_id": "AMP-b2bb57-003", "sequence": "KLTGAGKGIPKVASALKC"}]})
    return StudioTools(store, thread, task["id"])


def test_a_context_that_compares_the_options_survives(tmp_path):
    """The exact paragraph that was deleted five times."""
    asked = tools(tmp_path).ask_researcher(
        "003 的构建预览先按哪个宿主画？", "宿主决定二硫键是在胞内折好还是体外复性。",
        HOSTS, decision_context=FINDING,
        recommendation="先按 SHuffle T7(DE3) 画：这批带两对二硫键，胞质氧化环境更可能直接拿到可溶产物。")
    assert asked, "the call should go through"


def test_a_context_that_is_only_the_menu_is_still_dropped(tmp_path):
    """The case the repair was written for is unchanged."""
    with pytest.raises(ValueError) as raised:
        tools(tmp_path).ask_researcher(
            "003 的构建预览先按哪个宿主画？", "宿主决定二硫键是在胞内折好还是体外复性。",
            HOSTS, decision_context=JUST_THE_MENU,
            recommendation="先按 SHuffle T7(DE3) 画。")
    assert "decision_context" in str(raised.value)


def test_a_refusal_says_what_the_server_already_changed(tmp_path):
    """The repair note used to travel only on success, so a repaired-then-refused call told
    the model nothing about the repair. That is what made the loop unescapable."""
    with pytest.raises(ValueError) as raised:
        tools(tmp_path).ask_researcher(
            "003 的构建预览先按哪个宿主画？", "宿主决定二硫键是在胞内折好还是体外复性。",
            HOSTS, decision_context=JUST_THE_MENU,
            recommendation="先按 SHuffle T7(DE3) 画。")
    said = str(raised.value)
    assert "The server already changed this call" in said
    assert "repeated the option list" in said


def test_the_thinness_measure_counts_both_scripts():
    """Bilingual scientific prose is the normal case here: the technical terms are Latin and
    the reasoning is Chinese, so counting only one script reads a dense paragraph as empty."""
    assert _is_thin("") and _is_thin("   ")
    assert _is_thin("SHuffle T7(DE3) 或 BL21(DE3)。")
    assert not _is_thin(FINDING)
