"""Repeated imports are source contexts, not independent scientific papers."""
import copy
from types import SimpleNamespace

from runtime.studio_store import StudioStore
from studio.evidence_groups import group_evidence_sources, normalize_source_coverage
from studio.research import review_formulation


def source(ident,doi,context,title='A hydrated matrix and peptide comparison'):
    return {'id':ident,'collection':'formulation','title':title,'doi':doi,'coverage':'excerpt',
        'excerpt':'A reported comparison in a hydrated matrix.',
        'record':{'evidence_id':'row-'+ident,'paper_title':title,'doi':doi,
            'assay_context':context,'environment_contexts':[context],'carrier_or_matrix_terms':['matrix']}}


def test_publication_group_keeps_different_conditions_and_all_original_ids():
    sources=[source('s1','10.1000/one','pH 6'),source('s2','https://doi.org/10.1000/ONE','pH 7')]
    before=copy.deepcopy(sources)
    grouped=group_evidence_sources(sources)
    assert len(grouped)==1
    group=grouped[0]['paper_group']
    assert group['publication_count']==1 and group['record_count']==2
    assert group['source_ids']==['s1','s2']
    assert group['record_ids']==['row-s1','row-s2']
    assert {r['assay_context'] for r in group['studies']}=={'pH 6','pH 7'}
    assert sources==before


def test_conflicting_identifiers_do_not_merge_despite_similar_titles_or_bridging_record():
    first=source('s1','10.1000/one','pH 6')
    first['pmid']='123'
    bridge=source('s2','','pH 7')
    bridge['pmid']='123'
    different=source('s3','10.1000/two','pH 8',title='A hydrated matrix and peptide comparison II')
    different['pmid']='123'
    grouped=group_evidence_sources([first,bridge,different])
    assert len(grouped)==2
    assert grouped[0]['paper_group']['source_ids']==['s1','s2']
    assert grouped[1]['paper_group']['source_ids']==['s3']


def test_coverage_is_content_based_and_full_text_representative_keeps_other_contexts():
    title_only=source('s1','10.1000/one','title import')
    title_only['excerpt']=title_only['title']+'.'
    title_only['record']['abstract_available']=True
    view=normalize_source_coverage(title_only)
    assert view['coverage']=='metadata' and not view['excerpt']
    knowledge=source('s2','10.1000/one','knowledge tag')
    knowledge['collection']='knowledge'
    assert normalize_source_coverage(knowledge)['coverage']=='knowledge_summary'
    full=source('s3','10.1000/one','actual article passage')
    full['coverage']='full_text_excerpts'
    grouped=group_evidence_sources([title_only,knowledge,full])
    assert grouped[0]['id']=='s3'
    assert grouped[0]['coverage']=='full_text_excerpts'
    assert grouped[0]['paper_group']['record_count']==3
    chinese={'id':'zh','title':'肽水凝胶研究','excerpt':'研究比较了不同凝胶的释放情况。','coverage':'abstract','collection':'online_literature'}
    assert normalize_source_coverage(chinese)['coverage']=='abstract'


def test_review_search_budget_is_for_publications_and_preserves_all_indexed_rows(tmp_path,monkeypatch):
    from amp.formulation.search_service import FormulationSearchService
    store=StudioStore(tmp_path/'papers.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Compare formulation evidence','request',[])
    store.start(task['id'])
    cards=[]
    for i in range(12):
        row={'evidence_id':'fixture-'+str(i),'doi':'10.1000/repeated' if i<11 else '10.1000/other',
            'paper_title':'Repeated primary paper' if i<11 else 'A different primary paper',
            'claim':'Indexed matrix comparison','evidence_snippet':'A reported matrix comparison.',
            'assay_context':'condition '+str(i),'evidence_level':'primary_report'}
        cards.append(SimpleNamespace(evidence_id=row['evidence_id'],as_dict=lambda row=row:row))
    service=SimpleNamespace(evidence_cards=cards,search=lambda query,limit:cards[:limit],search_context=lambda query,limit:cards[:limit])
    monkeypatch.setattr(FormulationSearchService,'with_seed_evidence',lambda:service)
    result=review_formulation(store,thread,task['id'],query='hydrated matrix',application_context='material')
    assert len(result['sources'])==2
    assert result['evidence_counting']['indexed_records']==12
    first=result['sources'][0]['paper_group']
    assert first['publication_count']==1 and first['record_count']==11
    assert {r['assay_context'] for r in first['studies']}=={'condition '+str(i) for i in range(11)}
    assert len(store.snapshot(thread)['sources'])==12
    from studio.tools import StudioTools
    tools=StudioTools(store,thread,task['id'])
    search=tools.search_evidence('hydrated matrix','formulation',limit=2)
    assert len(search['sources'])==2
    assert search['evidence_counting']['identified_publications']==2
    group=search['sources'][0]['paper_group']
    assert group['record_count']==11 and group['studies_truncated']
    full=tools.read_source(search['sources'][0]['id'])
    assert len(full['paper_group']['studies'])==11


def test_knowledge_hits_share_a_paper_but_retain_separate_index_contexts(tmp_path,monkeypatch):
    """Five passages from one paper collapse into one source, keeping their contexts.

    The stub belongs on the branch actually taken. search_evidence only falls back to
    knowledge_corpus.search_amp_corpus when no embedding corpus is installed, so
    stubbing that ran the real 213,846-chunk index on any machine that has one and
    compared two unrelated papers against an expectation of one.
    """
    from amp.literature import semantic_corpus
    from studio.tools import StudioTools
    store=StudioStore(tmp_path/'knowledge.sqlite')
    thread=store.create_thread()['id']
    hits=[{'chunk_id':'k'+str(i),'title':'Indexed material context '+str(i),
        'source_url':'https://pubmed.ncbi.nlm.nih.gov/123456/',
        'text':'An index summary for condition '+str(i),'assay_context':'condition '+str(i),
        'evidence_snippet':'An index summary for condition '+str(i),
        'evidence_level':'knowledge_context',
        'limitation':'Knowledge entry; trace to its original source before using it as experimental evidence.'} for i in range(5)]
    found={'hits':hits,'hit_count':5,'status':'ready'}
    monkeypatch.setattr(semantic_corpus,'corpus_configured',lambda:True)
    monkeypatch.setattr(semantic_corpus,'get_corpus',
                        lambda:type('Corpus',(),{'search':lambda self,*a,**k:found})())
    tools=StudioTools(store,thread)
    result=tools.search_evidence('matrix','knowledge',limit=2)
    assert len(result['sources'])==1
    first=result['sources'][0]
    assert first['coverage']=='knowledge_summary'
    assert first['paper_group']['record_count']==5
    full=tools.read_source(first['id'])
    assert {r['assay_context'] for r in full['paper_group']['studies']}=={'condition '+str(i) for i in range(5)}
