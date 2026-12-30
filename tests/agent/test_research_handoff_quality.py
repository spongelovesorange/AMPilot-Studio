import copy
import math
import pytest
from studio.prediction_evidence import prediction_evidence, evidence_summary
from studio.handoff import handoff_review, handoff_markdown
from studio.research import normalize_evaluation_display


def test_unavailable_predictions_are_not_counted_as_model_results():
    payload={'summary':[{'candidate_id':'A','model_count':1}], 'candidates':[{'candidate_id':'A','predictions':[{'model_name':'missing','value':None}]}]}
    result=normalize_evaluation_display(payload)
    assert result['summary'][0]['model_count']==0
    assert result['prediction_evidence']['unavailable_prediction_count']==1
    assert result['prediction_evidence']['selection_basis']=='exploratory_test_panel'
    assert payload['summary'][0]['model_count']==1  # historical record remains untouched


@pytest.mark.parametrize('value',[None,math.nan,math.inf,{},True])
def test_invalid_results_cannot_be_qualified(value):
    p=prediction_evidence({'model_name':'m','value':value,'out_of_domain':False},{'models':[{'model_name':'m','gate_passed':True}]})
    assert p['status']=='unavailable'
    assert p['supports_efficacy_or_safety_ranking'] is False


def test_baseline_execution_and_validation_are_separate():
    p=prediction_evidence({'model_name':'m','value':2.3,'out_of_domain':False},{'models':[{'model_name':'m','gate_passed':False,'blockers':['requires_independent_revalidation']}]})
    assert p['status']=='computed' and p['validation_status']=='exploratory_only'
    assert p['value']==2.3
    assert 'requires_independent_revalidation' in p['validation_blockers']


def fixture():
    linked=[{'kind':'evaluation','payload':{'summary':[{'candidate_id':'A','sequence_sha256':'original','qualified_model_count':0}]}}]
    h={'candidate_ids':['A'],'molecular_form':'Proposed free termini; not adopted','production_route':'chemical_synthesis','formulation':'Compare carriers',
       'experiments':[{'question':'Does the matrix alter the readout?','comparison':'Peptide with and without matrix','controls':['Matrix only','Assay background'], 'readout':'Activity and accessible peptide','interpretation':'If interference accounts for the change, do not infer degradation.','parameters_to_confirm':['Measurement conditions']} ]}
    return linked,h


def test_complete_review_packet_is_not_a_validated_design_and_synthesis_needs_no_dna():
    linked,h=fixture();review=handoff_review({'sources':[]},linked,{},h)
    assert review['status']=='review_packet'
    assert not review['execution_ready'] and not review['experimentally_validated']
    assert not any(c['code']=='candidate_dna' for c in review['checks'])
    assert next(c for c in review['checks'] if c['code']=='predictive_evidence')['status']=='open'
    assert 'Measurement conditions' in handoff_markdown(review)


def test_empty_backbone_cannot_satisfy_recombinant_handoff():
    linked,h=fixture();h['production_route']='recombinant_expression'
    linked.append({'kind':'construct','payload':{'sequence_record':{'length_bp':5661},'sequence_link':{'role':'backbone_reference'}}})
    review=handoff_review({'sources':[]},linked,{},h)
    check=next(c for c in review['checks'] if c['code']=='candidate_dna')
    assert check['status']=='open' and check['owner']=='software'
    assert 'AMP 已插入' in check['finding']


def test_incomplete_brief_can_be_saved_without_another_question():
    linked,h=fixture();h['experiments']=[]
    review=handoff_review({'sources':[]},linked,{},h)
    assert review['status']=='discussion_draft'
    assert any(c['code']=='experiment_brief' and c['status']=='open' for c in review['checks'])


def test_foreign_candidates_sources_and_rejected_scope_are_not_accepted():
    linked,h=fixture();h['candidate_ids']=['OTHER']
    with pytest.raises(ValueError,match='linked evaluations'):handoff_review({'sources':[]},linked,{},h)
    linked,h=fixture();h['experiments'][0]['source_ids']=['s_foreign']
    with pytest.raises(ValueError,match='unknown source'):handoff_review({'sources':[]},linked,{},h)
    linked,h=fixture()
    with pytest.raises(ValueError,match='not_selected'):handoff_review({'sources':[]},linked,{'A':{'status':'not_selected'}},h)


def test_handoff_source_links_escape_authored_markup():
    linked,h=fixture();h['purpose']='[untrusted](https://external.example)';h['experiments'][0]['source_ids']=['s_123456789abc']
    rendered=handoff_markdown(handoff_review({'sources':[{'id':'s_123456789abc'}]},linked,{},h))
    assert '[来源 1](source:s_123456789abc)' in rendered
    assert '\\[untrusted\\]' in rendered


def test_file_read_routes_to_real_evaluation_and_recovery_stays_in_thread(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Evaluate the attached candidates','request',[]);store.start(task['id'])
    store.add_attachment(tid,'test.csv',str(tmp_path/'test.csv'),{'format':'csv','rows':[{'candidate_id':'TEST-A','sequence':'AAAA'}]},'file_original')
    tools=StudioTools(store,tid,task['id'])
    file=tools.read_attachment('file_original')
    assert file['saved_evaluations']==[]
    assert "evaluate_candidates(attachment_id='file_original'" in file['next_action']
    item=store.save_item(tid,task['id'],'evaluation','Actual saved assessment','Saved',{'attachment_id':'file_original'})
    assert tools.read_attachment('file_original')['saved_evaluations'][0]['id']==item['id']
    other=store.create_thread()['id'];other_task,_=store.submit(other,'Private assessment','private',[]);store.start(other_task['id']);store.save_item(other,other_task['id'],'evaluation','Private other assessment','Private',{})
    recovery=tools.recovery_info('read_research_item',{'item_id':'TEST-A'})
    assert [i['id'] for i in recovery['available_analyses']]==[item['id']]
    assert 'evaluate_candidates' in recovery['next_action']


def test_report_handoff_is_rendered_with_real_sources_and_not_mistaken_for_approval(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    from studio.reports import report_html
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Save handoff','report',[]);store.start(task['id'])
    item=store.save_item(tid,task['id'],'evaluation','Actual assessment','Saved',{'summary':[{'candidate_id':'A','length':10,'charge':1.0,'charge_ph':7.4,'sequence_sha256':'original'}],'candidates':[]})
    _,h=fixture()
    result=StudioTools(store,tid,task['id']).call('assemble_research_report',{'title':'实验交接稿','sections':[{'heading':'范围','content':'探索性比较，不是验证结果。'}],'evaluation_id':item['id'],'handoff':h})
    assert result['handoff_review']['execution_ready'] is False
    html=report_html(store,tid,result['artifact_id'])
    assert '实验交接审阅' in html and 'Assay background' in html and 'Measurement conditions' in html


@pytest.mark.parametrize('query',['AMP-6481c3-033 AMP-6481c3-004 original paper','"AMP-6481c3" peptide'])
def test_generated_identifiers_are_not_literature_evidence(query):
    from studio.tools import _public_literature_terms
    with pytest.raises(ValueError,match='local generated identifiers'):_public_literature_terms(query)
    _public_literature_terms('"antimicrobial peptide" surface coating')
    _public_literature_terms('LL-37 hydrogel')


def test_claim_review_fails_closed_on_malformed_or_missing_response(monkeypatch):
    from studio import claim_review as module
    class Response:
        def raise_for_status(self): pass
        def json(self):return {'choices':[{'message':{'content':'{"findings":"not a list"}'}}]}
    monkeypatch.setattr(module,'_review_completion',lambda *a,**kw:Response().json())
    result=module.review_claims({'draft':'fixture'},{'base_url':'http://fixture.invalid','api_key':'fixture','model':'fixture'})
    assert result['status']=='unavailable'


def test_claim_review_has_no_tools_and_returns_specific_corrections(monkeypatch):
    from studio import claim_review as module
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'choices':[{'message':{'content':'{"findings":[{"kind":"biological_overclaim","quote":"safer","correction":"Do not infer safer from the unvalidated baseline.","basis":"Validation failed"}]}'}}]}
    def complete(body,config):
        assert 'tools' not in body
        assert body['stream'] is True
        return Response().json()
    monkeypatch.setattr(module,'_review_completion',complete)
    result=module.review_claims({'draft':'Candidate A is safer.'},{'base_url':'http://fixture.invalid','api_key':'fixture','model':'fixture'})
    assert result['status']=='revise' and 'unvalidated' in result['findings'][0]['correction']


def test_report_recovery_never_instructs_an_ordinary_save(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Full report','report',[]);store.start(task['id'])
    tools=StudioTools(store,tid,task['id'])
    tools.call('update_research_plan',{'objective':'Report','work_items':[],'required_outputs':['illustrated_report']})
    recovery=tools.recovery_info('create_document',{})
    assert recovery['required_tool']=='assemble_research_report'
    assert 'Run any missing requested evaluation/formulation first' in recovery['next_action']
    assert 'call create_document' not in recovery['next_action']


def test_compatible_engine_hides_saves_disallowed_by_active_report_contract(monkeypatch):
    import asyncio,json
    from studio.agent import CompatibleEngine
    from studio.tools import TOOL_SPECS
    count=0
    async def complete(self,client,body,answer,progress,active,config):
        nonlocal count
        count+=1
        if count==1:
            return '',{0:{'id':'plan','type':'function','function':{'name':'update_research_plan','arguments':json.dumps({'objective':'Report','work_items':[],'required_outputs':['illustrated_report']})}}}
        names={t['function']['name'] for t in body['tools']}
        assert 'assemble_research_report' in names and 'read_document' in names
        assert not names & {'create_document','save_document','update_document'}
        return 'Done',{}
    monkeypatch.setattr(CompatibleEngine,'_completion',complete)
    engine=CompatibleEngine()
    asyncio.run(engine._run([],TOOL_SPECS,lambda name,args:{'id':'saved-plan'},lambda *a:None,lambda *a:None,lambda:True,{'model':'fixture'}))
    assert count==2


def test_review_cannot_block_on_a_sentence_it_invented(monkeypatch):
    from studio import claim_review as module
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'choices':[{'message':{'content':'{"findings":[{"kind":"biological_overclaim","quote":"This candidate is safer","correction":"Remove","basis":"Not validated"}]}'}}]}
    monkeypatch.setattr(module,'_review_completion',lambda *a,**kw:Response().json())
    result=module.review_claims({'draft':'This is an exploratory comparison, not an activity ranking.'},{'base_url':'http://fixture.invalid','api_key':'fixture','model':'fixture'})
    assert result['status']=='pass' and result['findings']==[]


def test_unique_report_analysis_is_resolved_without_choosing_between_evaluations(tmp_path):
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Full report','report',[]);store.start(task['id']);tools=StudioTools(store,tid,task['id'])
    tools.update_research_plan('Report',work_items=[],required_outputs=['illustrated_report'])
    one=store.save_item(tid,task['id'],'evaluation','First','First',{'summary':[{'candidate_id':'A'}]})
    args={'handoff':{'candidate_ids':['A']}}
    assert tools.resolve_report_inputs(args)['evaluation_id']==one['id']
    assert 'evaluation_id' not in args
    assert 'evaluation_id' not in tools.resolve_report_inputs({'handoff':{'candidate_ids':['foreign']}})
    store.save_item(tid,task['id'],'evaluation','Second','Second',{'summary':[{'candidate_id':'A'}]})
    assert 'evaluation_id' not in tools.resolve_report_inputs(args)


def test_review_cannot_veto_when_its_own_basis_finds_no_contradiction(monkeypatch):
    from studio import claim_review as module
    class Response:
        def raise_for_status(self):pass
        def json(self):return {'choices':[{'message':{'content':'{"findings":[{"kind":"numeric_contradiction","quote":"12.49","correction":"12.49 for A","basis":"The text already attributes it to A. No contradiction found."}]}'}}]}
    monkeypatch.setattr(module,'_review_completion',lambda *a,**kw:Response().json())
    assert module.review_claims({'draft':'A: 12.49 (exploratory only)'},{'base_url':'http://fixture.invalid','api_key':'fixture','model':'fixture'})['status']=='pass'


def test_saved_receipt_replaces_a_stale_still_saving_answer():
    from studio.agent import report_delivery_reply
    snapshot={'messages':[{'role':'user','text':'请实际保存中文交接稿'}], 'artifacts':[{'id':'artifact_saved','title':'交接稿'}],
              'deliveries':[{'task_id':'current','delivery_kind':'illustrated_report','status':'saved','artifact_id':'artifact_saved','linked_outputs':{'evaluation_id':'eval','sequence_attachment_ids':['map']},'handoff_summary':{'has_experiment_brief':True,'open_checks':[]}}]}
    reply=report_delivery_reply(snapshot,'current')
    assert '(document:artifact_saved)' in reply and '已保存' in reply and '实验比较' in reply
    assert '继续把' not in reply and '请确认' not in reply
    assert report_delivery_reply(snapshot,'another') is None
    snapshot['deliveries'][0]['status']='pending'
    assert report_delivery_reply(snapshot,'current') is None


def test_deferred_candidates_are_still_identified_in_a_comparison_handoff():
    linked,h=fixture();h.pop('candidate_ids')
    review=handoff_review({'sources':[]},linked,{'A':{'status':'deferred'}},h)
    assert review['candidate_ids']==['A']
    assert next(c for c in review['checks'] if c['code']=='candidate_scope')['status']=='recorded'


def test_plan_update_remains_available_without_a_mandatory_result_stage(monkeypatch):
    import asyncio,json
    from studio.agent import CompatibleEngine
    from studio.tools import TOOL_SPECS
    count=0
    async def complete(self,client,body,answer,progress,active,config):
        nonlocal count
        count+=1
        names={t['function']['name'] for t in body['tools']}
        if count==1:
            name='update_research_plan';args={'objective':'Report','work_items':[],'required_outputs':['illustrated_report']}
        elif count==2:
            assert 'update_research_plan' in names
            assert 'assemble_research_report' in names
            name='assemble_research_report';args={'title':'Report'}
        else:
            assert 'update_research_plan' in names
            assert 'update_document' not in names
            return 'Saved',{}
        return '',{0:{'id':str(count),'type':'function','function':{'name':name,'arguments':json.dumps(args)}}}
    monkeypatch.setattr(CompatibleEngine,'_completion',complete)
    asyncio.run(CompatibleEngine()._run([],TOOL_SPECS,lambda name,args:{'id':'saved'},lambda *a:None,lambda *a:None,lambda:True,{'model':'fixture'}))
    assert count==3


def test_a_citation_in_a_handoff_field_stays_clickable_and_an_unretrieved_one_is_refused():
    """Regression: the formulation paragraph of a live report named the two precedent
    coating papers its whole recommendation rested on, and neither was a link -- the
    blanket Markdown escape turned them into bracket text, while the structured
    source_ids in the comparisons right below rendered properly.
    """
    linked,h=fixture()
    h={**h,'formulation':'Keep the plasma + PEG underlayer under the peptide. '
                         '[Site specific immobilization](source:s_d9d2207bd3d1) reports the activity cost.'}
    review=handoff_review({'sources':[{'id':'s_d9d2207bd3d1'}]},linked,{},h)
    assert review['citable_source_ids']==['s_d9d2207bd3d1']
    markdown=handoff_markdown(review)
    assert '[Site specific immobilization](source:s_d9d2207bd3d1)' in markdown
    # Everything around it is still escaped, so a field cannot become markup.
    assert 'plasma \\+ PEG' in markdown
    with pytest.raises(ValueError,match='not retrieved in this research'):
        handoff_review({'sources':[]},linked,{},h)


def test_a_bracket_that_is_not_a_retrieved_citation_stays_inert():
    linked,h=fixture()
    h={**h,'formulation':'See [our internal note](source:s_aaaaaaaaaaaa) and ![banner](x).'}
    with pytest.raises(ValueError,match='not retrieved in this research'):
        handoff_review({'sources':[]},linked,{},h)
    review=handoff_review({'sources':[{'id':'s_aaaaaaaaaaaa'}]},linked,{},h)
    markdown=handoff_markdown(review)
    assert '[our internal note](source:s_aaaaaaaaaaaa)' in markdown
    assert '!\\[banner\\]' in markdown, 'an image is still escaped'


def test_an_answer_that_cites_the_saved_report_keeps_its_substance_and_gains_the_caveats():
    """Regression: asked whether the preservative would destroy the peptides, a live
    turn searched, read ten papers, ran the formulation review and saved a plan -- and
    the researcher's whole reply was "已保存可编辑交接稿", because the deterministic
    receipt replaced the answer. The receipt exists to stop a pre-save "still working"
    line being recycled; an answer citing the document that was just saved cannot be
    one of those.
    """
    from studio.agent import report_delivery_reply, delivered_report_id
    snapshot={'messages':[{'role':'user','text':'BAK 会不会把肽废掉？'}],
              'artifacts':[{'id':'artifact_saved','title':'滴眼液方案'}],
              'deliveries':[{'task_id':'current','delivery_kind':'illustrated_report','status':'saved',
                             'artifact_id':'artifact_saved','linked_outputs':{'evaluation_id':'eval','formulation_id':'form'},
                             'handoff_summary':{'candidate_ids':['AMP-abcdef-012'],'has_experiment_brief':True,
                                                'open_checks':[{'finding':'缺少候选与原始序列的一致性记录'}]}}]}
    assert delivered_report_id(snapshot,'current')=='artifact_saved'
    assert delivered_report_id(snapshot,'another') is None
    tail=report_delivery_reply(snapshot,'current',include_link=False)
    assert '已保存可编辑交接稿' not in tail and '(document:artifact_saved)' not in tail
    assert '尚未经过实验验证' in tail and '缺少候选与原始序列的一致性记录' in tail
    # The linking form is unchanged for the case it was built for.
    assert '(document:artifact_saved)' in report_delivery_reply(snapshot,'current')


def test_a_designed_plasmid_counts_as_candidate_dna():
    """Regression: design_expression_insert saves its assembled plasmid as a GenBank
    attachment carrying its own provenance, not as a construct item, so the handoff
    never saw it. A live round built a 5,790 bp His6-SUMO-TEV vector for
    AMP-c3afdc-012 -- TEV site confirmed by re-translating the backbone's own fusion
    region -- and was told in the same message that no candidate DNA existed and that
    a reference map does not mean the AMP was inserted. It was inserted.
    """
    linked,h=fixture()
    h={**h,'candidate_ids':['A'],'production_route':'recombinant_expression'}
    plain={'sources':[],'attachments':[]}
    check=lambda snap: next(c for c in handoff_review(snap,linked,{},h)['checks'] if c['code']=='candidate_dna')
    assert check(plain)['status']=='open'
    designed={'sources':[],'attachments':[{'id':'file_x','payload':{'format':'genbank',
        'expression_design_provenance':{'parent_candidate_id':'A','route':'recombinant_expression'}}}]}
    assert check(designed)['status']=='recorded'
    assert '计算自校验' in check(designed)['finding']
    # DNA designed for a candidate that is not being handed off does not count.
    other={'sources':[],'attachments':[{'id':'file_y','payload':{'format':'genbank',
        'expression_design_provenance':{'parent_candidate_id':'SOMETHING-ELSE'}}}]}
    assert check(other)['status']=='open'


def test_the_insertion_caveat_is_not_printed_about_a_plasmid_we_designed():
    from studio.agent import report_delivery_reply
    base={'messages':[{'role':'user','text':'请把表达载体也做出来'}],
          'artifacts':[{'id':'artifact_p','title':'表达方案'}],
          'deliveries':[{'task_id':'t','delivery_kind':'illustrated_report','status':'saved','artifact_id':'artifact_p',
                         'linked_outputs':{'sequence_attachment_ids':['file_x']},
                         'handoff_summary':{'candidate_ids':['A'],'open_checks':[]}}]}
    reference={**base,'attachments':[{'id':'file_x','payload':{'format':'genbank'}}]}
    assert '参考地图本身不代表已插入 AMP' in report_delivery_reply(reference,'t')
    built={**base,'attachments':[{'id':'file_x','payload':{'format':'genbank',
        'expression_design_provenance':{'parent_candidate_id':'A'}}}]}
    assert '参考地图本身不代表已插入 AMP' not in report_delivery_reply(built,'t')
