"""Project memory, human choices, scientific boundaries and report regressions."""
import re
import json
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from amp.tools.generation_conditions import parse_rule_attrs, build_generation_condition
from runtime.studio_store import StudioStore, Conflict
from studio.agent import StudioRunner, context_messages
from studio.tools import StudioTools
from studio.reports import assemble_report, report_html, preview_construct


@pytest.fixture
def work(tmp_path):
    store=StudioStore(tmp_path/'project.sqlite')
    thread=store.create_thread()['id']
    task,_=store.submit(thread,'Develop a research project','first-request',[])
    store.start(task['id'])
    return store,thread,task['id']


@pytest.mark.parametrize('text,charge,target',[
    ('Short cationic peptides at near neutral pH','positive','unknown'),
    ('AMP for Gram-negative bacteria at acidic pH','unknown','gram_negative'),
    ('Positively charged peptides for Gram-negative bacteria','positive','gram_negative'),
    ('Neutral charge peptides at basic pH','neutral','unknown'),
    ('Negatively charged peptides in neutral buffer','negative','unknown'),
    ('Not cationic peptides','unknown','unknown'),
    ('Compare cationic and anionic peptides','unknown','unknown'),
])
def test_charge_is_not_environment_or_gram_class(text,charge,target):
    parsed=parse_rule_attrs(text)
    assert parsed['charge_bin']==charge
    assert parsed['target_context']==target


def test_explicit_attributes_win_without_turning_ph_into_charge():
    condition=build_generation_condition({'user_query':'high KR cationic peptides at neutral pH','explicit_generation_constraints':{'charge_bin':'positive','target_context':'gram_negative'},'research_environment':{'ph':7}})
    assert condition['charge_bin']=='positive'
    assert condition['target_context']=='gram_negative'
    assert condition['attribute_sources']['charge_bin']=='explicit_research_constraint'
    assert condition['constraints']['environment']=={'ph':7}


def question(store,thread,task):
    return store.ask_question(thread,task,'Which research route?','This changes the material requirements.',[{'label':'Route A','description':'Lower complexity'},{'label':'Route B','description':'Different materials'}],question_kind='decision')


def test_answer_is_atomic_idempotent_and_restarts_with_saved_work(work):
    store,thread,task=work
    item=store.save_item(thread,task,'plan','A project','Objective',{'objective':'A project','work_items':[]})
    q=question(store,thread,task);store.finish(thread,task,'waiting')
    def reply(_):
        return StudioStore(store.path).submit(thread,'Route B','choice-request',[],q['id'])
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(reply,range(8)))
    assert sum(created for _,created in results)==1
    snapshot=store.snapshot(thread)
    assert len(snapshot['decisions'])==1
    assert snapshot['questions'][0]['response']=='Route B'
    assert snapshot['questions'][0]['status']=='answered'
    assert snapshot['research_items'][0]['id']==item['id']
    context=context_messages(snapshot)[0]['content']
    assert 'Route B' in context and item['id'] in context and 'research_plan' in context


def test_new_direction_is_not_consent_and_stale_question_cannot_be_answered(work):
    store,thread,task=work;q=question(store,thread,task)
    store.finish(thread,task,'waiting')
    store.submit(thread,'Pause route selection; compare the evidence','redirect-request',[])
    snapshot=store.snapshot(thread)
    assert not snapshot['decisions']
    assert snapshot['questions'][0]['status']=='superseded'
    with pytest.raises(Conflict):
        store.submit(thread,'Route A','late-choice-request',[],q['id'])


def test_runner_cannot_do_dependent_work_after_question(tmp_path):
    store=StudioStore(tmp_path/'runner.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Help design a project','runner-request',[])
    calls=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('ask_researcher',{'question':'Which route?','why_it_matters':'Materials differ.','options':[{'label':'Route A','description':'One route'},{'label':'Route B','description':'Another'}],'recommendation':'I would start from Route A; it needs the fewest new materials.'})
            calls.append('unreachable dependent work')
    StudioRunner(store,engine_factory=Engine).run(thread,task['id'])
    snapshot=store.snapshot(thread)
    assert not calls
    assert snapshot['tasks'][0]['status']=='waiting'
    assert snapshot['questions'][0]['status']=='pending'
    # Carried by the question card below this point, not repeated above it.
    assert snapshot['questions'][0]['payload']['why']=='Materials differ.'
    assert snapshot['messages'][-1]['text']!='Materials differ.'
    StudioStore(store.path).recover()
    assert store.snapshot(thread)['questions'][0]['status']=='pending'


def test_unfinished_own_plan_gets_completion_review_without_imposing_stages(tmp_path):
    store=StudioStore(tmp_path/'completion.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Help with a research project','completion-request',[])
    calls=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            calls.append(messages)
            if len(calls)==1:
                invoke('update_research_plan',{'objective':'Review a design','constraints':[],'open_questions':['Which route?'],'work_items':[{'title':'Choose an appropriate route','status':'waiting_for_user'}]})
                answer('I could continue if you want.',True)
            else:
                invoke('ask_researcher',{'question':'Which route fits your lab?','why_it_matters':'Materials differ.','options':[{'label':'Route A','description':'One route'},{'label':'Route B','description':'Another'}],'recommendation':'I would start from Route A; it needs the fewest new materials.'})
    StudioRunner(store,engine_factory=Engine).run(thread,task['id'])
    assert len(calls)==2
    assert 'Completion review:' in calls[-1][-1]['content']
    assert store.snapshot(thread)['tasks'][0]['status']=='waiting'


def test_brief_followup_does_not_restart_an_older_unfinished_plan(tmp_path):
    store=StudioStore(tmp_path/'brief.sqlite');thread=store.create_thread()['id']
    earlier,_=store.submit(thread,'Explore a research project','earlier-request',[])
    store.start(earlier['id'])
    original=store.save_item(thread,earlier['id'],'plan','Existing plan','Still open',{
        'objective':'Compare evidence', 'constraints':[], 'open_questions':[],
        'work_items':[{'title':'Compare existing sources','status':'in_progress'}]})
    store.finish(thread,earlier['id'])
    current,_=store.submit(thread,'Briefly explain my note. Do not update documents or run tools.','brief-question',[])
    calls=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            calls.append(messages)
            assert len(calls)==1, 'An older plan must not turn a brief answer into repeated work.'
            answer('Your new constraint limits the comparisons. No saved plan was changed.',True)
    StudioRunner(store,engine_factory=Engine).run(thread,current['id'])
    snapshot=store.snapshot(thread)
    assert len(calls)==1
    assert snapshot['tasks'][-1]['status']=='completed'
    assert snapshot['research_items'][0]['id']==original['id']
    assert snapshot['research_items'][0]['version']==1
    assert not any(e['kind']=='agent.commentary' for e in store.events(thread,0))


def test_completed_report_does_not_need_another_model_wrap_up(tmp_path):
    store=StudioStore(tmp_path/'complete.sqlite');thread=store.create_thread()['id']
    task,_=store.submit(thread,'Finish a report','complete-report',[])
    calls=[]
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            calls.append(True)
            plan={'objective':'Prepare a report','constraints':[],'open_questions':[],'work_items':[{'title':'Prepare report','status':'in_progress' if len(calls)==1 else 'completed'}]}
            if len(calls)>1:plan['work_items'][0]['result_ids']=[store.snapshot(thread)['artifacts'][0]['id']]
            invoke('update_research_plan',plan)
            if len(calls)==1:
                invoke('save_document',{'title':'Saved review','content':'Completed research draft.'})
                answer('The report is saved.',True)
            else:
                raise AssertionError('No redundant model call is needed after finishing the bookkeeping.')
    StudioRunner(store,engine_factory=Engine).run(thread,task['id'])
    state=store.snapshot(thread)
    assert state['tasks'][0]['status']=='completed'
    # The point of this test is that no second model call is needed, asserted above.
    # The published text also carries the saved document, because "The report is saved."
    # with nothing to click leaves the deliverable invisible.
    assert state['messages'][-1]['text'].startswith('The report is saved.')
    assert 'document:' + state['artifacts'][0]['id'] in state['messages'][-1]['text']


def test_generator_stops_the_local_process_when_researcher_redirects(tmp_path,monkeypatch):
    from amp.tools import tc_srf_attr_generator as module
    config={'enabled':True,'backend':'local_subprocess','workdir_exists':True,'checkpoint_exists':True,'script_exists':True,'python_exists':True,'script_name':'local-fixture','python':'not-executed','checkpoint':'fixture','workdir':str(tmp_path)}
    monkeypatch.setattr(module,'tc_srf_configured',lambda:config)
    terminated=[]
    class Process:
        def __enter__(self):return self
        def __exit__(self,*args):return False
        def terminate(self):terminated.append(True)
        def communicate(self,timeout=None):return '',''
    monkeypatch.setattr(module.subprocess,'Popen',lambda *args,**kwargs:Process())
    result=module.generate_with_tc_srf(condition=build_generation_condition({'user_query':'A short cationic peptide'}),n_samples=1,seed=0,guidance_scale=4,output_root=tmp_path,is_cancelled=lambda:True)
    assert terminated and not result['ok'] and result['records']==[]
    assert result['diagnostics']['status']=='cancelled'


def test_heavy_tool_queue_is_shared_and_cancellation_releases_waiter(tmp_path, monkeypatch):
    import threading
    from studio import tools
    entered, release = threading.Event(), threading.Event()
    calls = []
    store = StudioStore(tmp_path / 'limited.sqlite', limited=True)
    jobs = []
    for i in range(2):
        thread = store.create_thread()['id']
        task, _ = store.submit(thread, 'Queue check', f'queue-{i}', [])
        store.start(task['id'])
        jobs.append((thread, task['id']))
    def operation(self, **kwargs):
        calls.append(self.task_id)
        entered.set()
        assert release.wait(5)
        return {'status': 'queue-check-only'}
    monkeypatch.setattr(StudioTools, 'evaluate_candidates', operation)
    args = {'attachment_id': 'unused-queue-check', 'research_context': 'Queue check only'}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(StudioTools(store, *jobs[0]).call, 'evaluate_candidates', args)
        assert entered.wait(3)
        second = pool.submit(StudioTools(store, *jobs[1]).call, 'evaluate_candidates', args)
        try:
            store.cancel(jobs[1][0])
            with pytest.raises(ValueError, match='Task stopped'):
                second.result(timeout=3)
            assert calls == [jobs[0][1]]
        finally:
            release.set()
        assert first.result(timeout=3)['status'] == 'queue-check-only'
    assert tools._science_slot.acquire(blocking=False)
    tools._science_slot.release()


def test_saved_analysis_and_questions_have_late_write_and_scope_guards(work):
    store,thread,task=work
    item=store.save_item(thread,task,'evaluation','Dummy evaluation','No biological values',{'summary':[]})
    other=store.create_thread()['id']
    with pytest.raises(KeyError):store.item(other,item['id'])
    store.submit(thread,'New direction','new-direction',[])
    with pytest.raises(Conflict):store.save_item(thread,task,'plan','Late','Late',{})
    with pytest.raises(Conflict):question(store,thread,task)


def test_report_is_illustrated_sanitized_scoped_and_versioned(work):
    store,thread,task=work
    # Synthetic descriptor values only; no peptide sequence fixture or generation.
    item=store.save_item(thread,task,'evaluation','Dummy evaluation','Test metadata',{'summary':[{'candidate_id':'DUMMY-001','length':12,'charge':2,'charge_ph':7.4,'status':'unvalidated'}]})
    report=assemble_report(store,thread,task,'Design review',[{'heading':'Research question','content':'A draft. <script>alert(1)</script>\n\n![beacon](https://example.invalid/private)'}],evaluation_id=item['id'])
    output=report_html(store,thread,report['artifact_id'])
    assert 'data:image/svg+xml;base64,' in output
    assert 'AMPilot astronaut' in output
    assert '<script>' not in output
    assert 'src="https://' not in output
    assert 'DUMMY-001' in output and '@media print' in output
    doc=store.snapshot(thread)['artifacts'][0]
    store.save_artifact(thread,'Human edit','Preserve this',artifact_id=doc['id'],version=1)
    proposed=assemble_report(store,thread,task,'Stale edit',[{'heading':'Context','content':'Stale'}],artifact_id=doc['id'],version=1)
    assert proposed['requires_review'] and proposed['artifact_id'] != doc['id']
    original=next(a for a in store.snapshot(thread)['artifacts'] if a['id']==doc['id'])
    assert original['content']=='Preserve this' and original['version']==2
    with pytest.raises(ValueError):
        assemble_report(store,thread,task,'Unknown citation',[{'heading':'Evidence','content':'[Invented](source:s_ffffffffffff)'}])


def test_chemical_route_has_no_plasmid_and_expression_preview_is_labeled(work,tmp_path):
    store,thread,task=work
    from studio.files import parse_file
    path=tmp_path/'inert-candidate.csv';path.write_text('candidate_id,sequence\nDUMMY-001,AAAAAAAA\n')
    store.add_attachment(thread,path.name,str(path),parse_file(path.name,path.read_bytes()),'file_inert')
    store.save_item(thread,task,'evaluation','Inert original','Parser fixture',{'attachment_id':'file_inert','summary':[{'candidate_id':'DUMMY-001','length':8}]})
    chemical=preview_construct(store,thread,task,'chemical_synthesis',candidate_ids=['DUMMY-001'])
    assert chemical['figure_id'] is None
    expression=preview_construct(store,thread,task,'recombinant_expression',candidate_ids=['DUMMY-001'])
    figure=store.item(thread,expression['figure_id'])
    assert expression['build_ready'] is False
    assert 'sequence and junctions unverified' in figure['payload']['svg']
    assert 'not to scale' in figure['payload']['svg']


def test_report_combines_batches_without_silently_combining_ph_conditions(work):
    store,thread,task=work
    ids=[]
    for n in range(3):
        item=store.save_item(thread,task,'evaluation',f'Batch {n}','Metadata',{'summary':[{'candidate_id':f'DUMMY-{n}','length':12+n,'charge':n-1,'charge_ph':7,'status':'unvalidated'}]})
        ids.append(item['id'])
    report=assemble_report(store,thread,task,'Combined review',[{'heading':'Basis','content':'Saved calculations only.'}],evaluation_ids=ids)
    output=report_html(store,thread,report['artifact_id'])
    assert all(f'DUMMY-{n}' in output for n in range(3))
    assert len(report['figures'])==1
    different=store.save_item(thread,task,'evaluation','Different pH','Metadata',{'summary':[{'candidate_id':'DUMMY-X','length':12,'charge':0,'charge_ph':5,'status':'unvalidated'}]})
    with pytest.raises(ValueError,match='same pH'):
        assemble_report(store,thread,task,'Invalid comparison',[{'heading':'Basis','content':'Do not merge these.'}],evaluation_ids=ids+[different['id']])


def test_decision_brief_is_visible_before_the_question(work):
    store,thread,old_task=work;store.finish(thread,old_task)
    task,_=store.submit(thread,'Compare and ask me about the tradeoff','decision-brief',[])
    class Engine:
        def run(self,messages,specs,invoke,answer,progress,active,config):
            invoke('ask_researcher',{'question':'Which tradeoff fits your goal?','why_it_matters':'This changes the study.','decision_context':'DUMMY-A has an unresolved evidence gap; DUMMY-B has different material requirements.','options':[{'label':'Explore A','description':'Resolve the evidence gap'},{'label':'Explore B','description':'Assess material requirements'}],'recommendation':'I would start from the first option and tighten it once results land.'})
    StudioRunner(store,engine_factory=Engine).run(thread,task['id'])
    snapshot=store.snapshot(thread)
    assert snapshot['tasks'][-1]['status']=='waiting'
    assert 'DUMMY-A' in snapshot['messages'][-1]['text']
    assert 'DUMMY-B' in snapshot['questions'][-1]['payload']['decision_context']


def test_reference_identity_does_not_treat_missing_chemistry_as_unmodified(work,monkeypatch):
    from amp.datahub import search_service
    store,thread,task=work
    class Index:
        def search(self,**kwargs):
            return {'total':2,'records':[{'internal_id':f'REF-{n}','name':'Same published name','length':12+n,'modifications':[]} for n in range(2)]}
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Index())
    result=StudioTools(store,thread,task).search_evidence('Same published name','amp')
    assert all('2 distinct records' in source['limitation'] for source in result['sources'])
    assert all(source['molecule_identity']['modifications']=='Not verified' for source in result['sources'])
    assert all('does not establish unmodified' in source['limitation'] for source in result['sources'])


def test_focused_paper_reading_preserves_reported_chemistry_and_conditions():
    from studio.papers import paper_passages
    xml='<article><body><sec><title>Materials</title><p>The reference was an 11-residue peptide with C-terminal amidation. Solubility was assessed at pH 7.0.</p></sec><sec><title>Discussion</title><p>Limitations include unverified surface retention.</p></sec></body><back><ref-list><p>A different amidation study.</p></ref-list></back></article>'
    passages=paper_passages(xml,'reference amidation pH')
    assert len(passages)==1 and passages[0]['section']=='Materials'
    assert '11-residue' in passages[0]['text'] and 'pH 7.0' in passages[0]['text']
    assert not passages[0]['truncated']


def test_inaccessible_full_text_is_an_explicit_gap_not_false_verification(monkeypatch):
    import requests
    from amp.tools import literature_mcp
    from studio.papers import read_focused_paper
    response=requests.Response();response.status_code=404
    def unavailable(*args,**kwargs):
        raise requests.HTTPError(response=response)
    monkeypatch.setattr(literature_mcp,'_get_text',unavailable)
    result=read_focused_paper('PMC123','terminal chemistry')
    assert result['status']=='unavailable' and 'HTTP 404' in result['reason']
    assert 'passages' not in result


def test_scientific_mutations_are_not_available_via_readonly_connection(work):
    store,thread,task=work
    with pytest.raises(ValueError,match='read-only'):
        StudioTools(store,thread).call('evaluate_candidates',{'attachment_id':'missing','research_context':'A review'})
    from api.studio import tools as tools_schema
    assert all(s['name'] not in {'ask_researcher','evaluate_candidates','preview_construct','assemble_research_report'} for s in tools_schema())


def test_public_online_evidence_is_reusable_without_downgrading_coverage(work):
    store,thread,task=work
    source={'id':'s_0123456789ab','collection':'online_literature','title':'Peptide surface adsorption evidence','excerpt':'A public source excerpt with limitations.','coverage':'full_text_excerpts'}
    store.save_sources(thread,[source],task)
    other=store.create_thread()['id']
    store.save_sources(other,[{**source,'coverage':'metadata','excerpt':''}])
    found=store.search_library('surface adsorption')
    assert len(found)==1 and found[0]['coverage']=='full_text_excerpts'
    private={'id':'private-note','collection':'user_note','title':'Private study','excerpt':'Private study'}
    store.save_sources(thread,[private],task)
    assert not store.search_library('private')


@pytest.mark.parametrize('sequence,cys_status',[('A'*8,'pass'),('A'*7+'C','mismatch')])
def test_whole_peptide_summary_includes_termini_and_saves_real_descriptor_dossier(work,monkeypatch,sequence,cys_status):
    from studio.research import evaluate_candidates
    from amp.analysis import ampselect_pipeline as ampselect_evaluator
    from amp.datahub import search_service
    from amp.tools import predictors
    from unittest.mock import Mock
    store,thread,task=work
    # Inert descriptor fixtures, not generated AMP designs.
    store.add_attachment(thread,'descriptor-fixture.csv','unused',{'rows':[{'candidate_id':'DUMMY-001','sequence':sequence}],'format':'csv'},'fixture-file')
    store.save_item(thread,task,'generation','Fixture constraints','Metadata',{'attachment_id':'fixture-file','condition':{'cys_bin':'none'}})
    monkeypatch.setattr(ampselect_evaluator,'_run_ampselect_pipeline',lambda *args:{'status':'ok','rows':[]})
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Mock(sequence_search=Mock(return_value={'matches':[]})))
    monkeypatch.setattr(predictors,'predict_candidate',lambda *args:[])
    result=evaluate_candidates(store,thread,task,'fixture-file',environment_ph=7.0)
    row=result['summary'][0]
    assert -1<row['charge']<0
    assert 5<row['pi']<7
    assert 'free N and C termini' in row['chemistry_assumption']
    payload=store.item(thread,result['evaluation_id'])['payload']
    assert payload['candidates'][0]['dossier']['candidate_dossier']['metric_sections']['calculated_exact']['sequence_length']['value']==8
    assert sequence not in json.dumps(payload)
    assert next(c for c in row['constraint_checks'] if c['constraint']=='cysteine exclusion')['status']==cys_status



def _agree_brief(store, thread, task):
    """The first generation in a research thread needs a brief the researcher saw.

    The guard is on prepare_candidates, not on asking, so a test that generates
    directly has to put one on record first.
    """
    question = store.ask_question(
        thread, task, "Run this batch?", "It defines the run.",
        [{"label": "Go", "description": "Run it."}, {"label": "Change it", "description": "Adjust first."}],
        question_kind="decision", design_brief={"batch_size": 4, "length_range": [10, 25],
                      "generator_constraints": "net positive charge, no cysteine",
                      "post_generation_checks": "serum stability and hemolysis are filtered or tested afterwards",
                      "deliverables": ["candidates", "evaluation", "illustrated_report"]})
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response='Go' WHERE id=?", (question["id"],))
    return question

def test_preparation_returns_an_evaluation_without_an_extra_model_decision(work,monkeypatch):
    from studio import candidates
    store,thread,task=work
    _agree_brief(store,thread,task)
    monkeypatch.setattr(candidates,'prepare_candidates',lambda *args,**kwargs:{'attachment_id':'fixture-file','count':4})
    called=[]
    def evaluate(self,**kwargs):
        called.append(kwargs);return {'evaluation_id':'saved-evaluation'}
    monkeypatch.setattr(StudioTools,'evaluate_candidates',evaluate)
    result=StudioTools(store,thread,task).prepare_candidates(4,10,25,'Test project',environment={'ph':7.0})
    assert result['evaluation']['evaluation_id']=='saved-evaluation'
    assert called==[{'attachment_id':'fixture-file','research_context':'Test project','environment_ph':7.0}]


def test_a_report_reads_argument_then_handoff_then_records(work):
    """A design study says what it found before it says what to check.

    The handoff review used to sit between the title and section 1, so a live
    report opened with a `recorded / still needed` table and three fully specified
    comparisons -- readable, but placed where the reader had not yet been told what
    was designed or why. The order is the argument, the check on it, then the
    records it was built from.
    """
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Dummy evaluation', 'Test metadata',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    report = assemble_report(
        store, thread, task, '固定化短肽设计',
        [{'heading': '1. 目标和约束', 'content': '目标写在最前面。'},
         {'heading': '9. 限制和未决项', 'content': '仍未验证。'}],
        evaluation_id=item['id'],
        handoff={'selected_candidate_ids': ['DUMMY-001'], 'molecular_form': '未修饰线性肽',
                 'comparisons': [{'question': '谁的表面保留活性最好？', 'comparison': 'A vs B',
                                  'controls': ['未修饰镜片'], 'readouts': ['log10 CFU/lens'],
                                  'interpretation': '构象或可及性问题。'}]})
    content = store.versions(thread, report['artifact_id'])[0]['content']

    goal = content.index('1. 目标和约束')
    limits = content.index('9. 限制和未决项')
    handoff = content.index('实验交接审阅')
    appendix = content.index('附录 · 已保存记录')
    assert goal < limits < handoff < appendix
    # The title and the draft banner still come first, above everything.
    assert content.index('固定化短肽设计') < goal


def test_the_contents_list_nests_a_section_under_the_section_it_belongs_to(work):
    """A flat list made the appendix look like ten more chapters.

    Every generated block -- the candidate tables, the decision record, the source
    notes, the provenance -- was a second-level heading, so a nine-section report
    produced a contents list of nineteen equals with `Analysis provenance` beside
    `Target and constraints`. The list now follows the document's own structure.
    """
    from xml.etree import ElementTree
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Dummy evaluation', 'Test metadata',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    report = assemble_report(store, thread, task, 'Design review',
                             [{'heading': 'Purpose', 'content': 'A draft.'}],
                             evaluation_id=item['id'],
                             candidate_dispositions=[{'candidate_id': 'DUMMY-001', 'status': 'selected',
                                                      'reason': 'Comparison group.'}])
    output = report_html(store, thread, report['artifact_id'])
    nav = output[output.index('<nav class="report-contents"'):]
    nav = nav[:nav.index('</nav>') + len('</nav>')]
    tree = ElementTree.fromstring(nav)

    top = tree.find('ol')
    entries = [li.find('a').text for li in top.findall('li')]
    assert 'Purpose' in entries and 'Appendix · saved records' in entries
    # The generated blocks are inside the appendix entry, not beside it.
    appendix = next(li for li in top.findall('li') if li.find('a').text == 'Appendix · saved records')
    nested = [a.text for a in appendix.findall('ol/li/a')]
    assert 'Analysis provenance' in nested and 'Analysis provenance' not in entries
    assert 'Candidate review choices' in nested
    # Every entry can actually be jumped to.
    for anchor in tree.iter('a'):
        assert f'id="{anchor.get("href")[1:]}"' in output


def test_a_chinese_report_has_no_english_heading_left_in_it(work):
    """The generated blocks are translated by a lookup table, one entry each.

    A live Chinese report carried `Open questions` in English between 来源与阅读范围
    and 分析溯源, because that heading was added without its entry. A reader does not
    care which block a heading came from; every heading in a Chinese report is in
    Chinese, or the table is out of date.
    """
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Dummy evaluation', 'Test metadata',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    # The heading that slipped through is only emitted when the plan carries one.
    StudioTools(store, thread, task).call('update_research_plan',
        {'objective': '镜片表面固定化短肽', 'open_questions': ['镜片材料型号还没定']})
    report = assemble_report(store, thread, task, '固定化短肽设计',
                             [{'heading': '1. 目标和约束', 'content': '目标写在最前面。'}],
                             evaluation_id=item['id'],
                             candidate_dispositions=[{'candidate_id': 'DUMMY-001', 'status': 'selected',
                                                      'reason': '纳入比较。'}])
    content = store.versions(thread, report['artifact_id'])[0]['content']
    headings = [line for line in content.splitlines() if line.startswith('#')]
    english = [h for h in headings if not re.search(r'[一-鿿]', h)]
    assert not english, english
    # And the generated table cells, which a heading check does not cover. A live
    # Chinese report carried "Not selected · proposed" and "No choice was supplied
    # for this report." in its disposition column.
    for leaked in ('Not selected · proposed', 'Selected · proposed', 'Deferred · proposed',
                   'No choice was supplied for this report.', 'Choice not recorded'):
        assert leaked not in content, leaked


def test_a_report_cannot_link_a_document_that_does_not_exist(work):
    """A live draft shipped `[表达构建图](document:暂无，见下方序列图)`.

    The model wrote a description where an identifier goes, and the saved report
    carried a dead link. Source and figure references were already checked against
    what the research holds; document references were not.
    """
    store, thread, task = work
    item = store.save_item(thread, task, 'evaluation', 'Dummy evaluation', 'Test metadata',
                           {'summary': [{'candidate_id': 'DUMMY-001', 'length': 12, 'charge': 2,
                                         'charge_ph': 7.4, 'status': 'unvalidated'}]})
    with pytest.raises(ValueError, match='not a saved document'):
        assemble_report(store, thread, task, 'Bad link',
                        [{'heading': '6. 生产路线', 'content': '见 [表达构建图](document:暂无，见下方序列图)。'}],
                        evaluation_id=item['id'])
    with pytest.raises(ValueError, match='not a saved document'):
        assemble_report(store, thread, task, 'Bad link',
                        [{'heading': 'Route', 'content': '[Prior draft](document:artifact_ffffffffffffffffffff)'}],
                        evaluation_id=item['id'])

    # A link to a document this research actually holds still saves, including a
    # report updating itself.
    first = assemble_report(store, thread, task, 'Earlier draft',
                            [{'heading': 'Purpose', 'content': 'A draft.'}], evaluation_id=item['id'])
    later = assemble_report(store, thread, task, 'Later draft',
                            [{'heading': 'Purpose', 'content': f"See [the earlier draft](document:{first['artifact_id']})."}],
                            evaluation_id=item['id'])
    assert later['artifact_id']
    again = assemble_report(store, thread, task, 'Later draft',
                            [{'heading': 'Purpose', 'content': f"See [this document](document:{later['artifact_id']})."}],
                            evaluation_id=item['id'], artifact_id=later['artifact_id'], version=later['version'])
    assert again['version'] > later['version']


@pytest.mark.parametrize('sequence,expected_status',[
    # The three candidates a first-time user was offered for drug-resistant A. baumannii,
    # on a budget that allowed three synthesised peptides and no more. All three satisfied
    # "positive"; the third did so at +1.55 while being last in the batch on predicted MIC
    # and on selectivity, and was presented as an equal member of the shortlist.
    ('GGVKLNIPPLKKKK','pass'),
    ('KFKRRLEIGKKFKK','pass'),
    ('GLAKTTASWLASK','marginal'),
])
def test_a_barely_cationic_candidate_is_marked_rather_than_listed_as_an_equal(work,monkeypatch,sequence,expected_status):
    from studio.research import evaluate_candidates
    from amp.analysis import ampselect_pipeline as ampselect_evaluator
    from amp.datahub import search_service
    from amp.tools import predictors
    from unittest.mock import Mock
    store,thread,task=work
    store.add_attachment(thread,'charge-fixture.csv','unused',{'rows':[{'candidate_id':'DUMMY-001','sequence':sequence}],'format':'csv'},'charge-file')
    store.save_item(thread,task,'generation','Fixture constraints','Metadata',
                    {'attachment_id':'charge-file','condition':{'charge_bin':'positive'}})
    monkeypatch.setattr(ampselect_evaluator,'_run_ampselect_pipeline',lambda *args:{'status':'ok','rows':[]})
    monkeypatch.setattr(search_service,'get_amp_database_service',lambda:Mock(sequence_search=Mock(return_value={'matches':[]})))
    monkeypatch.setattr(predictors,'predict_candidate',lambda *args:[])
    result=evaluate_candidates(store,thread,task,'charge-file',environment_ph=7.4)
    row=result['summary'][0]
    check=next(c for c in row['constraint_checks'] if c['constraint']=='charge direction')
    assert check['status']==expected_status
    # Whatever it says, it never rejects: the direction asked for was genuinely satisfied.
    assert check['status']!='mismatch'
    if expected_status=='marginal':
        assert check['conventional_floor']==2.0
        assert 'not a threshold you set' in check['note']
        assert 'low-charge control' in check['note']
    # A cationic peptide must also now read as basic, which the old pI surrogate could not show.
    assert row['pi']>9.0
