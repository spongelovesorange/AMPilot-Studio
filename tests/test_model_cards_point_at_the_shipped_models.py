"""A model card has to say where the model it describes actually is.

The eight cards recorded a scratch path outside the tree, <tmp>/retrain_fixed/<name>.joblib, because the training
script wrote the absolute path whenever --out pointed outside the repository and that retrain
was run into a scratch directory. Both checkouts loaded their models from there. The eight
.joblib files committed under backend/amp/data/trained_models/ were never read, on the live
server either, and it worked only for as long as a directory under /tmp survived.

The eight .joblib files are hosted outside this repository -- iGEM's GitLab caps a push at
11 MiB and they are 40 MB -- so the two tests that open one take the `trained_models` fixture
and skip where the fetch has not happened. The card and the training script are in the
checkout, so the two tests that guard the actual defect run everywhere, CI included. Asserting
the binary was there instead failed sixteen times on a runner whose Zenodo fetch had not run.

A missing artifact degrades silently, which is what makes it worth a test rather than a fix:
_trained_prediction catches the load failure, returns value=None with a warning, the dossier
records "not_computed", and the researcher sees a candidate with no MIC and no reason given.
Nothing fails, nothing is logged where anyone looks, and the screening quietly stops being
able to order anything.
"""
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
CARDS = sorted((ROOT / "backend" / "amp" / "data" / "model_cards").glob("*.json"))
LOCAL = [p for p in CARDS if p.name.endswith("_baseline.json")]


def card(path):
    return json.loads(path.read_text())


def test_there_are_cards_to_check():
    assert LOCAL, "no local model cards found"


@pytest.mark.parametrize("path", LOCAL, ids=lambda p: p.stem)
def test_the_artifact_is_inside_the_repository(path):
    artifact = str(card(path).get("model_artifact") or "")
    assert artifact, "the card names no artifact"
    assert not Path(artifact).is_absolute(), (
        f"{artifact} is an absolute path, so it describes the machine it was trained on")
    resolved = (ROOT / artifact).resolve()
    assert ROOT in resolved.parents, f"{artifact} resolves outside the repository"


@pytest.mark.parametrize("path", LOCAL, ids=lambda p: p.stem)
def test_the_artifact_is_there(path, trained_models):
    artifact = (ROOT / str(card(path)["model_artifact"])).resolve()
    assert artifact.exists(), (
        f"{artifact} is missing; predictions from this model degrade to not_computed")


@pytest.mark.parametrize("path", LOCAL, ids=lambda p: p.stem)
def test_the_artifact_loads_and_predicts(path, trained_models):
    """Present is not the same as usable, and the failure mode is silence."""
    import sys
    sys.path.insert(0, str(ROOT / "backend"))
    from amp.tools.predictors import _load_model_artifact
    bundle = _load_model_artifact(str(card(path)["model_artifact"]))
    model = bundle.get("model") if isinstance(bundle, dict) else bundle
    assert hasattr(model, "predict"), "the loaded artifact is not a fitted estimator"


def test_the_training_script_cannot_write_a_path_outside_the_repository():
    """The card is generated, so fixing the eight files fixes nothing by itself: the next
    retrain into a scratch directory would write them back."""
    source = (ROOT / "backend" / "amp" / "tools" / "predictor_training.py").read_text()
    assert "SHIPPED_MODELS" in source
    assert "model_artifact = str(SHIPPED_MODELS.relative_to(REPO_ROOT) / model_path.name)" in source
    assert "model_artifact = str(model_path)" not in source, (
        "the fallback that recorded the absolute training path is back")


# Every card, not only the ones named *_baseline.json. `measure_study_model.json` is the
# first card in this repository that is not a per-endpoint regressor, and the guards above
# were keyed on that suffix, so the artifact it names was outside every check: it was
# gitignored, absent from ops/assets.json, and therefore unreachable in a fresh clone or on
# the CI runner while the card sat in the tree describing it. The endpoint that serves it
# returns 503 in that state, which is the right behaviour and not a reason to leave the gap.
ALL_CARDS = [p for p in CARDS if "model_artifact" in card(p)]


@pytest.mark.parametrize("path", ALL_CARDS, ids=lambda p: p.stem)
def test_every_cards_artifact_is_committed_or_fetchable(path):
    """A card describing a file nothing can obtain is a card describing nothing."""
    data = card(path)
    artifact = str(data["model_artifact"])
    # A third-party program is obtained separately and is not ours to republish -- Macrel is
    # a pip package, HemoPI2 is GPL-3.0 and run as a subprocess. The exemption is earned by
    # the card naming the program, not by the file being absent.
    if data.get("external_program"):
        assert str(data["external_program"]).strip(), path.name
        return
    # Or a card that says which script rebuilds it. The measurement bundle is 18 MB and is
    # not in the published archive -- listing it in ops/assets.json before the upload broke
    # the fetch for every OTHER model, because fetch() copies the listed files in order and
    # died on the one the archive did not have.
    #
    # This comment used to say the rebuild "takes a minute", which was the stated reason for
    # not doing it in CI and was wrong by about seven times: it takes 8.1s from a catalogue
    # the job has already rebuilt. backend-rest now builds it with --bundle-only, so the
    # measurement endpoint's 11 tests run instead of skipping, and naming the script here is
    # a statement about a rebuild that actually happens rather than one nobody tried.
    builder = str(data.get("built_by") or "")
    if builder:
        assert (ROOT / builder).exists(), f"{path.name} names {builder}, which is not here"
        return
    target = (ROOT / artifact)
    if target.exists() and _is_tracked(artifact):
        return
    assets = json.loads((ROOT / "ops" / "assets.json").read_text())
    listed = {entry["path"] for group in assets["groups"].values()
              for entry in group.get("files", [])}
    assert artifact in listed, (
        f"{path.name} names {artifact}, which is neither committed nor listed in "
        "ops/assets.json, so a fresh clone cannot obtain it and nothing says so")


def _is_tracked(relative: str) -> bool:
    import subprocess

    result = subprocess.run(["git", "ls-files", "--error-unmatch", relative],
                            cwd=str(ROOT), capture_output=True)
    return result.returncode == 0
