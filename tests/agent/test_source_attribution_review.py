from studio.claim_review import multi_source_passages,checked_answer,review_context


def test_shared_paragraph_retains_all_cited_study_ids_without_flagging_it():
 text='Study A used 5% fat; Study B varied salt. [A](source:s_111111111111) [B](source:s_222222222222)\n\nAnother finding [A](source:s_111111111111).'
 assert multi_source_passages(text)==[{'passage':text.split('\n\n')[0],'source_ids':['s_111111111111','s_222222222222']}]
 assert multi_source_passages('Two links to the same source [A](source:s_111111111111) [A](source:s_111111111111)')==[]


def test_review_context_keeps_attribution_passage_and_actual_evidence():
 text='They used 5% fat. [A](source:s_111111111111) [B](source:s_222222222222)'
 class Store:
  def snapshot(self,tid):return {'messages':[],'research_items':[],'attachments':[],
   'sources':[{'id':'s_111111111111','excerpt':'Five percent fat.'},{'id':'s_222222222222','excerpt':'Salt variation.'}]}
 result=review_context(Store(),'qa','chat_answer',{'content':text})
 assert result['multi_source_passages'][0]['passage']==text
 assert [s['excerpt'] for s in result['cited_sources']]==['Five percent fat.','Salt variation.']


def test_corrected_answer_rebuilds_passage_boundaries_before_recheck(monkeypatch):
 original='They used 5% fat. [A](source:s_111111111111) [B](source:s_222222222222)'
 corrected='A used 5% fat. [A](source:s_111111111111)\n\nB varied salt. [B](source:s_222222222222)'
 contexts=[]
 def check(context,config):
  contexts.append(context)
  return {'status':'revise','findings':[{'quote':'They used 5% fat.','kind':'provenance_invention'}],'revised_answer':corrected} if len(contexts)==1 else {'status':'pass','findings':[]}
 monkeypatch.setattr('studio.claim_review.review_claims',check)
 assert checked_answer({'draft':original,'multi_source_passages':multi_source_passages(original)}, {},lambda *args:None)==corrected
 assert contexts[1]['multi_source_passages']==[]
 assert contexts[1]['draft']==corrected


def test_local_correction_preserves_unrelated_measurement_conditions(monkeypatch):
    original='Both studies used 5% fat. [A](source:s_111111111111) [B](source:s_222222222222)\n\nAMP database: the assay pH was not provided. [AMP](source:s_333333333333)'
    seen=[]
    def review(context,config):
        seen.append(context)
        if len(seen)==1:
            return {'status':'revise','findings':[{'kind':'provenance_invention','quote':'Both studies used 5% fat.',
                'replacement':'Only study A reported 5% fat.'}],'revised_answer':'Only study A reported 5% fat.'}
        return {'status':'pass','findings':[]}
    monkeypatch.setattr('studio.claim_review.review_claims',review)
    result=checked_answer({'draft':original}, {},lambda *a:None)
    assert result==original.replace('Both studies used 5% fat.','Only study A reported 5% fat.')
    assert 'assay pH was not provided' in seen[1]['draft']


def test_output_limit_retries_same_evidence_once_with_more_answer_room(monkeypatch):
    from studio.claim_review import review_claims
    import copy
    seen=[]
    def complete(body,config):
        seen.append(copy.deepcopy(body))
        return {'choices':[{'message':{'content':'' if len(seen)==1 else '{"findings":[]}'},'finish_reason':'length' if len(seen)==1 else 'stop'}],
                'usage':{'completion_tokens':8192,'completion_tokens_details':{'reasoning_tokens':8192}}}
    monkeypatch.setattr('studio.claim_review._review_completion',complete)
    result=review_claims({'draft':'A bounded comparison.'},{'model':'gpt-5.4-mini','base_url':'https://test.invalid'})
    assert result['status']=='pass' and len(seen)==2
    assert seen[0]['messages']==seen[1]['messages']
    assert seen[0]['reasoning_effort']==seen[1]['reasoning_effort']=='medium'
    assert seen[0]['max_completion_tokens']==12288 and seen[1]['max_completion_tokens']==16384
    assert result['retry_receipts'][0]['usage']['reasoning_tokens']==8192


def test_repeated_review_truncation_is_bounded(monkeypatch):
    from studio.claim_review import review_claims
    seen=[]
    def complete(body,config):
        seen.append(body)
        return {'choices':[{'message':{'content':''},'finish_reason':'length'}]}
    monkeypatch.setattr('studio.claim_review._review_completion',complete)
    result=review_claims({'draft':'Draft'},{'model':'gpt-5.4-mini','base_url':'https://test.invalid'})
    assert result['status']=='unavailable' and result['failure_reason']=='output_limit'
    assert len(seen)==2 and len(result['retry_receipts'])==1


def test_stop_between_review_attempts_prevents_retry(monkeypatch):
    from studio.claim_review import review_claims
    seen=[];active=[True]
    def complete(body,config):
        seen.append(body);active[0]=False
        return {'choices':[{'message':{'content':''},'finish_reason':'length'}]}
    monkeypatch.setattr('studio.claim_review._review_completion',complete)
    result=review_claims({'draft':'Draft'},{'model':'gpt-5.4-mini','base_url':'https://test.invalid','_active':lambda:active[0]})
    assert result['status']=='unavailable' and len(seen)==1


def test_review_retry_still_obeys_the_per_turn_call_budget(monkeypatch):
    from studio.claim_review import review_claims
    calls=[];reservations=[]
    class Account:
        def reserve_model_request(self):reservations.append(True)
    monkeypatch.setattr('runtime.access.accounts',lambda:Account())
    def complete(body,config):
        calls.append(body)
        return {'choices':[{'message':{'content':''},'finish_reason':'length'}]}
    monkeypatch.setattr('studio.claim_review._review_completion',complete)
    result=review_claims({'draft':'Draft'},{'model':'gpt-5.4-mini','base_url':'https://test.invalid','limited':True,'model_requests':31})
    assert result['status']=='unavailable' and len(calls)==len(reservations)==1
