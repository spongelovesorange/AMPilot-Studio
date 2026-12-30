"""`fetch_assets.py` would have overwritten newer regressors with the published ones.

`state()` called any file whose SHA-256 did not match `ops/assets.json` **"corrupt"**, and
`main()` downloaded over anything not "ok". After a retrain that is a normal state: the
regressors on disk are the ones the model cards describe, and the manifest still records the
archive published before them.

So `python ops/fetch_assets.py models` could replace newer models with older ones --
silently, because the replacements verify against the manifest, leaving no error to notice.
Afterwards a deployment would serve regressors that no document in the repository describes.
The ways in are not obscure: README gives the bare command twice, `tests/conftest.py` prints
`run: python ops/fetch_assets.py models` in its skip message, so following a test's own advice
triggers it, and `ops/link_zenodo.py` runs it with no group argument at all.

A file that differs may be newer, not damaged, and "corrupt" is the word that licensed the
overwrite.

These tests build their own manifest and files under `tmp_path`. An earlier version asserted
that this checkout's eight models differ from the manifest, which was true in the development
worktree and false in the production one -- so it encoded a transient fact about one directory
and failed where it mattered most. A guard for "never overwrite a newer file" has to hold
whatever happens to be on this disk.
"""
import hashlib
import importlib.util
import json
import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "ops" / "fetch_assets.py"


def load(manifest_path, root):
    """A fresh module whose MANIFEST and ROOT point into the fixture, not the repository."""
    spec = importlib.util.spec_from_file_location("fetch_assets_probe", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.MANIFEST = manifest_path
    module.ROOT = root
    return module


@pytest.fixture
def world(tmp_path):
    """A two-file group whose state each test sets: `ok`, `differs` or `missing`."""
    def build(states):
        files = []
        for index, wanted in enumerate(states):
            relative = f"models/model_{index}.bin"
            path = tmp_path / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            published = f"published-{index}".encode()
            if wanted == "ok":
                path.write_bytes(published)
            elif wanted == "differs":
                path.write_bytes(f"retrained-{index}".encode())
            files.append({"path": relative,
                          "bytes": len(published),
                          "sha256": hashlib.sha256(published).hexdigest()})
        manifest = tmp_path / "assets.json"
        manifest.write_text(json.dumps(
            {"groups": {"models": {"url": "https://example.invalid/a.tar.gz", "files": files}}}))
        module = load(manifest, tmp_path)
        calls = []
        module.fetch = lambda name, group: calls.append(name) or True
        return module, calls
    return build


def run(module, *argv, monkeypatch):
    monkeypatch.setattr(sys, "argv", ["fetch_assets.py", *argv])
    return module.main()


def test_a_differing_file_is_reported_as_differing_not_corrupt(world, monkeypatch):
    """The word did the damage: "corrupt" licenses an overwrite, "differs" asks a question."""
    module, _ = world(["differs"])
    assert module.state(json.loads(module.MANIFEST.read_text())["groups"]["models"]["files"][0]) == "differs"
    assert 'return "ok" if digest(path) == entry["sha256"] else "corrupt"' not in SCRIPT.read_text()


def test_a_differing_file_is_not_downloaded_over(world, monkeypatch):
    """The guard itself, asked directly: `fetch` is a recorder, so the answer costs no network.

    Mutation-checking this by deleting the guard and running the real script is what must not
    be done -- it makes the script download 40 MB over the live regressors, which is the thing
    the guard prevents. A check that has to perform the damage to detect it is not a check.
    """
    module, calls = world(["ok", "differs"])
    assert run(module, "models", monkeypatch=monkeypatch) == 1
    assert calls == [], "it decided to download over a file that differs from the manifest"


def test_the_refusal_names_the_files_and_both_ways_out(world, monkeypatch, capsys):
    module, _ = world(["differs", "ok", "differs"])
    run(module, "models", monkeypatch=monkeypatch)
    out = capsys.readouterr().out
    assert "models/model_0.bin" in out and "models/model_2.bin" in out
    assert "models/model_1.bin" not in out, "a matching file is not at risk and is not listed"
    assert "--record" in out and "--force" in out


def test_force_is_what_opens_the_download(world, monkeypatch):
    """The escape hatch has to work, or the refusal is a wall rather than a question."""
    module, calls = world(["differs"])
    assert run(module, "--force", "models", monkeypatch=monkeypatch) == 0
    assert calls == ["models"]


def test_a_missing_file_still_downloads_without_force(world, monkeypatch):
    """Every CI runner is this case, and the refusal must not catch it: nothing is on disk,
    so nothing can be overwritten."""
    module, calls = world(["missing", "missing"])
    assert run(module, "models", monkeypatch=monkeypatch) == 0
    assert calls == ["models"], "a fresh clone has to be able to fetch"


def test_a_group_that_matches_is_left_alone(world, monkeypatch, capsys):
    module, calls = world(["ok", "ok"])
    assert run(module, "models", monkeypatch=monkeypatch) == 0
    assert calls == []
    assert "already present and verified" in capsys.readouterr().out


def test_missing_beside_differing_still_refuses(world, monkeypatch):
    """The mixed case, which is the dangerous one: fetching for the missing file would
    overwrite the differing one on the way past, since the archive carries the whole group."""
    module, calls = world(["missing", "differs"])
    assert run(module, "models", monkeypatch=monkeypatch) == 1
    assert calls == []


def test_check_reports_each_state_and_exits_nonzero_unless_all_ok(world, monkeypatch, capsys):
    """`ops/link_zenodo.py` reads this exit code, so its meaning must not drift."""
    module, _ = world(["ok", "differs"])
    assert run(module, "--check", monkeypatch=monkeypatch) == 1
    assert "differs" in capsys.readouterr().out

    module, _ = world(["ok", "ok"])
    assert run(module, "--check", monkeypatch=monkeypatch) == 0


def test_record_rewrites_the_manifest_from_disk(world, monkeypatch):
    """The way out after a retrain, so eight hashes are not edited by hand."""
    module, calls = world(["differs", "ok"])
    before = json.loads(module.MANIFEST.read_text())["groups"]["models"]["files"][0]["sha256"]
    assert run(module, "--record", "models", monkeypatch=monkeypatch) == 0
    files = json.loads(module.MANIFEST.read_text())["groups"]["models"]["files"]

    assert files[0]["sha256"] != before
    for entry in files:
        path = module.ROOT / entry["path"]
        assert entry["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()
        assert entry["bytes"] == path.stat().st_size
    assert calls == [], "recording must not download anything"


def test_record_leaves_a_missing_file_as_recorded(world, monkeypatch):
    """Recording is for a retrain, not for pruning the manifest down to what happens to be
    on this machine."""
    module, _ = world(["missing"])
    before = json.loads(module.MANIFEST.read_text())
    run(module, "--record", "models", monkeypatch=monkeypatch)
    assert json.loads(module.MANIFEST.read_text()) == before


def test_the_download_is_bounded():
    """urlopen has no default timeout: it waits forever. One CI run spent 329s of a 600s job
    budget in this step and was killed with pytest 23 seconds in."""
    source = SCRIPT.read_text()
    assert "DOWNLOAD_TIMEOUT_SECONDS" in source
    assert "urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS)" in source


def test_the_ci_step_is_bounded_too():
    """The socket deadline bounds each read, not the whole transfer, so the step has its own."""
    assert "timeout 180 python ops/fetch_assets.py" in (ROOT / ".gitlab-ci.yml").read_text()
