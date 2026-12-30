import re

import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.screening import what_a_pass_establishes


def payload():
    candidates = []
    summary = []
    for n in range(50):
        cid = f"AMP-test-{n+1:03}"
        summary.append({"candidate_id": cid, "length": 20, "charge": 5, "charge_ph": 7.4})
        candidates.append({"candidate_id": cid, "predictions": [
            {"model_name": "mic_gram_negative_random_forest_baseline", "task": "MIC regression", "value": 2},
            {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression",
             "value": {"hc50_uM": 40 if n < 17 else 10}},
        ]})
    return {"summary": summary, "candidates": candidates, "model_readiness": {"models": [
        {"model_name": "hc50_random_forest_baseline", "task": "hemolysis HC50 regression", "metrics": {"spearman": 0.4335, "mae": 17}},
        {"model_name": "mic_gram_negative_random_forest_baseline", "task": "MIC regression", "metrics": {"spearman": 0.5108, "mae": 20}},
    ]}}


@pytest.mark.parametrize("chinese", [False, True])
def test_screening_uses_conversation_language_and_preserves_counts(tmp_path, chinese):
    store = StudioStore(tmp_path / "isolated.sqlite")
    tid = store.create_thread()["id"]
    task, _ = store.submit(tid, "筛选已有候选" if chinese else "Screen the saved candidates", "start", [])
    store.start(task["id"])
    item = store.save_item(tid, task["id"], "evaluation", "Saved evaluation", "50 candidates", payload())
    tools = StudioTools(store, tid, task["id"])
    gate = {"min_selectivity_index":10,"min_length":12,"max_length":30,"min_net_charge":4,"max_net_charge":8}
    result = tools.call("screen_candidates", {"evaluation_id":item["id"],"gate":gate,"gate_source":"assistant_proposed"})
    assert result["passed"] == 17 and result["evaluated"] == 50
    claim = result["what_a_pass_establishes"][0]
    assert bool(re.search(r"[\u3400-\u9fff]", claim["means"])) is chinese
    assert all(value in claim["means"] for value in ["0.4335","0.5108"])
    assert claim["means"] == claim["means_zh" if chinese else "means_en"]
    card = next(c for c in store.snapshot(tid)["milestones"] if c["kind"] == "screening")
    assert card["gate"] == gate
    assert card["passing_candidate_ids"] == result["passing_candidate_ids"]
    assert card["what_a_pass_establishes"][0]["means_en"] == claim["means_en"]
    # The neighbouring model-error explanation must use the same conversation language.
    missed = tools.screen_candidates(item["id"], {"max_predicted_mic_um":1})
    reading = missed["threshold_inside_the_model_error"][0]["reading"]
    assert bool(re.search(r"[\u3400-\u9fff]", reading)) is chinese


@pytest.mark.parametrize("verdict", ["some_pass", "none_pass", "not_assessable"])
def test_pass_explanations_save_both_languages(verdict):
    claim = what_a_pass_establishes({"min_selectivity_index":10}, {}, chinese=False, verdict=verdict)[0]
    assert not re.search(r"[\u3400-\u9fff]", claim["means"])
    assert "assay" in claim["what_would_establish_it_en"][0]
    assert "实验" in claim["what_would_establish_it_zh"][0]
    if verdict == "none_pass":
        assert "Nothing cleared it" in claim["means"]
