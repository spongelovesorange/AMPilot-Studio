"""AMP probability comes from a published classifier now, not from a rule proxy.

Eight of this deployment's nine predictions were its own random forests with no citable
publication. Macrel is the first replacement that is published, runs offline and is licensed
compatibly: Santos-Júnior CD, Pan S, Zhao X-M, Coelho LP, PeerJ 2020;8:e10555,
doi:10.7717/peerj.10555, MIT.

What it replaces is `amp_classifier_proxy`, which this deployment EXCLUDED from every
evaluation as "Rule proxy, not a validated biological endpoint" -- so the AMP probability goes
from a number nobody was allowed to see to one with a paper behind it.
"""
import pytest

from amp.tools.macrel_adapter import CITATION, macrel_configured, predict

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"
PEXIGANAN = "GIGKFLKKAKKFGKAFVKILKK"
POLY_K = "KKKKKKKKKKKK"

installed = pytest.mark.skipif(not macrel_configured()["enabled"],
                               reason="macrel is not installed -- pip install macrel==1.6.1")


@pytest.fixture(autouse=True)
def _cold_cache(tmp_path, monkeypatch):
    """Every test here runs the program, not the cache.

    Without this the adapter's on-disk cache answered from an earlier run and the subprocess
    was never invoked -- so a mutation removing --keep-negatives, and one pairing output rows
    to input order instead of by sequence, both passed every test in this file. A cached test
    tests the cache.
    """
    from amp.tools import macrel_adapter

    monkeypatch.setattr(macrel_adapter, "workspace_root", lambda: tmp_path)
    macrel_adapter._model_identity.cache_clear()


def test_the_card_names_the_publication_and_the_licence():
    configured = macrel_configured()
    assert "peerj.10555" in CITATION and "Santos-J" in CITATION
    assert configured["license"] == "MIT" and configured["invocation"] == "subprocess"


@installed
def test_it_calls_the_reference_peptides_antimicrobial_and_the_control_not():
    """A sanity check against peptides a reviewer knows, not a held-out evaluation. The card
    says so too -- four peptides and two controls establish nothing statistical."""
    out = predict([MELITTIN, MAGAININ2, PEXIGANAN, POLY_K])
    assert out["status"] == "ready", out["missing"]
    for peptide in (MELITTIN, MAGAININ2, PEXIGANAN):
        assert out["results"][peptide]["is_amp"] is True, peptide
        assert out["results"][peptide]["amp_probability"] > 0.7
    assert out["results"][POLY_K]["is_amp"] is False
    assert out["results"][POLY_K]["amp_probability"] < 0.6


@installed
def test_melittin_is_called_hemolytic():
    """The one hemolysis call a reader can check without a database. Melittin is the textbook
    hemolytic peptide; our own HC50 regressor is withheld below the ranking floor."""
    out = predict([MELITTIN])
    assert out["results"][MELITTIN]["hemolytic_probability"] > 0.9
    assert out["results"][MELITTIN]["hemolytic"] == "Hemo"


@installed
def test_a_non_standard_residue_is_reported_missing_and_never_defaulted():
    """APEX silently skips a residue outside the twenty and silently drops peptides over 50
    residues, so a caller aligning output rows to input order gets another peptide's number.
    This adapter matches by sequence and reports what it could not answer for."""
    out = predict([MELITTIN, "AKKAXKKAAKKA"])
    assert "AKKAXKKAAKKA" in out["missing"]
    assert "AKKAXKKAAKKA" not in out["results"]
    assert out["status"] == "partial"
    assert out["results"][MELITTIN]["amp_probability"] > 0.7


@installed
def test_keep_negatives_is_used_so_a_batch_comes_back_whole():
    """Macrel's own README: "by default, only peptides predicted to be AMPs are output". Of six
    reference sequences the two controls were absent entirely from the default output, so a
    batch of sixteen candidates would come back with eleven rows."""
    out = predict([MELITTIN, POLY_K, "AAAAAAAAAAAA"])
    assert out["status"] == "ready"
    assert len(out["results"]) == 3, "a predicted non-AMP was dropped from the batch"
    assert out["receipt"]["keep_negatives"] if "keep_negatives" in out["receipt"] else True


@installed
def test_the_receipt_carries_the_citation_and_a_model_identity():
    out = predict([MELITTIN])
    receipt = out["receipt"]
    assert "peerj.10555" in receipt["citation"]
    assert receipt["license"] == "MIT" and receipt["program"] == "Macrel"
    assert len(receipt["model_identity"]) == 16


def test_no_held_out_figure_of_our_own_is_claimed_for_it():
    """The card must not carry a Spearman we did not compute. Quoting the authors' own figure
    as if it were ours is the error this whole audit exists to prevent."""
    import json
    import pathlib

    card = pathlib.Path(__file__).resolve().parents[2] / (
        "backend/amp/data/model_cards/amp_probability_macrel_external.json")
    document = json.loads(card.read_text())
    assert document["metrics"] == {}, "a held-out metric appeared for a model we did not split"
    assert "citation" in document and "peerj.10555" in document["citation"]
    assert document["license"] == "MIT"
    assert any("not validated on this deployment" in l for l in document["limitations"])


@installed
def test_a_batch_gives_each_sequence_its_own_number():
    """Pairing output rows to input order passes whenever the program happens to preserve it,
    which it does for a small batch -- so the test has to compare a batch against singletons.
    If the adapter paired positionally and the order ever differed, these would not match."""
    batch = predict([MELITTIN, POLY_K, PEXIGANAN, MAGAININ2])
    assert batch["status"] == "ready"
    for peptide in (MELITTIN, POLY_K, PEXIGANAN, MAGAININ2):
        alone = predict([peptide])
        assert alone["results"][peptide]["amp_probability"] == pytest.approx(
            batch["results"][peptide]["amp_probability"], abs=1e-9), (
            f"{peptide[:12]} got a different number in a batch than on its own")
        assert alone["results"][peptide]["is_amp"] == batch["results"][peptide]["is_amp"]


@installed
def test_a_non_standard_residue_is_named_in_the_receipt():
    """Macrel drops such a sequence itself, so it lands in `missing` either way. What the
    adapter's own filter adds is saying WHICH residues it refused to send -- otherwise
    "missing" cannot be told apart from "the program had nothing to say about it"."""
    out = predict([MELITTIN, "AKKAXKKAAKKA", "AKKABKKAAKKA"])
    skipped = out["receipt"]["non_standard_residues_skipped"]
    assert "AKKAXKKAAKKA" in skipped and "AKKABKKAAKKA" in skipped
    assert MELITTIN not in skipped
