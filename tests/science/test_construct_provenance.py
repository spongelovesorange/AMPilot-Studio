"""Real parsing and identity/decision regression checks; inert sequence fixtures."""
import hashlib
import io
from pathlib import Path

import pytest
from Bio import SeqIO
from Bio.Seq import Seq
from Bio.SeqFeature import SeqFeature, SimpleLocation, CompoundLocation, UnknownPosition
from Bio.SeqRecord import SeqRecord

from amp.constructs.schemas import ConstructPreviewRequest
from amp.constructs.seed_data import PARTS, BACKBONES
from amp.constructs.service import construct_preview, _sequence_hash
from amp.constructs.sequence_review import read_genbank_record, construct_artifacts
from runtime.studio_store import StudioStore
from studio.files import parse_file
from studio.reports import preview_construct, assemble_report, report_html


def genbank(dna='ATGGCTGCTGCTTAA', location=None, qualifiers=None):
    record=SeqRecord(Seq(dna),id='inert_fixture',name='inert_fixture',description='Inert parser fixture')
    record.annotations={'molecule_type':'DNA','topology':'circular'}
    record.features=[SeqFeature(location if location is not None else SimpleLocation(0,len(dna),strand=1),type='CDS',qualifiers=qualifiers or {'label':['test feature'],'transl_table':['11']})]
    buf=io.StringIO();SeqIO.write(record,buf,'genbank');return buf.getvalue()


@pytest.fixture
def work(tmp_path):
    store=StudioStore(tmp_path/'workspace.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Review inert test records','first',[]);store.start(task['id'])
    text='candidate_id,sequence\nTEST-A,MAAA\nTEST-B,AAAA\n'
    path=tmp_path/'candidates.csv';path.write_text(text)
    payload=parse_file(path.name,text.encode());store.add_attachment(thread,path.name,str(path),payload,'file_candidates')
    rows=[{'candidate_id':cid,'length':len(seq),'charge':1.234567,'charge_ph':7,'mass_da':123.456789,'nearest_identity_percent':42.22222,'sequence_sha256':hashlib.sha256(seq.encode()).hexdigest(),'status':'unvalidated'} for cid,seq in [('TEST-A','MAAA'),('TEST-B','AAAA')]]
    evaluation=store.save_item(thread,task['id'],'evaluation','Inert test evaluation','Unit fixture',{'attachment_id':'file_candidates','summary':rows})
    return store,thread,task['id'],evaluation,tmp_path


def test_no_fabricated_hashes_or_automatic_backbone():
    assert all(p.sequence_hash is None and not p.sequence_available for p in PARTS+BACKBONES)
    assert next(p for p in PARTS if p.slot=='insert').length_bp is None
    assert _sequence_hash('sha256:sha256:'+'a'*64)=='sha256:'+'a'*64
    assert _sequence_hash('sha256:fake-metadata') is None
    preview=construct_preview(ConstructPreviewRequest(route='recombinant_expression',selected_candidate_ids=['TEST-A']))
    assert preview['backbone']['backbone_id']=='UNSELECTED'
    assert preview['structural_validation']['construct_hash'] is None
    assert preview['structural_validation']['total_length_bp'] is None
    assert preview['structural_validation']['coordinates']==[]
    assert preview['circular_plasmid_map']['arcs']==[]
    assert all(p['documentation_status']=='unselected' for p in preview['parts'])
    assert all(c['status']!='pass' for c in preview['structural_validation']['deterministic_checks'])


@pytest.mark.parametrize('args',[{'backbone_id':'missing-backbone'},{'selected_part_ids':['missing-part']}])
def test_unknown_library_ids_raise(args):
    with pytest.raises(ValueError,match='Unknown'):
        construct_preview(ConstructPreviewRequest(route='recombinant_expression',**args))


def test_construct_links_actual_original_candidate(work):
    store,thread,task,_,_=work
    preview=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'])
    identity=preview['candidate_identities'][0]
    assert identity['mature_length_aa']==4
    assert identity['peptide_sha256']=='sha256:'+hashlib.sha256(b'MAAA').hexdigest()
    assert identity['identity_status']=='matched_original_candidate_file'
    assert preview['circular_plasmid_map']['candidate_identities'][0]['mature_coding_span_bp']==12
    assert '75' not in store.item(thread,preview['figure_id'])['payload']['svg']
    with pytest.raises(ValueError,match='No evaluated original'):
        preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['NOT-A-CANDIDATE'])


@pytest.mark.parametrize('reverse',[False,True])
def test_actual_dna_coordinates_orientation_hash_and_translation(reverse):
    dna=Seq('ATGGCTGCTGCTTAA');strand=-1 if reverse else 1
    if reverse:dna=dna.reverse_complement()
    record=read_genbank_record(genbank(str(dna),SimpleLocation(0,len(dna),strand=strand)),{'TEST-A':'MAAA'},'file_dna','example.gb')
    feature=record['features'][0]
    assert feature['translation_status']=='complete_cds_translation_checked'
    assert record['sequence_sha256']=='sha256:'+hashlib.sha256(str(dna).encode()).hexdigest()
    match=record['candidate_associations']['TEST-A'][0]
    assert match['match_status']=='complete_translation_match'
    assert match['coding_segments']==[{'start_bp':3 if reverse else 0,'end_bp':15 if reverse else 12}]
    validation,mapping=construct_artifacts({},[],[{'candidate_id':'TEST-A','mature_length_aa':4,'identity_status':'matched_original_candidate_file'}],record)
    assert validation['total_length_bp']==15 and validation['construct_hash']==record['sequence_sha256']
    assert mapping['arcs'][0]['segments'][0]['strand']==strand
    assert ('1–15 (−)' if reverse else '1–15 (+)') in mapping['svg']
    assert 'Feature spans follow coordinates' in mapping['svg']


def test_joined_feature_uses_parts_and_alternative_start():
    dna='GTGGCT'+'CCCCCC'+'GCTGCTTAA'
    location=CompoundLocation([SimpleLocation(0,6,strand=1),SimpleLocation(12,21,strand=1)])
    record=read_genbank_record(genbank(dna,location),{'TEST-A':'MAAA'},'file_dna','joined.gb')
    match=record['candidate_associations']['TEST-A'][0]
    assert match['match_status']=='complete_translation_match'
    assert match['coding_segments']==[{'start_bp':0,'end_bp':6},{'start_bp':12,'end_bp':18}]
    assert len(record['features'][0]['segments'])==2


def test_partial_cds_and_internal_stop_do_not_claim_complete_translation():
    partial=read_genbank_record(genbank('GCTGCTGCT'),{'TEST-B':'AAA'},'f','partial.gb')
    assert partial['candidate_associations']['TEST-B'][0]['match_status']=='translation_fragment_match'
    stopped=read_genbank_record(genbank('ATGTAAGCTGCTGCTTAA'),{'TEST-B':'AAA'},'f','stopped.gb')
    assert stopped['candidate_associations']['TEST-B']==[]
    assert 'Internal stop codon' in stopped['features'][0]['cds_integrity_notes']


def test_remote_features_not_drawn_as_local_coordinates():
    remote=SimpleLocation(100,115,strand=1,ref='OTHER_RECORD')
    record=read_genbank_record(genbank(location=remote),{'TEST-A':'MAAA'},'f','remote.gb')
    assert record['features'][0]['remote_feature_status']=='remote_feature_unresolved'
    assert record['candidate_associations']['TEST-A']==[]
    _,mapping=construct_artifacts({},[],[],record)
    assert 'Remote location unresolved' in mapping['svg']
    assert '101–115' not in mapping['svg']


def test_unknown_feature_position_has_a_readable_error(monkeypatch):
    record=SeqRecord(Seq('ATGGCTGCTGCTTAA'),id='unknown_position')
    record.features=[SeqFeature(SimpleLocation(UnknownPosition(),15,strand=1),type='CDS')]
    monkeypatch.setattr(SeqIO,'parse',lambda *args:iter([record]))
    with pytest.raises(ValueError,match='unresolved positions'):
        read_genbank_record('fixture',{},'f','unknown.gb')


def test_unspecified_topology_is_not_called_linear():
    record=read_genbank_record(genbank(),{},'f','unknown-topology.gb')
    record['topology']='unspecified'
    _,mapping=construct_artifacts({},[],[],record)
    assert 'Coordinate tracks · topology: unspecified' in mapping['svg']
    assert 'Linear coordinates' not in mapping['svg']


def test_report_choices_precision_figures_and_foreign_decisions(work):
    store,thread,task,evaluation,_=work
    report=assemble_report(store,thread,task,'Review',[{'heading':'Purpose','content':'Inert fixture research.'}],evaluation_id=evaluation['id'],candidate_dispositions=[{'candidate_id':'TEST-A','status':'selected','reason':'Compare distinct computed properties.'}])
    doc=next(d for d in store.snapshot(thread)['artifacts'] if d['id']==report['artifact_id'])
    assert '| TEST-A | Selected · proposed |' in doc['content']
    # A candidate with no review choice is named on one line, not given a row
    # repeating "no choice was supplied" once per candidate.
    assert '| TEST-B |' not in doc['content']
    assert 'The other 1 candidate(s) in this batch carry no review choice in this report: TEST-B.' in doc['content']
    assert '1.23' in doc['content'] and '1.234567' not in doc['content']
    assert '123.46' in doc['content'] and '42.2' in doc['content']
    output=report_html(store,thread,report['artifact_id'])
    assert 'data:image/svg+xml;base64,' in output and 'TEST-A' in output
    assert 'aria-label="Document contents"' in output and 'href="#report-section-' in output
    assert report['unrecorded_candidate_ids']==['TEST-B']
    with pytest.raises(ValueError,match='absent or revoked'):
        assemble_report(store,thread,task,'Bad link',[{'heading':'Purpose','content':'Fixture.'}],evaluation_id=evaluation['id'],candidate_dispositions=[{'candidate_id':'TEST-A','status':'selected','reason':'Fixture.','decision_id':'foreign'}])


def test_genbank_attachment_draws_a_real_map(work):
    store,thread,task,_,directory=work
    path=directory/'construct.gb';path.write_text(genbank())
    store.add_attachment(thread,path.name,str(path),parse_file(path.name,path.read_bytes()),'file_dna')
    preview=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],construct_attachment_id='file_dna')
    assert preview['sequence_record']['candidate_associations']['TEST-A'][0]['match_status']=='complete_translation_match'
    assert preview['build_ready'] is False
    svg=store.item(thread,preview['figure_id'])['payload']['svg']
    assert '15 bp' in svg and '4 residues' in svg and '12 bp mature coding span' in svg
    assert 'ATGGCT' not in str(preview)


def test_changed_genbank_attachment_is_rejected(work):
    store,thread,task,_,directory=work
    path=directory/'original.gb';path.write_text(genbank())
    checksum=hashlib.sha256(path.read_bytes()).hexdigest()
    store.add_attachment(thread,path.name,str(path),{'format':'genbank','sha256':checksum},'file_changed_dna')
    path.write_text(genbank('ATGGCTGCTGCTGCTTAA'))
    with pytest.raises(ValueError,match='GenBank file changed since it was attached'):
        preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],construct_attachment_id='file_changed_dna')


def test_report_omits_unused_search_hits_but_keeps_explicit_review_sources(work):
    store,thread,task,_,_=work
    sources=[{'id':'s_'+format(i,'012x'),'title':'Source '+str(i),'url':'https://example.org/paper/'+str(i),'coverage':'abstract','limitation':'Abstract only.'} for i in range(1,81)]
    store.save_sources(thread,sources,task)
    formulation=store.save_item(thread,task,'formulation','Related studies','Selected papers',{'linked_source_ids':[sources[1]['id'],'s_ffffffffffff']})
    report=assemble_report(store,thread,task,'Focused report',[{'heading':'Evidence','content':'A cited finding [paper](source:'+sources[0]['id']+').'}],formulation_id=formulation['id'])
    content=next(d['content'] for d in store.snapshot(thread)['artifacts'] if d['id']==report['artifact_id'])
    assert sources[0]['title'] in content and sources[1]['title'] in content
    assert 'Source 80' not in content and 'Source 79' not in content
    assert 'Missing source · s_ffffffffffff' in content
    assert len(report['reference_source_ids'])==3 and report['reference_warnings']
    assert len(store.snapshot(thread)['sources'])==80


def choose_expression(work):
    store,thread,task,evaluation,directory=work
    answer='His6-SUMO with Ulp1 release; initial material from synthesis'
    question=store.ask_question(thread,task,'Which expression concept?','Preserve the researcher choice.',[{'label':answer,'description':'Later expression feasibility review.'},{'label':'TrxA','description':'Discuss another fusion.'}],question_kind='decision')
    next_task,_=store.submit(thread,answer,'expression-answer',[],question_id=question['id']);store.start(next_task['id'])
    decision=store.snapshot(thread)['decisions'][-1]
    concept={'candidate_ids':['TEST-A'],'affinity_tag':'His6','fusion_partner':'SUMO','release_strategy':'Investigate Ulp1-mediated release and separation of the fusion-containing fraction.','proposed_role_order':['affinity_tag','fusion_partner','mature_peptide'],'product_goal':'Recover the intended mature peptide with its identity and terminal chemistry verified.','decision_id':decision['id'],'decision_quote':answer}
    return store,thread,next_task['id'],evaluation,directory,concept


def test_confirmed_expression_concept_has_role_and_processing_diagram(work):
    store,thread,task,evaluation,_,concept=choose_expression(work)
    preview=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],expression_concept=concept)
    assert preview['expression_concept']['decision_id']==concept['decision_id']
    assert preview['expression_concept']['status']=='researcher_selected_concept'
    assert preview['backbone']['backbone_id']=='UNSELECTED'
    assert preview['structural_validation']['coordinates']==[]
    assert preview['structural_validation']['construct_hash'] is None
    svg=store.item(thread,preview['figure_id'])['payload']['svg']
    assert all(word in svg for word in ('His6','SUMO','Ulp1','Proposed expression cassette','Intended mature AMP','not concatenated','TEST-A','4 mature residues'))
    assert 'stroke-dasharray="6 7"' not in svg
    assert preview['plasmid_concept_figure_id'] is None
    assert preview['interactive_view_url']==f"/#sequence/{thread}/{preview['id']}"
    report=assemble_report(store,thread,task,'Expression discussion',[{'heading':'Scope','content':'Synthesis first; expression is a later branch.'}],evaluation_id=evaluation['id'],construct_id=preview['id'])
    html=report_html(store,thread,report['artifact_id'])
    assert 'Proposed expression and mature-peptide recovery' in html and concept['decision_id'] in html
    assert 'His6' in html and 'Ulp1-mediated' in html
    assert html.count('data:image/svg+xml;base64,')==2


@pytest.mark.parametrize('change,error',[
    ({'decision_id':'foreign-decision'},'active researcher decision'),
    ({'decision_quote':'The researcher did not say this quote.'},'exact excerpt'),
    ({'candidate_ids':['UNKNOWN']},'belong to this construct'),
    ({'proposed_role_order':['fusion_partner','mature_peptide']},'each included protein role'),
    ({'fusion_partner':'GST'},'not present in the recorded'),
])
def test_expression_concept_rejects_untraceable_choices(work,change,error):
    store,thread,task,_,_,concept=choose_expression(work)
    with pytest.raises(ValueError,match=error):
        preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],expression_concept={**concept,**change})


def test_exact_record_and_expression_concept_keep_both_figures(work):
    store,thread,task,evaluation,directory,concept=choose_expression(work)
    path=directory/'with-concept.gb';path.write_text(genbank())
    store.add_attachment(thread,path.name,str(path),{'format':'genbank','sha256':hashlib.sha256(path.read_bytes()).hexdigest()},'file_concept_dna')
    preview=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['TEST-A'],construct_attachment_id='file_concept_dna',expression_concept=concept)
    assert preview['figure_id']!=preview['expression_concept_figure_id']
    assert preview['plasmid_concept_figure_id'] is None
    assert preview['structural_validation']['total_length_bp']==15
    report=assemble_report(store,thread,task,'Linked drawings',[{'heading':'Scope','content':'Independent concepts and an uploaded fixture.'}],evaluation_id=evaluation['id'],construct_id=preview['id'])
    assert len(report['figures'])==3
    assert report_html(store,thread,report['artifact_id']).count('data:image/svg+xml;base64,')==3


def test_multiple_decisions_do_not_replace_requested_report_title(work):
    store,thread,task,evaluation,_,_=choose_expression(work)
    question=store.ask_question(thread,task,'Which comparison should be discussed?','Keep study choices explicit.',[{'label':'Discuss comparison A.','description':'Compare A.'},{'label':'Discuss comparison B.','description':'Compare B.'}],question_kind='decision')
    next_task,_=store.submit(thread,'Discuss comparison A.','second-choice',[],question_id=question['id']);store.start(next_task['id'])
    assert len(store.snapshot(thread)['decisions'])==2
    title='PI review of the inert test project'
    report=assemble_report(store,thread,next_task['id'],title,[{'heading':'Purpose','content':'A report title must survive the decision appendix.'}],evaluation_id=evaluation['id'])
    document=next(d for d in store.snapshot(thread)['artifacts'] if d['id']==report['artifact_id'])
    assert document['title']==title and report['title']==title
    assert report['document_link']=='document:'+document['id']
    assert report['export_url'].endswith('/export?format=html')
    assert document['content'].startswith('# '+title+'\n')
    exported=report_html(store,thread,document['id'])
    assert '<title>'+title+'</title>' in exported and '<h1>'+title+'</h1>' in exported


def test_chat_choice_and_short_quote_need_no_repeat_or_decision_click(work):
    store,thread,task,evaluation,directory=work
    store.finish(thread,task)
    next_task,_=store.submit(thread,'选 His6-SUMO','short-chat-choice',[])
    store.start(next_task['id'])
    message=next(m for m in reversed(store.snapshot(thread)['messages']) if m['role']=='user')
    concept={'candidate_ids':['TEST-A'],'affinity_tag':'His6','fusion_partner':'SUMO',
             'release_strategy':'Release remains to be investigated with the researcher.',
             'proposed_role_order':['affinity_tag','fusion_partner','mature_peptide'],
             'source_message_id':message['id']}
    preview=preview_construct(store,thread,next_task['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept=concept)
    assert preview['expression_concept']['decision_quote']=='选 His6-SUMO'
    assert not store.snapshot(thread)['decisions']
    assert store.item(thread,preview['id'])['decision_review']['status']=='current'
    report=assemble_report(store,thread,next_task['id'],'Choice from chat',[{'heading':'Scope','content':'Reference concept only.'}],construct_id=preview['id'])
    html=report_html(store,thread,report['artifact_id'])
    assert message['id'] in html and 'no longer an active decision' not in html
    with pytest.raises(ValueError,match='active researcher decision'):
        preview_construct(store,thread,next_task['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept={**concept,'source_message_id':'msg_foreign'})


@pytest.mark.parametrize('published_card', [False, True])
def test_short_approval_traces_the_actual_preceding_proposal(work, published_card):
    store,thread,task,_,_=work
    question = store.ask_question(thread, task, 'Which architecture?', 'Choose a concept.',
        [{'label': 'Develop the native-release SUMO concept', 'description': 'Develop His6–SUMO with native termini as the goal.'},
         {'label': 'Compare the alternative', 'description': 'Consider thioredoxin instead.'}],
        question_kind='decision') if published_card else None
    store.answer(thread,task,'Proposed concept: His6-SUMO followed by the mature candidate. Release and terminal identity remain to be investigated.','waiting' if published_card else 'completed')
    proposal=store.snapshot(thread)['messages'][-1]
    store.finish(thread,task,'waiting' if published_card else 'completed')
    answer = 'Develop the native-release SUMO concept' if published_card else '就按这个方案'
    followup,_=store.submit(thread,answer,'approve-contextual-proposal',[],question['id'] if question else None);store.start(followup['id'])
    reply=store.snapshot(thread)['messages'][-1]
    concept={'candidate_ids':['TEST-A'],'affinity_tag':'His6','fusion_partner':'SUMO',
             'release_strategy':'Release and mature termini require investigation.',
             'proposed_role_order':['affinity_tag','fusion_partner','mature_peptide'],
             'source_message_id':reply['id'],'proposal_message_id':proposal['id']}
    preview=preview_construct(store,thread,followup['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept=concept)
    assert preview['expression_concept']['decision_quote']==answer
    assert preview['expression_concept']['proposal_message_id']==proposal['id']
    if published_card:
        selected = {key: value for key, value in concept.items() if key != 'proposal_message_id'}
        saved = preview_construct(store,thread,followup['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept=selected)
        assert saved['expression_concept']['affinity_tag']=='His6'
        with pytest.raises(ValueError,match='fusion partner label'):
            preview_construct(store,thread,followup['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept={**selected,'fusion_partner':'thioredoxin'})
    with pytest.raises(ValueError,match='immediately preceding'):
        preview_construct(store,thread,followup['id'],'recombinant_expression',candidate_ids=['TEST-A'],expression_concept={**concept,'proposal_message_id':'msg_unrelated'})
