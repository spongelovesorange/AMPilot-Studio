"""A candidate's positional charges and its net charge come from one pKa table.

Biopython returns only a total, so the positional descriptors -- charge centroid, dispersion,
asymmetry, linear moment, the sliding profile, the two terminal windows -- need their own
per-residue computation. That justified a second implementation. It did not justify a second
pKa set, and _charge_values carried one: K 10.5, R 12.5, H 6.0, D 3.9, E 4.1, C 8.3, Y 10.1,
matching none of Bjellqvist, EMBOSS, CRC 96th or Thurlkill, and citing nothing. So a
candidate's charge centroid and its net charge were titrated from different tables, and the
record gave a reader no way to tell.

The test is arithmetic rather than a string comparison of two tables: the per-residue values
plus the terminal contributions must equal what ProteinAnalysis.charge_at_pH returns, to
floating-point tolerance. Two implementations that agree to 1e-9 on real peptides are using
one table; nothing else makes that true.
"""
import pytest
from Bio.SeqUtils.IsoelectricPoint import negative_pKs, pKcterminal, pKnterminal, positive_pKs
from Bio.SeqUtils.ProtParam import ProteinAnalysis

from amp.analysis.candidate_evidence_dossier import _charge_values

PEPTIDES = [
    "GIGAVLKVLTTGLPALISWIKRKRQQ",      # melittin
    "GIGKFLHSAKKFGKAFVGEIMNS",          # magainin-2
    "ACDEFGHIKLMNPQRSTVWY",             # every residue once
    "AKKAAKKAAKKA",                     # a designed cationic 12-mer
    "DDDEEKKHHCCYY",                    # every titratable group, net negative
    "EAAAAAAAAAD",                      # E at the N terminus and D at the C terminus:
    "MAAAAAAAAAE",                      # the residue-specific terminal pKa overrides
    "PAAAAAAAAAA",
]


def terminal_contribution(sequence: str, ph: float = 7.4) -> float:
    """What Biopython adds for the two free termini, by its own residue-specific rules."""
    nterm = pKnterminal.get(sequence[0], positive_pKs["Nterm"])
    cterm = pKcterminal.get(sequence[-1], negative_pKs["Cterm"])
    return 1.0 / (1.0 + 10 ** (ph - nterm)) - 1.0 / (1.0 + 10 ** (cterm - ph))


@pytest.mark.parametrize("sequence", PEPTIDES)
def test_the_positional_charges_and_the_total_use_one_table(sequence):
    expected = ProteinAnalysis(sequence).charge_at_pH(7.4)
    rebuilt = sum(_charge_values(sequence)) + terminal_contribution(sequence)
    assert rebuilt == pytest.approx(expected, abs=1e-9), (
        f"{sequence}: positional sum {rebuilt} does not rebuild the whole-peptide "
        f"{expected}, so the two are on different pKa tables")


@pytest.mark.parametrize("sequence", PEPTIDES)
def test_it_holds_away_from_physiological_ph_too(sequence):
    """One table across the range, not a coincidence at 7.4. The charge curve is plotted from
    pH 2 to 12 and every point of it is this function."""
    for ph in (2.0, 4.0, 6.0, 7.0, 7.4, 9.0, 11.0, 12.0):
        expected = ProteinAnalysis(sequence).charge_at_pH(ph)
        rebuilt = sum(_charge_values(sequence, ph=ph)) + terminal_contribution(sequence, ph=ph)
        assert rebuilt == pytest.approx(expected, abs=1e-9), f"{sequence} at pH {ph}"


def test_the_old_table_is_gone():
    """The retyped values, named so a reintroduction is recognisable. 10.5 and 12.5 were the
    give-away: Bjellqvist has K at 10.0 and R at 12.0."""
    import inspect

    from amp.analysis import candidate_evidence_dossier as module

    source = inspect.getsource(module)
    for retyped in ('"K": 10.5', '"R": 12.5', '"H": 6.0,', '"D": 3.9', '"E": 4.1'):
        assert retyped not in source, f"the uncited pKa table is back: {retyped}"


def test_histidine_is_titrated_not_ignored():
    """His sits near its pKa in this range, so a positional profile that drops it loses the one
    residue whose charge actually moves between pH 6 and 8."""
    at_six = _charge_values("H", ph=6.0)[0]
    at_eight = _charge_values("H", ph=8.0)[0]
    assert at_six > at_eight > 0
    assert at_six == pytest.approx(1.0 / (1.0 + 10 ** (6.0 - positive_pKs["H"])), abs=1e-12)


def test_a_pi_at_the_search_bound_is_not_reported_as_a_number():
    """Biopython finds the pI by bisection over a fixed interval -- `def pi(self, pH=7.775,
    min_=4.05, max_=12)`. A peptide still net positive at pH 12 converges on the ceiling and
    12.00 comes back looking like a measurement.

    It is the same artefact as pepcalc's 14.00, which sits in DBAASP's Melittin-AMD record and
    in a published AAC table, and it is not an edge case here: 4,706 of the 24,843 computable
    sequences in the shipped catalogue -- 18.9% -- report exactly 12.00. Melittin and buforin
    II both do, each carrying arginine (pKa 12.0) and no acidic residue at all.
    """
    from amp.tools.sequence_utils import (PI_SEARCH_CEILING, PI_SEARCH_FLOOR,
                                          isoelectric_point_reading)

    for arg_rich in ("GIGAVLKVLTTGLPALISWIKRKRQQ",      # melittin
                     "TRSSRAGLQFPVGRVHRLLRK",            # buforin II
                     "RRRRRRRRRR"):
        reading = isoelectric_point_reading(arg_rich)
        assert reading["value"] is None, f"{arg_rich} reported a pI at the search ceiling"
        assert reading["above"] == PI_SEARCH_CEILING
        assert "not computed here" in reading["note"]

    # The floor is the same mistake upside down.
    low = isoelectric_point_reading("DDDDDDDDDDDD")
    assert low["value"] is None and low["below"] == PI_SEARCH_FLOOR

    # A peptide whose pI the search actually brackets still gets its number.
    for ordinary in ("GIGKFLHSAKKFGKAFVGEIMNS", "KKKKKKKKKKKK", "ACDEFGHIKLMNPQRSTVWY"):
        reading = isoelectric_point_reading(ordinary)
        assert reading["value"] is not None, ordinary
        assert PI_SEARCH_FLOOR < reading["value"] < PI_SEARCH_CEILING
        assert reading["note"] == ""


def test_the_summary_carries_the_reason_instead_of_the_bound():
    """What a researcher and the claim reviewer read is `pi`, so the substitution has to happen
    there and not only in the helper. claim_review.py lists "pi" among the fields it checks."""
    from amp.tools.sequence_utils import isoelectric_point_reading

    reading = isoelectric_point_reading("GIGAVLKVLTTGLPALISWIKRKRQQ")
    assert reading["value"] is None and reading["note"]


def test_the_profile_and_the_summary_report_the_same_pi():
    """One quantity, two numbers.

    The summary guarded the bisection ceiling and published None with a note; the
    descriptor profile read the dossier's raw estimated_pI and published 12.0. The same
    candidate therefore read "pI --" in one place and "isoelectric_point 12.0" in the
    comparison table the report is written from -- and 18.9% of the shipped catalogue is
    still positive at pH 12, which is where that number comes from.
    """
    from studio.descriptors import charge_axis

    def pi_row(summary, sections=None):
        rows = charge_axis({}, summary, sections or {})
        return next((r for r in rows if r["name"] == "isoelectric_point"), None)

    above = {"charge": 4.55, "pi": None, "pi_note": "still net positive at pH 12"}
    assert pi_row(above) is None, "no number where the summary has none"

    # The shape the saved data actually holds, and the one the first version of this test
    # never fed: research.py guards what it writes today, but 142 of the 2142 candidate
    # summaries saved on this deployment carry pi == 12.0 with no note beside it. Filtering
    # only the fallback -- which no saved evaluation reaches, since all 2142 carry the key --
    # left every stored candidate publishing the ceiling as a calculated pI.
    stored_ceiling = {"charge": 4.55, "pi": 12.0}
    assert pi_row(stored_ceiling) is None, "the ceiling is not a pI, wherever it is read from"
    assert pi_row({"charge": 4.55, "pi": 11.9})["value"] == 11.9, "and a real high pI survives"

    ordinary = {"charge": 4.0, "pi": 10.6}
    assert pi_row(ordinary)["value"] == 10.6

    # An evaluation saved without the key falls back to the dossier -- and the ceiling is
    # filtered there too, so the artefact cannot return through an unexpected shape.
    ceiling = {"calculated_method_dependent": {"estimated_pI": {"value": 12.0}}}
    assert pi_row({"charge": 4.55}, ceiling) is None
    real = {"calculated_method_dependent": {"estimated_pI": {"value": 10.6}}}
    assert pi_row({"charge": 4.0}, real)["value"] == 10.6


def test_the_public_endpoint_does_not_publish_the_ceiling_either():
    from amp.analysis.deterministic_profile import build_rule_computed_sequence_profile

    melittin = build_rule_computed_sequence_profile("GIGAVLKVLTTGLPALISWIKRKRQQ").model_dump()
    assert melittin["estimated_pI"]["value"] is None
    assert "12" in melittin["estimated_pI"]["assumption"], "and it says why"

    # The charge label named the other convention: "from basic/acidic residue counts",
    # which is the integer rule giving 5 for this peptide, not the 4.55 actually returned.
    charge = melittin["estimated_net_charge_at_ph"]
    assert charge["value"] == 4.55
    assert "Bjellqvist" in charge["method"]
    assert "residue counts" not in charge["method"]


def test_the_proline_convention_caveat_can_actually_fire():
    """A liability branch that no input could ever satisfy.

    in_vivo_liabilities raises protein_binding_undecided off
    boman_proline_convention_decides -- the case where the Boman index sits below the 2.48
    line only because the published scale scores proline as zero while still counting it in
    the length. The dose section built its input from the comparison table's `values`, which
    holds metric columns and not flags, so the key was never present and the branch was
    unreachable from the only place that calls it. The dossier has saved the flag beside
    boman_index the whole time; 2 of the 2142 candidates saved on this deployment carry it.
    """
    from amp.bench.translation_risk import in_vivo_liabilities
    from studio.reports import _proline_convention_flags

    def liabilities(values):
        return [entry["liability"] for entry in in_vivo_liabilities(values)["liabilities"]]

    assert "protein_binding_undecided" in liabilities(
        {"boman_index": 2.1, "boman_proline_convention_decides": True})
    assert "protein_binding_undecided" not in liabilities({"boman_index": 2.1})

    # And the reader can reach it in the shape the evaluation is actually saved in.
    saved = {"candidates": [{"candidate_id": "AMP-1", "dossier": {"candidate_dossier": {
        "metric_sections": {"calculated_method_dependent": {
            "sequence_physicochemical_indices": {"value": {
                "boman_index": 2.1, "boman_proline_convention_decides": True}}}}}}}]}
    assert _proline_convention_flags(saved) == {"AMP-1": True}
    assert _proline_convention_flags({"candidates": [{"candidate_id": "AMP-2"}]}) == {"AMP-2": False}


def test_the_panel_reads_no_ceiling_either_from_the_summary_or_the_dossier():
    """The two routes the researcher actually looks at.

    descriptors.py filters the profile and deterministic_profile.py filters the public endpoint,
    but ResearchPanel reads the evaluation payload straight: the candidate header prints
    summary.pi and the properties tab renders every key of calculated_method_dependent verbatim.
    Nulling one without the other would have put "pI --" in the header and "estimated_pI 12.0"
    two clicks away, in the same candidate.
    """
    from studio.research import normalize_evaluation_display

    payload = {
        "summary": [{"candidate_id": "AMP-1", "pi": 12.0, "charge_method": "Bjellqvist"},
                    {"candidate_id": "AMP-2", "pi": 10.6, "charge_method": "Bjellqvist"}],
        "candidates": [{"candidate_id": "AMP-1", "predictions": [], "dossier": {"candidate_dossier": {
            "metric_sections": {"calculated_method_dependent": {
                "estimated_pI": {"value": 12.0, "assumption": "Bjellqvist pKa model."},
                "estimated_pI_charge_scan": {"value": 12.0}}}}}}],
    }
    shown = normalize_evaluation_display(payload)

    rows = {row["candidate_id"]: row for row in shown["summary"]}
    assert rows["AMP-1"]["pi"] is None, "the header shows no ceiling"
    assert "search range" in (rows["AMP-1"]["pi_note"] or ""), "and says why it is blank"
    assert rows["AMP-2"]["pi"] == 10.6, "a resolved pI is untouched"

    section = shown["candidates"][0]["dossier"]["candidate_dossier"]["metric_sections"][
        "calculated_method_dependent"]
    for key in ("estimated_pI", "estimated_pI_charge_scan"):
        assert section[key]["value"] is None, f"{key} published the ceiling to the properties tab"
    assert "bound" in section["estimated_pI"]["assumption"], "the reason travels with it"
