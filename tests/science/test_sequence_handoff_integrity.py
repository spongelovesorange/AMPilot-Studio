"""Cross-entry-point map contracts; inert DNA only, not biological validation."""
import hashlib
import io

import pytest
from Bio import SeqIO
from Bio.SeqFeature import CompoundLocation, SeqFeature, SimpleLocation

from tests.science.test_construct_provenance import genbank, work
from amp.constructs.sequence_review import read_genbank_record, construct_artifacts
from studio.construct_sequences import sequence_checks
from studio.files import parse_file
from studio.reports import preview_construct, assemble_report, report_html
from studio.sequence_embed import packet_for_target, map_fragment
from studio.sequence_view import _packet


def test_order_is_not_a_verified_joined_cds():
    location = CompoundLocation([SimpleLocation(0, 6, strand=1), SimpleLocation(12, 21, strand=1)], operator='order')
    record = read_genbank_record(genbank('ATGGCT'+'CCCCCC'+'GCTGCTTAA', location), {'TEST-A': 'MAAA'}, 'f', 'order.gb')
    assert record['features'][0]['translation_status'] == 'unavailable_from_this_feature'
    assert record['candidate_associations']['TEST-A'] == []
    check = sequence_checks(record, ['TEST-A'], 'candidate_construct')
    assert check['status'] == 'needs_review'
    assert any('joined coding' in issue for issue in check['annotation_issues'])


@pytest.mark.parametrize('position', [6, 15])
def test_between_base_annotation_preserved_without_inventing_interval(position):
    original = SeqIO.read(io.StringIO(genbank()), 'genbank')
    original.features.append(SeqFeature(SimpleLocation(position, position, strand=1), type='misc_feature', qualifiers={'label':['Between-base fixture']}))
    buf = io.StringIO(); SeqIO.write(original, buf, 'genbank')
    packet = _packet(buf.getvalue().encode(), 'between.gb', 'f', {'TEST-A':'MAAA'})
    assert len(packet['annotations']) == 1
    assert packet['record']['features'][1]['segments'][0]['coordinate_status'] == 'between_base'
    assert packet['omitted_segments'][0]['reason'] == 'Between-base site (no interval)'
    assert sequence_checks(packet['record'], ['TEST-A'], 'candidate_construct')['status'] == 'sequence_matches'
    html = map_fragment(packet)
    expected = f'{position}^{1 if position == 15 else position+1}'
    assert 'between bases ' + expected in html
    _, drawing = construct_artifacts({}, [], [], packet['record'])
    assert 'Between bases ' + expected in drawing['svg']


def test_no_candidate_or_unconfirmed_file_cannot_claim_sequence_matches():
    record = read_genbank_record(genbank(), {'TEST-A':'MAAA'}, 'f', 'fixture.gb')
    assert sequence_checks(record, [], 'candidate_construct')['status'] == 'needs_review'
    assert sequence_checks(record, ['TEST-A'], 'unconfirmed')['status'] == 'needs_review'


@pytest.mark.parametrize('reference', [False, True])
def test_preview_and_export_share_role_hashes_and_candidate_checks(work, reference):
    store, thread, task, _, directory = work
    path=directory/'source.gb'; path.write_text(genbank())
    payload=parse_file(path.name,path.read_bytes())
    if reference: payload['reference_source']={'source_name':'Inert reference fixture', 'source_url':'https://example.org/original'}
    store.add_attachment(thread,path.name,str(path),payload,'file_dna')
    preview=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A','TEST-B'],construct_attachment_id='file_dna')
    role='backbone_reference' if reference else 'unconfirmed'
    assert preview['sequence_link']['role'] == role
    assert preview['sequence_link']['author'] == 'import_provenance'
    assert preview['sequence_link']['file_sha256'] == hashlib.sha256(path.read_bytes()).hexdigest()
    assert preview['circular_plasmid_map']['sequence_role'] == role
    assert not preview['build_ready']
    packet=packet_for_target(store,thread,preview['id'],1)
    html=map_fragment(packet)
    assert 'TEST-A' in html and 'TEST-B' in html
    assert 'No match found' in html and 'checked CDS' in html
    assert 'Assembly junctions' in html
    assert preview['candidate_identities'][0]['peptide_sha256'] in html
    assert 'rotate(' in html
    doc=assemble_report(store,thread,task,'Review',[{'heading':'Scope','content':'Parser fixture only.'}],construct_id=preview['id'])
    exported=report_html(store,thread,doc['artifact_id'])
    assert 'File role from import provenance' in exported
    assert 'No match found' in exported and 'TEST-B' in exported
    assert ('not the assembled AMP construct' if reference else 'Unconfirmed') in exported


def test_missing_checksum_cannot_bypass_preview(work):
    store,thread,task,_,directory=work
    path=directory/'legacy.gb';path.write_text(genbank())
    store.add_attachment(thread,path.name,str(path),{'format':'genbank'},'file_missing_hash')
    with pytest.raises(ValueError,match='re-import'):
        preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],construct_attachment_id='file_missing_hash')


def test_batch_filter_receipt_counts_every_chunk_and_separates_deduplication():
    from studio.candidates import _batch_filter_summary
    attempts=[{'sanity_filter':{'total':16,'passed':15,'filtered':1,'flag_counts':{'length':1}},'additional_cysteine_or_duplicate_exclusions':1}, {'sanity_filter':{'total':3,'passed':3,'filtered':0,'flag_counts':{}},'additional_cysteine_or_duplicate_exclusions':0}]
    summary=_batch_filter_summary(attempts,17)
    assert summary['total']==19 and summary['passed']==18 and summary['filtered']==1
    assert summary['returned_count']==17 and summary['additional_cysteine_or_duplicate_exclusions']==1
    assert summary['flag_counts']=={'length':1} and summary['chunk_count']==2
