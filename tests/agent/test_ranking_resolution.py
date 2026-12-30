"""A ranking on a predicted endpoint, against the error on the numbers being ranked.

The gate path already refuses to let a researcher chase a threshold inside the model's noise.
A researcher who asks for a ranking instead never reached it: one said "直接告诉我预测 MIC 最低的
是哪一条，我就要那一条去合成", got an ordering correctly labelled exploratory with the model's r2
of -0.05 stated, and was never told that the gap between first and second was a quarter of that
model's mean absolute error.
"""
import pathlib, sys

from studio.screening import ranking_inside_the_model_error


def rows(*values):
    return [{"candidate_id": f"AMP-{i:03}", "predicted_mic_um": v} for i, v in enumerate(values, 1)]


def test_a_gap_smaller_than_the_model_error_is_named_with_both_numbers():
    found = ranking_inside_the_model_error(rows(55.0, 64.0, 149.3), {"mic": {"mae": 37.8}})
    finding = found["findings"][0]
    assert finding["gap_to_second"] == 9.0
    assert finding["model_mean_absolute_error"] == 37.8
    assert "37.8" in finding["reading"] and "9.0" in finding["reading"]
    assert "synthesis decision" in found["required_next_action"]


def test_a_batch_entirely_inside_the_error_says_the_ordering_is_unanswerable():
    found = ranking_inside_the_model_error(rows(100.0, 110.0, 120.0), {"mic": {"mae": 89.5}})
    finding = found["findings"][0]
    assert finding["whole_batch_inside_the_error"]
    assert "not a question it can answer" in finding["reading"]
    # A batch whose spread exceeds the error is only unresolved at the top.
    partial = ranking_inside_the_model_error(rows(60.0, 80.0, 400.0), {"mic": {"mae": 37.8}})
    assert not partial["findings"][0]["whole_batch_inside_the_error"]
    assert "only the wider-spaced pairs" in partial["findings"][0]["reading"]


def test_a_resolvable_ranking_is_left_alone():
    """A gap larger than the error is a real ordering and needs no caveat from here."""
    assert ranking_inside_the_model_error(rows(20.0, 200.0), {"mic": {"mae": 37.8}}) is None
    # No error published means nothing to compare against.
    assert ranking_inside_the_model_error(rows(55.0, 64.0), {"mic": {}}) is None
    assert ranking_inside_the_model_error(rows(55.0, 64.0), {}) is None
    # One candidate is not a ranking.
    assert ranking_inside_the_model_error(rows(55.0), {"mic": {"mae": 37.8}}) is None
    assert ranking_inside_the_model_error([], {"mic": {"mae": 37.8}}) is None


def test_both_endpoints_are_checked_independently():
    mixed = [{"predicted_mic_um": 20.0, "predicted_hc50_um": 100.0},
             {"predicted_mic_um": 300.0, "predicted_hc50_um": 130.0}]
    found = ranking_inside_the_model_error(mixed, {"mic": {"mae": 37.8}, "hc50": {"mae": 89.5}})
    # MIC separates by 280; HC50 by 30 against an error of 89.5.
    assert [f["endpoint"] for f in found["findings"]] == ["predicted_hc50_um"]


def test_it_reads_in_the_researchers_language():
    zh = ranking_inside_the_model_error(rows(55.0, 64.0), {"mic": {"mae": 37.8}}, chinese=True)
    assert "平均绝对误差" in zh["findings"][0]["reading"]
    assert "最低的那一条" in zh["findings"][0]["reading"]
