import json
import numpy as np
import pytest
from amp.ingestion.import_embedding_corpus import import_corpus
from runtime.studio_store import StudioStore
from studio.tools import StudioTools,TOOL_SPECS

@pytest.fixture
def project(tmp_path,monkeypatch):
    rows=[]
    for i in range(2):
        rows.append(dict(chunk_id=f'paper:1#{i}',doc_id='paper:1',source='pmc',type='paper',title='Coating paper',text=f'Coating evidence passage {i} with source conditions.',chunk_index=i,n_chunks=2))
    rows.append(dict(chunk_id='patent:1#0',doc_id='patent:1',source='google_patent',type='patent',title='Coating patent',text='Coating patent disclosure.',chunk_index=0,n_chunks=1))
    chunks=tmp_path/'chunks.jsonl';chunks.write_text(''.join(json.dumps(r)+'\n' for r in rows))
    vectors=tmp_path/'vectors.npy';np.eye(3,dtype='<f4').tofile(vectors)
    root=tmp_path/'corpus';import_corpus(chunks,vectors,root,dimensions=3,embedding={'verified':False})
    monkeypatch.setenv('AMPILOT_CORPUS_ROOT',str(root))
    store=StudioStore(tmp_path/'project.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Compare public sources','first',[]);store.start(task['id'])
    return StudioTools(store,thread,task['id']),store,thread

def test_corpus_results_are_saved_readable_and_grouped_by_document(project):
    tools,store,thread=project
    result=tools.call('search_evidence',{'query':'coating','collection':'knowledge','document_type':'paper','retrieval_mode':'lexical'})
    assert len(result['sources'])==1 and result['retrieval']['retrieval_policy']=='lexical'
    source=result['sources'][0]
    assert source['coverage']=='excerpt' and source['paper_group']['publication_count']==1
    read=tools.call('read_source',{'source_id':source['id'],'context_radius':1})
    assert len(read['related_passages'])==2
    assert {s['record']['chunk_index'] for s in read['related_passages']}=={0,1}
    assert all(s['record']['text_sha256'] for s in read['related_passages'])
    assert all(s['collection']=='knowledge' for s in store.snapshot(thread)['sources'])

def test_patent_is_not_counted_as_a_paper(project):
    tools,_,_=project
    r=tools.search_evidence('coating','knowledge',document_type='patent',retrieval_mode='lexical')
    assert r['sources'][0]['paper_group']['publication_count']==0
    assert r['sources'][0]['paper_group']['document_type']=='patent'
    assert 'peer-reviewed' in r['sources'][0]['limitation']

def test_saved_context_cannot_be_read_from_another_research(project):
    tools,store,_=project
    result=tools.search_evidence('coating','knowledge',retrieval_mode='lexical')
    other=StudioTools(store,store.create_thread()['id'])
    with pytest.raises(ValueError,match='not been retrieved'):
        other.read_source(result['sources'][0]['id'],context_radius=1)

def test_optional_neighbors_do_not_block_reading_a_saved_online_source(project):
    tools,store,thread=project
    source={'id':'s_online','collection':'papers','title':'A saved paper','excerpt':'Reported condition: measured in broth.',
            'coverage':'abstract','record':{'pmid':'123','abstract':'Reported condition: measured in broth.'}}
    store.save_sources(thread,[source],tools.task_id)
    read=tools.call('read_source',{'source_id':'s_online','context_radius':2})
    assert read['excerpt']==source['excerpt']
    assert read['adjacent_context']['status']=='not_applicable'
    assert 'related_passages' not in read
    assert len(store.snapshot(thread)['sources'])==1

def test_degraded_status_and_no_raw_vector_in_tool_output(project):
    tools,_,_=project
    result=tools.search_evidence('coating','knowledge')
    assert result['retrieval']['status']=='degraded'
    assert result['retrieval']['semantic_unavailable']
    assert 'embedding' not in result['sources'][0].get('record',{})

def test_measurement_filters_reach_new_amp_catalog(project,monkeypatch):
    tools,_,_=project;seen={}
    from amp.datahub import search_service
    class Index:
        def search(self,**kwargs):seen.update(kwargs);return {'records':[],'total':0}
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Index())
    tools.call('search_evidence',{'query':'nisin','collection':'amp','organism':'Listeria','evidence_filter':'mic'})
    assert seen['organism']=='Listeria' and seen['evidence_filter']=='mic' and seen['include_sequence'] is False


def test_a_filter_that_cannot_apply_to_this_collection_is_dropped_not_refused(amp_catalog, project):
    """Regression: one live turn spent four round-trips being refused for passing
    `organism`/`evidence_filter` alongside collection='formulation'/'knowledge'
    and `document_type` alongside a non-knowledge collection. A filter that
    cannot apply narrows nothing, and the organism is already in the query text,
    so the search runs and the receipt names what was dropped.
    """
    tools,_,_=project
    r=tools.search_evidence('Pseudomonas aeruginosa coating','knowledge',retrieval_mode='lexical',
                            organism='Pseudomonas aeruginosa',evidence_filter='mic')
    assert r['sources'], 'the search still has to run'
    repair=' '.join(r['auto_repaired'])
    assert 'organism' in repair and 'evidence_filter' in repair and "collection='amp'" in repair
    assert tools.search_evidence('coating','amp',document_type='paper')['auto_repaired'] == [
        "Dropped document_type='paper' (applies only to collection='knowledge')"]
    assert 'auto_repaired' not in tools.search_evidence('coating','knowledge',document_type='paper',retrieval_mode='lexical')
