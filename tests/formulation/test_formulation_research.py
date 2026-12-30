"""Literature-backed formulation research preserves evidence and its limits."""
from types import SimpleNamespace

import pytest
import requests

from runtime.studio_store import StudioStore
from studio.tools import StudioTools, _source
from studio.papers import formulation_study, paper_passages, scoped_paper_query


@pytest.fixture
def research(tmp_path):
    store=StudioStore(tmp_path/'formulation.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Compare formulation ideas','research-request',[])
    store.start(task['id'])
    return store,thread,task['id']


def local_library(monkeypatch):
    from amp.formulation.search_service import FormulationSearchService
    def card(name):
        row={'evidence_id':name,'claim':name+' source excerpt','source_name':name,'evidence_level':'review'}
        return SimpleNamespace(evidence_id=name,as_dict=lambda:row)
    specific=card('Specific material study')
    generic=[card('Generic review '+str(n)) for n in range(10)]
    service=SimpleNamespace(evidence_cards=[specific]+generic,search=lambda *a,**k:[specific],search_context=lambda *a,**k:generic)
    monkeypatch.setattr(FormulationSearchService,'with_seed_evidence',lambda:service)


def test_review_includes_selected_paper_passages_and_prioritizes_specific_library_match(research,monkeypatch):
    store,thread,task=research
    local_library(monkeypatch)
    paper=_source({'title':'Hydrogel comparison','doi':'10.1/example','pmcid':'PMC123','publication_type':'Journal Article','abstract':'Hydrogel retention was compared with free peptide.'},'online_literature')
    paper['coverage']='full_text_excerpts'
    paper['record']['focused_reading']={'passages':[{'section':'Results','text':'Retention was compared with free peptide at pH 7.0.','truncated':False}]}
    store.save_sources(thread,[paper],task)
    result=StudioTools(store,thread,task).call('review_formulation',{'query':'hydrogel retention','application_context':'hydrogel','source_ids':[paper['id']]})
    assert result['linked_source_ids']==[paper['id']]
    comparison=result['study_comparison'][0]
    assert comparison['coverage']=='full_text_excerpts'
    assert comparison['passages'][0]['section']=='Results'
    assert 'pH 7.0' in comparison['passages'][0]['text']
    assert comparison['query_terms_in_text']==['hydrogel','retention']
    assert result['sources'][1]['title']=='Specific material study'
    assert all('record' not in source and 'excerpt' not in source for source in result['sources'])
    saved=store.item(thread,result['id'])['payload']
    assert saved['sources'][0]['record']['focused_reading']['passages']
    assert not store.snapshot(thread)['decisions']


def test_formulation_cannot_import_an_unretrieved_or_other_project_source(research):
    store,thread,task=research
    other=store.create_thread()['id']
    source=_source({'title':'Other project source','abstract':'Some evidence'},'online_literature')
    store.save_sources(other,[source])
    with pytest.raises(ValueError,match='absent from this research'):
        StudioTools(store,thread,task).review_formulation(query='hydrogel',application_context='hydrogel',source_ids=[source['id']])


def test_study_brief_labels_review_metadata_and_does_not_invent_observations():
    source=_source({'title':'Hydrogel delivery review','publication_type':'Review'},'online_literature')
    brief=formulation_study(source,'hydrogel retention')
    assert brief['publication_type']=='Review' and brief['coverage']=='metadata'
    assert brief['passages']==[] and brief['reported_library_tags']['materials']==[]
    assert any('Metadata only' in gap for gap in brief['reading_gaps'])
    assert any('underlying experimental study' in gap for gap in brief['reading_gaps'])
    assert 'retention' not in brief['query_terms_in_text']


def test_full_text_default_retains_methods_and_declares_selected_coverage(research,monkeypatch):
    from amp.tools import literature_mcp
    store,thread,task=research
    source=_source({'title':'Peptide hydrogel paper','pmcid':'PMC123','abstract':'A short abstract.'},'online_literature')
    store.save_sources(thread,[source],task)
    monkeypatch.setattr(literature_mcp,'_get_text',lambda *a,**k:{'text':'<article><body><sec><title>Methods</title><p>The peptide hydrogel release comparison used pH 7.0.</p></sec></body></article>','retrieved_at':'2026-09-11'})
    result=StudioTools(store,thread,task).read_paper_full_text(source['id'])
    assert result['coverage']=='full_text_excerpts'
    assert result['record']['focused_reading']['passages'][0]['section']=='Methods'
    assert 'pH 7.0' in result['excerpt']
    assert 'Only the returned passages' in result['limitation']


def test_full_text_tool_accepts_a_natural_research_question(research,monkeypatch):
    from amp.tools import literature_mcp
    store,thread,task=research
    source=_source({'title':'Carrier comparison','pmcid':'PMC123','abstract':'Study abstract.'},'online_literature')
    store.save_sources(thread,[source],task)
    monkeypatch.setattr(literature_mcp,'_get_text',lambda *a,**k:{'text':'<article><body><sec><title>Methods</title><p>The comparison included a carrier-only control and measured recovery separately.</p></sec></body></article>','retrieved_at':'2026-09-11'})
    focus='Which comparison groups and measurement controls were actually used in this paper? Explain whether recovery was measured separately from activity, and identify the information missing for transferring the findings to a different material and laboratory setup.'
    assert len(focus)>180
    result=StudioTools(store,thread,task).call('read_paper_full_text',{'source_id':source['id'],'focus':focus})
    assert result['coverage']=='full_text_excerpts'
    assert result['record']['focused_reading']['focus']==focus
    assert 'carrier-only control' in result['excerpt']


def test_passage_selection_does_not_let_one_section_hide_relevant_methods():
    discussion=''.join('<p>Hydrogel release peptide retention comparison '+str(n)+'.</p>' for n in range(7))
    xml='<article><body><sec><title>Discussion</title>'+discussion+'</sec><sec><title>Methods</title><p>The hydrogel reference used pH 7.0.</p></sec></body></article>'
    selected=paper_passages(xml,'hydrogel release peptide retention comparison',limit=3)
    assert len(selected)==3
    assert any(p['section']=='Methods' for p in selected)


def test_network_outage_is_not_a_zero_result_claim(research,monkeypatch):
    from amp.tools import literature_mcp
    store,thread,task=research
    def unavailable(*a,**k):
        raise requests.ConnectionError('Unavailable')
    monkeypatch.setattr(literature_mcp,'search_europe_pmc',unavailable)
    result=StudioTools(store,thread,task).search_papers_online('peptide hydrogel','europe_pmc')
    assert result['status']=='unavailable' and result['sources']==[]
    assert 'other provider' in result['note']


def test_europe_pmc_core_publication_types_are_available_to_reader(monkeypatch):
    from amp.tools import literature_mcp
    monkeypatch.setattr(literature_mcp,'_get_json',lambda *a,**k:{'resultList':{'result':[{'id':'123','source':'MED','title':'Carrier review','pubTypeList':{'pubType':['Journal Article','Review']},'abstractText':'A review of peptide carriers.'}]}})
    result=literature_mcp.search_europe_pmc('peptide hydrogel',1)
    assert result[0]['publication_type']=='Journal Article; Review'
    source=_source(result[0],'online_literature')
    assert source['publication_type']=='Journal Article; Review'


@pytest.mark.parametrize('provider,query,expected',[
    ('europe_pmc','antimicrobial peptide hydrogel','TITLE_ABS:(antimicrobial peptide hydrogel)'),
    ('europe_pmc','peptide AND (hydrogel OR chitosan)','TITLE_ABS:(peptide AND (hydrogel OR chitosan))'),
    ('pubmed','antimicrobial peptide hydrogel','antimicrobial[tiab] peptide[tiab] hydrogel[tiab]'),
    ('pubmed','"antimicrobial peptide" AND (hydrogel OR chitosan) NOT review','"antimicrobial peptide"[tiab] AND ( hydrogel[tiab] OR chitosan[tiab] ) NOT review[tiab]'),
])
def test_plain_queries_are_scoped_without_turning_all_words_into_one_phrase(provider,query,expected):
    result=scoped_paper_query(query,provider)
    assert result['effective_query']==expected
    assert result['search_scope']=='title_abstract'


@pytest.mark.parametrize('provider,query',[
    ('europe_pmc','TITLE_ABS:(peptide hydrogel) AND PUB_YEAR:2024'),
    ('europe_pmc','peptide AND FIRST_PDATE:[2010-01-01 TO 2026-09-11]'),
    ('pubmed','peptide[tiab] AND hydrogel[tiab] NOT review[pt]'),
    ('pubmed','"peptide hydrogel"[Title/Abstract:~2]'),
])
def test_explicit_fielded_searches_keep_their_requested_semantics(provider,query):
    for scope in ['title_abstract','all_text']:
        result=scoped_paper_query(query,provider,scope)
        assert result['effective_query']==query
        assert result['search_scope']=='custom_query' and result['requested_search_scope']==scope


def test_an_empty_narrow_search_broadens_once_and_always_says_so(research,monkeypatch):
    """This used to require the caller to broaden, so that an empty title/abstract
    result stayed a precise negative. In practice the agent did not: a live turn sent
    "cystic fibrosis airway antimicrobial peptide Pseudomonas aeruginosa sputum salt",
    got 0 from PubMed, got 0 from Europe PMC, and moved on -- while the same words
    unscoped return 2 and 374, including a paper measuring an antipseudomonal peptide
    in CF sputum. Both providers AND every term of a title/abstract search, so a
    natural phrase narrows to nothing fast.

    The protection that mattered is kept and tested here: the broadening is never
    silent. The result says which scope produced it, what the narrow query was, and
    that the match may sit outside the title and abstract.
    """
    from amp.tools import literature_mcp
    store,thread,task=research
    calls=[]
    monkeypatch.setattr(literature_mcp,'search_europe_pmc',lambda query,**k:calls.append(query) or [])
    tools=StudioTools(store,thread,task)
    narrow=tools.call('search_papers_online',{'query':'peptide hydrogel','provider':'europe_pmc'})
    assert calls==['TITLE_ABS:(peptide hydrogel)','peptide hydrogel']   # Narrow first, then broad. Once.
    assert narrow['status']=='no_results' and 'does not establish absence' in narrow['note']
    assert 'across all indexed fields' in narrow['note']
    assert narrow['scope']=='official_metadata_api'
    assert narrow['search_scope']=='all_text' and narrow['requested_search_scope']=='title_abstract'
    assert narrow['narrow_query_returned_nothing']=='TITLE_ABS:(peptide hydrogel)'
    assert 'may be anywhere in the record' in narrow['scope_note']
    calls.clear()
    broad=tools.call('search_papers_online',{'query':'peptide hydrogel','provider':'europe_pmc','search_scope':'all_text'})
    assert calls==['peptide hydrogel']   # Already broad: nothing to retry.
    assert broad['effective_query']=='peptide hydrogel' and broad['search_scope']=='all_text'
    assert 'narrow_query_returned_nothing' not in broad


def test_scope_is_present_even_when_provider_is_temporarily_unavailable(research,monkeypatch):
    from amp.tools import literature_mcp
    store,thread,task=research
    def unavailable(*args,**kwargs):
        raise requests.Timeout()
    monkeypatch.setattr(literature_mcp,'search_pubmed',unavailable)
    result=StudioTools(store,thread,task).search_papers_online('peptide hydrogel','pubmed')
    assert result['status']=='unavailable'
    assert result['effective_query']=='peptide[tiab] hydrogel[tiab]'
    assert result['search_scope']=='title_abstract'


def test_long_fielded_query_is_rejected_instead_of_silently_truncating_semantics(research):
    store,thread,task=research
    with pytest.raises(ValueError,match='rather than cutting off field syntax'):
        StudioTools(store,thread,task).search_papers_online('TITLE_ABS:('+('hydrogel OR '*35)+'alginate)','europe_pmc')
