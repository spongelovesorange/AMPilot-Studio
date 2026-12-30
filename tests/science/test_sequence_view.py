import hashlib
import io
import json
import pytest
from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import BeforePosition, CompoundLocation, SeqFeature, SimpleLocation
from Bio.SeqRecord import SeqRecord
from runtime.studio_store import StudioStore
from studio.files import parse_file
from studio.sequence_view import _packet, reference_sequence_view, sequence_view


def genbank_bytes(sequence="ACGT" * 30):
    record=SeqRecord(Seq(sequence), id="fixture.1", name="fixture", description="Import fixture")
    record.annotations={"molecule_type":"DNA", "topology":"circular"}
    record.features=[SeqFeature(SimpleLocation(9, 30, strand=-1), type="misc_feature")]
    stream=io.StringIO()
    SeqIO.write(record, stream, "genbank")
    return stream.getvalue().encode()


@pytest.mark.parametrize("annotation,expected_agreement,expected_status", [
    ("LLK", True, "translation_fragment_only"),
    ("MLK", True, "complete_cds_translation_checked"),
    ("MAK", False, "complete_cds_translation_checked"),
])
def test_internal_fusion_segment_does_not_get_an_initiator_methionine(annotation, expected_agreement, expected_status):
    record = SeqRecord(Seq("CTGCTGAAATAA"), id="coding_context", annotations={"molecule_type": "DNA"})
    record.features = [SeqFeature(SimpleLocation(0, 12, strand=1), type="CDS",
        qualifiers={"translation": [annotation]})]
    stream = io.StringIO()
    SeqIO.write(record, stream, "genbank")
    packet = _packet(stream.getvalue().encode(), "context.gb", "file_context", {"candidate": "LLK"})
    feature = packet["record"]["features"][0]
    assert feature["translation_qualifier_agrees"] is expected_agreement
    assert feature["translation_status"] == expected_status
    if annotation == "LLK":
        assert feature["candidate_matches"][0]["match_status"] == "translation_fragment_match"
        assert "initiation context" in feature["cds_integrity_notes"][0]


@pytest.mark.parametrize("extension", ["gb", "gbk", "genbank", "txt"])
def test_genbank_upload_has_local_sequence_identity_and_safe_summary(extension):
    blob=genbank_bytes()
    result=parse_file("Plasmid."+extension, blob)
    assert result["format"]=="genbank"
    assert result["sha256"]==hashlib.sha256(blob).hexdigest()
    assert result["records"][0]["length_bp"]==120
    assert result["records"][0]["topology"]=="circular"
    assert result["records"][0]["feature_count"]==1
    assert result["records"][0]["sequence_sha256"]==hashlib.sha256(("ACGT"*30).encode()).hexdigest()
    assert "ACGT"*10 not in json.dumps(result)
    assert "acgt"*10 not in json.dumps(result)


def test_genbank_rejects_empty_or_wrong_file_and_protein_record():
    for blob in (b"This is not a GenBank file", b">record\nACGTACGT\n", genbank_bytes("MLKDEW")):
        with pytest.raises(ValueError):
            parse_file("invalid.gbk", blob)


def test_genbank_record_limit_is_explicit():
    with pytest.raises(ValueError, match="20 GenBank"):
        parse_file("many.gb", genbank_bytes()*21)


def fixture():
    record=SeqRecord(Seq('ACGT'*30),id='inert_fixture',name='inert_fixture',description='Inert coordinate fixture')
    record.annotations={'molecule_type':'DNA','topology':'circular'}
    record.features=[
        SeqFeature(SimpleLocation(0,120,strand=1),type='source'),
        SeqFeature(SimpleLocation(0,7,strand=1),type='misc_feature',qualifiers={'label':['First bases']}),
        SeqFeature(SimpleLocation(111,120,strand=-1),type='misc_feature',qualifiers={'label':['Last bases']}),
        SeqFeature(CompoundLocation([SimpleLocation(108,120,strand=1),SimpleLocation(0,4,strand=1)]),type='misc_feature',qualifiers={'label':['Joined feature']}),
        SeqFeature(SimpleLocation(BeforePosition(14),22,strand=1),type='misc_feature',qualifiers={'label':['Fuzzy']}),
        SeqFeature(SimpleLocation(500,520,strand=1,ref='OTHER'),type='misc_feature',qualifiers={'label':['Remote']}),
        SeqFeature(SimpleLocation(32,36,strand=None),type='misc_feature',qualifiers={'label':['Unknown direction']}),
    ]
    out=io.StringIO();SeqIO.write(record,out,'genbank');return out.getvalue().encode()


def test_viewer_preserves_actual_coordinate_edges_joined_parts_and_directions():
    packet=_packet(fixture(),'fixture.gb','file_test')
    rows=packet['annotations']
    assert len(rows)==5
    assert (rows[0]['start'],rows[0]['end'],rows[0]['direction'])==(0,7,1)
    assert (rows[1]['start'],rows[1]['end'],rows[1]['direction'])==(111,120,-1)
    joined=[a for a in rows if a['feature_id']=='feature-4']
    assert [(a['start'],a['end']) for a in joined]==[(108,120),(0,4)]
    assert all(a['feature_id'] not in ('feature-5','feature-6') for a in rows)
    assert {s['reason'] for s in packet['omitted_segments']}=={'Uncertain boundary','External reference'}
    # GenBank has no native unspecified-strand notation for an ordinary location;
    # ensure the viewer itself does not force unknown parsed strands forward.
    assert packet['sequence_sha256']=='sha256:'+hashlib.sha256(('ACGT'*30).encode()).hexdigest()
    assert not packet['build_ready']


def test_file_hash_and_thread_ownership_are_required(tmp_path):
    store=StudioStore(tmp_path/'studio.sqlite');thread=store.create_thread()['id'];other=store.create_thread()['id']
    blob=fixture();path=tmp_path/'fixture.gb';path.write_bytes(blob)
    store.add_attachment(thread,path.name,str(path),parse_file(path.name,blob),'file_fixture')
    assert sequence_view(store,thread,'file_fixture')['original_file_verified']
    with pytest.raises(KeyError):sequence_view(store,other,'file_fixture')
    path.write_bytes(blob+b'\n')
    with pytest.raises(ValueError,match='checksum'):sequence_view(store,thread,'file_fixture')


def test_reference_is_checksummed_original_not_a_project_construct():
    packet=reference_sequence_view()
    assert packet['example_only'] and not packet['build_ready']
    assert packet['record']['record_id']=='M77789.2'
    assert packet['record']['length_bp']==2686 and packet['record']['topology']=='circular'
    assert packet['record']['candidate_associations']=={}
    assert packet['file_sha256']==packet['reference']['sha256']
    assert all(0<=a['start']<a['end']<=2686 for a in packet['annotations'])
    features = packet['record']['features'][1:]
    assert features[0]['label'] == 'M13mp19'
    assert all(f['label_source'] == 'note' and f['label'] == f['notes']['note'][0] for f in features)
    assert all(f['type'] == 'misc_feature' for f in features)  # No inferred genes or roles.
    assert len(set(a['color'] for a in packet['annotations'])) > 1


def test_sequence_routes_mount_and_expose_only_local_browser_endpoints(tmp_path,monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from api import studio
    store=StudioStore(tmp_path/'studio.sqlite');thread=store.create_thread()['id']
    blob=fixture();path=tmp_path/'fixture.gb';path.write_bytes(blob)
    store.add_attachment(thread,path.name,str(path),parse_file(path.name,blob),'file_fixture')
    monkeypatch.setattr(studio,'get_store',lambda:store)
    app=FastAPI();app.include_router(studio.router)
    client=TestClient(app)
    response=client.get(f'/api/studio/threads/{thread}/files/file_fixture/sequence-view')
    assert response.status_code==200 and response.json()['record']['length_bp']==120
    assert client.get('/api/studio/sequence-examples/puc19').json()['example_only']
    assert client.get(f'/api/studio/threads/{thread}/files/file_fixture/sequence-view',headers={'Origin':'https://unrelated.example'}).status_code==403
    path.write_bytes(blob+b'\n')
    assert client.get(f'/api/studio/threads/{thread}/files/file_fixture/sequence-view').status_code==400
