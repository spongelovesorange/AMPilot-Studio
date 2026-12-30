"""Every number and path the README states, pinned to the thing that makes it true.

The README asks, at "Contributing", that every number a researcher sees name its method or
be declared a heuristic. It was the one document in the repository that nothing checked,
and it had drifted in seven places at once: organism-specific models reported as "2 of 12"
when the record says nine measured and six served; "ten regressors" above a list of eight;
"40 MB" for an archive that is 58; a paragraph telling the reader the published archive was
a generation behind and that CI skipped the model tests, written when that was true and left
standing after it stopped being; a layout block naming a directory with no tracked files;
"one external program" after a second one was adopted; and a NOTICE.md that is called NOTICE.

Each wrong value had a correct twin already in the repository. So this does not re-state the
numbers -- it reads them from the files that own them and asserts the README agrees. A retrain
or a re-upload that moves one of them now fails here instead of quietly making the README lie.

Test counts are collected, not hardcoded, for the same reason.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
README = (ROOT / "README.md").read_text()


def _manifest():
    # meta carries all three counts. The top-level "organisms" key is the list of names,
    # not their number, and reading it for a count silently compares against a list.
    return json.loads((ROOT / "data/amp_database/explorer/catalog.manifest.json").read_text())["meta"]


def _assets():
    return json.loads((ROOT / "ops/assets.json").read_text())


def _decisions():
    return json.loads((ROOT / "backend/amp/data/model_cards/organism_model_decisions.json").read_text())


@pytest.mark.parametrize("key, label", [("total", "peptides"), ("mic_records", "MIC records"),
                                        ("organisms", "organisms")])
def test_the_corpus_numbers_are_the_manifests(key, label):
    """25,585 peptides and 101,823 MIC records are the catalogue's own counts, not a memory of them."""
    value = _manifest()[key]
    assert f"{value:,} {label}" in README, f"the README does not say {value:,} {label}"


def test_the_model_count_is_the_number_of_models():
    """The README says ten regressors, so this counts regressors.

    The group gained an eleventh file on 2026-10-15 -- the measurement bundle the planning
    endpoint serves, which is a base model, three study bases and their priors rather than a
    regressor -- and a test that counted everything in the group would have demanded the
    README call it an eleventh regressor, which it is not.
    """
    models = _assets()["groups"]["models"]["files"]
    regressors = [f for f in models if f["path"].endswith("_regressor.joblib")]
    assert len(regressors) == 10, "this test names ten below; update both together"
    assert "ten scikit-learn regressors" in README
    extra = [f for f in models if f not in regressors]
    for entry in extra:
        name = entry["path"].rsplit("/", 1)[-1]
        assert name in README, f"{name} is fetched but the README never mentions it"


@pytest.mark.parametrize("endpoint", ["Gram-negative", "Gram-positive", "*E. coli*",
                                      "*K. pneumoniae*", "*S. aureus*", "*S. epidermidis*"])
def test_every_trained_organism_is_named_where_they_are_listed(endpoint):
    """The list said ten and named eight. Gram-positive and S. aureus were the two it dropped."""
    block = README[README.index("ten scikit-learn regressors"):][:900]
    assert endpoint in block, f"{endpoint} has a trained model but the README's list omits it"


def test_the_download_size_is_the_size_of_the_download():
    megabytes = sum(f["bytes"] for f in _assets()["groups"]["models"]["files"]) / 1_000_000
    assert f"{round(megabytes)} MB" in README, f"the models archive is {megabytes:.1f} MB"


def test_the_organism_result_is_what_was_measured():
    """"only 2 of 12" matched no counting of this file: nine were measured and six are served."""
    decisions = _decisions()["decisions"]
    served = sum(1 for d in decisions if d["served"])
    assert f"{served} of the {len(decisions)}" in README, (
        f"{served} of {len(decisions)} targets are served; the README disagrees")


def test_external_programs_are_counted_the_way_the_code_counts_them():
    """Macrel was adopted and the README still said one."""
    source = (ROOT / "backend/amp/tools/predictors.py").read_text()
    names = re.search(r"EXTERNAL_MODEL_NAMES = \[(.*?)\]", source, re.S).group(1)
    count = len(re.findall(r'"', names)) // 2
    words = {1: "one external program", 2: "two external programs"}
    assert words[count] in README, f"predictors.py lists {count}; the README does not say '{words[count]}'"
    # The README says this twice. Asserting only that the right phrase appears somewhere
    # let one of the two keep the old count, which is how it drifted in the first place.
    wrong = words[2 if count == 1 else 1]
    assert wrong not in README, f"the README still says '{wrong}' somewhere"
    assert README.count(words[count]) == 2, (
        f"'{words[count]}' should appear at both places that count them, "
        f"found {README.count(words[count])}")


def _tracked(path: str) -> bool:
    out = subprocess.run(["git", "ls-files", "--error-unmatch", path], cwd=ROOT,
                         capture_output=True, text=True)
    return out.returncode == 0


def test_every_path_in_the_layout_block_is_in_a_clone():
    """A layout block is a claim about what a clone contains, so it is checked against one.

    frontend/studio/design/ is on this machine and tracked nowhere; a reader following the
    block from a fresh clone finds nothing there.
    """
    block = README[README.index("## Repository layout"):]
    block = block[:block.index("```", block.index("```text") + 7)]
    # The block is a tree, so a nested entry only means anything joined to its parent.
    # Reading the lines flat made "studio/" look like a top-level directory.
    paths, stack = [], []
    for line in block.splitlines():
        entry = re.match(r"^(\s*)([a-z][a-z0-9_.-]*/)(\s|$)", line)
        if not entry:
            continue
        indent, name = len(entry.group(1)), entry.group(2)
        while stack and stack[-1][0] >= indent:
            stack.pop()
        full = "".join(n for _, n in stack) + name
        stack.append((indent, name))
        paths.append(full)
    assert len(paths) > 20, f"the layout block parsed to only {len(paths)} paths"
    missing = [p for p in paths if not (ROOT / p).is_dir() or not _tracked(p.rstrip("/"))]
    assert not missing, f"named in the layout block, absent from a clone: {', '.join(missing)}"


def test_every_file_the_readme_tells_you_to_run_exists():
    named = set(re.findall(r"(?:python|bash|sh)\s+((?:ops|tools)/[a-z_]+\.py|server\.py)", README))
    named |= set(re.findall(r"`((?:ops|tools)/[a-z_]+\.(?:py|sh))`", README))
    missing = sorted(p for p in named if not (ROOT / p).exists())
    assert not missing, f"the README names commands that are not here: {', '.join(missing)}"


# Bare capitals in backticks are mostly environment variables, so only the three
# filenames this project actually has are matched by name. NOTICE.md was the drift
# this catches: the file is NOTICE, and the README sent the reader to NOTICE.md.
BARE_FILENAMES = ("LICENSE", "NOTICE", "CITATION.cff", "Dockerfile", "compose.yaml")


def test_every_repository_file_the_readme_points_at_exists():
    named = set(re.findall(r"`((?:docs|backend|frontend|packages|data|ops|tools)/[A-Za-z0-9_./-]+\.[a-z]+)`", README))
    named |= set(re.findall(r"`([A-Za-z_]+\.(?:md|txt|cff|json|toml|lock|yaml|yml))`", README))
    named = {n for n in named if "/" in n or n in BARE_FILENAMES or n.endswith((".md", ".txt", ".cff"))}
    missing = sorted(p for p in named if not (ROOT / p).exists())
    assert not missing, f"the README points at files that are not here: {', '.join(missing)}"


def test_the_test_counts_are_collected_not_remembered():
    """Stated counts drift on every added test, so they are read from a real collection.

    Not an equality. Collection is environment-dependent -- CI counted 2260 where a machine
    with every optional asset counted 2265 -- so pinning the README to one environment's
    figure fails in the other, which is what the first version of this did to the pipeline.
    The README states the full suite, so an environment may collect fewer and never more,
    and a figure that has genuinely gone stale still shows up as a gap far wider than that.
    """
    # ops/env.sh is why this runs at all: without DYLD_LIBRARY_PATH six science modules
    # fail to import pyexpat and collection stops 64 tests short, which would make this
    # test report a number that is only true of a broken environment.
    run = subprocess.run([sys.executable, "-m", "pytest", "tests", "packages/amp-select/tests",
                          "-q", "--collect-only", "-p", "no:cacheprovider", "-p", "no:randomly"],
                         cwd=ROOT, capture_output=True, text=True)
    assert "errors during collection" not in run.stdout, (
        "collection itself failed; run under ops/env.sh\n" + run.stdout[-600:])
    collected = re.search(r"(\d+) tests? collected", run.stdout)
    assert collected, f"could not collect: {run.stdout[-400:]}"
    here = int(collected.group(1))
    stated = re.search(r"(\d+) backend tests", README)
    assert stated, "the README states no backend test count"
    stated = int(stated.group(1))
    assert here <= stated, (
        f"{here} tests collect here but the README claims {stated}; it understates the suite")
    assert stated - here <= max(25, here // 50), (
        f"the README claims {stated} and only {here} collect here -- too wide to be "
        "optional assets; the number has gone stale")


def test_the_turn_gate_is_counted_from_the_gate():
    """"thirty checks" was the file's def count, helpers included, and not what is enforced."""
    gate = re.search(r"empty_direction=\((.*?)\)\n\s+needs=",
                     (ROOT / "backend/studio/agent.py").read_text(), re.S).group(1)
    conditions = re.findall(r"([a-z_][a-z_0-9]*)\(", gate)
    owned = set(re.findall(r"^def ([a-z][a-z_0-9]*)",
                           (ROOT / "backend/studio/input_needs.py").read_text(), re.M))
    here = sum(1 for name in conditions if name in owned)
    assert f"disjunction of {len(conditions)} conditions" in README, (
        f"the gate has {len(conditions)} conditions")
    assert f"{here} of them live in" in README, f"{here} of them are in input_needs.py"


def test_every_image_is_referenced_and_every_reference_resolves():
    """An image in the tree that nothing shows, and a reference to one that is not there,
    are the same defect seen from the two ends."""
    referenced = set(re.findall(r"!\[[^\]]*\]\(([^)]+)\)", README))
    referenced |= set(re.findall(r'<img src="([^"]+)"', README))
    local = {r for r in referenced if not r.startswith("http")}
    missing = sorted(r for r in local if not (ROOT / r).exists())
    assert not missing, f"the README shows images that are not here: {', '.join(missing)}"

    on_disk = {str(q.relative_to(ROOT)) for q in (ROOT / "docs/images").glob("*")}
    unshown = sorted(on_disk - local)
    assert not unshown, f"docs/images holds files the README never shows: {', '.join(unshown)}"


def test_the_review_packet_runs_and_finds_no_unobtainable_artifact():
    """The final check a reviewer makes should not depend on us assembling it by hand.

    tools/review_packet.py prints data membership, the frozen configuration, every card's
    artifact reconciled against ops/assets.json, the claim statuses, and the one sentence
    about which region every number comes from. It exits non-zero only for a card whose
    artifact NOTHING can obtain, which is a defect; a file on disk that differs from the
    manifest is the documented state between a retrain and a re-upload and must not fail.
    """
    run = subprocess.run([sys.executable, "tools/review_packet.py"],
                         cwd=ROOT, capture_output=True, text=True, timeout=600)
    assert run.returncode == 0, (
        "the review packet reports a card whose artifact nothing can obtain\n"
        + run.stdout[-900:] + run.stderr[-400:])
    for section in ("data membership", "frozen configuration", "artifacts", "claims",
                    "what region every number is from"):
        assert section in run.stdout, f"the packet is missing the {section} section"
    assert "REVIEWER QUESTION" in run.stdout, (
        "a packet of facts with no question attached makes the reviewer guess what to check")


def test_the_readme_does_not_call_the_confirmation_region_sealed():
    """The two documents said opposite things about the same region, in public.

    `docs/measurement_decision_method.md` has recorded since the re-draw audit that the
    confirmation region is **spent** — five draws exposed about half its readings and
    712 observations over 2 studies were never exposed, which cannot support the
    leave-one-study-out measurement it was sealed for. The README went on saying "the
    confirmation region is still sealed", which is the sentence a reader reaches first.

    A later experiment declining to read the region does not restore its independence,
    so "not touched this time" must not be written as "still sealed" either.
    """
    readme = (ROOT / "README.md").read_text()
    method = (ROOT / "docs" / "measurement_decision_method.md").read_text()

    assert "spent" in method and "no longer a clean held-out set" in method, (
        "this guard exists to keep the README agreeing with the method page; if the "
        "method page's own finding has changed, change this test deliberately")
    for claim in ("still sealed", "remains sealed", "cleanly sealed", "is sealed"):
        assert claim not in readme.lower(), (
            f"the README says the confirmation region {claim!r} while the method page "
            f"says it is spent. Two public documents, opposite claims, and the README "
            f"is the one a judge reads first.")
    assert "spent" in readme, (
        "the README has to carry the finding, not merely stop contradicting it")


def test_one_number_per_quantity_wherever_the_readme_states_it():
    """The backend count is collected and checked; the frontend count was neither.

    The README stated 235 frontend tests in its tree listing and 202 in its command list, in the
    same file, and nothing noticed: only the backend number had a guard. Both counts also appear
    twice, so each has a second place to drift from.

    The frontend number cannot be collected here -- node runs it, and a regex over `test(` in the
    .mjs files misses the ones declared another way (236 by that count against 242 reported). So
    this asserts the weaker, checkable thing: every statement of one quantity agrees with the
    others. Two different numbers for one quantity is the defect, whichever is right.
    """
    for quantity in ("backend tests", "frontend tests"):
        stated = {int(n) for n in re.findall(r"(\d+) " + quantity, README)}
        assert stated, f"the README states no {quantity} count"
        assert len(stated) == 1, f"the README gives {sorted(stated)} for {quantity}"
