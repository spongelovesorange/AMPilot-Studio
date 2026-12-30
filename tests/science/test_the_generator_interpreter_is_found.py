"""Generation died on 2026-10-06 and reported itself available for eight days.

`_python_bin` chose the interpreter for the TC-SRF subprocess by looking for a `.venv` in two
places under `models/tc_srf_amp/`, neither of which has ever existed, and then falling back to
`sys.executable` -- the application venv, which has no torch and should not: torch alone is
larger than everything in requirements.txt together. Every generation therefore died on
`import torch` with `external_generator_failed`.

The environment was there the whole time. `ops/generator-installed.lock` pins 122 packages
including torch and ml_collections, and `<repo>/.venv-generator/bin/python` (Python 3.10)
satisfies them. It was simply not on the search path.

The second half is worse than the first. `tc_srf_configured` computed availability from the
workdir, the checkpoint and the script existing on disk, and never from whether the chosen
interpreter could import what the script imports -- so it reported `enabled: true` and
`auto_local_available: true` throughout. `python_exists` was satisfied by `sys.executable`,
which always exists. A readiness surface that says available for something that cannot run is
worse than one that says nothing.
"""
import pathlib
import sys

import pytest

from amp.tools import tc_srf_attr_generator as generator
from amp.tools.tc_srf_attr_generator import (
    GENERATOR_IMPORTS,
    _python_bin,
    generator_imports_available,
    tc_srf_configured,
)


def fake_env(root: pathlib.Path, name: str, modules=("torch", "ml_collections")):
    """A venv-shaped directory whose site-packages holds the named modules."""
    binary = root / name / "bin" / "python"
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_text("#!/bin/sh\n")
    packages = root / name / "lib" / "python3.10" / "site-packages"
    packages.mkdir(parents=True, exist_ok=True)
    for module in modules:
        (packages / module).mkdir(exist_ok=True)
    return binary


def test_the_repo_root_generator_venv_is_on_the_search_path(tmp_path, monkeypatch):
    """The one line whose absence killed generation for eight days."""
    expected = fake_env(tmp_path, ".venv-generator")
    monkeypatch.setattr(generator, "repo_root", lambda: tmp_path)
    monkeypatch.delenv("AEGIS_TC_SRF_PYTHON", raising=False)
    assert _python_bin() == str(expected)


def test_the_environment_variable_still_wins(tmp_path, monkeypatch):
    fake_env(tmp_path, ".venv-generator")
    monkeypatch.setattr(generator, "repo_root", lambda: tmp_path)
    monkeypatch.setenv("AEGIS_TC_SRF_PYTHON", "/explicit/python")
    assert _python_bin() == "/explicit/python"


def test_sys_executable_is_the_last_resort_not_the_second(tmp_path, monkeypatch):
    """Right for a deployment that installed everything into one environment, wrong as the
    thing that happens whenever the search misses."""
    monkeypatch.setattr(generator, "repo_root", lambda: tmp_path)
    monkeypatch.delenv("AEGIS_TC_SRF_PYTHON", raising=False)
    assert _python_bin() == sys.executable, "nothing on disk, so the fallback applies"

    expected = fake_env(tmp_path, ".venv-generator")
    generator._python_bin.cache_clear() if hasattr(generator._python_bin, "cache_clear") else None
    assert _python_bin() == str(expected), "once it exists it must be preferred"


def test_an_interpreter_without_the_generator_imports_is_reported_as_lacking_them(tmp_path):
    bare = fake_env(tmp_path, ".venv-bare", modules=())
    assert generator_imports_available(str(bare)) == {name: False for name in GENERATOR_IMPORTS}

    full = fake_env(tmp_path, ".venv-full")
    assert generator_imports_available(str(full)) == {name: True for name in GENERATOR_IMPORTS}


def test_an_interpreter_that_is_not_a_venv_reports_unknown_rather_than_guessing(tmp_path):
    """None, not False: a system python may well have torch and this check cannot see it."""
    assert generator_imports_available(str(tmp_path / "nothing-here")) == {
        name: None for name in GENERATOR_IMPORTS}


def test_availability_includes_whether_the_interpreter_can_import_torch(tmp_path, monkeypatch):
    """The defect that made the first one invisible. Files on disk were enough to claim
    available, so the readiness surface said yes for eight days of failures."""
    bare = fake_env(tmp_path, ".venv-generator", modules=())
    monkeypatch.setattr(generator, "repo_root", lambda: tmp_path)
    monkeypatch.delenv("AEGIS_TC_SRF_PYTHON", raising=False)
    monkeypatch.delenv("AEGIS_TC_SRF_ENABLED", raising=False)
    generator_imports_available.cache_clear()

    # Make the on-disk half of the check pass, so only the imports can fail it.
    monkeypatch.setattr(generator, "_default_workdir", lambda: tmp_path)
    monkeypatch.setattr(generator, "_default_checkpoint", lambda workdir: bare)
    (tmp_path / "scripts").mkdir(exist_ok=True)
    (tmp_path / "scripts" / "run_strict_nl_prompt_benchmark.py").write_text("")

    config = tc_srf_configured()
    assert config["auto_local_available"] is False
    assert config["enabled"] is False
    assert config["enabled_source"] == "auto_detected_unavailable"
    assert set(config["missing_generator_imports"]) == set(GENERATOR_IMPORTS)
    generator_imports_available.cache_clear()


def test_the_configuration_reports_what_is_missing_not_just_that_it_is_unavailable():
    """`external_generator_failed` several frames later is not a diagnosis."""
    config = tc_srf_configured()
    assert "generator_imports" in config
    assert "missing_generator_imports" in config
