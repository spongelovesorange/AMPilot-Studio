"""A wiki page is where a number goes to drift.

wiki-drafts/ holds drop-in drafts for the iGEM wiki, which is a separate site with its own
repository — so these pages are copied out of this repository and edited over there, and
the numbers in them stop being checked by anything the moment they leave.

The drafts are NOT part of the software deliverable: the iGEM GitLab repository carries the
files needed to RUN AMPilot, and wiki authoring lives outside it (see .gitignore). So this
guard holds the drafts to the register when they are present and SKIPS when they are not,
the same way every other test here skips on a file it cannot fetch. The checks that cover
files which ARE part of the repository -- README.md, the method note, the claim register --
still run unconditionally, and the repository-wide withdrawn-figure scan below is unaffected. The defect that
produced `test_the_documented_tables_match_the_cards.py` was exactly this one layer in: on
2026-10-13, eight of nine documented figures disagreed with the model cards.

This cannot follow a number onto the wiki. What it can do is hold the drafts to the claim
register and the method note while they are still here, so what gets copied is right on the
day it is copied.
"""
from __future__ import annotations

import os
import pathlib
import re

import pytest

from amp.evaluation.claims_and_limits import CLAIMS
from runtime.project_paths import repo_root

ROOT = repo_root()
WIKI = pathlib.Path(os.environ.get("AMPILOT_WIKI_DRAFTS", ROOT / "wiki-drafts"))
PAGES = sorted(WIKI.glob("*.md")) if WIKI.is_dir() else []
NO_DRAFTS = f"wiki drafts are not in this checkout ({WIKI}); they are authored outside the \
software repository. Set AMPILOT_WIKI_DRAFTS to run these checks against them."
needs_drafts = pytest.mark.skipif(not PAGES, reason=NO_DRAFTS)


def text(name: str) -> str:
    return (WIKI / name).read_text(encoding="utf-8")


def _in_repo(relative: str) -> bool:
    """A SHARED path that ships with the software, as opposed to a wiki draft."""
    return not relative.startswith("wiki-drafts/")


@needs_drafts
def test_the_drafts_exist_and_say_what_they_are_for():
    assert {p.name for p in PAGES} >= {"README.md", "model.md", "results.md",
                                       "contribution.md"}
    index = text("README.md")
    assert "2026.igem.wiki" in index, "the index does not say which site these are for"
    for page in ("model.md", "results.md", "contribution.md"):
        assert page in index, f"{page} is not listed in the index"


@needs_drafts
@pytest.mark.parametrize("page", [p.name for p in PAGES] or [pytest.param("", marks=needs_drafts)])
def test_every_image_a_draft_references_is_in_the_repository(page):
    for match in re.finditer(r"!\[[^\]]*\]\(([^)]+)\)", text(page)):
        target = (WIKI / match.group(1)).resolve()
        assert target.exists(), f"{page} references {match.group(1)}, which is not here"


# The figures that appear in more than one place, and must agree wherever they appear.
# Each is (what it is, the string, the files that all have to carry it).
#
# Two entries used to read ("the cannot-call share before", "59", ...) and
# ("...after", "14", ...). Both were removed on 2026-10-16 for two reasons. They guarded a
# WITHDRAWN figure -- 59 % to 14 % is the retracted undetermined-share claim -- so the test
# was holding the drafts to a number the register had already retracted. And they matched a
# bare substring, so in docs/wiki/results.md "59" was being satisfied by "59.7", the APEXgo
# panel's censoring rate, and "14" by "0.0114" and "14.4": the guard had stopped guarding
# anything at all while still passing. Withdrawn figures are now handled below, by requiring
# the retraction to travel with them rather than requiring the digits to exist.
SHARED = [
    ("the censoring slope", "+0.051",
     ["wiki-drafts/results.md", "wiki-drafts/contribution.md", "README.md"]),
    ("the ranking invariance", "0.0000",
     ["wiki-drafts/results.md", "wiki-drafts/model.md", "README.md"]),
    ("eta at zero", "0.818", ["wiki-drafts/model.md"]),
    # QMAP, under the benchmark's own protocol. Distinctive strings on purpose: a bare "14"
    # is not a guard.
    ("the QMAP E. coli mean", "0.571",
     ["wiki-drafts/results.md", "docs/measurement_decision_method.md",
      "backend/amp/evaluation/claims_and_limits.py"]),
    ("the QMAP weighted-mean R2", "+0.018",
     ["wiki-drafts/results.md", "docs/measurement_decision_method.md",
      "backend/amp/evaluation/claims_and_limits.py"]),
    ("the share of the gap that is homology", "+0.172",
     ["wiki-drafts/results.md", "docs/measurement_decision_method.md"]),
    ("what one constant recovers", "+0.240",
     ["wiki-drafts/results.md", "docs/measurement_decision_method.md",
      "backend/amp/evaluation/claims_and_limits.py"]),
    ("the share of the benchmark we can score", "34.4",
     ["wiki-drafts/results.md", "docs/measurement_decision_method.md",
      "backend/amp/evaluation/claims_and_limits.py"]),
]


@pytest.mark.parametrize("name,figure,files", SHARED, ids=[row[0] for row in SHARED])
def test_a_figure_quoted_twice_is_the_same_figure(name, figure, files):
    """Files that ship with the software are always checked; drafts only when present.

    A figure quoted ONLY in the drafts cannot be checked from a bare clone, so it skips
    rather than failing -- but it still has to agree the moment the drafts are here.
    """
    checked = 0
    for relative in files:
        if _in_repo(relative):
            body = (ROOT / relative).read_text(encoding="utf-8")
        elif PAGES:
            body = (WIKI / pathlib.Path(relative).name).read_text(encoding="utf-8")
        else:
            continue
        assert figure in body, f"{relative} no longer carries {name} ({figure})"
        checked += 1
    if not checked:
        pytest.skip(NO_DRAFTS)


# A retracted number is allowed to stay -- this project keeps them visible on purpose -- but
# it may never appear without the retraction beside it. The failure this prevents is real and
# recent: "59 % to 14 %" survived in backend/api/tools.py as the live OpenAPI description's
# headline, stated as current, for days after every other copy had been corrected.
#
# THE FIRST VERSION OF THIS GUARD WAS A COIN FLIP, and a sister session measured it rather
# than arguing about it. It asked only for a retraction word within +/-1800 characters, and on
# the files where it matters most the share of positions that already satisfy that window --
# regardless of what the sentence says -- was README.md 54.2%, the method note 50.8%,
# docs/wiki/results.md 43.4%. Those are exactly the three files the retracted figure survived
# in, so the guard's own stated purpose ("would have caught the OpenAPI headline days
# earlier") was close to untrue. Two causes: 1800 either side is about 300 words each way, and
# "no longer" and "invalid" are ordinary English that turns up for unrelated reasons.
#
# So proximity is no longer the primary check. The sites where a withdrawn figure may appear
# are ENUMERATED below with a count, and an occurrence anywhere else fails on the count alone,
# whatever words happen to surround it. Proximity is kept as a second check on the known
# sites, and its scope is now the figure's own paragraph intersected with +/-750 characters --
# tighter than the paragraph (the claim register has no blank line for 34,000 characters) and
# well under half the old window.
WITHDRAWN_FIGURE = ("the undetermined share falling", ("59 % to 14 %", "59% to 14%"))
RETRACTION_MARKS = ("withdraw", "retract", "artefact", "artifact", "no longer", "invalid",
                    "superseded")
# path -> how many times the retracted figure may appear there, and what each one is for.
WITHDRAWN_SITES = {
    # the planning endpoint's own introduction, then the results summary further down
    "README.md": 2,
    # the OpenAPI description a caller reads: the one that was wrong for days
    "backend/api/tools.py": 1,
    # the typed register, and the document generated from it
    "backend/amp/evaluation/claims_and_limits.py": 1,
    "docs/claims_and_limits.md": 1,
    # the method note's own account of what was withdrawn and why
    "docs/measurement_decision_method.md": 1,
}
SEARCHED = ("**/*.md", "backend/**/*.py")
SKIP_PARTS = ("node_modules", ".venv", "studio-dist")


def _inside_a_nested_checkout(path):
    """Whether this file belongs to another checkout living under the repository root.

    A git worktree created inside the repository -- which is where this app puts the ones it
    makes for its own agents, under .claude/worktrees/ -- carries a full copy of every file
    here. The scan below walks the filesystem rather than git's index, so it counted the
    withdrawn figure once per worktree and the guard went red naming paths that are not this
    repository's content. A guard that is red for the wrong reason is one nobody reads, which
    is how a genuine new copy of a retracted figure would get past it.

    Keyed on the nested .git marker rather than on the directory's name, so a plain clone or an
    unpacked archive under the root is skipped too.
    """
    for parent in path.parents:
        if parent == ROOT:
            return False
        if (parent / ".git").exists():
            return True
    return False


def _occurrences(variants):
    """path (repo-relative) -> [offsets], over every searched file."""
    found: dict[str, list[int]] = {}
    for pattern in SEARCHED:
        for path in sorted(ROOT.glob(pattern)):
            if any(part in path.parts for part in SKIP_PARTS):
                continue
            if _inside_a_nested_checkout(path):
                continue
            body = path.read_text(encoding="utf-8", errors="ignore")
            at_list = []
            for figure in variants:
                start = 0
                while (at := body.find(figure, start)) != -1:
                    at_list.append(at)
                    start = at + len(figure)
            if at_list:
                found[str(path.relative_to(ROOT))] = sorted(at_list)
    return found


def _scope(body: str, at: int, width: int = 750) -> str:
    """The figure's own paragraph, narrowed to +/-width characters around it."""
    low = body.rfind("\n\n", 0, at)
    low = 0 if low == -1 else low + 2
    high = body.find("\n\n", at)
    high = len(body) if high == -1 else high
    return body[max(low, at - width):min(high, at + width)].lower()


def test_a_withdrawn_figure_appears_only_where_it_is_accounted_for():
    """A new copy of a retracted figure fails on the count, not on nearby words.

    This is the check that cannot be satisfied by accident. If someone restates the withdrawn
    share in a new paragraph, or in a file not listed here, the counts stop matching and the
    test names the path -- whatever the surrounding prose happens to contain.
    """
    name, variants = WITHDRAWN_FIGURE
    found = _occurrences(variants)
    assert found, f"{name} is nowhere, so this guard is checking nothing"
    counts = {path: len(offsets) for path, offsets in found.items()}
    assert counts == WITHDRAWN_SITES, (
        f"{name} appears in places this test does not account for, or has moved.\n"
        f"  found:    {counts}\n  expected: {WITHDRAWN_SITES}\n"
        f"A new occurrence is the defect this guards against: the figure is withdrawn and "
        f"must not be restated as current. If a new copy is legitimate, add the file here "
        f"with its count and say what it is for.")


def test_every_accounted_copy_of_a_withdrawn_figure_carries_its_retraction():
    """And each known copy still has the retraction in its own paragraph, not a page away."""
    name, variants = WITHDRAWN_FIGURE
    for path, offsets in _occurrences(variants).items():
        body = (ROOT / path).read_text(encoding="utf-8", errors="ignore")
        for at in offsets:
            window = _scope(body, at)
            assert any(mark in window for mark in RETRACTION_MARKS), (
                f"{path} carries {name} with no retraction in its own paragraph; it is a "
                f"withdrawn figure and must not read as current")


@needs_drafts
def test_the_results_page_reports_the_refuted_claim():
    """The page exists to be read by judges, which is the worst place to drop a negative."""
    body = text("results.md")
    assert "refuted" in body.lower()
    assert "last of nine" in body
    refuted = [claim for claim in CLAIMS if claim.status == "refuted"]
    assert refuted and all(
        any(word in body for word in ("greedy", "Thompson")) for _ in refuted)


@needs_drafts
def test_every_page_states_that_nothing_here_is_our_own_wet_lab_work():
    """The one sentence that must survive being copied onto a wiki."""
    for page in ("results.md", "contribution.md"):
        body = text(page)
        assert "wet-lab" in body or "wet lab" in body, page
        assert "own bench" in body or "own wet-lab" in body, page


def test_a_retraction_in_another_paragraph_cannot_qualify_a_current_claim():
    body = 'This unrelated result is withdrawn.\n\nThe undetermined share fell from 59% to 14%.'
    assert not any(mark in _scope(body, body.index('59%')) for mark in RETRACTION_MARKS)


def test_a_distant_retraction_in_one_long_paragraph_is_outside_scope():
    body = 'withdrawn ' + 'x' * 1600 + ' 59% to 14%'
    assert not any(mark in _scope(body, body.index('59%')) for mark in RETRACTION_MARKS)


def test_decimal_values_do_not_match_the_withdrawn_phrase():
    body = 'The observed values were 59.7% to 14.4%.'
    assert not any(v in body for v in WITHDRAWN_FIGURE[1])
