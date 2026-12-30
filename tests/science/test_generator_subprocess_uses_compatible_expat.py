"""An installed Homebrew generator must not use the older macOS Expat ABI."""
import os
import subprocess

import pytest

from amp.tools import tc_srf_attr_generator as generator


def homebrew_python(tmp_path, *, expat=True, formula="python@3.10"):
    prefix = tmp_path / "homebrew"
    binary = prefix / "Cellar" / formula / "3.10.21" / "bin" / "python3.10"
    binary.parent.mkdir(parents=True)
    binary.touch()
    venv = tmp_path / "venv" / "bin" / "python"
    venv.parent.mkdir(parents=True)
    venv.symlink_to(binary)
    library = prefix / "opt" / "expat" / "lib"
    if expat:
        library.mkdir(parents=True)
        (library / "libexpat.1.dylib").touch()
    return venv, library


def test_homebrew_venv_gets_its_prefix_expat_without_mutating_app_env(tmp_path, monkeypatch):
    python, library = homebrew_python(tmp_path)
    monkeypatch.setattr(generator.sys, "platform", "darwin")
    monkeypatch.setenv("DYLD_LIBRARY_PATH", "/existing/libraries")
    monkeypatch.setenv("GENERATOR_TEST_SETTING", "retained")
    before = dict(os.environ)
    environment = generator._generator_subprocess_env(str(python))
    assert environment["DYLD_LIBRARY_PATH"] == str(library) + os.pathsep + "/existing/libraries"
    assert environment["GENERATOR_TEST_SETTING"] == "retained"
    assert dict(os.environ) == before


def test_existing_expat_entry_is_not_duplicated(tmp_path, monkeypatch):
    python, library = homebrew_python(tmp_path)
    monkeypatch.setattr(generator.sys, "platform", "darwin")
    monkeypatch.setenv("DYLD_LIBRARY_PATH", os.pathsep.join(["/another", str(library)]))
    assert generator._generator_subprocess_env(str(python))["DYLD_LIBRARY_PATH"] == os.pathsep.join([str(library), "/another"])


@pytest.mark.parametrize("platform,expat,formula", [
    ("linux", True, "python@3.10"),
    ("darwin", False, "python@3.10"),
    ("darwin", True, "unrelated-interpreter"),
])
def test_other_platforms_missing_expat_and_non_python_formula_are_unchanged(tmp_path, monkeypatch, platform, expat, formula):
    python, _ = homebrew_python(tmp_path, expat=expat, formula=formula)
    monkeypatch.setattr(generator.sys, "platform", platform)
    assert generator._generator_subprocess_env(str(python)) == dict(os.environ)


def test_non_homebrew_python_is_unchanged(tmp_path, monkeypatch):
    monkeypatch.setattr(generator.sys, "platform", "darwin")
    python = tmp_path / "python"
    python.touch()
    assert generator._generator_subprocess_env(str(python)) == dict(os.environ)


@pytest.mark.parametrize("cancellable", [False, True])
def test_both_generator_launch_paths_receive_scoped_environment(tmp_path, monkeypatch, cancellable):
    config = {"enabled": True, "backend": "local_subprocess", "workdir_exists": True,
              "checkpoint_exists": True, "script_exists": True, "python_exists": True,
              "script_name": "local-fixture", "python": "not-executed", "checkpoint": "fixture",
              "workdir": str(tmp_path)}
    monkeypatch.setattr(generator, "tc_srf_configured", lambda: config)
    environment = {"DYLD_LIBRARY_PATH": "/fixture/expat"}
    monkeypatch.setattr(generator, "_generator_subprocess_env", lambda binary: environment)
    seen = {}

    def run(command, **kwargs):
        seen.update(kwargs)
        return subprocess.CompletedProcess(command, 1, "", "fixture failure")

    class Process:
        returncode = 1
        def __init__(self, command, **kwargs):
            seen.update(kwargs)
        def __enter__(self):
            return self
        def __exit__(self, *args):
            return False
        def communicate(self, timeout=None):
            return "", "fixture failure"

    monkeypatch.setattr(generator.subprocess, "run", run)
    monkeypatch.setattr(generator.subprocess, "Popen", Process)
    result = generator.generate_with_tc_srf(condition={}, n_samples=1, seed=0,
                                            guidance_scale=1.0, output_root=tmp_path,
                                            is_cancelled=(lambda: False) if cancellable else None)
    assert seen["env"] is environment
    assert result["diagnostics"]["reason"] == "external_generator_failed"
