import pytest
from studio.numeric_evidence import count_scale_findings
from studio.claim_review import review_claims,checked_answer

SOURCE='At 20 days, populations were less than controls; log(10) 5(.)8 vs 7(.)2 cfu cm(-2) respectively.'

def context(text,excerpt=SOURCE):
 return {'save_tool':'chat_answer','draft':text+' [Study](source:s_0123456789ab)',
         'cited_sources':[{'id':'s_0123456789ab','excerpt':excerpt}]}

def test_actual_live_answer_omitted_log_scale_is_corrected_before_model_review(monkeypatch):
 ctx=context('4°C 储存后 2 天内初始下降约 2 log，20 天后为 5.8 vs 7.2 cfu/cm²。')
 def forbidden(*a):raise AssertionError('Known contradiction should be caught before a model call')
 monkeypatch.setattr('studio.claim_review._review_completion',forbidden)
 r=review_claims(ctx,{})
 assert r['status']=='revise' and r['method']=='cited_count_scale_check'
 assert r['findings'][0]['quote']=='5.8 vs 7.2 cfu/cm²'
 assert '5.8 vs 7.2 log₁₀(cfu/cm²)' in r['revised_answer']
 assert r['findings'][0]['quote'] in ctx['draft']

@pytest.mark.parametrize('text',[
 'At day 20: log10 5.8 vs 7.2 CFU/cm².',
 'At day 20: 5.8 vs 7.2 log₁₀(CFU/cm²).',
 '20 天的对数菌落数为 5.8 vs 7.2 CFU/cm²。',
 'At day 20: 5.8 vs 7.2 CFU/mL.',
 'At day 20: 5.8 vs 7.3 CFU/cm².',
])
def test_explicit_scale_or_different_measurement_does_not_trigger(text):
 assert not count_scale_findings(context(text))

def test_uncited_log_source_cannot_change_a_measurement():
 ctx=context('5.8 vs 7.2 CFU/cm².')
 ctx['draft']=ctx['draft'].replace('s_0123456789ab','s_abcdef012345')
 assert not count_scale_findings(ctx)

def test_linear_measurement_remains_linear():
    assert not count_scale_findings(context('5.8 vs 7.2 CFU/cm².','Counts were 5.8 vs 7.2 CFU/cm².'))

def test_log_reduction_elsewhere_in_source_does_not_relabel_linear_counts():
    assert not count_scale_findings(context('5.8 vs 7.2 CFU/cm².','After a 2 log10 reduction counts were 5.8 vs 7.2 CFU/cm².'))

def test_ambiguous_repeated_quote_is_left_for_scientific_review():
 assert not count_scale_findings(context('5.8 vs 7.2 CFU/cm².\n\nAnother group: 5.8 vs 7.2 CFU/cm².'))

def test_corrected_answer_is_still_reviewed_and_published_only_after_pass(monkeypatch):
 seen=[]
 def model(body,config):
  seen.append(body)
  return {'choices':[{'message':{'content':'{"findings":[]}'},'finish_reason':'stop'}]}
 monkeypatch.setattr('studio.claim_review._review_completion',model)
 events=[]
 final=checked_answer(context('5.8 vs 7.2 CFU/cm².'),{'model':'test','base_url':'https://test.invalid'},lambda kind,data:events.append(data))
 assert 'log₁₀(CFU/cm²)' in final
 assert [e['status'] for e in events]==['revise','pass'] and len(seen)==1
