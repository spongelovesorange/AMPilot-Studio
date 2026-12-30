"""The backend CI job is split in three, and a test that no job runs is a test that lies.

The job did not fit in the runner's 10-minute cap. Measured across two failures and one
success: setup costs 50s on a fast runner and 243s on a slow one -- `pip install -r
requirements.txt` alone was 35s against 200s -- and the suite needs 282s to 430s on top. The
runner ignores the `timeout:` in .gitlab-ci.yml, so no bounding of any single step makes
243 + 430 fit.

It was two jobs and is now three. `backend-rest` was reported at 533s of the 600s cap on the
first green run after the two-way split, and on 2026-10-15 the observation-table, split-
manifest and study-model tests added about a third to its local runtime and it was killed at
10m with its results unreported. `tests/science` is the natural third: it is the half that
touches the catalogue, building the observation table, computing similarity families over
9,474 peptides and fitting baselines, none of which the rest does.

The LAST job is defined by EXCLUSION -- `tests packages/amp-select/tests --ignore=...` -- so
that a new tests/ subdirectory lands in it automatically. An explicit include list would have
let a new directory be skipped by every job and reported green, which is the failure this
file exists to prevent, and the tests below are written over however many jobs there are
rather than over a hard-coded two.
"""
import fnmatch
import shlex
import functools
import pathlib
import re
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CI = ROOT / ".gitlab-ci.yml"


def jobs():
    return yaml.safe_load(CI.read_text())


def pytest_targets(script_lines):
    """The paths and ignores a job's pytest invocation names."""
    command = " ".join(script_lines)
    assert "pytest" in command, command
    paths = [w for w in command.split() if w.startswith("tests") or w.startswith("packages")]
    ignores = re.findall(r"--ignore=(\S+)", command)
    return paths, ignores


@functools.lru_cache(maxsize=None)
def _collected(args: tuple[str, ...]) -> int:
    result = subprocess.run(
        [sys.executable, "-m", "pytest", *args, "-q", "--collect-only", "-p", "no:cacheprovider"],
        capture_output=True, text=True, cwd=str(ROOT))
    found = re.search(r"^(\d+) tests? collected", result.stdout, re.M) or \
        re.search(r"(\d+)/(\d+) tests collected", result.stdout, re.M)
    assert found, result.stdout[-2000:]
    return int(found.group(1))


def collected(args) -> int:
    """How many tests an argument list collects, counted once per session.

    Each call spawns a pytest that collects the whole tree, and the tests below ask for the
    same four argument lists repeatedly -- nine nested collections between them once the
    split went from two jobs to three. That is twelve seconds here and over a minute on the
    runner whose 600s cap this file exists because of.
    """
    return _collected(tuple(args))


def backend_jobs():
    """Every job extending the shared backend setup, in the file's own order.

    Derived rather than listed, so a fourth job is covered by these tests the day it is
    added instead of the day someone remembers to add it here.
    """
    config = jobs()
    expanded = {}
    for name, job in config.items():
        if not isinstance(job, dict) or job.get("extends") != ".backend-base":
            continue
        if "parallel" not in job:
            expanded[name] = job
            continue
        from tools.ci_agent_tests import pytest_command
        assert job["script"] == ['python tools/ci_agent_tests.py "$CI_NODE_INDEX" "$CI_NODE_TOTAL"']
        for index in range(1, job["parallel"] + 1):
            expanded[f"{name}-{index}"] = {
                **job, "script": [shlex.join(pytest_command(ROOT, index, job["parallel"]))]}
    return expanded


def test_the_backend_jobs_exist_and_share_one_setup():
    config = jobs()
    assert ".backend-base" in config, "the shared setup must live in one place"
    names = backend_jobs()
    assert len(names) >= 2, f"the split is gone: {sorted(names)}"
    assert "backend" not in config, "the single job should be gone, not left beside the split"


def test_the_catch_all_job_is_defined_by_exclusion_not_by_a_list():
    """An include list lets a new tests/ subdirectory be skipped by every job, green."""
    paths, ignores = pytest_targets(jobs()["backend-rest"]["script"])
    assert "tests" in paths, "backend-rest must start from the whole suite"
    assert ignores, "backend-rest must exclude the other jobs rather than enumerate its own"
    # Everything the other jobs run has to be excluded here, or it runs twice.
    others = {name: pytest_targets(job["script"])[0]
              for name, job in backend_jobs().items() if name != "backend-rest"}
    for name, targets in others.items():
        for target in targets:
            assert any(target == i or target.startswith(i + "/") for i in ignores), (
                f"{name} runs {target} and backend-rest does not skip it")


def test_the_jobs_are_an_exact_partition_of_the_suite():
    """Nothing collected twice, nothing collected by no job at all."""
    counts = {}
    for name, job in backend_jobs().items():
        paths, ignores = pytest_targets(job["script"])
        counts[name] = collected(paths + [f"--ignore={i}" for i in ignores])
    rest_paths, _ = pytest_targets(jobs()["backend-rest"]["script"])
    whole = collected(rest_paths)
    assert sum(counts.values()) == whole, (
        f"{counts} sum to {sum(counts.values())}, but the whole suite collects {whole}")
    assert all(count > 0 for count in counts.values()), counts


def test_neither_job_is_so_large_that_it_cannot_fit():
    """A rough guard on the reason for splitting at all: keep the halves comparable.

    This counts tests, which is NOT the binding resource -- runtime is. Test count is used
    anyway because it is cheap and stable, while measuring runtime here would make this suite
    time itself. The two are not proportional: locally tests/agent is 1181 tests in 28.9s and
    the rest is 967 in 36.2s, so the split is balanced by time while looking lopsided by count.

    And job DURATIONS on the runner say even less. The first green run after the split reported
    backend-rest at 533s and backend-agent at 171s, which reads like a bad split and is not
    one: the two jobs landed on runners of different speeds, and setup alone is 50s on a fast
    one against 243s on a slow one. Do not redivide this split on the strength of one
    pipeline's timings -- measure the suite locally, as above.
    """
    rest_paths, _ = pytest_targets(jobs()["backend-rest"]["script"])
    whole = collected(rest_paths)
    for name, job in backend_jobs().items():
        paths, ignores = pytest_targets(job["script"])
        share = collected(paths + [f"--ignore={i}" for i in ignores]) / whole
        assert share < 0.75, f"{name} is now {share:.0%} of the suite; redivide the split"


def test_each_job_reports_its_own_junit_artifact():
    """Two jobs writing one filename would have the second overwrite the first."""
    names = {}
    for name, job in backend_jobs().items():
        command = " ".join(job["script"])
        match = re.search(r"--junitxml=(\S+)", command)
        assert match, f"{name} does not write a JUnit report"
        names[name] = match.group(1)
        assert fnmatch.fnmatch(names[name], job["artifacts"]["reports"]["junit"])
    assert len(set(names.values())) == len(names), names


def test_agent_shards_include_every_module_once(tmp_path):
    from tools.ci_agent_tests import shard_files
    folder = tmp_path / "tests" / "agent"
    folder.mkdir(parents=True)
    for name in ["test_a.py", "test_b.py", "test_c.py", "test_new.py"]:
        (folder / name).touch()
    shards = [shard_files(tmp_path, i, 3) for i in range(1, 4)]
    flat = sum(shards, [])
    assert len(flat) == len(set(flat)) == 4
    assert set(flat) == set(folder.glob("test_*.py"))
    with pytest.raises(ValueError):
        shard_files(tmp_path, 0, 3)


def test_both_jobs_fetch_the_same_assets():
    """Scoping one job's assets narrower does not fail it -- the tests that need them skip.

    backend-agent was given ASSET_GROUPS=models on the reasoning that tests/agent wanted the
    regressors and not the explorer. Eleven target-coverage tests do want the regressors; twelve
    others want the explorer catalogue, including the one that recognises a pasted sequence as a
    published peptide. With the explorer absent they skipped, the job stayed green, and the
    suite quietly covered twelve fewer things. It only surfaced when a separate fault delivered
    a corrupt catalogue and turned those skips into failures.

    So the two jobs ask for the same groups, and a future narrowing has to come past this.
    """
    groups = {name: job.get("variables", {}).get("ASSET_GROUPS")
              for name, job in backend_jobs().items()}
    assert all(groups.values()), f"every job must declare ASSET_GROUPS: {groups}"
    assert len(set(groups.values())) == 1, (
        f"the jobs fetch different assets, so one of them silently skips tests: {groups}")


def test_the_built_catalogue_is_not_cached():
    """It is WAL-mode SQLite, and the cache archives the paths it is given, not their sidecars.

    backend/amp/datahub/repository.py sets journal_mode=WAL, so committed pages can be sitting
    in catalog.sqlite-wal when the job ends. Caching catalog.sqlite alone restored a database
    without them and every test that opened it raised "AMP catalog checksum mismatch". The
    build takes about seven seconds from the explorer HTML, which the cache does hold.
    """
    caches = jobs()[".backend-base"]["cache"]
    cached = [path for entry in caches for path in entry.get("paths", [])]
    assert not any("catalog.sqlite" in path for path in cached), (
        f"the built catalogue must be rebuilt, not cached: {cached}")
    assert any("frontend/public/explorer" in path for path in cached), (
        "the HTML it is built from should be cached, or the rebuild downloads 85 MB first")


def test_the_catalogue_step_verifies_rather_than_tests_for_existence():
    """`test -f` passed on a file that existed and did not match its manifest.

    A cache restored a WAL-mode catalogue missing the pages still in its sidecar. The file
    was there, so the rebuild was skipped, and every test that opened it raised "AMP catalog
    checksum mismatch". Existence was never the question.
    """
    setup = " ".join(jobs()[".backend-base"]["before_script"])
    assert "import_explorer_catalog.py --check" in setup, (
        "the catalogue must be checked against its manifest before the rebuild is skipped")
    assert "test -f data/amp_database/explorer/catalog.sqlite" not in setup, (
        "testing for the file's existence is what let a mismatched catalogue through")
