"""A gate whose verdict depends on its tool's version has to name the version.

On 2026-10-15 two sessions spent an hour disagreeing about whether `ops/lint.py` was red.
Both were right about what they ran. At 5b80095, `def mean(field: str)` inside `summarise`
in `backend/amp/measure/replay.py` drew `import 'field' from line 35 shadowed by loop
variable` under pyflakes 3.2.0 and nothing at all under 4.0.3 -- `ImportShadowedByLoopVar`
was raised for a function parameter by the older version and is not by the pin. That message
is in ALWAYS_A_BUG, so the gate genuinely failed under one version and genuinely passed
under the other, and nothing in the output said which had run. One session committed a
message blaming another's commit for breaking lint; the other had to correct the record.

The checks are pyflakes' own and will keep changing between versions, so this is not a
one-off to patch -- it is a property of the gate. These tests hold the two things that make
a finding attributable: the pin is stated in one place that agrees with CI, and the output
says which version produced the verdict.
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LINT = (ROOT / "ops/lint.py").read_text(encoding="utf-8")


def test_the_pin_in_the_gate_is_the_pin_ci_installs():
    """Three copies of one version number, which is two chances to drift.

    `pyproject.toml` declares the dev dependency, `.gitlab-ci.yml` installs it in the lint
    job, and `ops/lint.py` reports whether what ran is that one. A gate that compares
    against a stale constant would call the CI version "not the pinned version".
    """
    stated = re.search(r'PINNED_PYFLAKES = "([^"]+)"', LINT)
    assert stated, "ops/lint.py must state the pyflakes version it expects"
    pinned = stated.group(1)

    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert f"pyflakes=={pinned}" in project, (
        f"ops/lint.py expects pyflakes {pinned}; pyproject.toml's dev extra disagrees")

    ci = (ROOT / ".gitlab-ci.yml").read_text(encoding="utf-8")
    assert f"pyflakes=={pinned}" in ci, (
        f"ops/lint.py expects pyflakes {pinned}; the CI lint job installs something else, "
        "so CI's verdict and a local one are not comparable")


def test_the_summary_reports_the_version_that_produced_it():
    """Unconditionally, not only on a mismatch: a green run gets attributed too."""
    assert "pyflakes {version}" in LINT, (
        "the summary must print the running pyflakes version, or a finding cannot be "
        "attributed to anything")
    assert 'getattr(pyflakes, "__version__"' in LINT, (
        "read the version from the module that actually ran, not from the pin")


def test_an_unpinned_version_is_called_out_rather_than_just_printed():
    """The number alone is not enough: a reader has to be told it is not CI's.

    This is the sentence that would have ended the disagreement in one round.
    """
    assert "NOT the pinned" in LINT
    assert "differ between versions" in LINT
    assert "before attributing it to a commit" in LINT


def test_a_missing_pyflakes_still_says_nothing_was_examined():
    """The other half of the same confusion, and it must not regress.

    A non-zero exit reading "needs pyflakes" looks exactly like a failing gate. It has to
    say that no file was looked at and that the exit code is about the environment.
    """
    assert "DID NOT RUN" in LINT
    assert "no file was examined" in LINT
    assert "do not attribute it to a commit" in LINT
