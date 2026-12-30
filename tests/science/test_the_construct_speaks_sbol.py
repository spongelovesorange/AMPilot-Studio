"""Every construct this workbench designs, said in the field's own data standard.

A tool that emits only GenBank makes every other tool re-parse a flat file to work out
what it built. These tests hold the conversion to the thing that actually matters: a
construct that goes out as SBOL and comes back must be the same construct -- same
bases, same features at the same coordinates on the same strand, same topology, and
the qualifiers a wet lab needs, which SBOL 3 has no field for and which are therefore
the easiest thing to lose without noticing.

They run against the real vectors in backend/resources/sequence_examples and a real
designed insert, not synthetic examples, because the failures found while writing this
were both in real data: a one-off in every coordinate (BioPython parses GenBank starts
0-indexed, SBOL Ranges are 1-indexed) and every circular plasmid coming back linear.
"""
from __future__ import annotations

import io
import pathlib

import pytest
from Bio import SeqIO

sbol3 = pytest.importorskip("sbol3", reason="SBOL support needs sbol3; pip install -r requirements.txt")

from amp.constructs import sbol  # noqa: E402
from amp.constructs.expression_insert_design import design_lic_fusion_insert  # noqa: E402

VECTORS = sorted((pathlib.Path(__file__).resolve().parents[2]
                  / "backend" / "resources" / "sequence_examples").glob("*.gb"))


def shape(record):
    """What has to survive: where every feature is, which way it points, what it is."""
    return sorted((int(f.location.start), int(f.location.end), f.location.strand,
                   str(f.type), (f.qualifiers.get("label") or [None])[0])
                  for f in record.features)


@pytest.mark.parametrize("path", VECTORS, ids=lambda p: p.name)
def test_a_real_vector_survives_the_round_trip(path):
    original = SeqIO.read(str(path), "genbank")
    returned = sbol.sbol3_to_record(sbol.record_to_sbol3(original))
    assert str(returned.seq).upper() == str(original.seq).upper()
    assert shape(returned) == shape(original), "a coordinate, strand or feature type moved"


@pytest.mark.parametrize("path", VECTORS, ids=lambda p: p.name)
def test_a_circular_plasmid_does_not_come_back_linear(path):
    # SBOL 3 has no topology field, so this rides as an annotation. The first version
    # wrote it correctly and read it back with getattr, which silently returned the
    # default -- every one of these plasmids is circular and every one came back linear,
    # while the feature comparison above still passed.
    original = SeqIO.read(str(path), "genbank")
    assert original.annotations.get("topology") == "circular", "fixture expectation"
    returned = sbol.sbol3_to_record(sbol.record_to_sbol3(original))
    assert returned.annotations.get("topology") == "circular"


def designed():
    backbone = (pathlib.Path(__file__).resolve().parents[2] / "backend" / "resources"
                / "sequence_examples" / "1S.MacroLab.2014.gb").read_text()
    return design_lic_fusion_insert(backbone, "KRWWKWWRRWKK", "AMP-008")["genbank_text"]


def test_a_designed_insert_survives_with_everything_a_bench_needs():
    text = designed()
    original = SeqIO.read(io.StringIO(text), "genbank")
    returned = sbol.sbol3_to_record(sbol.genbank_to_sbol3(text))
    assert str(returned.seq).upper() == str(original.seq).upper()
    assert shape(returned) == shape(original)

    before = next(f for f in original.features if f.type == "CDS")
    after = next(f for f in returned.features if f.type == "CDS")
    for qualifier in ("label", "translation", "codon_start", "transl_table", "note"):
        assert after.qualifiers.get(qualifier) == before.qualifiers.get(qualifier), qualifier
    # The note says the insert is computational and unverified. Losing that in a format
    # conversion would be the one qualifier it is least acceptable to lose.
    assert "unverified" in after.qualifiers["label"][0]


def test_the_document_is_sbol_the_rest_of_the_field_can_read():
    document = sbol3.Document()
    document.read_string(sbol.genbank_to_sbol3(designed()), sbol3.TURTLE)
    component = next(obj for obj in document.objects if isinstance(obj, sbol3.Component))
    assert sbol3.SBO_DNA in component.types
    assert sbol3.SO_ENGINEERED_REGION in component.roles
    sequence = document.find(component.sequences[0])
    assert sequence.encoding == sbol3.IUPAC_DNA_ENCODING
    assert all(location.orientation in (sbol3.SO_FORWARD, sbol3.SO_REVERSE)
               for feature in component.features for location in feature.locations)


def test_a_feature_type_with_no_ontology_term_is_still_carried():
    from Bio.Seq import Seq
    from Bio.SeqFeature import SeqFeature, SimpleLocation
    from Bio.SeqRecord import SeqRecord
    record = SeqRecord(Seq("ATGAAATAG"), id="t", name="t", description="")
    record.annotations.update({"molecule_type": "DNA", "topology": "linear"})
    record.features = [SeqFeature(SimpleLocation(0, 9, strand=1), type="stem_loop",
                                  qualifiers={"label": ["odd one"]})]
    returned = sbol.sbol3_to_record(sbol.record_to_sbol3(record))
    assert returned.features[0].type == "stem_loop", "an unmapped type must not become misc_feature"
    assert returned.features[0].qualifiers["label"] == ["odd one"]


def test_a_reverse_strand_feature_stays_on_the_reverse_strand():
    original = SeqIO.read(str(VECTORS[0]), "genbank")
    reverse = [f for f in original.features if f.location.strand == -1]
    assert reverse, "fixture expectation: this vector annotates something on the minus strand"
    returned = sbol.sbol3_to_record(sbol.record_to_sbol3(original))
    assert len([f for f in returned.features if f.location.strand == -1]) == len(reverse)
