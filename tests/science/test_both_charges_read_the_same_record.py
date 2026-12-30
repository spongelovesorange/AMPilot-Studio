"""The integer charge and the fractional charge read the same chemistry record.

`build_method_dependent_metrics` has computed the charge curve from the candidate's recorded
termini since the curve was written: an amidated C terminus removes the carboxylate and is
worth about +1, which is a design decision most natural AMPs make. Then
`normalize_evaluation_display` overwrote the saved `whole_peptide_charge_at_selected_ph` with
`ProteinAnalysis(seq).charge_at_pH(ph)`, which cannot express a terminus at all -- so the
record-blind number was the one that reached the payload.

Beside it, `formal_charge(seq)` was called with no `c_terminal_amide` argument, while
`FORMAL_CHARGE_RULE` has advertised "+1 for a C-terminal amide" the whole time. The keyword
existed, was tested, and was never passed anything but its default outside the tests.

Uploaded CSV rows now preserve terminal chemistry. The end-to-end test below checks
that both saved charge fields follow the real upload path, without monkeypatching
chemistry into a candidate. Reverting the summary to the record-blind charge calculation
must fail this test.
"""
import pytest
from Bio.SeqUtils.ProtParam import ProteinAnalysis

from amp.analysis.candidate_evidence_dossier import (
    build_candidate_chemistry,
    build_method_dependent_metrics,
    whole_peptide_charge_at_ph,
)
from amp.tools.sequence_utils import (
    c_terminus_is_an_amide,
    formal_charge,
    normalize_sequence,
)

MELITTIN = "GIGAVLKVLTTGLPALISWIKRKRQQ"
MAGAININ2 = "GIGKFLHSAKKFGKAFVGEIMNS"
REFERENCES = [MELITTIN, MAGAININ2, "LLGDFFRKSKEKIGKEFKRIVQRIKDFLRNLVPRTES", "KKKKKKKKKK", "DDDEEKK"]


def chemistry(sequence, **record):
    return build_candidate_chemistry({"sequence": sequence, **record}, normalize_sequence(sequence))


@pytest.mark.parametrize("sequence", REFERENCES)
def test_the_replacement_preserves_every_current_number(sequence):
    """Free-acid candidates retain their previously computed charge."""
    assert whole_peptide_charge_at_ph(sequence, 7.4, True, True) == pytest.approx(
        round(ProteinAnalysis(sequence).charge_at_pH(7.4), 4), abs=1e-4)


def test_an_amidated_c_terminus_moves_both_charges_by_about_one():
    free_frac = whole_peptide_charge_at_ph(MELITTIN, 7.4, True, True)
    amide_frac = whole_peptide_charge_at_ph(MELITTIN, 7.4, True, False)
    assert amide_frac - free_frac == pytest.approx(1.0, abs=0.01)
    assert formal_charge(MELITTIN, c_terminal_amide=True) - formal_charge(MELITTIN) == 1


def test_melittin_amidated_is_the_six_the_published_record_prints():
    """The reason the formal charge exists: to be comparable with a published number. APD
    gives melittin 6, and it gives 6 because melittin is amidated -- the free-acid count is 5.
    """
    assert formal_charge(MELITTIN) == 5
    assert formal_charge(MELITTIN, c_terminal_amide=True) == 6
    assert formal_charge(MAGAININ2) == 3, "magainin-2 is a free acid and APD prints 3"


@pytest.mark.parametrize("recorded,expected", [
    ("amidated", True), ("amide", True), ("NH2", True), ("-nh2", True),
    ("amidated_c_terminus", True), ("c_terminal_amide", True),
    ("free_c_terminus", False), ("methyl_ester", False), ("unspecified", False),
    ("", False), (None, False),
])
def test_only_an_amide_collects_the_extra_charge(recorded, expected):
    """Not `!= "free_c_terminus"`. An ester is not an amide, and "unspecified" -- the default
    for a candidate whose chemistry was never stated -- is not a licence to add a charge."""
    assert c_terminus_is_an_amide(recorded) is expected


def test_deamidation_is_not_a_terminal_amide():
    """The one word that would break a careless substring match. It is a liability flag over
    Asn and Gln side chains, not a terminus."""
    assert c_terminus_is_an_amide("deamidation") is False
    assert c_terminus_is_an_amide("deamidation_watch") is False


def test_the_curve_in_the_dossier_follows_the_record():
    """The path that was already right, locked so the repair cannot regress it."""
    free = build_method_dependent_metrics(MELITTIN, chemistry(MELITTIN))
    amidated = build_method_dependent_metrics(
        MELITTIN, chemistry(MELITTIN, c_terminus="amidated"))
    gap = (amidated["net_charge_at_ph_7_4"]["value"] - free["net_charge_at_ph_7_4"]["value"])
    assert gap == pytest.approx(1.0, abs=0.01)


def test_uploaded_terminal_chemistry_reaches_both_saved_charges(tmp_path, monkeypatch):
    """A real uploaded record controls both integer and fractional summary charges."""
    from unittest.mock import Mock

    from amp.analysis import ampselect_pipeline as ampselect_evaluator
    from amp.datahub import search_service
    from amp.tools import predictors
    from runtime.studio_store import StudioStore
    from studio.research import evaluate_candidates

    monkeypatch.setattr(predictors, "predict_candidate", lambda candidate, context: [])
    monkeypatch.setattr(ampselect_evaluator, "_run_ampselect_pipeline",
                        lambda *args: {"status": "ok", "rows": []})
    monkeypatch.setattr(search_service, "get_amp_database_service",
                        lambda: Mock(sequence_search=Mock(return_value={"matches": []})))

    rows = []
    for name, extra in (("FREE", {}), ("AMIDE", {"c_terminus": "amidated"})):
        store = StudioStore(tmp_path / f"{name}.sqlite")
        thread = store.create_thread()["id"]
        task, _ = store.submit(thread, "probe", "fixture", [])
        store.start(task["id"])
        store.add_attachment(thread, "f.csv", "unused",
                             {"rows": [{"candidate_id": name, "sequence": MELITTIN, **extra}],
                              "format": "csv"}, "file")
        rows.append(evaluate_candidates(store, thread, task["id"], "file",
                                        environment_ph=7.4)["summary"][0])

    free, amide = rows
    assert free["formal_charge"] == 5
    assert amide["formal_charge"] == 6
    assert amide["charge"] - free["charge"] == pytest.approx(1.0, abs=0.01)
