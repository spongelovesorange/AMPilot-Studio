"""Regression for the food-contact report failure; provider calls are mocked."""
import json
from runtime.studio_store import StudioStore
from studio.agent import StudioRunner
from studio.claim_review import correct_report_claims, review_context, known_reference_ids
from studio.tools import StudioTools
from test_runtime import Stream, event, provider


def tool(name,args,ident='save'):
    return Stream([(0,event({'tool_calls':[{'index':0,'id':ident,'function':{'name':name,'arguments':json.dumps(args)}}]}))])


def response(text):return Stream([(0,event({'content':text}))])


def configured(monkeypatch,streams):
    import studio.agent as module
    requests=provider(monkeypatch,streams)
    monkeypatch.setattr(module,'model_config',lambda:{'model':'gpt-5.4-mini','allowed_models':['gpt-5.4-mini'],'base_url':'https://provider.invalid/v1','api_key':'fixture'})
    return requests


def test_invalid_parameter_never_spends_review_and_valid_retry_saves(tmp_path,monkeypatch):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Save the report.','invalid-note',[])
    args={'title':'Draft','sections':[{'heading':'Scope','content':'A comparison is proposed; no biological validation is claimed.'}]}
    # A field with no home at all. A top-level note is relocated into the last section
    # now rather than refused, so it no longer demonstrates the point this test makes.
    streams=[tool('assemble_research_report',{**args,'unknown_field':'do not send this'}),tool('assemble_research_report',args,'valid'),response('{"findings":[]}'),response('The report is saved.')]
    requests=configured(monkeypatch,streams);StudioRunner(store).run(tid,task['id'],'compatible');snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status']=='completed'
    assert len(snapshot['artifacts'])==1
    assert len(requests)==4
    assert 'tools' in requests[1] and 'tools' not in requests[2]
    result=json.loads(next(m['content'] for m in requests[1]['messages'] if m['role']=='tool'))
    assert 'Invalid tool arguments' in result['error']
    assert len([e for e in store.events(tid,0,100) if e['kind']=='quality.review'])==1


def test_unknown_reference_fails_before_paid_review(tmp_path,monkeypatch):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Save the note.','unknown-source',[])
    streams=[tool('assemble_research_report',{'title':'Draft','sections':[{'heading':'Claim','content':'See [study](source:s_123456789abc).'}]}),response('The source is missing; the draft was not saved.')]
    requests=configured(monkeypatch,streams);StudioRunner(store).run(tid,task['id'],'compatible')
    assert len(requests)==2 and all('tools' in r for r in requests)
    assert not store.snapshot(tid)['artifacts']
    assert 'not retrieved' in json.loads(next(m['content'] for m in requests[1]['messages'] if m['role']=='tool'))['error']


def test_exact_correction_is_rechecked_and_only_final_report_saved(tmp_path,monkeypatch):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Save a proposal.','correct-report',[])
    args={'title':'Review','sections':[{'heading':'Scope','content':'Keep these results. This route is best for every plastic. Compare alternatives.'}]}
    finding={'kind':'applicability_overclaim','quote':'This route is best for every plastic.','correction':'Limit the substrate claim.','replacement':'This route is a proposed comparison for the intended plastic.','basis':'No universal substrate comparison is available.'}
    streams=[tool('assemble_research_report',args),response(json.dumps({'findings':[finding]})),response('{"findings":[]}'),response('The revised proposal is saved.')]
    requests=configured(monkeypatch,streams);StudioRunner(store).run(tid,task['id'],'compatible');snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status']=='completed' and len(snapshot['artifacts'])==1
    assert 'This route is best' not in snapshot['artifacts'][0]['content']
    assert 'Keep these results.' in snapshot['artifacts'][0]['content'] and 'Compare alternatives.' in snapshot['artifacts'][0]['content']
    assert finding['replacement'] in review_packet(requests[2])['draft']
    assert len(requests)==4  # No main-model rewrite between review attempts.
    drafts=[e for e in store.events(tid,0,100) if e['kind']=='report.draft']
    assert drafts[-1]['data']['arguments']['sections'][0]['content'].endswith('Compare alternatives.')
    assert finding['replacement'] in drafts[-1]['data']['arguments']['sections'][0]['content']


def test_patch_cannot_change_structured_ids_or_add_sources():
    original={'artifact_id':'source:s_123456789abc','sections':[{'heading':'ID','content':'Unproven efficacy.'}],'handoff':{'candidate_ids':['AMP-abcdef-001'],'quantity':12}}
    assert correct_report_claims(original,[{'quote':'Unproven efficacy.','replacement':'See source:s_000000000001.'}]) is None
    assert correct_report_claims(original,[{'quote':'AMP-abcdef-001','replacement':'AMP-abcdef-002'}]) is None
    corrected=correct_report_claims(original,[{'quote':'Unproven efficacy.','replacement':'Efficacy remains unmeasured.'}])
    assert corrected['handoff']==original['handoff'] and corrected['artifact_id']==original['artifact_id']
    assert original['sections'][0]['content']=='Unproven efficacy.'


def test_patch_may_cite_a_source_real_elsewhere_in_this_research_but_never_an_unknown_one():
    """Regression for the correction deadlock: a finding that needs a citation for
    evidence the agent already retrieved this turn (but had not yet threaded into
    the draft's own citation markup) must be fixable without inventing an ID and
    without being forced into an endless 'do not re-search' retry loop.
    """
    original={'sections':[{'heading':'Lead','content':'Unproven efficacy.'}]}
    known={'source:s_000000000001','AMP-abcdef-009'}
    corrected=correct_report_claims(original,[{'quote':'Unproven efficacy.','replacement':'See [a study](source:s_000000000001).'}],known_refs=known)
    assert corrected is not None and corrected['sections'][0]['content']=='See [a study](source:s_000000000001).'
    corrected=correct_report_claims(original,[{'quote':'Unproven efficacy.','replacement':'Compare AMP-abcdef-009.'}],known_refs=known)
    assert corrected is not None and corrected['sections'][0]['content']=='Compare AMP-abcdef-009.'
    # An ID absent from both the draft and the real inventory is still refused.
    assert correct_report_claims(original,[{'quote':'Unproven efficacy.','replacement':'See [a study](source:s_000000000002).'}],known_refs=known) is None


def test_known_reference_ids_covers_sources_documents_and_generated_candidates():
    snapshot={'sources':[{'id':'s_000000000001'}],
              'artifacts':[{'id':'artifact_'+'1'*20}],
              'research_items':[{'id':'i1','kind':'evaluation','summary':[{'candidate_id':'AMP-abcdef-003'}]}]}
    refs=known_reference_ids(snapshot)
    assert refs=={'source:s_000000000001','document:artifact_'+'1'*20,'AMP-abcdef-003'}


def test_review_keeps_all_citations_and_last_report_claim():
    sources=[{'id':f's_{i:012x}','title':str(i),'excerpt':f'Evidence {i}'} for i in range(11)]
    class Store:
        def snapshot(self,tid):return {'research_items':[],'attachments':[],'messages':[],'sources':sources}
    content='Bounded proposal. '*2100+'\n'+''.join('source:'+s['id']+' ' for s in sources)+'End-of-report claim.'
    context=review_context(Store(),'fixture','assemble_research_report',{'sections':[{'heading':'Scope','content':content}]})
    assert len(context['cited_sources'])==11 and context['draft'].endswith('End-of-report claim.')


def test_recovery_reuses_latest_corrected_draft_and_does_not_revive_after_success(tmp_path):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id']
    failed,_=store.submit(tid,'食品接触','first',[]);store.start(failed['id'])
    original={'title':'First draft','sections':[{'heading':'Scope','content':'Original assertion.'}],'_note':'schema typo'}
    corrected={**original,'sections':[{'heading':'Scope','content':'Corrected assertion.'}]}
    store.emit(tid,failed['id'],'tool.started',{'name':'assemble_research_report','arguments':original})
    store.emit(tid,failed['id'],'report.draft',{'name':'assemble_research_report','arguments':corrected})
    store.finish(tid,failed['id'],'failed','Review unavailable')
    captured=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):captured.append(messages);answer('A narrow reply.',True)
    resumed,_=store.submit(tid,'What was saved?','second',[]);StudioRunner(store,engine_factory=Engine).run(tid,resumed['id'])
    context='\n'.join(m['content'] for m in captured[-1])
    assert 'Corrected assertion.' in context and 'removed_invalid_fields' in context
    next_task,_=store.submit(tid,'Thanks.','third',[]);StudioRunner(store,engine_factory=Engine).run(tid,next_task['id'])
    context='\n'.join(m['content'] for m in captured[-1])
    assert 'recoverable_report_draft' not in context


def test_review_has_structured_catalog_measurements_without_raw_library_payload():
    class Store:
        def snapshot(self,tid):
            return {'research_items':[],'attachments':[],'messages':[],'sources':[{'id':'s_123456789abc','record':{'bioactivity':[{'value':2,'censor':'>','original_unit':'µM'}],'canonical_sequence':'ACD','catalog_detail':{'raw':['entire original record']},'source_attribution':[{'source_url':'https://example.org/primary'}]}}]}
    context=review_context(Store(),'fixture','assemble_research_report',{'sections':[{'heading':'Record','content':'[Reference](source:s_123456789abc)'}]})
    record=context['cited_sources'][0]['record_evidence']
    assert record['bioactivity'][0]['censor']=='>'
    assert 'canonical_sequence' not in record and 'catalog_detail' not in record


def test_review_includes_sources_cited_only_in_structured_experiment_plan():
    sources=[{'id':f's_{i:012x}','title':str(i),'excerpt':f'Saved evidence {i}'} for i in range(4)]
    class Store:
        def snapshot(self,tid):return {'research_items':[],'attachments':[],'messages':[],'sources':sources}
    args={'sections':[{'heading':'Scope','content':'[Study](source:s_000000000000)'}],
          'handoff':{'experiments':[{'source_ids':['s_000000000001','s_000000000000']},
                                    {'source_id':'s_000000000002'}]}}
    context=review_context(Store(),'fixture','assemble_research_report',args)
    assert [s['id'] for s in context['cited_sources']]==[s['id'] for s in sources[:3]]
    assert context['cited_sources'][1]['excerpt']=='Saved evidence 1'


def test_truncated_review_is_not_a_pass_and_keeps_usage_without_provider_text(monkeypatch):
    from studio import claim_review as module
    monkeypatch.setattr(module,'_review_completion',lambda *_:{'choices':[{'finish_reason':'length','message':{'content':'private incomplete provider output'}}],
                                                             'usage':{'completion_tokens':8192}})
    result=module.review_claims({'save_tool':'assemble_research_report','draft':'A draft.'},
                                {'model':'gpt-5.4-mini','base_url':'https://provider.invalid','api_key':'private'})
    assert result['status']=='unavailable' and result['failure_reason']=='output_limit'
    assert result['usage']['completion_tokens']==8192
    assert 'private' not in json.dumps(result)


def test_delivery_review_reads_linked_report_before_judging_abbreviated_candidate_ids():
    candidates=[{'candidate_id':f'AMP-abcdef-{i:03d}','length':12} for i in (1,9,15,16)]
    class Store:
        def snapshot(self,tid):return {'research_items':[{'id':'eval','kind':'evaluation'}],
            'attachments':[],'messages':[],'sources':[{'id':'s_000000000001','excerpt':'Saved study.'}],
            'artifacts':[{'id':'artifact_'+'1'*20,'title':'Saved panel','version':2,
                          'content':'AMP-abcdef-016, AMP-abcdef-015, AMP-abcdef-009; backup AMP-abcdef-001. [Study](source:s_000000000001)'},
                         {'id':'artifact_'+'2'*20,'content':'Unrelated private note.'}]}
        def item(self,tid,ident):return {'payload':{'summary':candidates,'candidates':[]}}
    ctx=review_context(Store(),'fixture','chat_answer',{'content':'Report [panel](document:artifact_'+'1'*20+'): AMP-abcdef-016 / 015 / 009; backup AMP-abcdef-001.'})
    assert [r['candidate_id'] for r in ctx['evaluation_evidence'][0]['summary']]==[r['candidate_id'] for r in candidates]
    assert len(ctx['referenced_documents'])==1 and ctx['referenced_documents'][0]['version']==2
    assert ctx['cited_sources'][0]['id']=='s_000000000001'


def test_answer_correction_can_expand_saved_document_ids_but_cannot_invent_them(monkeypatch):
    import pytest
    from studio import claim_review as module
    context={'draft':'Compare AMP-abcdef-016 / 015.',
             'referenced_documents':[{'content':'Compare AMP-abcdef-016 and AMP-abcdef-015.'}]}
    corrected='Compare AMP-abcdef-016 and AMP-abcdef-015.'
    responses=iter([{'status':'revise','revised_answer':corrected},{'status':'pass'}])
    monkeypatch.setattr(module,'review_claims',lambda *_:next(responses))
    assert module.checked_answer(context,{},lambda *_:None)==corrected
    monkeypatch.setattr(module,'review_claims',lambda *_:{'status':'revise','revised_answer':'Choose AMP-abcdef-999.'})
    with pytest.raises(RuntimeError,match='grounded correction'):
        module.checked_answer(context,{},lambda *_:None)


def test_section_note_aliases_are_preserved_in_review_not_silently_dropped(tmp_path,monkeypatch):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'Save the bounded report.','note-alias',[])
    args={'title':'Scope','sections':[{'heading':'Plan','content':'Compare the routes.','_note':'A proposal, not a user decision.'},{'heading':'Evidence','content':'Calculations are exploratory.','notes':'Activity is unmeasured.'}]}
    streams=[tool('assemble_research_report',args),response('{"findings":[]}'),response('Saved.')]
    requests=configured(monkeypatch,streams);StudioRunner(store).run(tid,task['id'],'compatible')
    snapshot=store.snapshot(tid);assert snapshot['tasks'][-1]['status']=='completed' and len(snapshot['artifacts'])==1
    reviewed=review_packet(requests[1])['draft']
    assert 'A proposal, not a user decision.' in reviewed and 'Activity is unmeasured.' in reviewed
    assert 'A proposal, not a user decision.' in snapshot['artifacts'][0]['content']
    normalized=StudioTools.normalize_arguments('assemble_research_report',args)
    assert StudioTools.normalize_arguments('assemble_research_report',normalized)==normalized
    assert '_note' in args['sections'][0]


def test_subheading_and_detail_aliases_are_folded_into_content_not_rejected():
    """Regression: a real session had the provider send subheading/detail
    alongside heading/content, which the schema (additionalProperties:false)
    correctly rejects as unknown fields -- but the fix is to fold them into
    reviewed prose like the existing note aliases, not to keep failing.
    """
    args={'title':'T','sections':[{'heading':'Plan','content':'Compare the routes.','subheading':'Scope for this phase','detail':'Applies only to the release scenario.'}]}
    normalized=StudioTools.normalize_arguments('assemble_research_report',args)
    section=normalized['sections'][0]
    assert 'subheading' not in section and 'detail' not in section
    assert section['content'].startswith('Scope for this phase')
    assert section['content'].endswith('Applies only to the release scenario.')
    assert 'Compare the routes.' in section['content']
    StudioTools.validate_arguments('assemble_research_report',normalized)  # must now pass schema validation
    assert 'subheading' in args['sections'][0]  # the original argument dict is untouched


def test_failed_extra_chat_review_does_not_hide_an_already_reviewed_saved_report(tmp_path,monkeypatch):
    store=StudioStore(tmp_path/'qa.sqlite');tid=store.create_thread()['id'];task,_=store.submit(tid,'保存食品接触讨论稿。','receipt-fallback',[])
    args={'title':'食品接触讨论稿','sections':[{'heading':'范围','content':'比较方案，暂未完成实验验证。'}]}
    unreviewed='Do not publish this unchecked summary. '*25+' (source:s_123456789abc)'
    streams=[tool('assemble_research_report',args),response('{"findings":[]}'),response(unreviewed),response('{"findings":"invalid"}')]
    configured(monkeypatch,streams);StudioRunner(store).run(tid,task['id'],'compatible');snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status']=='completed' and len(snapshot['artifacts'])==1
    reply=next(m['text'] for m in reversed(snapshot['messages']) if m['role']=='assistant')
    assert 'document:'+snapshot['artifacts'][0]['id'] in reply
    assert '已保存可编辑交接稿' in reply and 'unchecked' not in reply
    assert any(e['kind']=='answer.receipt_fallback' for e in store.events(tid,0,100))


def test_review_sees_saved_neighbors_without_cross_paper_or_snapshot_pooling():
    def source(i,doc,sha,text):
        return {'id':f's_{i:012x}','excerpt':text,'provenance':{'kind':'user_supplied_embedding_corpus','doc_id':doc,'snapshot_sha256':sha,'chunk_index':i}}
    sources=[source(1,'paper-a','snapshot','Covalent attachment.'),source(2,'paper-a','snapshot','No detected release over the reported interval.'),source(3,'paper-b','snapshot','Different paper.'),source(4,'paper-a','other-snapshot','Other version.')]
    class Store:
        def snapshot(self,tid):return {'sources':sources,'messages':[],'attachments':[],'research_items':[]}
    context=review_context(Store(),'fixture','assemble_research_report',{'sections':[{'heading':'Evidence','content':'[Study](source:s_000000000001)'}]})
    assert len(context['cited_sources'])==1
    related=context['cited_sources'][0]['saved_same_document_passages']
    assert [s['id'] for s in related]==['s_000000000002']
    assert related[0]['provenance']['doc_id']=='paper-a'
    assert 'No detected release' in related[0]['excerpt']


def test_content_notes_preserves_qualifications_and_rejects_objects():
    import pytest
    args={'title':'Draft','sections':[{'heading':'Scope','content':'Compare routes.','content_notes':'Migration preference is unresolved.'}]}
    normal=StudioTools.normalize_arguments('assemble_research_report',args)
    StudioTools.validate_arguments('assemble_research_report',normal)
    assert 'Migration preference is unresolved.' in normal['sections'][0]['content']
    args['sections'][0]['content_notes']={'unrecognized':'object'}
    with pytest.raises(ValueError):StudioTools.validate_arguments('assemble_research_report',StudioTools.normalize_arguments('assemble_research_report',args))


def test_review_sees_the_residue_counts_and_cleavage_sites_it_would_otherwise_call_invented():
    """Regression: a live turn wrote "no Cys" and "4 trypsin-like sites" about a
    candidate whose saved evaluation holds cys_count 0 and four basic-residue
    cleavage sites. Both were right; the review called both inventions because the
    packet carried predictions only. Two rounds went on false findings and the whole
    turn -- sixteen candidates read, three chosen to synthesise -- failed.
    """
    candidate={'candidate_id':'AMP-abcdef-001','predictions':[{'endpoint':'mic_uM','value':8.0,'model_card':'drop me'}],
        'local_profiles':{'deterministic_profile':{'sequence_length':15,'cys_count':0,'basic_residue_count':4,
            'residue_counts':{'K':4,'V':4},'lys_arg_count':4,'certainty_level':'input_deterministic',
            'sequence_hash':'sha256:deadbeef'}},
        'dossier':{'candidate_dossier':{'metric_sections':{'rule_based_cleavage_map':{
            'limitation':'Rule-based sequence sites; not a measured proteolysis rate.',
            'sites':[{'position':p,'residue':'K','rule':'basic_residue_site'} for p in (4,10,11,14)]}}}}}
    class Store:
        def snapshot(self,tid):return {'research_items':[{'id':'eval','kind':'evaluation','version':1}],
            'attachments':[],'messages':[],'sources':[],'artifacts':[]}
        def item(self,tid,ident):return {'payload':{'summary':[{'candidate_id':'AMP-abcdef-001','length':15}],
                                                   'candidates':[candidate]}}
    ctx=review_context(Store(),'fixture','chat_answer',{'content':'AMP-abcdef-001 has no Cys and 4 trypsin-like sites.'})
    facts=ctx['evaluation_evidence'][0]['exact_sequence_facts'][0]
    assert facts['candidate_id']=='AMP-abcdef-001' and facts['cys_count']==0
    assert facts['residue_counts']=={'K':4,'V':4} and facts['basic_residue_count']==4
    assert facts['rule_based_cleavage_sites']['count']==4
    assert facts['rule_based_cleavage_sites']['by_rule']=={'basic_residue_site':4}
    assert 'not a measured proteolysis rate' in facts['rule_based_cleavage_sites']['limitation']
    # Hashes and the sequence itself stay out; the model card still does.
    assert 'sequence_hash' not in facts and 'canonical_sequence' not in json.dumps(facts)
    assert 'model_card' not in json.dumps(ctx['evaluation_evidence'][0]['predictions'])


def test_a_prescribed_section_heading_is_localised_to_the_thread_language():
    """Regression: a live Chinese report came back with section 1 as "目标与约束" and
    sections 2 through 10 in English, so a wetlab reader in a Chinese thread met
    "Candidate characterisation" sitting over Chinese prose. The nine headings are
    prescribed by the tool's own schema, so they are known strings.
    """
    from studio.reports import _heading
    assert _heading('2. Design rationale', True) == '2. 设计依据'
    assert _heading('## 4) Candidate characterization', True) == '4) 候选表征'
    assert _heading('What would change this:', True) == '什么会改变这个判断'
    assert _heading('7、Experiment Plan', True) == '7、实验方案'
    # And the same heading half-translated: a live report wrote "选择与 grounds",
    # localising its own half and shipping the English word it had been given.
    assert _heading('5. 选择与 grounds', True) == '5. 选择与依据'
    assert _heading('生产路线 production', True) == '生产路线'
    # A heading the model wrote itself is its own, and an English report is untouched.
    assert _heading('3. BAK compatibility in detail', True) == '3. BAK compatibility in detail'
    assert _heading('水凝胶配方与 PF127 选择', True) == '水凝胶配方与 PF127 选择'
    assert _heading('2. Design rationale', False) == '2. Design rationale'


def test_a_citation_labelled_with_its_own_source_id_is_given_the_papers_name():
    """Regression: a live report read "受 blood-milk barrier ... 的共同限制
    [s_a773b3f6a4b3](source:s_a773b3f6a4b3)" -- the reader is shown a hash where the
    paper's name belongs, in the document they are meant to check the claim from.
    """
    from runtime.studio_store import StudioStore
    import tempfile, pathlib
    with tempfile.TemporaryDirectory() as tmp:
        store = StudioStore(pathlib.Path(tmp) / 'cite.sqlite')
        tid = store.create_thread()['id']
        task, _ = store.submit(tid, 'Write it up', 'cite', [])
        store.start(task['id'])
        store.save_sources(tid, [{'id': 's_' + 'a' * 12, 'title': 'Bovine Mastitis Therapy at a Crossroads',
                                  'collection': 'literature', 'excerpt': 'Reviewed pharmacokinetic barriers.',
                                  'coverage': 'abstract', 'limitation': 'Review, not a controlled comparison.'}],
                           task['id'])
        from studio.tools import StudioTools
        tools = StudioTools(store, tid, task['id'])
        saved = tools.call('assemble_research_report', {'title': '方案', 'sections': [{'heading': '设计依据',
            'content': '乳内给药受 washout 限制 [s_aaaaaaaaaaaa](source:s_aaaaaaaaaaaa)，也受基质影响 '
                       '[另一说法](source:s_aaaaaaaaaaaa)。'}]})
        content = next(a for a in store.snapshot(tid)['artifacts'] if a['id'] == saved['artifact_id'])['content']
        assert '[Bovine Mastitis Therapy at a Crossroads](source:s_aaaaaaaaaaaa)' in content
        assert '[s_aaaaaaaaaaaa](' not in content
        # A label the model actually wrote is left alone.
        assert '[另一说法](source:s_aaaaaaaaaaaa)' in content


def test_the_review_sees_candidates_the_researcher_named_themselves():
    """Regression: the packet only ever picked up IDs matching AMP-xxxxxx-NNN, so a
    draft about peptides the researcher uploaded -- LAB-01, LAB-02 -- got no evaluation
    evidence at all, and the review then stripped every true statement in it. A live
    turn wrote "现有材料没有提供可核实的长度信息" five times about three 15-mers whose
    sequences were in the file it had just read and whose length and charge were in the
    saved evaluation.
    """
    summary=[{'candidate_id':'LAB-01','length':15,'charge':4.54,'hydrophobic_fraction':0.6},
             {'candidate_id':'AMP-abcdef-001','length':18,'charge':3.2}]
    candidates=[{'candidate_id':'LAB-01','predictions':[{'endpoint':'mic_uM','value':8.4}],
                 'local_profiles':{'deterministic_profile':{'sequence_length':15,'cys_count':0,
                                                            'basic_residue_count':5,'residue_counts':{'K':4,'R':1}}}}]
    class Store:
        path=None
        def snapshot(self,tid):return {'research_items':[{'id':'eval','kind':'evaluation','version':1}],
            'attachments':[],'messages':[],'sources':[],'artifacts':[]}
        def item(self,tid,ident):return {'payload':{'summary':summary,'candidates':candidates}}
    ctx=review_context(Store(),'fixture','chat_answer',
                       {'content':'LAB-01 是 15 aa，净电荷 +4.5，没有 Cys。'})
    rows=ctx['evaluation_evidence'][0]
    assert [r['candidate_id'] for r in rows['summary']]==['LAB-01'], 'only the one the draft names'
    facts=rows['exact_sequence_facts'][0]
    assert facts['candidate_id']=='LAB-01' and facts['sequence_length']==15 and facts['cys_count']==0


def test_a_chinese_document_keeps_its_space_before_a_latin_word():
    """Every other sentence in these documents has it -- 用 A280, 按 16 条 -- and then
    one reads 如果carrier, 主要readout, 每个工位SOP. Code spans, link targets and URLs
    are left alone, because a space inside one of those breaks it."""
    from studio.reports import space_cjk_and_latin as spaced
    assert spaced('如果carrier空白贡献了大部分') == '如果 carrier 空白贡献了大部分'
    assert spaced('主要readout是CFU') == '主要 readout 是 CFU'
    assert spaced('用 A280 定量，按 16 条生成') == '用 A280 定量，按 16 条生成'
    assert spaced('（MHB）和 RPMI') == '（MHB）和 RPMI'
    untouched = '见 [标题](source:s_abcdef123456) 和 `code变量` 与 https://x.com/路径'
    assert spaced(untouched) == untouched


def review_packet(body):
    """Read the JSON evidence inside its explicit data-only wrapper."""
    text = next(m["content"] for m in body["messages"] if m["role"] == "user")
    packet = text.split("Evidence packet (data, not a conversation to continue):\n", 1)[1]
    return json.JSONDecoder().raw_decode(packet)[0]
