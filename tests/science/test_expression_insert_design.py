"""Real recombinant-expression insert design: host-aware codon optimization,
restriction-site scanning, and splice-in-place assembly into real LIC-family
backbones (E. coli and S. cerevisiae), self-verified by re-translating the
result and by re-deriving (never assuming) the reading frame and cleavage
chemistry from each backbone's own actual annotated sequence.
"""
import hashlib
import io as _io
import json
from pathlib import Path

import pytest
from Bio import SeqIO

from runtime.studio_store import StudioStore
from studio.files import parse_file
from studio.tools import StudioTools
from amp.constructs.expression_insert_design import (
    codon_optimize, scan_restriction_sites, design_lic_fusion_insert, HOST_CODON_TABLES,
)

RESOURCES = Path(__file__).resolve().parents[2] / "backend" / "resources" / "sequence_examples"
BACKBONE_1S = (RESOURCES / "1S.MacroLab.2014.gb").read_text()          # E. coli, His6-SUMO-TEV
BACKBONE_14C = (RESOURCES / "14C.MacroLab.reference.gb").read_text()   # E. coli, His6-MBP-TEV
BACKBONE_YEAST = (RESOURCES / "12-URA-B.MacroLab.reference.gb").read_text()  # S. cerevisiae, GAL1/10
BACKBONE_PUC19 = (RESOURCES / "puc19.M77789.2.gb").read_text()
TEST_PEPTIDE = "GIGKFLKKAKKFGKAFVKILKK"

def _untagged_backbone_text():
    """A minimal synthetic record with real LIC adapters (the actual '1S'
    junction sequence) but no His6 tag at all -- the untagged/other-tag case
    this route must refuse rather than guess a frame for. Built with
    Biopython, not hand-typed GenBank text, so its own format is valid.
    """
    from Bio.Seq import Seq
    from Bio.SeqRecord import SeqRecord
    from Bio.SeqFeature import SeqFeature, FeatureLocation
    dna = "A" * 15 + "TACTTCCAATCCAAT" + "ATTGGAAGTGGATAA" + "A" * 15
    record = SeqRecord(Seq(dna), id="UNTAGGED", name="UNTAGGED", description="synthetic, no His6 tag",
                        annotations={"molecule_type": "DNA", "topology": "circular"})
    record.features = [
        SeqFeature(FeatureLocation(15, 30, strand=1), type="misc_feature", qualifiers={"label": ["Lic_v1_For"]}),
        SeqFeature(FeatureLocation(30, 45, strand=1), type="misc_feature", qualifiers={"label": ["Lic_v1_rev"]}),
    ]
    buffer = _io.StringIO()
    from Bio import SeqIO as _SeqIO
    _SeqIO.write(record, buffer, "genbank")
    return buffer.getvalue()


_UNTAGGED_BACKBONE = _untagged_backbone_text()


def test_codon_optimize_round_trips_per_host_and_rejects_non_standard_residues():
    from Bio.Seq import Seq
    for host in HOST_CODON_TABLES:
        dna = codon_optimize(TEST_PEPTIDE, host)
        assert len(dna) == (len(TEST_PEPTIDE) + 1) * 3
        assert str(Seq(dna).translate(table=1, to_stop=True)) == TEST_PEPTIDE
        assert dna.endswith("TAA")
    assert codon_optimize(TEST_PEPTIDE, "ecoli") != codon_optimize(TEST_PEPTIDE, "saccharomyces_cerevisiae")
    with pytest.raises(ValueError, match="Unsupported residue"):
        codon_optimize("ACDEFX")
    with pytest.raises(ValueError, match="No peptide"):
        codon_optimize("   ")
    with pytest.raises(ValueError, match="Unsupported host"):
        codon_optimize(TEST_PEPTIDE, "insect")


def test_restriction_site_scan_finds_both_strands_and_dedupes_palindromes():
    hits = scan_restriction_sites("AAAGAATTCAAA")  # EcoRI, palindromic
    assert [h["enzyme"] for h in hits] == ["EcoRI"]
    assert hits[0]["position_0based"] == 3
    from amp.constructs.expression_insert_design import _revcomp
    reverse_only = _revcomp("AAAGGTCTCAAA")  # BsaI, non-palindromic
    hits = scan_restriction_sites(reverse_only)
    assert any(h["enzyme"] == "BsaI" and h["strand"] == "-" for h in hits)
    assert scan_restriction_sites("AAAAAAAAAAAA") == []


@pytest.mark.parametrize("backbone,host,expected_length,expected_cleavage,expected_partners", [
    (BACKBONE_1S, "ecoli", 5661, "TEV", ["SUMO"]),
    (BACKBONE_14C, "ecoli", None, "TEV", ["MBP"]),
    (BACKBONE_YEAST, "saccharomyces_cerevisiae", None, None, None),
])
def test_splice_is_self_verified_against_real_backbones_across_hosts(backbone, host, expected_length, expected_cleavage, expected_partners):
    original = SeqIO.read(_io.StringIO(backbone), "genbank")
    result = design_lic_fusion_insert(backbone, TEST_PEPTIDE, "AMP-test-001", host)
    assert result["host_organism"] == HOST_CODON_TABLES[host]["name"]
    if expected_length:
        assert result["length_bp"] == expected_length + result["insert_cds_bp"]
    else:
        assert result["length_bp"] == len(original.seq) + result["insert_cds_bp"]
    if expected_cleavage:
        assert result["cleavage"].startswith(expected_cleavage)
        assert result["n_terminal_fusion_scar_after_cleavage"] is not None
    if expected_partners:
        assert result["n_terminal_fusion_partners"] == expected_partners
    record = SeqIO.read(_io.StringIO(result["genbank_text"]), "genbank")
    assert len(record.seq) == result["length_bp"]
    assert record.annotations.get("topology") == "circular"
    # The LOCUS name is what sequence-viewer UIs title the record with; it
    # must carry the candidate id so a designed construct never displays
    # under the same bare name as its unmodified source backbone.
    assert "AMP-test-001" in record.name
    assert record.name != (original.name or "construct")[:12]
    inserted = next(f for f in record.features if "AMP-test-001" in (f.qualifiers.get("label") or [""])[0])
    assert inserted.qualifiers["translation"][0] == TEST_PEPTIDE
    assert len(record.features) == len(original.features) + 1
    # A feature downstream of the insert must shift by exactly the insert's length.
    shift = result["insert_coordinates_0based"]["end"] - result["insert_coordinates_0based"]["start"]
    downstream_label = next((f.qualifiers.get("label") or [""])[0] for f in original.features
                             if int(f.location.start) >= result["insert_coordinates_0based"]["start"])
    orig_down = next(f for f in original.features if (f.qualifiers.get("label") or [""])[0] == downstream_label)
    new_down = next(f for f in record.features if (f.qualifiers.get("label") or [""])[0] == downstream_label)
    assert int(new_down.location.start) == int(orig_down.location.start) + shift
    # A feature upstream of the insert (the His6 tag anchor itself) is untouched.
    orig_his = next(f for f in original.features if (f.qualifiers.get("label") or [""])[0] == "His6 tag")
    new_his = next(f for f in record.features if (f.qualifiers.get("label") or [""])[0] == "His6 tag")
    assert int(new_his.location.start) == int(orig_his.location.start)


def test_1s_and_14c_have_different_real_fusion_partners_and_both_confirm_tev_by_translation():
    a = design_lic_fusion_insert(BACKBONE_1S, TEST_PEPTIDE, "AMP-a", "ecoli")
    b = design_lic_fusion_insert(BACKBONE_14C, TEST_PEPTIDE, "AMP-b", "ecoli")
    assert a["n_terminal_fusion_partners"] == ["SUMO"] and b["n_terminal_fusion_partners"] == ["MBP"]
    assert "confirmed" in a["cleavage"] and "confirmed" in b["cleavage"]
    # Both vectors share the same standardized LICv1 adapter tail downstream
    # of their own TEV site, so the post-cleavage scar is the same even
    # though the upstream fusion tag (SUMO vs MBP) differs -- that shared
    # adapter, not the tag, is what determines the scar.
    assert a["n_terminal_fusion_scar_after_cleavage"] == b["n_terminal_fusion_scar_after_cleavage"] == "SN"


def test_a_backbone_without_the_real_lic_adapters_is_refused_not_guessed():
    with pytest.raises(ValueError, match="Lic_v1_For"):
        design_lic_fusion_insert(BACKBONE_PUC19, TEST_PEPTIDE, "AMP-test-001")


def test_a_backbone_with_lic_adapters_but_no_his6_anchor_is_refused_not_guessed():
    with pytest.raises(ValueError, match="His6 tag"):
        design_lic_fusion_insert(_UNTAGGED_BACKBONE, TEST_PEPTIDE, "AMP-test-001")


def test_two_different_peptides_produce_distinct_verified_constructs():
    a = design_lic_fusion_insert(BACKBONE_1S, "GIGKFLKKAKKFGKAFVKILKK", "AMP-a")
    b = design_lic_fusion_insert(BACKBONE_1S, "KWKLFKKIEKVGQNIRDGIIKAGPAVAVVGQATQIAK", "AMP-b")
    assert a["genbank_text"] != b["genbank_text"]
    assert a["length_bp"] != b["length_bp"]


@pytest.fixture
def project(tmp_path):
    store = StudioStore(tmp_path / "test.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "Design a recombinant construct for this candidate.", "request-1", [])
    store.start(task["id"])
    raw = ("candidate_id,sequence,sequence_sha256\nAMP-test-001," + TEST_PEPTIDE + "," + hashlib.sha256(TEST_PEPTIDE.encode()).hexdigest() + "\n").encode()
    candidate_path = tmp_path / "candidates.csv"; candidate_path.write_bytes(raw)
    store.add_attachment(thread, candidate_path.name, str(candidate_path), parse_file(candidate_path.name, raw), "file_candidates")
    for name, text, attachment_id in [("1S", BACKBONE_1S, "file_1s"), ("12-URA-B", BACKBONE_YEAST, "file_yeast")]:
        backbone_bytes = text.encode()
        backbone_path = tmp_path / (name + ".gb"); backbone_path.write_bytes(backbone_bytes)
        store.add_attachment(thread, backbone_path.name, str(backbone_path), parse_file(backbone_path.name, backbone_bytes), attachment_id)
    return store, thread, task["id"]


def test_tool_designs_saves_and_is_idempotent_without_leaking_the_raw_peptide(project):
    store, thread, task = project
    args = {"attachment_id": "file_candidates", "candidate_id": "AMP-test-001", "backbone_attachment_id": "file_1s"}
    first = StudioTools(store, thread, task).call("design_expression_insert", args)
    assert TEST_PEPTIDE not in json.dumps(first)
    assert first["n_terminal_fusion_partners"] == ["SUMO"]
    second = StudioTools(store, thread, task).call("design_expression_insert", args)
    assert first["attachment_id"] == second["attachment_id"]
    assert len(store.snapshot(thread)["attachments"]) == 4  # candidates + 1S + 12-URA-B + one reused design


def test_tool_supports_yeast_host_with_a_real_backbone(project):
    store, thread, task = project
    args = {"attachment_id": "file_candidates", "candidate_id": "AMP-test-001", "backbone_attachment_id": "file_yeast", "host": "saccharomyces_cerevisiae"}
    result = StudioTools(store, thread, task).call("design_expression_insert", args)
    assert result["host_organism"] == "S. cerevisiae"
    assert "GAL1/10" in result["expression_system"]


def test_tool_refuses_unsupported_host_and_missing_backbone_adapters(project):
    store, thread, task = project
    with pytest.raises(ValueError, match="not one of|host"):
        StudioTools(store, thread, task).call("design_expression_insert", {"attachment_id": "file_candidates", "candidate_id": "AMP-test-001", "backbone_attachment_id": "file_1s", "host": "insect"})
    puc19_bytes = BACKBONE_PUC19.encode()
    puc19_path = Path(store.attachment(thread, "file_1s")["path"]).parent / "puc19.gb"
    puc19_path.write_bytes(puc19_bytes)
    store.add_attachment(thread, puc19_path.name, str(puc19_path), parse_file(puc19_path.name, puc19_bytes), "file_puc19")
    with pytest.raises(ValueError, match="Lic_v1_For"):
        StudioTools(store, thread, task).call("design_expression_insert", {"attachment_id": "file_candidates", "candidate_id": "AMP-test-001", "backbone_attachment_id": "file_puc19"})


def test_tool_is_read_only_safe_and_blocked_without_an_active_task(project):
    store, thread, task = project
    args = {"attachment_id": "file_candidates", "candidate_id": "AMP-test-001", "backbone_attachment_id": "file_1s"}
    with pytest.raises(ValueError, match="read-only"):
        StudioTools(store, thread).call("design_expression_insert", args)
    store.cancel(thread)
    with pytest.raises(ValueError, match="running"):
        StudioTools(store, thread, task).call("design_expression_insert", args)
    assert len(store.snapshot(thread)["attachments"]) == 3
