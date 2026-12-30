"""The constrained decoder lives in another repository, and this is what checks it.

TC-SRF-AMP owns the sampler, so the masking had to be built there. It is a separate project
under its own licence, run as a subprocess, and what crosses the boundary is a list of
sequences. These tests hold the two things that make that arrangement safe:

  * the two repositories mean the SAME thing by the constraint vocabulary -- a residue class
    that differs between the decoder and the checker would show up only as inexplicable
    rejections, and neither repository can see it alone
  * the arm that claims to enforce the constraints emitted nothing that violates them, as
    judged by `amp.tools.sequence_constraints`, which was written against the sequence alone
    and shares no line of code with the decoder

Nothing here is about activity. Every sequence named below has been shown to satisfy a
constraint set, and nothing whatever has been shown about whether it works.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from amp.tools.sequence_constraints import CLASSES, ConstraintSet, admissible_yield, check
from runtime.project_paths import repo_root

REPORT_DIR = repo_root() / "backend/amp/data/constrained_decoding"
RENDERED = repo_root() / "docs/constrained_decoding.md"
ENFORCING_ARMS = ("constrained", "constrained_unbounded", "solver")


def reports() -> list[dict]:
    paths = sorted(REPORT_DIR.glob("seed*.json"))
    assert paths, f"no constrained-decoding reports under {REPORT_DIR}"
    return [json.loads(path.read_text(encoding="utf-8")) for path in paths]


@pytest.fixture(scope="module")
def loaded() -> list[dict]:
    return reports()


def test_every_report_is_the_format_this_repository_knows_how_to_grade(loaded):
    for report in loaded:
        assert report["format"] == "tc-srf-amp-constrained-decoding-v1"
        assert report["budget"]["model_forward_passes"] > 0
        assert report["run"]["checkpoint"]


def test_the_decoder_and_the_checker_mean_the_same_thing_by_a_residue_class(loaded):
    """`cationic` has to be KR on both sides of the process boundary.

    The decoder writes its own table into the report precisely so this can be an assertion
    rather than an assumption. A disagreement here would make every yield number below
    meaningless, and it would look like a decoder bug rather than a vocabulary mismatch.
    """
    for report in loaded:
        assert report["residue_classes"] == dict(sorted(CLASSES.items()))


def test_the_constrained_arm_emitted_nothing_this_checker_rejects(loaded):
    """The criterion the whole exercise turns on.

    A refusal is not a violation: when the edit bound leaves the decoder no admissible
    move it returns nothing, which costs yield and is counted against the arm. What must
    never happen is the decoder emitting a sequence it believes is admissible and this
    checker disagreeing.
    """
    for report in loaded:
        for name, block in report["constraint_sets"].items():
            constraints = ConstraintSet.from_data(block["constraints"])
            for arm in ENFORCING_ARMS:
                for sequence in block["arms"][arm]["sequences"]:
                    if not sequence:
                        continue
                    verdict = check(sequence, constraints)
                    assert verdict.admissible, (
                        f"{arm} on {name} emitted {sequence!r}, which this checker rejects "
                        f"for {verdict.violated}")


def test_the_unconstrained_arm_is_not_accidentally_admissible(loaded):
    """If generate-then-filter already worked, none of this would have been worth building.

    This is the control on the premise rather than on the method: the comparison only means
    something if the shipped path really does miss, and it is asserted here so that a future
    change which quietly makes the baseline pass cannot leave the claim standing unexamined.
    """
    for report in loaded:
        for name, block in report["constraint_sets"].items():
            constraints = ConstraintSet.from_data(block["constraints"])
            plain = admissible_yield(block["arms"]["plain"]["sequences"], constraints)
            constrained = admissible_yield(
                block["arms"]["constrained_unbounded"]["sequences"], constraints)
            assert plain["yield"] < 0.2, (name, plain["yield"])
            assert constrained["unique_admissible"] > plain["unique_admissible"], name


def test_the_generator_free_control_is_reported_and_not_quietly_dropped(loaded):
    """The row that says whether the model is contributing has to be present to say it."""
    for report in loaded:
        for block in report["constraint_sets"].values():
            assert block["arms"]["solver"]["sequences"], (
                "the control is the result, not an optional extra")


def test_the_rendered_comparison_cannot_drift_from_the_reports():
    """`--check` re-renders and compares rather than rewriting, as the claims table does."""
    completed = subprocess.run(
        [sys.executable, "tools/measure_constrained_decoding.py",
         "--report", *[str(p) for p in sorted(REPORT_DIR.glob("seed*.json"))],
         "--product", str(REPORT_DIR / "product.json"),
         "--output", str(RENDERED.relative_to(repo_root())), "--check"],
        cwd=repo_root(), capture_output=True, text=True)
    assert completed.returncode == 0, completed.stdout + completed.stderr


def test_what_the_product_does_is_reported_beside_what_the_arms_did():
    """A decoder that wins the comparison and is not reachable from the tool changed nothing.

    So the document carries both, and this is the half that says a researcher who states a
    requirement gets candidates satisfying it. Both arms are the same tool on the same
    request -- `prepare_candidates`, with `constrained_decoding=False` for the old one --
    rather than one tool against a description of another.
    """
    product = json.loads((REPORT_DIR / "product.json").read_text(encoding="utf-8"))
    assert product["format"] == "ampilot-constrained-generation-in-the-product-v1"
    assert product["run"]["draws_per_arm"] >= 2, (
        "the chunk seeds are not fixed, so one run is one draw and a single draw cannot "
        "carry a comparison")
    assert "not reproducible" in product["reproducibility"] or "no run of this tool repeats" \
        in product["reproducibility"], "the report has to say it is not reproducible"
    for request in product["requests"]:
        arms = {arm["arm"]: arm for arm in request["arms"]}
        assert set(arms) == {"constrained", "generate_then_filter"}
        constrained = arms["constrained"]
        # The claim. Every candidate the constrained arm returned satisfies the stated
        # request, as judged by this repository's checker, in every draw.
        assert constrained["satisfying_the_request"] == constrained["returned"] > 0, (
            f"{request['name']}: {constrained['violations']}")
        assert constrained["violations"] == {}
        # And nothing the decoder emitted was rejected by the checker, which would be a
        # decoder defect rather than a constraint being too tight.
        assert all(value == 0 for value in constrained["checker_rejected_per_draw"]), (
            f"{request['name']}: the decoder emitted sequences this checker rejects, "
            "which is a defect in the decoder")
