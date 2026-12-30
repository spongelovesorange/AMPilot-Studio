"""Import alignment, exact IP, source fidelity and visible retrieval failures."""
import hashlib,json
import numpy as np
import pytest
from amp.ingestion.import_embedding_corpus import import_corpus
from amp.literature.semantic_corpus import SemanticCorpus, EmbeddingUnavailable
CONFIG={'verified':True,'model':'fixture-embedding','query_prefix':'query: ','document_prefix':'passage: '}
def rows():
    return [
        dict(chunk_id='doi:fixture#0',doc_id='doi:fixture',source='pmc',type='paper',title='Coating evidence',text='Polymer surfaces and peptide attachment.',chunk_index=0,n_chunks=2,doi='10.0000/fixture'),
        dict(chunk_id='doi:fixture#1',doc_id='doi:fixture',source='pmc',type='paper',title='Coating evidence',text='Adjacent assay context and a limitation.',chunk_index=1,n_chunks=2,doi='10.0000/fixture'),
        dict(chunk_id='trial:1#0',doc_id='trial:1',source='trialtrove',type='trial',title='Coating trial',text='Planned endpoints, no completed results.',chunk_index=0,n_chunks=1),
        dict(chunk_id='patent:1#0',doc_id='patent:1',source='google_patent',type='patent',title=None,text='Surface coating patent disclosure.',chunk_index=0,n_chunks=1)]
def prepare(tmp_path,data=None,array=None):
    data=rows() if data is None else data
    array=np.array([[1.00001,0,0,0],[.6,.8,0,0],[0,1,0,0],[0,0,1,0]],dtype='<f4') if array is None else array
    chunks=tmp_path/'chunks.jsonl';vectors=tmp_path/'vectors.npy'
    chunks.write_text(''.join(json.dumps(r)+'\n' for r in data));array.tofile(vectors)
    return chunks,vectors
@pytest.fixture
def corpus(tmp_path):
    chunks,vectors=prepare(tmp_path);root=tmp_path/'index'
    import_corpus(chunks,vectors,root,dimensions=4,embedding=CONFIG)
    return SemanticCorpus(root)
def test_import_preserves_bytes_order_and_missing_metadata(corpus):
    m=corpus.manifest
    assert (m['chunk_count'],m['document_count'],m['missing_title_chunks'])==(4,3,1)
    assert m['normalization_applied'] is False and corpus.vectors[0,0]==np.float32(1.00001)
    assert m['vectors_sha256']==hashlib.sha256((corpus.root/'embeddings.npy').read_bytes()).hexdigest()
    with corpus.connect() as db:
        assert [r[0] for r in db.execute('SELECT chunk_id FROM chunks ORDER BY row_id')]==[r['chunk_id'] for r in rows()]
        r=corpus.public_chunk(db.execute('SELECT * FROM chunks WHERE row_id=4').fetchone())
        assert r['title']=='patent:1' and r['provenance']['original_title'] is None
        assert r['source_type']=='patent' and 'peer-reviewed' in r['limitation']
def test_exact_ip_and_deduplication(corpus):
    v=np.array([1,0,0,0],dtype=np.float32);before=(corpus.root/'embeddings.npy').read_bytes()
    np.testing.assert_array_equal(corpus.inner_products(v),np.array([1.00001,.6,0,0],dtype=np.float32))
    result=corpus.search('unrelated terms',mode='semantic',query_vector=v)
    assert result['retrieval_policy']=='semantic' and result['retrieved_document_count']==1
    assert result['hits'][0]['chunk_id']=='doi:fixture#0'
    assert before==(corpus.root/'embeddings.npy').read_bytes()
def test_hybrid_filter_and_literal_fts(corpus):
    r=corpus.search('coating',kind='trial',query_vector=np.array([0,1,0,0],dtype=np.float32))
    assert r['retrieved_document_count']==1 and {h['type'] for h in r['hits']}=={'trial'}
    assert r['hits'][0]['retrieval']['semantic_document_rank']==1
    assert r['hits'][0]['retrieval']['lexical_document_rank']==1
    assert corpus.search('" OR * NOT :',mode='lexical')['hits']==[]
def test_unavailable_service_has_explicit_lexical_only_status(corpus,monkeypatch):
    monkeypatch.delenv('AMPILOT_EMBEDDING_BASE_URL',raising=False)
    r=corpus.search('coating')
    assert r['status']=='degraded' and r['retrieval_policy']=='lexical' and r['semantic_unavailable'] and r['hits']
    with pytest.raises(EmbeddingUnavailable):corpus.search('coating',mode='semantic')
def test_invalid_query_vectors_never_silently_normalized(corpus):
    for v in (np.ones(4,dtype=np.float32),np.array([1,0]),np.array([np.nan,0,0,0])):
        with pytest.raises(EmbeddingUnavailable):corpus.inner_products(v)
def test_adjacent_context_remains_in_same_document(corpus):
    r=corpus.neighbors('doi:fixture#1',2)
    assert [h['chunk_id'] for h in r]==['doi:fixture#0','doi:fixture#1']
    assert r[0]['text']==rows()[0]['text']
    assert r[0]['text_sha256']==hashlib.sha256(rows()[0]['text'].encode()).hexdigest()
    with pytest.raises(ValueError):corpus.neighbors('unknown')
@pytest.mark.parametrize('defect',['row_count','nonfinite','nonunit','duplicate','missing_chunk','blank_row'])
def test_invalid_import_publishes_nothing(tmp_path,defect):
    data=rows();v=np.eye(4,dtype='<f4')
    if defect=='row_count':v=v[:3]
    if defect=='nonfinite':v[1,0]=np.nan
    if defect=='nonunit':v[1]*=2
    if defect=='duplicate':data[1]['chunk_id']=data[0]['chunk_id']
    if defect=='missing_chunk':data[1]['chunk_index']=0
    chunks,vectors=prepare(tmp_path,data,v)
    if defect=='blank_row':chunks.write_text(chunks.read_text()+'\n')
    with pytest.raises(Exception):import_corpus(chunks,vectors,tmp_path/'index',dimensions=4,embedding=CONFIG)
    assert not (tmp_path/'index').exists() and not list(tmp_path.glob('.import-*'))
def test_corrupted_snapshot_rejected(corpus):
    with (corpus.root/'embeddings.npy').open('r+b') as f:f.write(b'FAIL')
    with pytest.raises(ValueError,match='checksum'):SemanticCorpus(corpus.root)
def test_matching_model_prefix_and_query_cache(corpus,monkeypatch):
    import amp.literature.semantic_corpus as module
    module._QUERY_CACHE.clear();calls=[]
    monkeypatch.setenv('AMPILOT_EMBEDDING_BASE_URL','https://embedding.example.test/v1')
    monkeypatch.setenv('AMPILOT_EMBEDDING_API_KEY','fixture-secret')
    class Client:
        def __init__(self,**kwargs):pass
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def post(self,url,**kwargs):
            calls.append((url,kwargs))
            class Response:
                status_code=200
                def json(self):return {'model':'fixture-embedding','data':[{'embedding':[1,0,0,0]}],'usage':{'total_tokens':5}}
            return Response()
    monkeypatch.setattr(module.httpx,'Client',Client)
    first,_=corpus.embed_query('public coating evidence');second,cached=corpus.embed_query('public coating evidence')
    assert len(calls)==1 and cached['cached']
    assert calls[0][0]=='https://embedding.example.test/v1/embeddings'
    assert calls[0][1]['json']['input']=='query: public coating evidence'
    assert calls[0][1]['json']['model']=='fixture-embedding'
    np.testing.assert_array_equal(first,second)
def test_a_cjk_query_the_keyword_index_cannot_split_is_not_reported_as_hybrid(corpus):
    v=np.array([0,1,0,0],dtype=np.float32)
    zh=corpus.search('未知中文连续短句',query_vector=v)
    assert zh['requested_retrieval']=='hybrid' and zh['retrieval_policy']=='semantic'
    assert zh['hits'] and all(h['retrieval']['lexical_document_rank'] is None for h in zh['hits'])
    assert 'CJK' in zh['keyword_index_note'] and 'Semantic similarity alone' in zh['keyword_index_note']
    # One English term in the same query engages the keyword half, so this one really did fuse
    # two rankings: the downgrade reads what matched, never what alphabet the query was in.
    mixed=corpus.search('抗菌肽 coating',query_vector=v)
    assert mixed['retrieval_policy']=='hybrid' and mixed['keyword_index_note'] is None
    assert any(h['retrieval']['lexical_document_rank'] for h in mixed['hits'])
    # An all-English query that fuses both halves is still hybrid, and says nothing about CJK.
    assert corpus.search('coating',query_vector=v)['keyword_index_note'] is None
def test_an_empty_cjk_result_says_why_instead_of_returning_nothing(corpus):
    # Keyword-only mode cannot rank a CJK phrase at all. Without the note this is a bare
    # empty list, the one failure a reader has no way to tell from "no such evidence exists".
    r=corpus.search('未知中文连续短句',mode='lexical')
    assert r['hits']==[] and r['retrieval_policy']=='lexical'
    assert 'Nothing else ranked them' in r['keyword_index_note']
def test_the_corpus_tool_sends_the_model_to_english_not_multilingual(corpus):
    # The query language is set only by this description, and a Chinese query measurably loses
    # the keyword half plus ~0.08 inner product. A promise of multilingual search invites that.
    from studio.tools import TOOL_SPECS
    spec=next(t for t in TOOL_SPECS if t['name']=='search_evidence')['description']
    assert 'multilingual' not in spec.lower() and 'English even in a Chinese thread' in spec


def test_bilingual_expansion_recalls_english_chunks_and_records_the_rewrite(corpus):
    zh = corpus.search('抗菌肽涂层', mode='lexical')
    en = corpus.search('coating', mode='lexical')
    mixed = corpus.search('涂层 coating', mode='lexical')
    assert zh['hits'] and en['hits'] and mixed['hits']
    assert zh['lexical_query_expansions']['涂层'] == 'coating'
    assert {h['doc_id'] for h in zh['hits']} == {h['doc_id'] for h in en['hits']}


def test_known_cjk_terms_expand_into_the_english_keyword_index(corpus):
    result=corpus.search('抗菌肽涂层的高盐稳定性',query_vector=np.array([0,1,0,0],dtype=np.float32))
    assert result['requested_retrieval']=='hybrid' and result['retrieval_policy']=='hybrid'
    assert result['lexical_query_expansions']=={'抗菌肽':'antimicrobial peptide','涂层':'coating','高盐':'salt'}
    assert any(hit['retrieval']['lexical_document_rank'] for hit in result['hits'])
    assert result['keyword_index_note'] is None
