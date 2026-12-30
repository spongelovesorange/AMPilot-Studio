"""Keep deployment configuration out of the test session.

Importing backend.server loads the project's .env into os.environ, so whatever a
machine happens to be deployed with leaks into every test that runs afterwards in
the same process. This deployment sets AMPILOT_OUTPUT_LIMIT_PARAMETER=max_tokens
for its provider, which made three output-ceiling tests pass alone and fail in the
full suite, purely on import order -- a failure that says nothing about the code.

Explicitly set values still win at runtime (server.py re-applies the real
environment over .env), so this only removes the file's influence on tests. A test
that wants a specific parameter name sets it itself.
"""
import os

import pytest

import pathlib
import sys

# The repository root, found by what is in it rather than by counting directories up
# from this file. Fifteen tests used to each carry their own
# `parents[1] / "backend"`, and every one of them broke when the test moved a level
# down. pyproject's `pythonpath` covers the normal pytest run; this keeps a test file
# runnable on its own, and gives tests a stable handle on the repository.
ROOT = next(parent for parent in pathlib.Path(__file__).resolve().parents
            if (parent / "pyproject.toml").exists())
FIXTURES = ROOT / "tests" / "fixtures"
for path in (ROOT, ROOT / "backend", ROOT / "packages" / "amp-select"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))


DEPLOYMENT_ONLY = ("AMPILOT_OUTPUT_LIMIT_PARAMETER",)


@pytest.fixture(autouse=True)
def _deployment_env_does_not_decide_test_outcomes(monkeypatch):
    for name in DEPLOYMENT_ONLY:
        if name in os.environ:
            monkeypatch.delenv(name, raising=False)


TRAINED_MODELS = ROOT / "backend" / "amp" / "data" / "trained_models"


@pytest.fixture(scope="session")
def trained_models():
    """The eight regressors, which are hosted outside the repository.

    iGEM's GitLab caps a push at 11 MiB, so 40 MB of model binaries cannot live here.
    A clone that has not fetched them should say so once, per test, instead of failing
    eleven assertions about organism coverage that are really one missing download.
    """
    if not TRAINED_MODELS.is_dir() or not any(TRAINED_MODELS.glob("*.joblib")):
        pytest.skip("trained models not fetched -- run: python ops/fetch_assets.py models")
    return TRAINED_MODELS


AMP_CATALOG = ROOT / "data" / "amp_database" / "explorer" / "catalog.sqlite"
STUDIO_DIST = ROOT / "frontend" / "studio-dist"


@pytest.fixture(scope="session")
def amp_catalog():
    """The imported AMP catalogue, which is built locally and published nowhere.

    Unlike the regressors there is no fetch for it: it is not in ops/assets.json, it is
    a *.sqlite and so gitignored, and the checkout carries only its manifests. A clone
    that has not built it -- every CI runner, and anyone who has just cloned -- should
    be told that once per test instead of failing eighteen assertions about references,
    organisms and known peptides that are really one absent file.

    get_amp_database_service raises rather than falling back when the explorer directory
    is present without its catalogue, which is right: legacy ingestion is different
    science, not a degraded copy. That raise is what these tests hit.
    """
    if not AMP_CATALOG.exists():
        pytest.skip("the AMP catalogue is not built -- data/amp_database/explorer/catalog.sqlite "
                    "is local-only; import it before running the tests that read it")
    return AMP_CATALOG


@pytest.fixture(scope="session")
def built_interface():
    """The compiled frontend, which the bundle stage builds after this job has run.

    The backend job serves static files from frontend/studio-dist, and on a runner that
    directory does not exist yet -- the bundle stage is what creates it, and it runs
    afterwards on purpose, so a bundle that does not compile is a different failure from
    a test that does not pass.
    """
    if not STUDIO_DIST.is_dir():
        pytest.skip("the interface is not built -- run: npm run build")
    return STUDIO_DIST
