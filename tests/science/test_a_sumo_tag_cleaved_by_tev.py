"""A SUMO fusion cleaved by TEV is a tradeoff, and it was presented as none.

SUMO's reason for existing as a fusion partner is that its own protease recognises the folded
SUMO domain and cuts at its C-terminus, releasing the mature peptide with nothing left behind.
A handoff recorded a His6-SUMO construct cleaved by TEV, left an SN scar on the mature
peptide, described what the scar changes, and never said that the tag already on the construct
has a scarless option -- so the researcher accepted the scar without being told they were
giving up the thing SUMO was chosen for. The backbone is what it is; what was missing is the
sentence.

The same handoff said the SN scar changed "length and net charge". Serine and asparagine are
both neutral at pH 7.4 and the free N-terminal amine is still there, so the net charge does
not change. That is the kind of caveat that sounds right and is computed from nothing.
"""
from amp.constructs.expression_insert_design import _cleavage_note


def test_a_neutral_scar_does_not_change_the_net_charge():
    note = _cleavage_note(["SUMO"], "TEV protease (ENLYFQ↓)", "SN")
    assert note["scar_changes"] == "length and mass"


def test_a_charged_scar_does():
    assert _cleavage_note([], "TEV", "SK")["scar_changes"] == "length, mass and net charge"
    assert _cleavage_note([], "TEV", "SD")["scar_changes"] == "length, mass and net charge"


def test_sumo_with_tev_says_what_it_gives_up():
    note = _cleavage_note(["SUMO"], "TEV protease (ENLYFQ↓), confirmed", "SN")
    said = note["tag_and_protease"]
    assert "SUMO protease" in said or "Ulp1" in said
    assert "scarless" in said
    assert "deciding" in said or "decide" in said, "a tradeoff, not a correction"


def test_another_tag_with_tev_is_not_flagged():
    """MBP and the rest are cleaved by a separate protease by design; TEV is the normal
    partner there and there is nothing being given up."""
    assert "tag_and_protease" not in (_cleavage_note(["MBP"], "TEV", "SN") or {})


def test_sumo_without_a_tev_site_is_not_flagged():
    note = _cleavage_note(["SUMO"], "Not confirmed by re-translating this backbone", None)
    assert note is None or "tag_and_protease" not in note


def test_no_scar_and_no_tag_says_nothing():
    assert _cleavage_note([], "Not confirmed", None) is None
