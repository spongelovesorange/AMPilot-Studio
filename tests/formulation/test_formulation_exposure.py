"""A formulation card has to say something different about different candidates.

The review this replaces set three of its six axes from the application context
alone, so a batch of three candidates produced three byte-identical cards, and
every axis value was a review category restating the question. The live card a
researcher rejected read, for all three candidates: solubility "初步合理",
everything else "未评定", release fit "surface retention or release must be
defined".

The properties tested here are the ones that make this a formulation step rather
than a label: the candidate's own numbers decide the verdict, the matrix decides
which axes exist and in what order, and neither a magnitude nor an absolute
threshold is invented from a direction.
"""
import pytest

from amp.formulation.exposure import assess_exposure, batch_recommendation
from amp.formulation.matrices import PROFILES

# The three candidates from a live contact-lens run, with their saved descriptors.
CANDIDATES = {
    "AMP-001": {"net_charge": 4.55, "charge_density": 0.416, "gravy_kyte_doolittle": -0.93,
                "aggregation_descriptor": 0.14, "boman_binding_proxy": 2.9,
                "trypsin_like_sites": 5, "elastase_like_sites": 3, "chymotrypsin_like_sites": 2, "length": 12},
    "AMP-003": {"net_charge": 3.5, "charge_density": 0.233, "gravy_kyte_doolittle": -0.53,
                "aggregation_descriptor": 0.27, "boman_binding_proxy": 2.1,
                "trypsin_like_sites": 4, "elastase_like_sites": 5, "chymotrypsin_like_sites": 1, "length": 15},
    "AMP-016": {"net_charge": 2.5, "charge_density": 0.167, "gravy_kyte_doolittle": -0.65,
                "aggregation_descriptor": 0.21, "boman_binding_proxy": 1.6,
                "trypsin_like_sites": 3, "elastase_like_sites": 4, "chymotrypsin_like_sites": 0, "length": 15},
}


def cards(matrix_key, candidates=None):
    return assess_exposure(candidates or CANDIDATES, PROFILES[matrix_key])


def test_three_candidates_do_not_get_the_same_card():
    """The defect this replaces, stated as a test."""
    rendered = [tuple((f.axis, f.verdict, f.driver_zh) for f in card.findings) for card in cards("tear_film")]
    assert len(set(rendered)) == len(rendered) == 3


def test_the_matrix_decides_which_axes_exist_and_in_what_order():
    tears = [f.axis for f in cards("tear_film")[0].findings]
    serum = [f.axis for f in cards("serum")[0].findings]
    gel = [f.axis for f in cards("hydrogel_dressing")[0].findings]

    assert tears[0] == "anionic_protein_masking"
    assert serum[0] == "protein_binding"
    assert tears != serum
    # Complexation with an anionic matrix polymer is a dressing problem and
    # nothing to do with an eye.
    assert "matrix_charge_complexation" in gel and "matrix_charge_complexation" not in tears


def test_the_same_candidate_reads_differently_in_two_matrices():
    """If the environment can be swapped without changing the answer, it is decoration."""
    tears = {f.axis: f for f in cards("tear_film")[0].findings}
    serum = {f.axis: f for f in cards("serum")[0].findings}
    # Divalent cations exist in both, and the matrix numbers make one minor and
    # the other worth designing around: ~0.67 mM against ~2 mM.
    assert tears["divalent_cations"].why_here_zh != serum["divalent_cations"].why_here_zh
    assert "次要" in tears["divalent_cations"].why_here_zh
    assert "次要" not in serum["divalent_cations"].why_here_zh


def test_the_protease_axis_counts_the_families_the_matrix_actually_has():
    """A single "protease sites" number silently means trypsin.

    Tear fluid and wound exudate are elastase environments; serum is a trypsin-like
    one. Counting the wrong family is worse than not counting.
    """
    tears = next(f for f in cards("tear_film")[0].findings if f.axis == "proteolysis")
    serum = next(f for f in cards("serum")[0].findings if f.axis == "proteolysis")
    assert "elastase_like_sites" in tears.basis and "trypsin_like_sites" not in tears.basis
    assert "trypsin_like_sites" in serum.basis


def test_a_verdict_is_comparative_and_says_which_batch_it_is_comparing_within():
    for card in cards("tear_film"):
        for finding in card.findings:
            if finding.applies_to_all:
                continue
            assert finding.verdict in {"lower", "moderate", "elevated", "not_enough_data"}
            assert finding.batch_size == 3
            assert finding.rank_in_batch in {1, 2, 3}
    # The most cationic candidate is the most exposed on a charge-driven axis.
    masking = {c.candidate_id: next(f for f in c.findings if f.axis == "anionic_protein_masking")
               for c in cards("tear_film")}
    assert masking["AMP-001"].verdict == "elevated"
    assert masking["AMP-016"].verdict == "lower"


def test_one_candidate_alone_is_ranked_against_nothing():
    """A single candidate has no batch, and "lowest of one" is not a finding."""
    single = cards("tear_film", {"AMP-001": CANDIDATES["AMP-001"]})
    for finding in single[0].findings:
        if not finding.applies_to_all:
            assert finding.rank_in_batch is None
            assert finding.verdict == "not_enough_data"
    recommendation = batch_recommendation(single, PROFILES["tear_film"])
    assert recommendation["leading_candidate"] is None
    assert "no order" in recommendation["reason_en"]


def test_every_finding_carries_the_descriptors_and_the_paper_behind_it():
    for card in cards("tear_film") + cards("serum") + cards("hydrogel_dressing"):
        for finding in card.findings:
            assert finding.reference, finding.axis
            assert finding.how_to_test_zh and finding.how_to_test_en, finding.axis
            assert finding.what_to_do_zh and finding.what_to_do_en, finding.axis
            if not finding.applies_to_all:
                assert finding.basis, finding.axis
                assert finding.driver_zh, finding.axis


def test_the_matrix_level_cost_is_marked_as_applying_to_everyone():
    """~100-fold on immobilization is the most reliable line on the card, and it
    is not about any candidate. Dressing it as a per-candidate finding would make
    the weakest kind of statement look like the strongest."""
    surface = cards("material_surface")
    costs = [next(f for f in c.findings if f.axis == "immobilization_activity_cost") for c in surface]
    assert all(cost.applies_to_all and cost.verdict == "applies_to_all" for cost in costs)
    assert all(cost.rank_in_batch is None and not cost.driver_zh for cost in costs)
    assert len({cost.why_here_zh for cost in costs}) == 1
    assert "100" in costs[0].why_here_zh and "spacer" in costs[0].what_to_do_zh


def test_agreement_between_axes_that_rank_on_one_number_is_not_sold_as_evidence():
    recommendation = batch_recommendation(cards("tear_film"), PROFILES["tear_film"])
    assert recommendation["leading_candidate"] == "AMP-016"
    assert "净电荷" in recommendation["reason_zh"]
    assert "不是几条独立证据" in recommendation["reason_zh"]


def test_a_missing_descriptor_drops_the_axis_instead_of_filling_it_with_not_assessed():
    """"未评定" on five of six rows is what made the live card unreadable."""
    bare = {"AMP-A": {"net_charge": 3.0}, "AMP-B": {"net_charge": 2.0}}
    findings = cards("hydrogel_dressing", bare)[0].findings
    axes = {f.axis for f in findings}
    # Charge-driven axes survive; the ones needing Boman or aggregation do not
    # appear at all rather than appearing empty.
    assert "matrix_charge_complexation" in axes and "ionic_strength" in axes
    assert "protein_binding" not in axes
    assert all(f.driver_zh or f.applies_to_all for f in findings)


def test_a_number_keeps_its_significant_zeros():
    """140 mM printed as "14 mM" would be a tenfold error in a card about ionic
    strength, from trimming trailing zeros on an integer."""
    salt = next(f for f in cards("serum")[0].findings if f.axis == "ionic_strength")
    assert "140" in salt.why_here_zh
    tears = next(f for f in cards("tear_film")[0].findings if f.axis == "ionic_strength")
    assert "115" in tears.why_here_zh


def test_the_only_absolute_line_is_the_one_this_codebase_already_draws():
    """Everything else is comparative. Aggregation has a watch value in
    sequence_utils, and that is the single place an absolute call is made."""
    sticky = {"AMP-X": {"aggregation_descriptor": 0.80, "gravy_kyte_doolittle": 0.4, "net_charge": 3.0},
              "AMP-Y": {"aggregation_descriptor": 0.10, "gravy_kyte_doolittle": -0.4, "net_charge": 3.0}}
    findings = {c.candidate_id: {f.axis: f for f in c.findings} for c in cards("saline_buffer", sticky)}
    assert findings["AMP-X"]["aggregation"].verdict == "elevated"
    assert "0.72" in findings["AMP-X"]["aggregation"].driver_zh
    assert "0.72" not in findings["AMP-Y"]["aggregation"].driver_zh


def test_the_biofilm_axis_appears_where_the_indication_is_a_biofilm_one():
    """A 2026 translational review asks for biofilm activity in the minimum
    preclinical package, and keratitis and chronic wounds are biofilm diseases.
    Ranking candidates on a planktonic MIC there ranks them on the wrong assay."""
    for key in ("tear_film", "wound_exudate", "material_surface"):
        axes = [f.axis for f in cards(key)[0].findings]
        assert "biofilm_state" in axes, key
    biofilm = next(f for f in cards("tear_film")[0].findings if f.axis == "biofilm_state")
    assert biofilm.applies_to_all and biofilm.rank_in_batch is None
    # It states the direction that is established and invents no fold-ratio.
    assert "MBEC" in biofilm.why_here_en
    assert len({b.why_here_zh for b in
                [next(f for f in c.findings if f.axis == "biofilm_state") for c in cards("tear_film")]}) == 1


def test_a_protein_free_buffer_has_no_biofilm_or_masking_axis():
    """Every axis has to be there for a reason. Saline is where container loss
    dominates, and inventing a biofilm row for it would be filler."""
    axes = [f.axis for f in cards("saline_buffer")[0].findings]
    assert "container_adsorption" in axes
    assert "biofilm_state" not in axes and "anionic_protein_masking" not in axes


def test_each_finding_carries_the_sentence_to_write_from():
    """The draft written from this payload said "更低的屏蔽/吸附负担".

    A verdict of "lower" is a position among three candidates; that sentence made
    it a property of the peptide, and the pre-publication evidence check refused
    the answer three rounds running. The qualification now travels inside the
    sentence, the way the reviewer's own `replacement` does.
    """
    for card in cards("tear_film"):
        for finding in card.findings:
            assert finding.statement_zh and finding.statement_en, finding.axis
            if finding.applies_to_all:
                # A matrix property names no candidate.
                assert card.candidate_id not in finding.statement_zh
                continue
            assert card.candidate_id in finding.statement_zh
            # Says what it is, and what it is not, in the same sentence.
            assert "相对位置" in finding.statement_zh
            assert "不是性能预测" in finding.statement_zh
            assert "position among" in finding.statement_en and "not a prediction" in finding.statement_en
            # And names the numbers it was computed from.
            assert "算出" in finding.statement_zh


def test_the_statement_says_which_quantity_it_is_not_measuring():
    """"not a prediction" alone is generic. Naming the quantity is what stops the
    sentence being reused as one."""
    masking = next(f for f in cards("tear_film")[0].findings if f.axis == "anionic_protein_masking")
    assert "实际会吸附多少蛋白" in masking.statement_zh
    protease = next(f for f in cards("tear_film")[0].findings if f.axis == "proteolysis")
    assert "实际会被切得多快" in protease.statement_zh


def test_a_preserved_care_solution_is_its_own_environment():
    """A live run asked about a PHMB/EDTA/poloxamer multipurpose solution and the
    review answered about saline, tear film and a device surface. None of them is
    a bottle with a polycationic biocide already in it."""
    from amp.formulation.matrices import matrices_for
    text = "free peptide added to a PHMB multipurpose contact lens care solution with EDTA and poloxamer"
    keys = [m.key for m in matrices_for("topical", text)]
    assert "preserved_solution" in keys

    axes = [f.axis for f in cards("preserved_solution")[0].findings]
    assert axes[0] == "polycation_redundancy"
    # Divalent-cation antagonism is not an axis here: the EDTA chelates them, and
    # that is stated as a condition rather than scored as a risk.
    assert "divalent_cations" not in axes
    conditions = " ".join(c.value for c in PROFILES["preserved_solution"].conditions)
    assert "EDTA" in conditions and "chelate" in conditions


def test_the_necessity_question_is_asked_by_the_card_not_left_to_the_model():
    """The agent proposed adding a cationic peptide to a PHMB solution across
    several turns and never asked what the peptide adds that the polycation
    already in the bottle does not. It is a property of the formulation, so it
    belongs to the formulation review rather than to whether the model thinks of it."""
    finding = next(f for f in cards("preserved_solution")[0].findings
                   if f.axis == "polycation_redundancy")
    assert finding.applies_to_all and finding.rank_in_batch is None
    assert "Acanthamoeba" in finding.why_here_en
    assert "必要性" in finding.what_to_do_zh
    # It names the comparison that answers it, not just the concern.
    assert "拮抗" in finding.how_to_test_zh


def test_the_card_names_the_preservative_the_researcher_actually_has():
    """A benzalkonium-preserved eye drop was told about PHMB.

    The matrix named its preservative as a constant, so every preserved solution
    got the same two agents regardless of what was in the bottle.
    """
    from amp.formulation.matrices import detect_preservative
    bak = detect_preservative("多剂量滴眼液，用苯扎氯铵做防腐")
    assert bak and bak.key == "bak" and bak.family == "polycation"
    finding = next(f for f in assess_exposure(CANDIDATES, PROFILES["preserved_solution"], bak)[0].findings
                   if f.axis == "polycation_redundancy")
    assert "苯扎氯铵" in finding.why_here_zh
    assert "PHMB" not in finding.why_here_zh


def test_an_oxidising_preservative_gets_a_different_axis_entirely():
    """Peroxide does not compete for anionic sites; it modifies Met, Cys and Trp.
    Printing the polycation argument there would be the same error with a
    different name."""
    from amp.formulation.matrices import detect_preservative
    peroxide = detect_preservative("双氧水护理液系统")
    assert peroxide and peroxide.family == "oxidiser"
    axes = [f.axis for f in assess_exposure(CANDIDATES, PROFILES["preserved_solution"], peroxide)[0].findings]
    assert "oxidative_damage" in axes and "polycation_redundancy" not in axes
    finding = next(f for f in assess_exposure(CANDIDATES, PROFILES["preserved_solution"], peroxide)[0].findings
                   if f.axis == "oxidative_damage")
    assert "Met" in finding.why_here_zh and "Cys" in finding.why_here_zh


def test_with_no_preservative_named_it_stays_generic_rather_than_guessing():
    axes = [f.axis for f in assess_exposure(CANDIDATES, PROFILES["preserved_solution"])[0].findings]
    assert "polycation_redundancy" in axes
    finding = next(f for f in assess_exposure(CANDIDATES, PROFILES["preserved_solution"])[0].findings
                   if f.axis == "polycation_redundancy")
    assert "PHMB 或 polyquaternium-1" in finding.why_here_zh


def test_no_matrix_value_reaches_a_chinese_reader_in_english():
    """`value` is shown in both languages, which is right for a number and a unit
    and wrong for anything with words in it. A Chinese report carried "创面渗出液
    的 pH 是 7.5–9 in chronic wounds" and "~150 mM (serum-like)"."""
    import re
    # Unit and technical tokens a Chinese reader reads as-is; anything else with
    # four or more letters is prose that was never translated.
    tokens = {"spacer", "polyquaternium", "poloxamer", "phmb", "edta", "lens", "mosm", "nacl", "log10",
              # Units and named substances a Chinese reader reads as-is.
              "mmol", "koch", "bsa", "taurocholate", "lecithin", "dermcidin", "aureus", "muc5b", "muc7",
              "fassif", "fessif", "nisin", "listeria", "monocytogenes", "plasmin"}
    for key, profile in PROFILES.items():
        for condition in profile.conditions:
            shown = condition.shown(True)
            words = [w for w in re.findall(r"[A-Za-z]{4,}", shown) if w.lower() not in tokens]
            assert not words, f"{key} / {condition.name_zh}: {shown} -> {words}"
            # And the English is still there for an English reader.
            assert condition.value
