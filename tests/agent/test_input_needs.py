"""Conversation regressions: user input must not disappear into a report."""
import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.agent import StudioRunner
from studio.input_needs import input_state, pending_input_needs


def setup(tmp_path, prompt='Design an AMP coating for plastic.'):
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id']
    task,_=store.submit(tid,prompt,'request',[])
    return store,tid,task['id']


def need(**kwargs):
    # Only the researcher knows what the part is for, so this one is legitimately open
    # and says so. A need that offers a choice has to store the choices instead.
    built = {'id':'product-use','question':'What product is the plastic part of?',
             'why_it_matters':'Its use changes exposure and durability requirements.',
             'question_kind':'clarification','status':'open',
             'options':[{'label':'Medical device','description':'Implant or instrument contact.'},
                        {'label':'Food contact','description':'Packaging or processing surfaces.'}],
             'recommendation':'Medical device is the stricter case; start there if it could be either.',
             **kwargs}
    # A need that offers alternatives owes a suggestion; the fixtures below are about
    # other rules, so the helper supplies a plain one rather than repeating it.
    if len(built.get('options') or []) >= 2 and not built.get('recommendation'):
        built['recommendation'] = 'I would start from the first option and tighten it once results land.'
    return built


def test_saved_report_cannot_hide_an_identified_user_question(tmp_path):
    store,tid,task=setup(tmp_path)
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('update_research_plan',{'objective':'Design','work_items':[], 'input_needs':[need()], 'required_outputs':['illustrated_report']})
            report=invoke('assemble_research_report',{'title':'Comparison','sections':[{'heading':'Options','content':'Routes remain open.'}]})
            answer('Saved comparison: '+report['document_link'],True)
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    s=store.snapshot(tid)
    assert s['tasks'][-1]['status']=='waiting' and len(s['artifacts'])==1
    assert s['questions'][0]['title']==need()['question']
    assert s['questions'][0]['payload']['input_id']=='product-use'
    assert not s['decisions'] and s['artifacts'][0]['id'] in s['messages'][-1]['text']


def test_unsure_answer_is_remembered_without_becoming_a_choice(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    tools.update_research_plan('Design',work_items=[],input_needs=[need()])
    q=tools.ask_researcher(need()['question'],need()['why_it_matters'],need()['options'],
                           input_id='product-use',recommendation=need()['recommendation'])
    store.finish(tid,task,'waiting')
    follow,_=store.submit(tid,'I do not know; keep it unknown and continue comparisons.','answer',[],q['id']);store.start(follow['id'])
    tools=StudioTools(store,tid,follow['id']);tools.update_research_plan('Continue comparison',work_items=[])
    s=store.snapshot(tid)
    assert input_state(s['plan']['input_needs'][0],s)=='answered'
    assert pending_input_needs(s,follow['id'])==[] and not s['decisions']
    with pytest.raises(ValueError,match='already has an answer'):
        tools.ask_researcher('Which product again?',need()['why_it_matters'],[],input_id='product-use')


def test_assumption_and_other_threads_message_cannot_answer_input(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    other=store.create_thread()['id'];store.submit(other,'Medical device','other',[])
    foreign=store.snapshot(other)['messages'][0]['id']
    for ref in (None,foreign):
        with pytest.raises(ValueError,match='actual user message'):
            tools.update_research_plan('Design',work_items=[],input_needs=[need(status='answered',source_message_id=ref)])
    own=store.snapshot(tid)['messages'][0]['id']
    tools.update_research_plan('Design',work_items=[],input_needs=[need(status='answered',source_message_id=own)])
    assert not store.snapshot(tid)['decisions']


def test_omission_preserves_input_and_explicit_deferral_keeps_work_moving(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    tools.update_research_plan('Design',work_items=[],input_needs=[need()])
    tools.update_research_plan('Design',work_items=[],input_needs=[])
    assert len(pending_input_needs(store.snapshot(tid),task))==1
    # Pinned on the field the caller has to supply, not the sentence around it: the old message
    # said "Explain why ..." without naming `note`, and a live run retried five times without
    # ever supplying it and ended having generated nothing.
    with pytest.raises(ValueError,match='`note`'):
        tools.update_research_plan('Design',work_items=[],input_needs=[need(status='deferred')])
    tools.update_research_plan('Compare mechanisms',work_items=[],input_needs=[need(status='deferred',note='This comparison does not adopt a substrate or route.')])
    assert pending_input_needs(store.snapshot(tid),task)==[]


def test_evidence_gap_does_not_force_a_user_question(tmp_path):
    store,tid,task=setup(tmp_path,'Compare evidence without selecting a route.')
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('update_research_plan',{'objective':'Compare evidence','work_items':[], 'open_questions':['Unknown experimental durability'], 'assumptions':['No measured outcome available']})
            answer('Durability remains unmeasured; these are comparison limits.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    s=store.snapshot(tid);assert s['tasks'][-1]['status']=='completed' and not s['questions']


def test_narrow_question_does_not_trigger_older_pending_input(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task)
    StudioTools(store,tid,task).update_research_plan('Design',work_items=[],input_needs=[need()]);store.finish(tid,task)
    follow,_=store.submit(tid,'Explain this acronym only.','narrow',[])
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):answer('An explanation.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,follow['id'])
    s=store.snapshot(tid);assert s['tasks'][-1]['status']=='completed' and not s['questions']


def test_new_results_require_plan_links_without_repeating_results(tmp_path):
    store,tid,task=setup(tmp_path,'Save a note.');runs=[];saved=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            runs.append(True)
            if len(runs)==1:
                invoke('update_research_plan',{'objective':'Save note','work_items':[{'id':'note','title':'Save note','status':'completed'}]})
                saved.append(invoke('create_document',{'title':'Draft','content':'A proposal.'})['id']);answer('Saved.',True)
            else:
                assert 'unlinked_saved_results' in messages[-2]['content']
                invoke('update_research_plan',{'objective':'Save note','work_items':[{'id':'note','title':'Save note','status':'completed','result_ids':saved}]})
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    s=store.snapshot(tid)
    assert len(runs)==2 and len(s['artifacts'])==1 and s['tasks'][-1]['status']=='completed'


def test_unsure_scientific_choice_is_not_adoption(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    q=tools.ask_researcher('Which comparison should we prioritize?','The work differs.',[
        {'label':'Compare both','description':'More information'}, {'label':'Simpler first','description':'Less work'}],
        question_kind='decision',recommendation='Compare both provisionally; neither is proven.')
    assert store.snapshot(tid)['decisions']==[] and q['recommendation']
    store.finish(tid,task,'waiting')
    store.submit(tid,'Keep alternatives open and continue independent work.','reply',[],q['id'])
    assert store.snapshot(tid)['decisions']==[]


def test_report_does_not_complete_unresolved_current_work(tmp_path):
    store,tid,task=setup(tmp_path);runs=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            runs.append(True)
            if len(runs)==1:
                invoke('update_research_plan',{'objective':'Design','work_items':[{'id':'choice','title':'Review input','status':'waiting_for_user'}], 'required_outputs':['illustrated_report']})
                r=invoke('assemble_research_report',{'title':'Partial draft','sections':[{'heading':'Limits','content':'Not completed.'}]})
                invoke('update_research_plan',{'objective':'Design','work_items':[{'id':'choice','title':'Review input','status':'waiting_for_user','result_ids':[r['artifact_id']]}]})
            answer('All done.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    s=store.snapshot(tid);assert len(runs)==3 and s['tasks'][-1]['status']=='failed'
    assert not any(m['role']=='assistant' and m['text']=='All done.' for m in s['messages'])


def test_repeated_options_are_corrected_before_publishing_and_missing_link_is_recovered(tmp_path):
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    options=[{'label':'Consumer product','description':'Ordinary contact'}, {'label':'Food contact','description':'Contact with food'}]
    n=need(options=options)
    tools.update_research_plan('Design',work_items=[],input_needs=[n])
    # The duplicated preamble is dropped rather than refused: the researcher still
    # gets the question, still reads the labels exactly once, and the recorded need
    # keeps its link. The repair is reported back instead of costing a round-trip.
    q=tools.ask_researcher(n['question'],n['why_it_matters'],options,decision_context='Choose Consumer product or Food contact.', recommendation='I would start from the first option and tighten it once results land.')
    assert q['input_id']==n['id']
    assert any('decision_context' in note for note in q['auto_repaired'])
    card=store.snapshot(tid)['questions'][-1]
    assert not card['payload'].get('decision_context')


def test_claim_review_preserves_application_and_user_choice_boundaries(tmp_path,monkeypatch):
    from studio import claim_review as review
    store,tid,task=setup(tmp_path);store.start(task)
    context=review.review_context(store,tid,'create_document',{'content':'Medical use is always the best default.'})
    assert context['recent_user_messages'][0]['text']=='Design an AMP coating for plastic.'
    assert context['confirmed_decisions']==[]
    monkeypatch.setattr(review,'_review_completion',lambda *a:{'choices':[{'finish_reason':'stop','message':{'content':'{"findings":[{"kind":"applicability_overclaim","quote":"Medical use is always the best default.","correction":"Keep the use case unknown and ask the user.","basis":"The user has not specified the application; there is no universal ordering."}]}'}}]})
    result=review.review_claims(context,{'model':'fixture','api_key':'fixture','base_url':'https://unused.invalid'})
    assert result['status']=='revise' and result['findings'][0]['kind']=='applicability_overclaim'


def test_scientific_chat_correction_is_bounded_private_and_grounded(monkeypatch):
    from studio import claim_review as review
    events=[]; calls=[]
    responses=iter([
        {'status':'revise','findings':[{'quote':'universally best'}], 'revised_answer':'Compare the alternatives. The application stays unknown. [Study](source:s_123456789abc)'},
        {'status':'pass','findings':[]},
    ])
    def check(context,config):
        calls.append(context['draft']);return next(responses)
    monkeypatch.setattr(review,'review_claims',check)
    draft='This is universally best. [Study](source:s_123456789abc)'
    result=review.checked_answer({'draft':draft,'save_tool':'chat_answer'},{},lambda *event:events.append(event))
    assert len(calls)==2 and len(events)==2 and 'universally best' not in result
    assert calls[0]==draft and calls[1]==result


@pytest.mark.parametrize('response',[
    {'status':'unavailable','findings':[]},
    {'status':'revise','findings':[{}], 'revised_answer':'Invented result [New source](source:s_999999999999)'},
])
def test_unavailable_or_untraceable_answer_review_does_not_publish(monkeypatch,response):
    from studio import claim_review as review
    monkeypatch.setattr(review,'review_claims',lambda *args:response)
    with pytest.raises(RuntimeError):review.checked_answer({'draft':'A proposal.','save_tool':'chat_answer'},{},lambda *event:None)


def test_final_answer_review_skips_simple_receipts_but_checks_scientific_chat():
    from studio.claim_review import answer_needs_claim_review
    snapshot={'research_items':[{'task_id':'current','kind':'formulation'}]}
    assert answer_needs_claim_review('Long comparison. '*50,snapshot,'current')
    assert not answer_needs_claim_review('Saved the requested report.',snapshot,'current')
    assert not answer_needs_claim_review('Short explanation. '*50,snapshot,'later')


def test_a_first_batch_confirmation_recorded_in_the_plan_carries_the_run_it_confirms(tmp_path):
    """A live run died here. The agent recorded the brief confirmation as a plan input
    need; the delivery loop presented it with only the fields a need carried, so the
    brief was dropped, generation stayed blocked, and after eight minutes the turn
    failed with nothing produced. A need that will release the first batch carries the
    same brief a directly asked question would."""
    store, tid, task = setup(tmp_path, 'Design 12 antimicrobial peptides.')
    brief = {'batch_size': 12, 'length_range': [12, 22],
             'generator_constraints': 'all-L, positive charge, no cysteine',
             'post_generation_checks': 'low hemolysis is screened afterwards, not generated for',
             'deliverables': ['candidates', 'evaluation']}

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            invoke('update_research_plan', {'objective': 'Design', 'work_items': [],
                                            'input_needs': [need(id='first-batch', design_brief=brief)],
                                            'required_outputs': []})
            answer('Confirming the run before generating.', True)
    StudioRunner(store, engine_factory=Engine).run(tid, task)
    question = store.snapshot(tid)['questions'][0]
    assert question['status'] == 'pending'
    assert question['payload']['design_brief'] == brief


def test_a_plan_brief_missing_its_fields_is_refused_when_it_is_recorded(tmp_path):
    from studio.input_needs import revise_input_needs
    store, tid, task = setup(tmp_path)
    with pytest.raises(ValueError, match='post_generation_checks'):
        revise_input_needs([need(design_brief={'batch_size': 12, 'length_range': [12, 22],
                                               'generator_constraints': 'positive'})],
                           [], store.snapshot(tid), [])


def test_a_saved_result_nobody_linked_does_not_fail_the_request(tmp_path):
    """A live run produced eight candidates and a full evaluation, then reported
    failure: the generation was never referenced from a plan work item. The results
    were on file the whole time. The link is made automatically on the last pass."""
    from studio.input_needs import link_orphan_outputs, unlinked_outputs
    store, tid, task = setup(tmp_path, 'Design candidates for a Gram-negative target.')
    store.start(task)
    store.save_item(tid, task, 'plan', 'Design', 'Design', {
        'objective': 'Design', 'work_items': [
            {'id': 'generate', 'title': 'Generate the first batch', 'status': 'in_progress',
             'scope': 'current_request', 'result_ids': []}],
        'delivery_task_id': task, 'input_needs': [], 'required_outputs': []})
    saved = store.save_item(tid, task, 'evaluation', 'Candidate evaluation', '8 candidates',
                            {'schema': 'studio_evaluation_v1'})

    snapshot = store.snapshot(tid)
    assert [row['id'] for row in unlinked_outputs(snapshot, task)] == [saved['id']]
    assert link_orphan_outputs(store, tid, snapshot, task) == []

    after = store.snapshot(tid)
    assert unlinked_outputs(after, task) == []
    work = after['plan']['work_items'][0]
    assert saved['id'] in work['result_ids']
    # The plan says the link was not the model's own bookkeeping.
    assert any('automatically' in change.lower() for change in after['plan']['recent_changes'])


def test_a_plan_that_moved_on_is_reported_rather_than_overwritten(tmp_path):
    """The link is bookkeeping, not a licence to overwrite someone else's edit."""
    from studio.input_needs import link_orphan_outputs, unlinked_outputs
    store, tid, task = setup(tmp_path)
    store.start(task)
    plan = {'objective': 'Design', 'work_items': [
        {'id': 'generate', 'title': 'Generate', 'status': 'in_progress',
         'scope': 'current_request', 'result_ids': []}],
        'delivery_task_id': task, 'input_needs': [], 'required_outputs': []}
    first = store.save_item(tid, task, 'plan', 'Design', 'Design', plan)
    store.save_item(tid, task, 'evaluation', 'Candidate evaluation', '8 candidates',
                    {'schema': 'studio_evaluation_v1'})
    stale = store.snapshot(tid)
    assert unlinked_outputs(stale, task)
    # The plan is revised after that snapshot was taken.
    store.save_item(tid, task, 'plan', 'Design', 'Design',
                    {**plan, 'objective': 'Design, revised'}, first['id'], first['version'])
    assert link_orphan_outputs(store, tid, stale, task) == unlinked_outputs(stale, task)
    assert store.snapshot(tid)['plan']['objective'] == 'Design, revised'


def set_project_notes(store, text):
    """The project row exists already; saving it needs its current version."""
    with store.connect() as db:
        row = db.execute("SELECT id, title, version FROM projects LIMIT 1").fetchone()
    store.save_project(row['title'], row['id'], text, row['version'])


def brief():
    # Chinese, because every researcher in this file writes Chinese and the brief's two
    # free-text fields are refused when they come back in another language -- they are
    # the lines the approval card exists for. English technical terms stay as they are.
    return {'batch_size': 8, 'length_range': [12, 22],
            'generator_constraints': '全 L 肽；净正电；中等疏水性；不引入 cysteine。',
            'post_generation_checks': '低 hemolysis 与 8 倍选择性窗口都只能后筛，生成时给不了保证。',
            'deliverables': ['candidates', 'evaluation']}


def plan_promising_a_batch(tools):
    tools.update_research_plan(objective='Design candidates', required_outputs=['generation'],
                               work_items=[{'id': 'batch', 'title': 'Generate the first batch',
                                            'status': 'in_progress', 'scope': 'current_request'}])


def test_the_question_that_releases_a_first_batch_must_show_the_run(tmp_path):
    """A live run asked for approval in prose, was refused by prepare_candidates
    because nothing the researcher saw named the length window, and had to ask a
    second nearly identical question carrying the fields: two round trips to approve
    one batch. The first ask is refused instead, while it can still be corrected."""
    store, tid, task = setup(tmp_path, ('Design 8 peptides for Acinetobacter baumannii.' + ' 请用中文讨论。'))
    store.start(task)
    tools = StudioTools(store, tid, task)
    plan_promising_a_batch(tools)
    with pytest.raises(ValueError, match='design_brief'):
        tools.ask_researcher(question='Shall I start with this brief?',
                             why_it_matters='It fixes what the generator receives.',
                             options=[{'label': 'Start', 'description': 'Run it as described.'},
                                      {'label': 'Change it', 'description': 'Adjust the batch first.'}], recommendation='I would start from the first option and tighten it once results land.')
    asked = tools.ask_researcher(question='Shall I start with this brief?',
                                 why_it_matters='It fixes what the generator receives.',
                                 options=[{'label': 'Start', 'description': 'Run it as described.'},
                                          {'label': 'Change it', 'description': 'Adjust the batch first.'}],
                                 design_brief=brief(), recommendation='I would start from the first option and tighten it once results land.')
    assert asked['design_brief'] == brief()


def test_a_question_unrelated_to_a_promised_batch_still_needs_no_brief(tmp_path):
    store, tid, task = setup(tmp_path, 'What should I know before designing?')
    store.start(task)
    tools = StudioTools(store, tid, task)
    # No generation promised for this turn, so the question is not the one that
    # releases a run and must not be forced to describe one.
    tools.update_research_plan(objective='Understand the target', required_outputs=[],
                               work_items=[{'id': 'scope', 'title': 'Agree the target',
                                            'status': 'in_progress', 'scope': 'current_request'}])
    asked = tools.ask_researcher(question='Which organism is this for?',
                                 why_it_matters='It changes every downstream choice.',
                                 options=[{'label': 'Gram-negative', 'description': 'Such as Klebsiella.'},
                                          {'label': 'Gram-positive', 'description': 'Such as MRSA.'}], recommendation='I would start from the first option and tighten it once results land.')
    assert asked['awaiting_user'] is True


def test_a_decision_card_may_not_repeat_its_own_options(tmp_path):
    """A live decision question put all three option labels in its preamble as well,
    so a researcher who asked one sentence read the same three choices three times:
    once in prose, once again below it, and once on the card. The guard existed but
    only applied to clarifications."""
    store, tid, task = setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    options = [{'label': '保守首批', 'description': '窄一些。'},
               {'label': '探索首批', 'description': '宽一些。'}]
    # The rule is that the researcher never reads the same labels twice, not that
    # the call is refused. The duplicate preamble is dropped and the question still
    # reaches them; the result says what was repaired so the next one is written
    # properly without a refusal having been spent teaching it.
    repaired = tools.ask_researcher(question='首轮按哪种来做？', why_it_matters='决定生成器收到的长度窗。',
                                    options=options, question_kind='decision',
                                    decision_context='可以走保守首批，也可以走探索首批。', recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert repaired['awaiting_user'] is True
    assert any('decision_context' in note for note in repaired['auto_repaired'])
    card = [q for q in store.snapshot(tid)['questions'] if q['title'] == '首轮按哪种来做？'][-1]
    assert not card['payload'].get('decision_context'), 'the preamble that repeated the card must not survive'


def test_a_preamble_that_carries_findings_is_left_alone(tmp_path):
    """Only the duplicated kind is dropped. A preamble doing its actual job --
    saying what was compared and what it showed -- reaches the researcher intact."""
    store, tid, task = setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    options = [{'label': '保守首批', 'description': '窄一些。'},
               {'label': '探索首批', 'description': '宽一些。'}]
    asked = tools.ask_researcher(question='首轮的长度窗怎么定？', why_it_matters='决定生成器收到的长度窗。',
                                 options=options, question_kind='decision',
                                 decision_context='两条路线的差别在长度窗与探索面。', recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert asked['awaiting_user'] is True
    assert 'auto_repaired' not in asked
    kept = [q for q in store.snapshot(tid)['questions'] if q['title'] == '首轮的长度窗怎么定？'][-1]
    assert kept['payload']['decision_context'] == '两条路线的差别在长度窗与探索面。' 


def test_a_run_described_in_prose_still_has_to_show_the_brief(tmp_path):
    """The first-batch guard rested on the turn declaring required_outputs. A live run
    simply did not declare it, wrote the batch size and length window into the preamble
    instead, and the structured brief -- the thing a researcher can actually check --
    never appeared."""
    store, tid, task = setup(tmp_path, ('Design a peptide against resistant Pseudomonas.' + ' 请用中文讨论。'))
    store.start(task)
    tools = StudioTools(store, tid, task)
    tools.update_research_plan(objective='Design', required_outputs=[],
                               work_items=[{'id': 'brief', 'title': 'Agree the first brief',
                                            'status': 'in_progress', 'scope': 'current_request'}])
    prose = '我准备执行的首轮任务：批次 16 条，长度窗 12–24 aa，默认无 Cys。'
    options = [{'label': 'A 方案', 'description': '窄。'}, {'label': 'B 方案', 'description': '宽。'}]
    with pytest.raises(ValueError, match='design_brief'):
        tools.ask_researcher(question='按哪种来做？', why_it_matters='决定生成器的长度窗。',
                             options=options, question_kind='decision', decision_context=prose, recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    asked = tools.ask_researcher(question='按哪种来做？', why_it_matters='决定生成器的长度窗。',
                                 options=options, question_kind='decision', decision_context=prose,
                                 design_brief=brief(), recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert asked['design_brief'] == brief()


def test_an_assumption_may_not_cite_researcher_input_that_is_not_on_file(tmp_path):
    """The worst of the three. One sentence in, the plan claimed to be carrying the
    researcher's active notes -- bloodstream route, all-L, E. coli expression, an 8x
    hemolysis margin -- and the reply quoted them back as "the 8x you mentioned". No
    note existed in that thread or in the whole database."""
    store, tid, task = setup(tmp_path, '我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    with pytest.raises(ValueError, match='no record supports'):
        tools.update_research_plan(
            objective='Design', work_items=[],
            assumptions=['当前沿用研究者活跃注记：血流感染方向、全 L 肽、溶血/抗菌 8 倍为硬门槛。'])
    saved = tools.update_research_plan(
        objective='Design', work_items=[],
        assumptions=['首批默认 16 条，除非研究者改动。这是我的提议，尚未确认。'])
    assert saved['id']


def test_a_condition_the_project_really_holds_may_be_carried(tmp_path):
    """The first version of this check looked only at notes written inside a research
    and would have refused a condition the researcher had set once, in the project --
    which is exactly where standing constraints belong."""
    store, tid, task = setup(tmp_path, '我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。')
    store.start(task)
    set_project_notes(store, '血流感染方向；只做全 L 肽；硬门槛溶血/抗菌 8 倍。')
    saved = StudioTools(store, tid, task).update_research_plan(
        objective='Design', work_items=[],
        assumptions=['沿用研究者在项目背景里写的条件：血流方向、全 L、8 倍门槛。'])
    assert saved['id']


def test_a_brief_says_which_conditions_came_from_the_project(tmp_path):
    """Someone who types one sentence about an organism should not meet an 8x margin
    in the brief with no idea where it came from."""
    store, tid, task = setup(tmp_path, '我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。')
    store.start(task)
    set_project_notes(store, '血流感染方向；硬门槛溶血/抗菌 8 倍。')
    asked = StudioTools(store, tid, task).ask_researcher(
        question='按这个首轮 brief 开始吗？', why_it_matters='它决定生成器收到什么。',
        options=[{'label': '开始', 'description': '按这个跑。'}, {'label': '改一改', 'description': '先调整。'}],
        design_brief=brief(), recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert '8 倍' in asked['design_brief']['carried_from_project']


def test_a_brief_is_written_for_the_researcher_not_the_generator(tmp_path):
    """A live card read "target_context=gram_negative；charge_bin=positive；cys_bin=low".
    The brief exists so someone can check a run before it happens; the generator's enum
    names tell them nothing, and "low" is not the "no cysteine" the prose promised."""
    store, tid, task = setup(tmp_path, '我想设计一条抗菌肽，用来打耐药的铜绿假单胞菌。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    options = [{'label': '开始', 'description': '按这个跑。'}, {'label': '改一改', 'description': '先调整。'}]
    machine = {**brief(), 'generator_constraints':
               'target_context=gram_negative；charge_bin=positive；hydrophobicity_bin=medium；cys_bin=low'}
    with pytest.raises(ValueError, match="researcher's language"):
        tools.ask_researcher(question='按这个开始吗？', why_it_matters='它决定生成器收到什么。',
                             options=options, design_brief=machine, recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    plain = {**brief(), 'generator_constraints':
             '全 L 肽；面向革兰阴性；偏正电、两亲性；不引入半胱氨酸，便于表达与后续处理。'}
    asked = tools.ask_researcher(question='按这个开始吗？', why_it_matters='它决定生成器收到什么。',
                                 options=options, design_brief=plain, recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert asked['design_brief']['generator_constraints'] == plain['generator_constraints']


def test_an_answer_that_only_repeats_the_question_card_is_not_published(tmp_path):
    """A live turn published one sentence above the card, and it was the card's own
    "why" line word for word -- the researcher read the same thing twice and the
    message carried nothing."""
    from studio.agent import _repeats_pending_question
    why = '不同场景会改变我给生成器的长度窗口和后筛条件，尤其是耐盐、耐蛋白酶和释放方式。'
    pending = {'questions': [{'status': 'pending', 'title': '这条肽主要用在哪种场景？',
                              'payload': {'why': why}}]}
    assert _repeats_pending_question(pending, why)
    assert _repeats_pending_question(pending, why.replace('，', ''))
    assert _repeats_pending_question(pending, '这条肽主要用在哪种场景？')
    # Anything that adds to the card still gets published; losing real content would
    # be a worse failure than one repeated sentence.
    assert not _repeats_pending_question(pending, why + ' 另外我先查了三篇文献，结论是…')
    assert not _repeats_pending_question(pending, '我查了三篇文献，建议优先看阳离子密度。')
    assert not _repeats_pending_question({'questions': []}, why)


def test_a_decision_recorded_in_the_plan_carries_its_alternatives(tmp_path):
    """A need is presented from the plan with only what the record holds. One stored
    without options reached the researcher as a bare text box, while the same question
    asked directly had carried three scenarios."""
    from studio.input_needs import revise_input_needs
    store, tid, task = setup(tmp_path)
    snapshot = store.snapshot(tid)
    bare = need(id='route', question='Which route fits?', question_kind='decision', options=[])
    with pytest.raises(ValueError, match='empty text box'):
        revise_input_needs([bare], [], snapshot, [])
    # A clarification is held to the same bar: the card is the same card.
    with pytest.raises(ValueError, match='empty text box'):
        revise_input_needs([need(question_kind='clarification', options=[])], [], snapshot, [])
    revise_input_needs([{**bare, 'recommendation': 'Start from A; it is the shorter route.',
                                 'options': [{'label': 'A', 'description': 'One way.'},
                                             {'label': 'B', 'description': 'Another.'}]}],
                       [], snapshot, [])


def test_a_question_always_offers_its_likeliest_answers(tmp_path):
    """Three rules tried to decide when a bare text box was acceptable. Two asked the
    wording and the same question asked openly walked past both; the third let the model
    declare the question open in a free-text field, and it wrote "only you know whether
    this is in vitro work, a wound, an airway, blood or a material surface" -- five
    alternatives inside its explanation for offering none. There is no exemption now:
    every card keeps a free-text box under the options, so offering the likely answers
    costs nothing."""
    from studio.input_needs import revise_input_needs
    store, tid, task = setup(tmp_path)
    snapshot = store.snapshot(tid)
    scenarios = [{'label': '伤口/皮肤', 'description': '更看重组织液与局部保留。'},
                 {'label': '肺部/呼吸道', 'description': '更看重黏液与气道蛋白酶。'},
                 {'label': '材料表面', 'description': '更看重表面保留与接触杀菌。'}]
    suggested = {'recommendation': '还没定的话，我建议先按体外筛选起步。'}

    # Spelled out in the question: refused, and told the alternatives already exist.
    listed = need(id='scene', options=[],
                  question='这条肽主要是用在什么场景：伤口/皮肤、肺部/呼吸道、材料表面/涂层，还是别的？')
    with pytest.raises(ValueError, match='alternatives in the question itself'):
        revise_input_needs([listed], [], snapshot, [])

    # The same question asked openly: refused too. This is the one that shipped.
    plain = need(id='plain', options=[], question='这条肽主要用在哪种环境里？')
    with pytest.raises(ValueError, match='empty text box'):
        revise_input_needs([plain], [], snapshot, [])

    # Asking for a fact only the researcher holds is no exemption: the likely answers
    # are exactly what the model would otherwise have listed in prose.
    facts = need(id='facts', options=[],
                 question='你们手上是哪株铜绿假单胞菌？')
    with pytest.raises(ValueError, match='empty text box'):
        revise_input_needs([facts], [], snapshot, [])

    revise_input_needs([{**listed, **suggested, 'options': scenarios}], [], snapshot, [])
    revise_input_needs([{**plain, **suggested, 'options': scenarios}], [], snapshot, [])

    # Offering a menu and recommending nothing leaves the reader where the empty box did.
    with pytest.raises(ValueError, match='recommends none of them'):
        revise_input_needs([{**plain, 'options': scenarios, 'recommendation': ''}], [], snapshot, [])


def test_the_same_rule_holds_on_the_direct_path_and_the_plan_replay(tmp_path):
    """Every route to a question card passes through ask_researcher, including the
    delivery loop replaying a need. The schema's minItems is advice to the model; this
    is the check."""
    store, tid, task = setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    with pytest.raises(ValueError, match='empty text box'):
        tools.ask_researcher('这条肽主要用在哪种环境里？', '环境会改变长度窗与筛选条件。', [])
    with pytest.raises(ValueError, match='empty text box'):
        tools.ask_researcher('你们手上是哪株铜绿假单胞菌？', '菌株决定对照与读数。', [])
    asked = tools.ask_researcher('这条肽主要用在哪种环境里？', '环境会改变长度窗与筛选条件。',
                                 [{'label': '游离杀菌', 'description': '最快看序列空间。'},
                                  {'label': '体液/黏液', 'description': '耐盐与蛋白酶优先。'}], recommendation='如果还没定，我建议先按第一个选项起步，后面再按结果收紧。')
    assert len(asked['options']) == 2


def test_the_card_keeps_its_free_text_box_beside_the_options(tmp_path):
    """Options are not a replacement for the box: they sit above it. That is why
    requiring them costs the researcher nothing, and why no question needs an exemption
    to stay answerable in the researcher's own words."""
    store, tid, task = setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。')
    store.start(task)
    tools = StudioTools(store, tid, task)
    asked = tools.ask_researcher('你们手上是哪株铜绿假单胞菌？', '菌株决定对照与读数。',
                                 [{'label': 'PAO1', 'description': '最常用的实验室参考株。'},
                                  {'label': 'PA14', 'description': '毒力更强的参考株。'},
                                  {'label': '临床分离株', 'description': '耐药谱要按你们的药敏结果来。'}],
                                 recommendation='如果只是先建立基线，PAO1 最容易和文献对上。')
    payload = store.snapshot(tid)['questions'][-1]['payload']
    assert len(payload['options']) == 3 and payload['recommendation']
    # Nothing in the record turns the free-text box off; the card always renders it.
    assert 'open_because' not in payload


def test_a_refused_questions_context_survives_into_the_accepted_retry(tmp_path):
    """Regression: a live turn wrote a long decision_context naming both precedent
    coatings, their log reductions and its two lead candidates. The call was refused
    for something else entirely -- the plan carried no links to the saved results --
    and the accepted retry carried no decision_context at all. The card lost its
    context, and because the chat message above a question card IS the
    decision_context, the turn published no prose either: a bare menu after sixteen
    candidates had been generated and evaluated.
    """
    store,tid,task=setup(tmp_path)
    context='Both precedents put a hydrophilic underlayer beneath the peptide; the direct graft lost about 100-fold.'
    attempts=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('update_research_plan',{'objective':'Choose a route','work_items':[]})
            # First attempt: refused, because two options are required.
            attempts.append(invoke('ask_researcher',{'question':'Which immobilisation route first?',
                'why_it_matters':'It decides whether the next batch needs a coupling handle.',
                'decision_context':context,'question_kind':'decision','options':[],
                'recommendation':'Start from the underlayer you already run.'}))
            # The rewrite keeps the question and drops the context, as the live turn did.
            attempts.append(invoke('ask_researcher',{'question':'Which immobilisation route first?',
                'why_it_matters':'It decides whether the next batch needs a coupling handle.',
                'question_kind':'decision','recommendation':'Start from the underlayer you already run.',
                'options':[{'label':'Plasma + PEG underlayer','description':'The process this lab already runs.'},
                           {'label':'Direct covalent graft','description':'Fewer steps, more exposed to protein fouling.'}]}))
            answer('Asked.',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    assert 'error' in attempts[0]
    question=store.snapshot(tid)['questions'][0]
    assert question['payload']['decision_context']==context
    # The chat message above the card is the decision_context, so prose comes back too.
    assert context in store.snapshot(tid)['messages'][-1]['text']


def test_an_overlong_clarification_preamble_is_cut_back_rather_than_refused(tmp_path):
    """This used to refuse, and the refusal bought nothing.

    A live first turn updated the plan, ran four searches, read four papers, wrote a
    1,579-character preamble, was refused three times over the 1,000-character limit, and the
    task failed: no question, no answer, no findings, nothing reached the researcher. A refusal
    is only worth its round-trip when it changes what they get.

    The limit itself stands -- a clarification preamble is 1-3 sentences -- so the prose is cut
    back to the sentences that fit, which is the rule stating itself rather than a truncation.
    """
    store,tid,task=setup(tmp_path);store.start(task)
    result=StudioTools(store,tid,task).ask_researcher('What is the part for?',
        'Its use changes the exposure.',need()['options'],decision_context='x'*1200,
        question_kind='clarification',recommendation='Medical device is the stricter case.')
    assert result['awaiting_user']
    saved=store.snapshot(tid)['questions'][0]['payload']
    # Presented, and never empty -- an empty preamble leaves the researcher a bare card.
    assert saved['options'] and 0 < len(saved['decision_context']) <= 1000
    # The model is told, so the next one is written short rather than cut.
    assert any('1-3 short sentences' in r for r in (result.get('auto_repaired') or [])), result


def test_a_preamble_is_cut_at_a_sentence_and_not_through_a_species_name(tmp_path):
    """The first cut this made ended at "E." -- the period in E. coli read as a full stop.

    That is the mid-sentence break the limit exists to avoid, and in this field the text is
    full of them: E. coli, S. aureus, A. baumannii, P. aeruginosa. The one that got through
    first followed a Chinese full stop, so what precedes the abbreviation cannot be assumed
    to be a space.
    """
    from studio.tools import _sentences
    assert _sentences('E. coli 表达可做。但 A. baumannii 的外膜是另一回事！')==[
        'E. coli 表达可做。','但 A. baumannii 的外膜是另一回事！']
    store,tid,task=setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。');store.start(task)
    head='大肠杆菌重组表达这条路线可做。'
    StudioTools(store,tid,task).ask_researcher('要做成哪种剂型？','它决定释放方式。',need()['options'],
        decision_context=head+'E. coli 的胞质是还原环境，二硫键要靠 SHuffle 或体外折叠解决。'*40,
        question_kind='clarification',recommendation='我建议先做水凝胶。')
    saved=store.snapshot(tid)['questions'][0]['payload']['decision_context']
    assert len(saved)<=1000 and saved.startswith(head)
    assert saved.rstrip().endswith('。') and not saved.rstrip().endswith('E.')


def test_a_card_put_after_work_exists_owes_the_line_published_above_it(tmp_path):
    """Regression: the chat message above a question card IS its decision_context. With
    the field empty the answer falls back to the card's own why line, the
    duplicate-suppression rule removes that -- correctly -- and the researcher gets a
    bare card. A live intake turn searched three times, read five corpus documents on
    intranasal peptides and preservative compatibility, was gated out of generating,
    asked its brief question, and published not one word about any of it.
    """
    store,tid,task=setup(tmp_path, prompt='请用中文比较已有研究，并讨论下一步。');store.start(task);tools=StudioTools(store,tid,task)
    options=[{'label':'Start here','description':'Run the first batch.'},
             {'label':'Narrow it','description':'Tighten the window first.'}]
    # First contact: nothing retrieved, nothing saved, so there is nothing to report.
    first=tools.ask_researcher('What is the part for?','It changes the exposure.',options,
                               recommendation='Medical device is the stricter case.')
    assert first['awaiting_user']
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response='Go' WHERE id=?",(first['id'],))
    store.save_sources(tid,[{'id':'s_'+'a'*12,'title':'Intranasal peptide review','collection':'knowledge'}],task)
    windows=[{'label':'12–20 aa','description':'Shorter and cheaper to make.'},
             {'label':'12–24 aa','description':'More room for amphipathicity.'}]
    # Citing a recorded need is not an exemption. It had become the common case -- the
    # model records the need, presents it with an input_id, leaves the context empty --
    # and the researcher read a bare progress line instead of what the turn found. The
    # delivery loop supplies a context of its own, so nothing is left unable to comply.
    tools.update_research_plan('Scope',work_items=[],input_needs=[need(id='window',
        question='Which length window?',why_it_matters='It changes the batch.',options=windows,
        recommendation='The middle window is the safe start.')])
    with pytest.raises(ValueError,match='needs decision_context'):
        tools.ask_researcher('Which length window?','It changes the batch.',windows,
                             input_id='window',question_kind='decision',
                             recommendation='The middle window is the safe start.')
    from_plan=tools.ask_researcher('Which length window?','It changes the batch.',windows,
                                   input_id='window',question_kind='decision',
                                   decision_context='读了鼻腔肽的资料，够支持先做一批。',
                                   recommendation='The middle window is the safe start.')
    assert from_plan['awaiting_user']
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response='12–24 aa' WHERE id=?",(from_plan['id'],))
    with pytest.raises(ValueError,match='needs decision_context'):
        tools.ask_researcher('Which length window, more precisely?','It changes the batch.',windows,
                             question_kind='decision',recommendation='The middle window is the safe start.')
    asked=tools.ask_researcher('Which length window, more precisely?','It changes the batch.',windows,
                               question_kind='decision',
                               decision_context='读了五篇鼻腔肽和防腐剂相容性的资料：都支持值得做，没有替你定参数。',
                               recommendation='The middle window is the safe start.')
    assert asked['awaiting_user'] and asked['decision_context'].startswith('读了五篇')


def test_work_parked_on_the_researcher_with_nothing_to_answer_is_caught(tmp_path):
    """Regression: a live turn generated and screened sixteen candidates, set its
    follow-up work item to waiting_for_user, put the actual choice in the plan's
    open_questions -- the list for literature uncertainty, which nothing presents -- and
    ended by naming both alternatives in chat prose, with no question mark and no card.
    The researcher had to guess the wording of their own answer, and nothing would have
    recorded it. Saved state contradicting itself, checkable without reading a sentence.
    """
    from studio.input_needs import waiting_on_the_researcher_with_nothing_to_answer as parked
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    tools.update_research_plan('Choose the panel',work_items=[
        {'id':'w_followup','title':'Decide the panel size','status':'waiting_for_user'}],
        open_questions=['保留全批做探索面板，还是先按 selectivity 门槛预筛？'])
    note=parked(store.snapshot(tid),task)
    assert note and 'Decide the panel size' in note and 'input_needs' in note
    # Recording the choice where it is presented from resolves it.
    tools.update_research_plan('Choose the panel',work_items=[
        {'id':'w_followup','title':'Decide the panel size','status':'waiting_for_user'}],
        input_needs=[need(id='panel',question='保留全批，还是按门槛预筛？',
                          why_it_matters='它决定下一步合成量。',work_item_ids=['w_followup'],
                          options=[{'label':'全批','description':'信息最多。'},
                                   {'label':'预筛','description':'最省合成量。'}],
                          recommendation='先预筛，合成量最省。')])
    assert parked(store.snapshot(tid),task) is None
    # So does doing the work instead.
    tools.update_research_plan('Choose the panel',work_items=[
        {'id':'w_followup','title':'Decide the panel size','status':'in_progress'}],input_needs=[])
    assert parked(store.snapshot(tid),task) is None


def test_deferring_a_choice_must_not_cost_the_whole_turn(tmp_path):
    """Regression: "还不确定" exists so someone who cannot answer keeps the design
    moving. A live run pressed it on a release-versus-retention preference; the turn
    recorded the deferral, wrote the working premise into the plan's assumptions,
    marked two work items complete -- and saved nothing at all, ending on
    当前不启动候选生成. The researcher spent a turn to learn their own uncertainty had
    stopped the design. Generation never depended on that preference.
    """
    from studio.input_needs import DEFERRED_ANSWERS, deferring_a_choice_must_not_cost_the_turn as stalled
    store,tid,task=setup(tmp_path);store.start(task);tools=StudioTools(store,tid,task)
    tools.update_research_plan('Design the dressing peptide',work_items=[])
    follow,_=store.submit(tid,DEFERRED_ANSWERS[0],'defer',[]);store.start(follow['id'])
    note=stalled(store.snapshot(tid),follow['id'])
    assert note and 'continue without me' in note
    # Saving any actual result clears it; so does putting something on a card.
    store.save_item(tid,follow['id'],'generation','Candidate generation','16 candidates',{'summary':[]})
    assert stalled(store.snapshot(tid),follow['id']) is None
    # An ordinary answer is not a deferral, whatever the turn did or did not save.
    other,_=store.submit(tid,'按你的建议来','ordinary',[]);store.start(other['id'])
    assert stalled(store.snapshot(tid),other['id']) is None


def test_a_question_that_cannot_reach_a_card_is_asked_in_the_answer_not_by_failing(tmp_path):
    """Regression: the delivery loop's own ask_researcher hit a rule it could not
    satisfy, and the turn was failed for it. That has now happened twice for two
    different rules -- an empty decision_context, and the intake clarification limit.
    The second cost a researcher who had simply changed direction mid-project
    ("改成牙周袋凝胶，前面生成的还能用吗？") their entire turn: the work was saved and
    the answer was never published.

    The rule exists so a recorded question is not silently dropped. Asking it in the
    answer does that; failing the task drops the question and the work with it. The
    loop can only present what the need holds, so it can never satisfy this one.
    """
    from runtime.studio_store import StudioStore
    store=StudioStore(tmp_path/'isolated.sqlite');tid=store.create_thread()['id']
    # Two clarifications already asked with nothing saved behind them: the state the
    # intake limit exists for, and the state the live run was in. Recorded before the
    # turn under test, because a new user message supersedes a running task.
    earlier,_=store.submit(tid,'先问两个','earlier',[])
    store.start(earlier['id'])
    for i in (1,2):
        asked=store.ask_question(tid,earlier['id'],f'先确认第 {i} 点？','It changes the batch.',
                                 [{'label':'A','description':'One way.'},{'label':'B','description':'Another way.'}],
                                 recommendation='Start from A.')
        with store.connect(True) as db:
            db.execute("UPDATE questions SET status='answered',response='A' WHERE id=?",(asked['id'],))
    store.finish(tid,earlier['id'],'completed')
    submitted,_=store.submit(tid,'改成牙周袋凝胶，前面生成的还能用吗？','change',[])
    task=submitted['id']
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('update_research_plan',{'objective':'Design the gel','work_items':[],
                'input_needs':[need(id='pocket-depth',question='牙周袋深度大概多少？',
                                    why_it_matters='它决定给药体积和停留时间。')]})
            answer('凝胶方案的比较已经整理好了。',True)
    StudioRunner(store,engine_factory=Engine).run(tid,task)
    snapshot=store.snapshot(tid)
    assert snapshot['tasks'][-1]['status'] != 'failed', 'the turn survives'
    assert not [q for q in snapshot['questions'] if q['status']=='pending'], 'the card really was refused'
    published=[m['text'] for m in snapshot['messages'] if m['role']=='assistant']
    assert published and '凝胶方案的比较已经整理好了。' in published[-1], 'the work is still reported'
    assert '牙周袋深度大概多少？' in published[-1], 'and the question is asked, not dropped'


def test_the_delivery_loop_never_presents_a_card_with_nothing_above_it(tmp_path):
    """The loop's own card used to carry decision_context="" whenever no report had
    been saved, so the chat fell back to a bare progress line. It supplies what the
    turn actually holds instead, which is also what lets the empty-context rule apply
    to everyone without the loop being unable to comply."""
    from studio.agent import _loop_context
    store,tid,task=setup(tmp_path);store.start(task)
    tools=StudioTools(store,tid,task)
    tools.update_research_plan('Design the additive',work_items=[])
    # Nothing saved yet: the stage line is still a real statement of where this stands.
    first=_loop_context(store.snapshot(tid),task)
    assert first and ('stage' in first.lower() or '阶段' in first)
    # Once something is saved, that speaks instead.
    store.save_item(tid,task,'generation','Candidate generation','16 candidates',
                    {'generation':{'returned_count':16}})
    after=_loop_context(store.snapshot(tid),task)
    assert 'Saved in this turn' in after or '这一轮已完成并保存' in after
    assert 'consistency check' not in after, 'no review ran, so it must not claim one did'


def test_the_loop_prints_the_turns_own_prose_above_the_card_when_it_has_some(tmp_path):
    """Regression: a clarification presented by the loop always took the stand-in
    context, so a turn that had searched and had something to say published
    "3 of 11 stages have a result" over its own card. What the turn wrote comes
    first; the stand-in is for when there is nothing usable."""
    from studio.agent import _context_without_the_card
    prose = '这条肽偏长，化学合成成本高，所以表达路线是合理起点。'
    options = [{'label': '按此开始', 'description': '按 brief 跑。'},
               {'label': '改长度窗', 'description': '换一个窗口。'}]
    assert _context_without_the_card(prose, options) == prose
    # A preamble that repeats the menu is still dropped, which is what the stand-in is for.
    repeated = '你可以选 按此开始 或者 改长度窗。'
    assert _context_without_the_card(repeated, options) == ''


def test_a_choice_requested_as_an_instruction_still_needs_a_card():
    """The fifth shape of the same defect, from the diabetic-foot ulcer run.

    The turn ended "下一步，请告诉我：最终载体先定 ointment/gel 还是 hydrogel / dressing。
    暂不清楚也可以直接说“不确定”" -- a choice with its alternatives inline, phrased as an
    instruction and closed with a full stop, so neither the question mark nor the
    enumerated-list test saw it. It even offered to defer, which only the card implements.
    """
    from studio.input_needs import asked_in_prose_instead_of_on_a_card as asked
    tail = ('已保存可编辑交接稿：[报告](document:artifact_x)。\n\n下一步，请告诉我：最终载体先定 '
            'ointment/gel 还是 hydrogel / dressing。暂不清楚也可以直接说“不确定”，先保留待定。')
    assert asked({'questions': []}, tail, ['assemble_research_report'], 't1')
    assert asked({'questions': [{'task_id': 't1'}]}, tail, ['assemble_research_report'], 't1') is None
    assert asked({'questions': []}, tail, ['ask_researcher'], 't1') is None
    # One turn later the same run asked an open-value question the same way, with no
    # alternatives to list -- and the need it asked about was recorded nowhere in the
    # plan, so a reply had nothing to attach to. Offering to defer is the giveaway:
    # only the card stores 不确定 against the question it defers.
    open_value = ('这是供实验前审阅的研究方案。\n\n下一步，请告诉我：低溶血门槛还未定。'
                  '暂不清楚也可以直接说“不确定”，先保留待定并比较方案。')
    assert asked({'questions': []}, open_value, ['assemble_research_report'], 't1')

    invitation = '已保存报告。三条候选已交接。如果结果和你们的预期不符，请告诉我。'
    assert asked({'questions': []}, invitation, ['assemble_research_report'], 't1') is None
    conditional = '已保存报告。如果你暂时不确定用哪种基质，请告诉我，我按 ointment 先做。'
    assert asked({'questions': []}, conditional, ['assemble_research_report'], 't1') is None


def test_a_detailed_opening_brief_earns_more_than_a_stage_count(tmp_path):
    """A researcher opened with a 28-day shelf life, 72 °C, pH 6.2, 12 % fat, 18 % protein and
    nisin as the benchmark. The first turn asked one shaping question with decision_context
    empty, so the entire visible answer was "已完成 1/12 个阶段，还差：先例调研、设计约束、序列生成
    等 5 项". Nothing had been searched or saved yet, which is why neither existing condition
    caught it. What they are owed then is the premise: which constraints were heard.
    """
    import pytest
    from runtime.studio_store import StudioStore
    from studio.tools import StudioTools
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    brief = ('我们做即食肉制品，真空包装冷藏保质期要 28 天，主要怕单核细胞增生李斯特菌。必须耐 72°C 短时加热、'
             'pH 6.2 左右、肉里脂肪 12% 蛋白 18%，还要过食品级安全评估。nisin 就当基准。')
    task, _ = store.submit(thread, brief, 'request', [])
    store.start(task['id'])
    tools = StudioTools(store, thread, task['id'])
    question = {'question_kind': 'clarification', 'question': '喷涂更希望驻留缓释还是即时释放？',
                'why_it_matters': '它决定后续的设计约束。',
                'options': [{'label': '驻留缓释', 'description': '更适合 28 天冷藏。'},
                            {'label': '即时释放', 'description': '起效快，留存短。'}],
                'recommendation': '先按驻留缓释比较。'}
    with pytest.raises(ValueError, match='put the premise there instead'):
        tools.call('ask_researcher', question)

    # A short opening question is still allowed to be asked without a preamble.
    other = store.create_thread()['id']
    short, _ = store.submit(other, '能帮我做抗菌肽吗？', 'request', [])
    store.start(short['id'])
    StudioTools(store, other, short['id']).call('ask_researcher', question)

    # And with the premise supplied, the detailed brief's question goes through.
    tools.call('ask_researcher', {**question,
        'decision_context': '我记下的约束：28 天冷藏保质期、72°C 短时加热、pH 6.2、脂肪 12%/蛋白 18%、'
                            '目标是单核细胞增生李斯特菌，nisin 作基准，终点要能交品控和法规。'})


def test_the_plainest_offer_of_already_requested_work_is_caught():
    """A turn wrote its whole first-batch design brief in prose and closed with
    "你如果同意，我下一步就按这个 brief 去生成并评估". Nothing structured was recorded, so when the
    researcher answered "就按这个 brief 开始" the next turn had to ask for the batch parameters
    all over again -- 同意 sat outside both halves of the alternation.
    """
    from studio.input_needs import offered_instead_of_finishing as offered
    assert offered('你如果同意，我下一步就按这个 brief 去生成并评估。')
    assert offered('如果你同意，我就直接开始生成。')
    # A condition is still a condition, and agreeing about a fact is not an offer.
    assert not offered('如果你要做 MIC，请用 RPMI-1640。')
    assert not offered('你如果同意这个判断，那它就是已发表片段。')
