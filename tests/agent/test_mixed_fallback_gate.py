from studio.screening import screening_profile, apply_gate, _orders_candidates


def test_one_external_success_cannot_qualify_another_candidates_fallback():
    models = [{"model_name": name, "task": "MIC regression", "metrics": {"spearman": rho}}
              for name, rho in [("external", .6), ("local", .1)]]
    payload = {"model_readiness": {"models": models}, "summary": [], "candidates": [
        {"candidate_id": cid, "predictions": [{"model_name": model, "task": "MIC regression", "value": 1}]}
        for cid, model in [("strong", "external"), ("fallback", "local")]]}
    result = apply_gate(screening_profile(payload), {"max_predicted_mic_um": 8})
    assert result["passing_candidate_ids"] == ["strong"]
    blocked = next(r for r in result['closest_candidates'] if r['candidate_id'] == 'fallback')
    assert blocked['unassessable_criteria'] == ['max_predicted_mic_um']


def test_r_squared_is_not_rank_validation():
    assert not _orders_candidates({"r2": .9})
    assert not _orders_candidates({"spearman": .2, "r2": .9})
    assert _orders_candidates({"spearman": .4})
