"""The QMAP run has to be QMAP's protocol, and three earlier approximations were not.

This file does not need the `qmap` package or its 17 MB of splits. It pins the decisions
that were wrong for as long as the package was believed to be uninstallable, each of which
was measured against the real benchmark before being fixed:

  * a D-amino acid is not an L-amino acid. The old selection uppercased a sequence before
    checking it against the 20-letter alphabet, and in DBAASP a lowercase letter means a
    D-residue, so `rllrllrlll` was scored as if it were `RLLRLLRLLL`. Two different counts,
    because an earlier version of this file gave the first under the second's name: the
    filter ADMITTED 18/20/20/10/17 such peptides on splits 0-4, and 7/4/7/6/4 distinct
    peptides actually reached scoring;
  * a target set averaged over five splits has to be the same set in all five, and the
    benchmark's own `compute_metrics` raises on a property with one reading;
  * with the package absent the tool must decline and say what to install, not fail.
"""
from __future__ import annotations

import importlib.util
import math
from pathlib import Path

import pytest

MODULE = Path(__file__).resolve().parents[2] / "tools" / "measure_qmap_benchmark.py"


def _tool():
    spec = importlib.util.spec_from_file_location("measure_qmap_benchmark", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class _Sample:
    def __init__(self, sequence, targets):
        self.sequence = sequence
        self.targets = dict(targets)


class _Dataset:
    def __init__(self, samples):
        self.samples = list(samples)

    def __len__(self):
        return len(self.samples)


class _Point:
    def __init__(self, mean):
        self.mean = mean


class _Base:
    """Returns the probe's own index, so the mapping back onto samples is checkable."""

    def __init__(self):
        self.seen = []

    def predict(self, probes):
        self.seen = list(probes)
        return [_Point(float(index)) for index, _ in enumerate(probes)]


def test_a_d_amino_acid_peptide_is_declined_rather_than_uppercased():
    """`rllrllrlll` is an all-D peptide and is not in this model's domain.

    The selection this replaced did `(entry.get("sequence") or "").upper()` and then checked
    the result against the canonical alphabet, so every D-residue became its L twin and the
    peptide was predicted as a different molecule.

    Measured on the real splits, and kept as two numbers on purpose. That filter ADMITTED 18,
    20, 20, 10 and 17 D-amino-acid-containing peptides on splits 0 to 4, which is 1.0 % to
    2.4 % of what it admitted. Of those, 7, 4, 7, 6 and 4 distinct peptides survived the old
    script's exact-sequence drop and its 80 % identity exclusion and were actually scored --
    42 peptide-species readings out of the 3,090 it scored, or 1.36 %. Reporting the admitted
    counts as the scored ones overstates the damage threefold, and reporting only "admitted"
    would throw away the fact that some really were scored.
    """
    tool = _tool()
    dataset = _Dataset([
        _Sample("RLLRLLRLLL", {"Escherichia coli": (1.0, 1.0, 1.0)}),
        _Sample("rllrllrlll", {"Escherichia coli": (1.0, 1.0, 1.0)}),
        _Sample("kRkIaArArLvA", {"Escherichia coli": (1.0, 1.0, 1.0)}),
        _Sample("KRWWKWmRRO", {"Escherichia coli": (1.0, 1.0, 1.0)}),
    ])
    base = _Base()
    predictions, declined, scored = tool._predictions_for(dataset, base, ["Escherichia coli"])

    assert declined == 3, "only the all-L peptide belongs to this model's domain"
    assert scored == 1
    assert predictions[0] == {"Escherichia coli": 0.0 * math.log10(2.0)}
    assert predictions[1] == {} and predictions[2] == {} and predictions[3] == {}
    assert len(predictions) == len(dataset), (
        "compute_metrics requires one entry per sample and raises otherwise, so a declined "
        "sample must still occupy its place")


def test_the_scored_target_set_is_the_same_in_every_split():
    """A target that is thin in ONE split is dropped from all of them.

    Two reasons, and the first is not a preference: the benchmark's `compute_metrics` hands
    whatever it is given to scipy's `pearsonr`, which raises on fewer than two readings, and
    315 of the benchmark's targets include organisms measured once. The second is that a
    correlation averaged across splits over a target set that changes between them is not an
    average of anything.
    """
    tool = _tool()
    splits = [
        _Dataset([_Sample("KWKLFKKIGIGKFLHSAKKF",
                          {"Escherichia coli": (1, 1, 1), "Rare organism": (1, 1, 1)})
                  for _ in range(5)]),
        _Dataset([_Sample("GIGKFLHSAKKFGKAFVGEIMNS", {"Escherichia coli": (1, 1, 1)})
                  for _ in range(5)]),
    ]
    kept, covered, total = tool.scorable_targets(splits, minimum=5)
    assert kept == ["Escherichia coli"], (
        "'Rare organism' clears the minimum in the first split and has nothing in the "
        "second, so it cannot be part of a five-split average")
    assert total == 15 and covered == 10

    everywhere, _, _ = tool.scorable_targets(splits, minimum=6)
    assert everywhere == [], "nothing clears a minimum above the per-split count"


def test_the_tool_declines_and_names_the_package_when_it_is_absent(monkeypatch, capsys):
    """A fresh clone has no `qmap`, and must be told that rather than shown a traceback."""
    tool = _tool()
    monkeypatch.setattr(tool.sys, "argv", ["measure_qmap_benchmark.py", "--data", "/nope"])
    real_import = __import__

    def refuse(name, *args, **kwargs):
        if name == "qmap" or name.startswith("qmap."):
            raise ModuleNotFoundError("No module named 'qmap'")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr("builtins.__import__", refuse)
    assert tool.main() == 0, "an absent optional package is a skip, not a failure"
    printed = capsys.readouterr().out
    assert "qmap-benchmark" in printed and "0.1.1" in printed
    assert "did not run" in printed
    assert "anthol42/qmap_benchmark_2025" in printed, "name where the splits come from"


def test_the_official_mask_parameters_are_recorded_not_defaulted():
    """The protocol is blosum45 global identity at 0.6, not our 80 % edit similarity.

    The two rules are not interchangeable and the difference was measured on split 0: of our
    6,158 development+calibration peptides the official rule excludes 1,399 and ours excludes
    1,177, and the sets nest -- 222 that only the official rule removes, zero the other way.
    The tool must therefore say which rule produced a number, so the docstring carries the
    parameters and this test holds them there.
    """
    tool = _tool()
    text = MODULE.read_text(encoding="utf-8")
    for token in ("blosum45", "0.6", "get_train_mask", "consensus"):
        assert token in text, f"the protocol's {token!r} is not stated in the tool"
    assert "min_activity, max_activity, consensus" in text, (
        "the target triple's real meaning has to be written down: an earlier version "
        "inferred (min, max, mean) and scored all three, where the benchmark scores only "
        "the consensus")


class _Target:
    def __init__(self, consensus):
        self.consensus = consensus
        self.min_activity = consensus
        self.max_activity = consensus


def test_the_offset_decomposition_separates_a_wrong_level_from_a_wrong_order():
    """A prediction that is right except for a constant must read as exactly that.

    This is the measurement that turns "our R2 on an outside corpus is about zero" into a
    statement with a cause. If a single constant recovers the whole affine ceiling, the
    model's ordering is intact and only its level is wrong -- which is the premise the
    adaptation method rests on and the reason it asks for a few of the laboratory's own
    readings. So the decomposition has to be checked against a case where the answer is
    known, not just run on real data and believed.
    """
    tool = _tool()
    truth = [0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 0.75, 1.25]
    shift = 0.4
    samples = [_Sample("KWKLFKKIGIGKFLHSAKKF", {}) for _ in truth]
    predictions = []
    for sample, value in zip(samples, truth):
        sample.targets = {"Escherichia coli": _Target(10.0 ** value)}
        predictions.append({"Escherichia coli": value - shift})
    pieces = tool.offset_decomposition(_Dataset(samples), predictions,
                                       ["Escherichia coli"])

    assert pieces["n"] == len(truth)
    assert pieces["offset_log10"] == pytest.approx(shift), (
        "the recovered constant is the mean residual, and here it is the shift exactly")
    assert pieces["r2_after_offset"] == pytest.approx(1.0), (
        "once the constant is removed nothing is left: the ordering was never wrong")
    assert pieces["r2_ceiling"] == pytest.approx(1.0)
    assert pieces["r2"] < pieces["r2_after_offset"], (
        "and the raw figure must be the worse one, or the decomposition says nothing")

    # A wrong ORDER cannot be rescued by any constant, which is the other half.
    scrambled = [{"Escherichia coli": value}
                 for value in reversed([v - shift for v in truth])]
    wrong = tool.offset_decomposition(_Dataset(samples), scrambled, ["Escherichia coli"])
    assert wrong["r2_ceiling"] < 0.95, (
        "a reversed ranking has little an affine map can recover, and the ceiling is what "
        "reports that")


def test_a_target_whose_consensus_is_unusable_is_left_out_of_the_decomposition():
    """log10 of zero is not a number, and a benchmark row can carry one."""
    tool = _tool()
    samples = [_Sample("KWKLFKKIGIGKFLHSAKKF", {"Escherichia coli": _Target(10.0)}),
               _Sample("GIGKFLHSAKKFGKAFVGEIMNS", {"Escherichia coli": _Target(0.0)}),
               _Sample("FLPIIGKLLSGLL", {"Escherichia coli": _Target(100.0)}),
               _Sample("RWRWRWRWRW", {"Escherichia coli": _Target(1000.0)})]
    predictions = [{"Escherichia coli": 1.0}, {"Escherichia coli": 2.0},
                   {"Escherichia coli": 2.0}, {"Escherichia coli": 3.0}]
    pieces = tool.offset_decomposition(_Dataset(samples), predictions, ["Escherichia coli"])
    assert pieces["n"] == 3, "the zero consensus is dropped rather than crashing log10"
