"""Reading a saved record and writing it back must round-trip.

Every case here is a call that a live turn actually made and that was refused on
argument shape alone, each costing a full model round-trip -- about 12s of the
researcher's wait -- to learn something it could not act on. Over 2026-09-22..24
these were 18% of all tool calls. None of them is a scientific guard: the plan's
result-ID rule, ask_researcher's two-option rule and the first-batch design brief
are all unchanged and are asserted here to still refuse.
"""
import pytest
from runtime.studio_store import StudioStore
from studio.tools import StudioTools


def workspace(tmp_path, said='Compare existing work.'):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, said, 'request-id', [])
    store.start(task['id'])
    return store, tid, task['id'], StudioTools(store, tid, task['id'])


def test_plan_round_trips_the_fields_the_workspace_added_for_reading(tmp_path):
    """delivery_task_id and recent_changes are returned by the save, never accepted by it."""
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Compare candidates',
        'work_items': [{'id': 'w1', 'title': 'Read saved comparison', 'status': 'planned'}]})
    echoed = store.snapshot(tid)['plan']
    assert 'delivery_task_id' in echoed and 'recent_changes' in echoed
    second = tools.call('update_research_plan', {**echoed, 'item_id': first['id'], 'version': first['version'],
        'work_items': [{'id': 'w1', 'title': 'Read saved comparison', 'status': 'in_progress'}]})
    assert second['work_items'][0]['status'] == 'in_progress'


def test_input_needs_round_trip_their_rendered_status(tmp_path):
    """effective_status is added when the plan is rendered for the model to read."""
    store, tid, task, tools = workspace(tmp_path)
    tools.call('update_research_plan', {'objective': 'Decide the route', 'work_items': [],
        'input_needs': [{'id': 'route', 'question': 'Which production route?',
                         'why_it_matters': 'It decides the next step.',
                         'recommendation': 'Start with synthesis.',
                         'options': [{'label': 'Chemical synthesis', 'description': 'Fastest first sample.'},
                                     {'label': 'Recombinant expression', 'description': 'Better once scaling.'}],
                         'effective_status': 'open', 'response': '', 'open_because': 'not asked yet'}]})
    assert store.snapshot(tid)['plan']['input_needs'][0]['id'] == 'route'


def test_partial_plan_update_inherits_what_it_does_not_restate(tmp_path):
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Compare candidates',
        'work_items': [{'id': 'w1', 'title': 'Read saved comparison', 'status': 'planned'}]})
    # Changing one work item without restating the objective.
    moved = tools.call('update_research_plan', {'item_id': first['id'], 'version': first['version'],
        'focus': 'Rechecking the comparison',
        'work_items': [{'id': 'w1', 'title': 'Read saved comparison', 'status': 'completed'}]})
    assert store.snapshot(tid)['plan']['objective'] == 'Compare candidates'
    # Changing only brief fields, restating no work items at all.
    tools.call('update_research_plan', {'objective': 'Compare candidates', 'item_id': first['id'],
        'version': moved['version'], 'current_deliverable': 'A short comparison'})
    plan = store.snapshot(tid)['plan']
    assert plan['current_deliverable'] == 'A short comparison'
    assert [w['id'] for w in plan['work_items']] == ['w1'], 'omitting work_items must not erase them'


def test_an_explicit_empty_work_list_still_clears_it(tmp_path):
    """Absence inherits; [] is a deliberate instruction and keeps its meaning."""
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Compare candidates',
        'work_items': [{'id': 'w1', 'title': 'Read saved comparison', 'status': 'planned'}]})
    tools.call('update_research_plan', {'objective': 'Compare candidates', 'item_id': first['id'],
        'version': first['version'], 'work_items': []})
    assert store.snapshot(tid)['plan']['work_items'] == []


def test_a_brand_new_plan_still_has_to_say_what_it_is_for(tmp_path):
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError, match='needs an objective'):
        tools.call('update_research_plan', {'work_items': [{'title': 'Something', 'status': 'planned'}]})


def test_the_document_tools_parameter_name_is_accepted_for_the_plan(tmp_path):
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Compare candidates', 'work_items': []})
    again = tools.call('update_research_plan', {'objective': 'Compare candidates',
        'artifact_id': first['id'], 'version': first['version'], 'work_items': [
            {'id': 'w1', 'title': 'Read saved comparison', 'status': 'planned'}]})
    assert again['id'] == first['id'], 'artifact_id named the same plan, not a second one'


def test_a_recorded_question_can_be_presented_without_retyping_it(tmp_path):
    """The delivery loop presents a need from exactly these fields; so may the model."""
    store, tid, task, tools = workspace(tmp_path)
    tools.call('update_research_plan', {'objective': 'Decide the route', 'work_items': [],
        'input_needs': [{'id': 'route', 'question': 'Which production route should we start from?',
            'why_it_matters': 'It decides whether we buy peptide or build a construct.',
            'question_kind': 'decision', 'recommendation': 'Start with synthesis.',
            'options': [{'label': 'Chemical synthesis', 'description': 'Fastest first sample.'},
                        {'label': 'Recombinant expression', 'description': 'Better once scaling.'}]}]})
    asked = tools.call('ask_researcher', {'input_id': 'route', 'question_kind': 'decision'})
    assert asked['awaiting_user']
    question = store.snapshot(tid)['questions'][-1]
    assert question['title'] == 'Which production route should we start from?'
    assert len(question['payload']['options']) == 2


def test_a_question_without_options_reaches_the_rule_that_explains_why(tmp_path):
    """The schema's required list used to preempt this guard with a bare message."""
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError, match='empty text box'):
        tools.call('ask_researcher', {'question': 'Which setting is this peptide for?',
                                      'why_it_matters': 'It changes which work is useful.'})
    with pytest.raises(ValueError, match='options: minItems=2, got 1'):
        tools.call('ask_researcher', {'question': 'Which setting is this peptide for?',
            'why_it_matters': 'It changes which work is useful.',
            'options': [{'label': 'Surface coating', 'description': 'One option only.'}]})


def test_a_question_with_no_text_anywhere_is_still_refused(tmp_path):
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError, match='question: the question the researcher will read'):
        tools.call('ask_researcher', {'why_it_matters': 'It matters.',
            'options': [{'label': 'First option', 'description': 'a'},
                        {'label': 'Second option', 'description': 'b'}]})


def test_every_missing_field_is_reported_in_one_go(tmp_path):
    """A live turn omitted why_it_matters, was refused, omitted it again, was
    refused again, then supplied it and was refused a third time for a missing
    design_brief: three model round-trips for three problems all visible on the
    first call."""
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError) as caught:
        tools.call('ask_researcher', {
            'options': [{'label': 'First option', 'description': 'a'},
                        {'label': 'Second option', 'description': 'b'}]})
    message = str(caught.value)
    assert 'missing 2 thing(s)' in message
    assert 'question:' in message and 'why_it_matters:' in message
    assert 'one per attempt' in message


def test_unknown_fields_and_the_result_id_rule_are_unchanged(tmp_path):
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError, match='Additional properties'):
        tools.call('update_research_plan', {'objective': 'x', 'work_items': [], 'invented_field': 1})
    with pytest.raises(ValueError, match='must reference an existing saved'):
        tools.call('update_research_plan', {'objective': 'x', 'work_items': [
            {'id': 'w1', 'title': 'Read it', 'status': 'completed', 'result_ids': ['doc_that_never_saved']}]})


def test_the_delivery_loop_never_hands_its_own_guard_a_call_it_must_refuse():
    """A turn that had generated and screened sixteen candidates died here.

    ask_researcher refuses a preamble repeating two or more option labels. The
    delivery loop was passing the model's draft answer -- written about that very
    question, so a restatement of those options by construction -- and its call is
    the last act of the turn, with no retry behind it. Observed three times on
    2026-09-24 alone, each ending a turn whose work was already saved.
    """
    from studio.agent import _context_without_the_card
    options = [{'label': '按 selectivity 收窄'}, {'label': '按 predicted MIC 收窄'},
               {'label': '保留多样性 panel'}]
    restated = ('下一步需要你选一个收窄轴。- **按 selectivity 收窄**：先保留 HC50 更高的条目。'
                '- **按 predicted MIC 收窄**：优先保留预测 MIC 更低的条目。'
                '- **保留多样性 panel**：保留长度、电荷不同的几条。')
    assert _context_without_the_card(restated, options) == ''
    analysis = '本批 16 条候选的 selectivity 中位数为 3.2，其中 5 条 HC50 预测高于阈值。'
    assert _context_without_the_card(analysis, options) == analysis, 'real analysis must survive'
    assert _context_without_the_card(analysis, []) == analysis
    assert _context_without_the_card('', options) == ''


def test_a_replayed_question_reaches_the_researcher_after_the_preamble_is_dropped(tmp_path):
    from studio.agent import _context_without_the_card
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': 'By selectivity', 'description': 'Keep the higher HC50 rows.'},
               {'label': 'By predicted MIC', 'description': 'Keep the lower predicted MIC rows.'}]
    draft = 'Pick one: By selectivity, or By predicted MIC, whichever you prefer.'
    # Two layers, and neither one refuses. The loop trims before it calls, so a
    # duplicate preamble never reaches the tool; the tool drops it anyway for calls
    # the model makes itself. Either way the question is asked and the labels are
    # printed once.
    assert _context_without_the_card(draft, options) == ''
    asked = tools.call('ask_researcher', {'question': 'Which axis should narrow the batch?',
        'why_it_matters': 'It decides which candidates survive.', 'options': options,
        'recommendation': 'Start from selectivity.', 'question_kind': 'decision',
        'decision_context': draft})
    assert asked['awaiting_user']
    assert any('decision_context' in note for note in asked['auto_repaired'])
    card = store.snapshot(tid)['questions'][-1]
    assert not card['payload'].get('decision_context')


def test_a_stale_input_id_asks_the_question_directly_instead_of_refusing(tmp_path):
    """The refusal's own advice was "ask a direct question without input_id".

    The call already carried its question, its reason and its options, so it WAS
    that direct question -- taking the stale id off is the whole repair. Sending it
    back spent a model round-trip to be told to do what could just be done, twice
    in one 2026-09-24 thread.
    """
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': 'Chemical synthesis', 'description': 'Fastest first sample.'},
               {'label': 'Recombinant expression', 'description': 'Better once scaling.'}]
    asked = tools.call('ask_researcher', {
        'input_id': 'a_need_that_was_never_recorded',
        'question': 'Which production route should we start from?',
        'why_it_matters': 'It decides whether we buy peptide or build a construct.',
        'options': options, 'recommendation': 'Start with synthesis.', 'question_kind': 'decision'})
    assert asked['awaiting_user']
    assert not asked.get('input_id'), 'the stale id must not be recorded against the question'
    assert any('a_need_that_was_never_recorded' in note for note in asked['auto_repaired'])
    card = store.snapshot(tid)['questions'][-1]
    assert card['title'] == 'Which production route should we start from?'
    assert len(card['payload']['options']) == 2


def test_a_real_input_id_is_still_linked_and_a_resolved_one_still_refused(tmp_path):
    """Dropping a stale id must not stop a good one from linking, or let an
    already-answered need be asked a second time."""
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': 'Chemical synthesis', 'description': 'Fastest first sample.'},
               {'label': 'Recombinant expression', 'description': 'Better once scaling.'}]
    tools.call('update_research_plan', {'objective': 'Decide the route', 'work_items': [],
        'input_needs': [{'id': 'route', 'question': 'Which production route?',
                         'why_it_matters': 'It decides the next step.',
                         'recommendation': 'Start with synthesis.', 'options': options}]})
    asked = tools.call('ask_researcher', {'input_id': 'route', 'question_kind': 'decision'})
    assert asked['input_id'] == 'route'
    assert 'auto_repaired' not in asked
    with pytest.raises(ValueError, match='already has an answer or a pending question'):
        tools.call('ask_researcher', {'input_id': 'route', 'question_kind': 'decision'})


def _answered(store, tid, task, question, options, response):
    store.ask_question(tid, task, question, 'It changes which work is useful.', options,
                       '', 'clarification', recommendation='Start from the first.')
    q = store.snapshot(tid)['questions'][-1]
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", (response, q['id']))
    return q


def test_the_context_states_when_a_reply_named_none_of_the_options(tmp_path):
    """The "not sure" button sends a sentence carrying an instruction; a researcher
    typing their own words sends four characters, and the same situation reached the
    model looking like an ordinary answer. The two runs diverged completely -- typed:
    no search, no candidates, an opinion about which option was 更稳妥; button: two
    searches, a source read, fifteen references and an explicit refusal to converge.
    The fact is now on the record instead of being inferred from wording."""
    from studio.input_needs import answer_selection
    from studio.agent import context_messages
    options = [{'label': '开放伤口接触', 'description': '看渗出液环境。'},
               {'label': '体表接触', 'description': '看长期表面抗菌。'}]
    base = {'status': 'answered', 'payload': {'options': options}}
    assert answer_selection({**base, 'response': '开放伤口接触'})['option_named_by_the_reply'] == '开放伤口接触'
    typed = answer_selection({**base, 'response': '不太清楚，你觉得呢'})
    assert typed['option_named_by_the_reply'] is None and typed['options_offered'] == 2
    assert '不确定' not in str(typed), 'it must not claim to know what they meant'
    # A reply that names no option may equally be a redirection, and the record says
    # only what is on file.
    assert answer_selection({**base, 'response': '我们其实是做导尿管的'})['option_named_by_the_reply'] is None
    assert answer_selection({**base, 'status': 'pending', 'response': ''}) is None
    assert answer_selection({'status': 'answered', 'response': '随便', 'payload': {'options': []}}) is None

    store, tid, task, tools = workspace(tmp_path)
    store.ask_question(tid, task, '这个敷料用在哪？', 'It changes the screen.', options,
                       '', 'clarification', recommendation='Start from the first.')
    q = store.snapshot(tid)['questions'][-1]
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", ('不太清楚', q['id']))
    rendered = context_messages(store.snapshot(tid))[0]['content']
    assert 'option_named_by_the_reply' in rendered, 'the turn must be able to see it'


def test_work_waiting_on_a_declined_choice_does_not_fail_the_turn(tmp_path):
    """A researcher deferred which way a dressing should carry the peptide. The turn
    did the literature work anyway, read four sources and linked them, and its single
    work item -- 确定敷料中抗菌肽的使用方式 -- stayed in_progress because the choice it
    names is the one that had just been declined. The loop failed a turn that owed
    nothing, while telling the model to check five other things that were all fine."""
    from studio.input_needs import park_work_blocked_by_a_declined_choice
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '表面留存', 'description': '固定在表面。'},
               {'label': '缓慢释放', 'description': '逐步释放。'}]
    doc = tools.create_document('证据比较', '两条路线的现有证据。')
    tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': [
        {'id': 'mode', 'title': '确定敷料中抗菌肽的使用方式', 'status': 'in_progress',
         'scope': 'current_request', 'result_ids': [doc['id']]}]})
    _answered(store, tid, task, '你希望抗菌肽留在表面还是慢慢释放？', options,
              '这一点我还不确定。请保留为未知，说明你的暂定建议，并继续目前能做的工作。')
    parked = park_work_blocked_by_a_declined_choice(store, tid, store.snapshot(tid), task)
    assert parked == ['确定敷料中抗菌肽的使用方式']
    item = store.snapshot(tid)['plan']['work_items'][0]
    assert item['status'] == 'deferred'
    assert 'Parked automatically' in item['note']
    assert item['result_ids'] == [doc['id']], 'the work it did must stay linked'


def test_nothing_is_parked_without_a_declined_choice_on_file(tmp_path):
    """Without that evidence an in_progress item means what it says."""
    from studio.input_needs import park_work_blocked_by_a_declined_choice
    store, tid, task, tools = workspace(tmp_path)
    tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': [
        {'id': 'mode', 'title': '确定使用方式', 'status': 'in_progress', 'scope': 'current_request'}]})
    assert park_work_blocked_by_a_declined_choice(store, tid, store.snapshot(tid), task) == []
    # A question the researcher actually answered is not a declined choice either.
    options = [{'label': '表面留存', 'description': '固定。'}, {'label': '缓慢释放', 'description': '释放。'}]
    _answered(store, tid, task, '留在表面还是慢慢释放？', options, '表面留存')
    assert park_work_blocked_by_a_declined_choice(store, tid, store.snapshot(tid), task) == []
    assert store.snapshot(tid)['plan']['work_items'][0]['status'] == 'in_progress'


def test_the_same_choice_reworded_is_still_the_same_choice(tmp_path):
    """Matching the wording caught nothing. A researcher typed "不太清楚，你觉得呢" and
    the next turn asked "你想先选哪种：1）慢慢释放；2）表面固定；3）两条都保留做比较？" --
    a different sentence offering two of the same three options. That run did no
    searching, generated nothing, and spent itself asking again."""
    store, tid, task, tools = workspace(tmp_path, said='请用中文比较已有研究，并讨论下一步。')
    first = [{'label': '慢慢释放', 'description': '持续抑菌。'},
             {'label': '表面固定', 'description': '少释放。'},
             {'label': '还不确定', 'description': '两条并行。'}]
    tools.call('ask_researcher', {'question': '你更想先做哪一种：慢慢放出抗菌肽，还是尽量不释放？',
        'why_it_matters': '决定后续路线。', 'options': first, 'recommendation': '先按慢慢释放。'})
    q = store.snapshot(tid)['questions'][-1]
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", ('不太清楚，你觉得呢', q['id']))
    reworded = [{'label': '慢慢释放', 'description': '持续抑菌。'},
                {'label': '表面固定', 'description': '少释放。'},
                {'label': '两条都保留比较', 'description': '并行。'}]
    with pytest.raises(ValueError, match='same choice again, reworded') as caught:
        tools.call('ask_researcher', {'question': '你想先选哪种：1）慢慢释放；2）表面固定；3）两条都保留做比较？',
            'why_it_matters': '决定后续路线。', 'options': reworded, 'recommendation': '先按慢慢释放。'})
    # The refusal has to say what to do instead, not only that this is refused.
    assert '不太清楚，你觉得呢' in str(caught.value), 'it should quote what they already said'
    assert 'assumptions' in str(caught.value)


def test_a_genuinely_different_choice_is_still_allowed(tmp_path):
    """One shared label is a shared vocabulary, not a repeated question."""
    store, tid, task, tools = workspace(tmp_path, said='请用中文比较已有研究，并讨论下一步。')
    first = [{'label': '慢慢释放', 'description': '持续抑菌。'}, {'label': '表面固定', 'description': '少释放。'}]
    tools.call('ask_researcher', {'question': '抗菌肽怎么留在敷料里？', 'why_it_matters': '决定路线。',
        'options': first, 'recommendation': '先按慢慢释放。'})
    q = store.snapshot(tid)['questions'][-1]
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", ('慢慢释放', q['id']))
    later = [{'label': '慢慢释放', 'description': '同一个词，不同的问题。'},
             {'label': '先做体外筛选', 'description': '不同的决定。'}]
    asked = tools.call('ask_researcher', {'question': '下一步先做哪项实验？', 'why_it_matters': '决定首轮读数。',
        'options': later, 'recommendation': '先做体外筛选。'})
    assert asked['awaiting_user']


def test_the_record_does_not_claim_which_option_was_taken(tmp_path):
    """An earlier version said WHICH option the turn adopted, by finding a label in
    the answer. A live run proved that unsound: offered 释放型 / 表面保留型 / 两种都看,
    the turn adopted the second and wrote it "表面保留/弱缓释", matching no label, while
    the only label appearing literally was 释放型 -- in the closing offer to switch to
    it later. The record stated the opposite of what the turn was doing."""
    from studio.input_needs import record_unresolved_choice
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '释放型', 'description': '慢慢释放。'},
               {'label': '表面保留型', 'description': '固定在表面。'},
               {'label': '两种都看', 'description': '并行比较。'}]
    tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': []})
    _answered(store, tid, task, '你更希望它慢慢释放，还是固定在材料表面？', options, '不太清楚，你觉得呢')
    answer = '我先按**表面保留/弱缓释**来推进。之后如果你更想让肽扩散，再切到**释放型**也可以。'
    added = record_unresolved_choice(store, tid, store.snapshot(tid), task, answer)
    assert len(added) == 1
    assert '释放型' not in added[0] and '表面保留' not in added[0], 'it must name no option at all'
    assert '没有选定任何给出的选项' in added[0]
    assert '不太清楚，你觉得呢' in added[0]


def test_it_records_beside_the_model_s_own_assumptions_without_contradicting_them(tmp_path):
    """A run recorded 当前材料是用于伤口敷料 and 尚未提供具体基材 -- neither about a
    route -- while the answer led with 先做持续释放, so the premise the work rested on
    lived in prose alone. Testing whether an assumption covers the choice does not
    work: a model that does record its route writes 表面保留/弱缓释 where the label says
    表面保留型. This names no option, so it cannot contradict one that does."""
    from studio.input_needs import record_unresolved_choice
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '释放型', 'description': '慢慢释放。'}, {'label': '表面保留型', 'description': '固定。'}]
    tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': [],
        'assumptions': ['默认先按表面保留/弱缓释进行后续比较。']})
    _answered(store, tid, task, '你更希望它慢慢释放，还是固定在材料表面？', options, '不太清楚')
    added = record_unresolved_choice(store, tid, store.snapshot(tid), task, '我先按表面保留推进。')
    assert len(added) == 1
    assert '释放型' not in added[0] and '表面保留型' not in added[0], 'still names no option'
    assumptions = store.snapshot(tid)['plan']['assumptions']
    assert '默认先按表面保留/弱缓释进行后续比较。' in assumptions, "the model's own is kept"
    # And it does not pile up a second copy of itself on the next turn.
    assert record_unresolved_choice(store, tid, store.snapshot(tid), task, '我先按表面保留推进。') == []


def test_nothing_is_recorded_when_the_reply_chose_an_option(tmp_path):
    from studio.input_needs import choices_left_unresolved
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '释放型', 'description': '慢慢释放。'}, {'label': '表面保留型', 'description': '固定。'}]
    _answered(store, tid, task, '你更希望它慢慢释放，还是固定在材料表面？', options, '释放型')
    assert choices_left_unresolved(store.snapshot(tid), '好，按释放型继续。') == []


def test_a_follow_up_after_a_real_choice_is_not_a_repeat(tmp_path):
    """A run chose 先下调疏水性, the batch came back short, and the turn was blocked
    three times from asking which knob to turn next from the same menu. Re-offering a
    menu nobody answered is repetition; re-offering one they used is work continuing."""
    store, tid, task, tools = workspace(tmp_path, said='请用中文比较已有研究，并讨论下一步。')
    menu = [{'label': '先下调疏水性', 'description': '降疏水。'},
            {'label': '先提高正电一档', 'description': '升电荷。'},
            {'label': '先放宽长度窗', 'description': '放长度。'}]
    tools.call('ask_researcher', {'question': '第一批偏少，先调哪个？', 'why_it_matters': '决定下一批约束。',
        'options': menu, 'recommendation': '先下调疏水性。'})
    q = store.snapshot(tid)['questions'][-1]
    with store.connect(True) as db:
        db.execute("UPDATE questions SET status='answered',response=? WHERE id=?", ('先下调疏水性', q['id']))
    again = tools.call('ask_researcher', {'question': '还是偏少，接下来调哪个？', 'why_it_matters': '决定再下一批。',
        'options': [{'label': '先提高正电一档', 'description': '升电荷。'},
                    {'label': '先放宽长度窗', 'description': '放长度。'}],
        'recommendation': '先提高正电一档。'})
    assert again['awaiting_user'], 'a follow-up after a real choice must go through'


def test_a_generator_returning_nothing_stops_the_constraint_interrogation(tmp_path):
    """One run asked for candidates ten times over eleven minutes -- widening the
    length window, dropping the charge bin, changing hydrophobicity -- while every
    call came back "no candidates passing the basic checks", and between them kept
    asking the researcher which limit to relax. Nothing counted those: the tool had
    succeeded each time, so no refusal was recorded."""
    import json as _json
    from studio.agent import StudioRunner, ResearchProgressStopped
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / 'gen.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '帮我生成一批候选', 'req-empty', [])
    seen = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            for attempt in range(5):
                out = invoke('prepare_candidates', {'count': 16, 'min_length': 12 + attempt,
                    'max_length': 20, 'research_context': '创面敷料',
                    'constraints': {'charge_bin': 'positive', 'hydrophobicity_bin': 'low'}})
                seen.append(out)
            answer('done', True)

    class Tools:
        """The generator succeeds and yields nothing, exactly as the live one did."""
        def __init__(self, *a, **k): pass
        normalize_arguments = staticmethod(lambda name, args: args)
        validate_arguments = staticmethod(lambda name, args: None)
        def call(self, name, args):
            return {'status': 'no_candidates', 'reason': 'The configured local generator returned no candidates passing the basic checks.'}
        def recovery_info(self, name, args): return {}
        def saved_analysis_previews(self): return []

    import studio.agent as agent
    original = agent.StudioTools
    agent.StudioTools = Tools
    try:
        StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    finally:
        agent.StudioTools = original
    # Three calls are made; the third raises before returning, so two results land.
    assert len(seen) == 2, f'it must stop on the third empty batch, got {len(seen)} results'
    failed = store.snapshot(tid)['tasks'][-1]
    assert failed['status'] == 'failed'
    assert 'not the constraints being too tight' in failed['error']


def test_the_turn_is_told_up_front_that_saving_needs_a_refreshed_plan(tmp_path):
    """Fifteen live turns did the research, went to save, and were sent back to call
    update_research_plan first -- a model round-trip each, spent on an ordering rule
    rather than on the work."""
    from studio.agent import context_messages
    store, tid, task, tools = workspace(tmp_path)
    tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': []})
    rendered = context_messages(store.snapshot(tid))[0]['content']
    assert '"refreshed_for_this_request": true' in rendered.lower().replace("'", '"')
    assert 'saving_is_blocked_until_you_refresh_it' not in rendered

    # A later turn inherits the plan, and the plan no longer names it.
    later, _ = store.submit(tid, '把结果写成报告', 'second-request', [])
    store.start(later['id'])
    rendered = context_messages(store.snapshot(tid))[0]['content']
    assert 'saving_is_blocked_until_you_refresh_it' in rendered
    assert 'required_outputs' in rendered
    # The guard itself lives in the runner's invoke wrapper, not in the tool, so the
    # statement above is the only place a turn can learn this before it spends a call.
    import inspect
    from studio import agent
    assert 'Refresh update_research_plan for THIS request before saving' in inspect.getsource(agent.StudioRunner._run_turn)


def test_a_document_read_back_can_be_written_back(tmp_path):
    """read_document returns a version; update_document and create_document do not
    take one. Three live saves were refused for carrying what they had just read."""
    store, tid, task, tools = workspace(tmp_path)
    created = tools.call('create_document', {'title': '起步手卡', 'content': '正文。', 'version': 1})
    read = tools.call('read_document', {'artifact_id': created['id']})
    assert read['version'] == 1
    updated = tools.call('update_document', {'artifact_id': created['id'], 'title': read['title'],
                                             'content': '改过的正文。', 'version': read['version']})
    assert updated['version'] == 2


def test_updating_a_report_inherits_the_title_it_is_updating(tmp_path):
    """Three live saves were refused for a missing title while naming the very
    document whose title it would be."""
    store, tid, task, tools = workspace(tmp_path)
    doc = tools.create_document('008/005 起步手卡', '第一版。')
    resolved = tools.resolve_report_inputs({'artifact_id': doc['id'], 'sections': [{'heading': 'A', 'content': 'B'}]})
    assert resolved['title'] == '008/005 起步手卡'
    tools.validate_report_dependencies(**resolved)
    # A brand-new report still has to say what it is.
    with pytest.raises(ValueError, match='A new report needs a title'):
        tools.validate_report_dependencies(sections=[{'heading': 'A', 'content': 'B'}])


def test_every_field_the_workspace_adds_to_a_plan_can_be_sent_back(tmp_path):
    """Found by driving the whole workflow: a turn echoed the plan record's own
    created/updated timestamps and was refused. The context's derived fields --
    including the ones added to tell a turn that saving needs a refreshed plan --
    would do the same."""
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': '为敷料加入抗菌肽', 'work_items': []})
    echoed = {**store.snapshot(tid)['plan'], 'created': '2026-09-24T08:00:00Z',
              'updated': '2026-09-24T08:10:00Z', 'needs_update_for_latest_direction': True,
              'refreshed_for_this_request': False,
              'saving_is_blocked_until_you_refresh_it': 'call update_research_plan first',
              'item_id': first['id'], 'version': first['version'],
              'work_items': [{'id': 'w1', 'title': '读证据', 'status': 'in_progress'}]}
    again = tools.call('update_research_plan', echoed)
    assert again['work_items'][0]['status'] == 'in_progress'


def test_a_question_record_can_be_presented_again_as_it_was_read(tmp_path):
    """A saved question keeps its text under `title` and carries bookkeeping besides;
    a turn reading one to present it sent all of it back."""
    store, tid, task, tools = workspace(tmp_path, said='请用中文比较已有研究，并讨论下一步。')
    asked = tools.call('ask_researcher', {
        'title': '要走哪条生产路线？', 'why_it_matters': '决定后面是采购还是构建。',
        'options': [{'label': '化学合成', 'description': '最快拿到样品。'},
                    {'label': '重组表达', 'description': '放大时更合适。'}],
        'recommendation': '先做化学合成。', 'id': 'question_echoed', 'status': 'pending',
        'response': '', 'created': '2026-09-24T08:00:00Z'})
    assert asked['awaiting_user']
    assert store.snapshot(tid)['questions'][-1]['title'] == '要走哪条生产路线？'


def test_a_flagged_candidate_is_listed_everywhere_it_still_appears():
    """A live report spent 467 seconds and six review rounds being told that
    AMP-d9ae6f-015 was not in the retained working set -- the decision was 只保留 013
    throughout -- fixing one mention each round while the next one waited."""
    from studio.claim_review import every_mention_of_flagged_candidates
    args = {'title': '交接稿', 'sections': [
        {'heading': '工作集', 'content': '当前工作集为 AMP-d9ae6f-013（主构建）和 AMP-d9ae6f-015（长度对照）。'},
        {'heading': '实验计划', 'content': '首轮 MIC 覆盖 AMP-d9ae6f-013 与 AMP-d9ae6f-015 的自由液体制备。'},
        {'heading': '只提到保留的那条', 'content': 'AMP-d9ae6f-013 走重组表达。'}],
        'handoff': {'candidate_ids': ['AMP-d9ae6f-013', 'AMP-d9ae6f-015']},
        'candidate_dispositions': [{'candidate_id': 'AMP-d9ae6f-015', 'status': 'selected', 'reason': '长度对照'}]}
    findings = [{'kind': 'decision_invention',
                 'quote': '当前工作集为 AMP-d9ae6f-013（主构建）和 AMP-d9ae6f-015（长度对照）。',
                 'correction': '当前工作集仅为 AMP-d9ae6f-013（主构建）。',
                 'basis': 'Confirmed decision answer is 只保留 013, with no retained AMP-d9ae6f-015.'}]
    places = every_mention_of_flagged_candidates(args, findings)
    assert set(places) == {'AMP-d9ae6f-015'}, 'only the candidate the review objected to'
    where = places['AMP-d9ae6f-015']
    assert '工作集' in where and '实验计划' in where and 'handoff' in where
    assert any('candidate_dispositions' in w for w in where)
    assert '只提到保留的那条' not in where

    # A finding about something other than a decision does not trigger the listing.
    assert every_mention_of_flagged_candidates(args, [{'kind': 'causal_overclaim', 'quote': '净电荷更高'}]) == {}
    # And a correction naming no candidate says nothing rather than guessing: the
    # first round's quote named the retained candidate as well as the invented one.
    assert every_mention_of_flagged_candidates(args, [{'kind': 'decision_invention',
        'quote': '当前工作集为 AMP-d9ae6f-013（主构建）和 AMP-d9ae6f-015（长度对照）。',
        'correction': 'The working set should contain only the retained main candidate.'}]) == {}


def test_a_direction_with_no_work_behind_it_does_not_end_the_turn(tmp_path):
    """Asked which way a dressing should carry the peptide, a researcher typed
    "不太清楚，你觉得呢". The turn replied with four hundred words recommending one
    route and called nothing at all -- no search, no candidates, not even a plan
    update. Twice, on different days. Blocking the two easier exits (deciding for
    them, asking again reworded) made another run search and read; this was the exit
    left."""
    from studio.input_needs import took_a_direction_without_doing_anything
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '主要留在表面', 'description': '接触杀菌。'},
               {'label': '慢慢释放', 'description': '扩散覆盖。'}]
    store.ask_question(tid, task, '抗菌肽你更想让它留在表面还是慢慢释放？',
                       'It changes which work is useful.', options, '', 'clarification',
                       recommendation='Start from the first.')
    question = store.snapshot(tid)['questions'][-1]
    store.submit(tid, '不太清楚，你觉得呢', 'answer-card', [], question['id'])
    answer = '如果你现在没有明确场景，我建议先按主要留在材料表面来做第一版。'
    snap = store.snapshot(tid)
    note = took_a_direction_without_doing_anything(snap, answer, set())
    assert note and 'did no work' in note
    # Bookkeeping is not work; a plan update on its own leaves the direction bare.
    assert took_a_direction_without_doing_anything(snap, answer, {'update_research_plan', 'ask_researcher'})
    # One real retrieval clears it. This judges presence, not quality.
    assert took_a_direction_without_doing_anything(snap, answer, {'search_evidence'}) is None


def test_a_turn_answering_a_chosen_option_is_not_asked_for_more(tmp_path):
    """Only a declined choice triggers it. A researcher who picked a route and got a
    short confirmation back is not owed a literature review for it."""
    from studio.input_needs import took_a_direction_without_doing_anything
    store, tid, task, tools = workspace(tmp_path)
    options = [{'label': '主要留在表面', 'description': '接触杀菌。'},
               {'label': '慢慢释放', 'description': '扩散覆盖。'}]
    store.ask_question(tid, task, '抗菌肽你更想让它留在表面还是慢慢释放？',
                       'It changes which work is useful.', options, '', 'clarification',
                       recommendation='Start from the first.')
    question = store.snapshot(tid)['questions'][-1]
    store.submit(tid, '主要留在表面', 'answer-card', [], question['id'])
    assert took_a_direction_without_doing_anything(
        store.snapshot(tid), '好，按主要留在表面继续。', set()) is None


def test_an_answer_that_arrives_twice_is_published_once():
    """A live answer came back as its own text twice over, 537 characters of which
    the second half repeated the first exactly. Publication replaces rather than
    appends and no review had run, so it arrived that way."""
    from studio.agent import StudioRunner
    import inspect
    source = inspect.getsource(StudioRunner._run_turn)
    assert 'collapsed_duplicate' in source
    body = '我先按渗液多的慢性伤口来起草路线，因为这类场景最容易把释放、耐盐、抗蛋白酶、保留活性这些问题都暴露出来。'
    doubled = body + body
    half = doubled[:len(doubled) // 2].strip()
    assert half == doubled[len(doubled) // 2:].strip() and half == body
    # A normal answer is never its own two halves.
    ordinary = body + '如果你的敷料其实是别的创面，设计会换一套。'
    assert ordinary[:len(ordinary) // 2].strip() != ordinary[len(ordinary) // 2:].strip()


def test_the_missing_options_refusal_also_asks_for_the_recommendation(tmp_path):
    """A live turn hit the two rules in sequence -- options, then recommendation --
    and then abandoned the tool, writing its question and all three alternatives into
    the chat as prose, where nothing records the answer."""
    store, tid, task, tools = workspace(tmp_path)
    with pytest.raises(ValueError, match='empty text box') as caught:
        tools.call('ask_researcher', {'question': '这块敷料用在什么伤口？',
                                      'why_it_matters': '决定后面比较哪类载体。'})
    assert 'recommendation' in str(caught.value)
    assert 'another round-trip' in str(caught.value)


def test_a_question_written_into_the_chat_is_sent_to_the_card(tmp_path):
    """One run asked 你们希望抗菌肽是可释放到伤口里，还是尽量固定在敷料表面不怎么释放？ in
    ninety-one characters, having called nothing. Another reached the tool, was
    refused twice -- missing options, then missing recommendation -- and wrote the
    question and all three alternatives into the chat instead. A question in prose
    records nothing: the reply arrives as an ordinary message with no options stored
    and nothing to read it back against."""
    from studio.input_needs import asked_in_prose_instead_of_on_a_card
    store, tid, task, tools = workspace(tmp_path, said='请用中文比较已有研究，并讨论下一步。')
    prose = ('我先确认一个点：你们希望抗菌肽是**可释放**到伤口里，还是尽量固定在敷料表面不怎么释放？')
    note = asked_in_prose_instead_of_on_a_card(store.snapshot(tid), prose, set(), task)
    assert note and 'no question card was created' in note

    # An answer that is not a question is left alone, whatever else the turn did.
    assert asked_in_prose_instead_of_on_a_card(
        store.snapshot(tid), '这一批的 selectivity 中位数是 3.2。', set(), task) is None
    # Having searched is not an exemption. A fourth live run read the researcher's own
    # uploaded backbone, assessed it well, and still closed with "你想先走哪一种？" and
    # two alternatives in the prose, with nothing to record the answer against.
    assert asked_in_prose_instead_of_on_a_card(store.snapshot(tid), prose, {'search_evidence'}, task)
    # Putting something on the record for them is the exemption.
    assert asked_in_prose_instead_of_on_a_card(
        store.snapshot(tid), prose, {'propose_decision'}, task) is None
    # A third run put the question in the middle and its three alternatives below it as
    # a numbered list, then closed with a full stop, so ending-on-a-question-mark missed
    # it. The list IS the card's options field, written into prose.
    listed = ('我先把设计框架定住。\n\n'
              '**你们更想要哪一种凝胶行为？**\n'
              '1. **可释放型**：肽能从凝胶里释放出来。\n'
              '2. **表面滞留型**：肽尽量留在皮损表面。\n'
              '3. **不确定**：先按可释放型做探索。\n\n'
              '这个选择会改变我接下来重点找的证据和候选偏好。')
    assert asked_in_prose_instead_of_on_a_card(store.snapshot(tid), listed, set(), task)
    # A list that is not answering a question of its own is not this.
    assert asked_in_prose_instead_of_on_a_card(store.snapshot(tid),
        '这一批的结果如下。\n1. 中位 selectivity 3.2。\n2. 两条过线。\n以上都是探索性预测。', set(), task) is None
    # And once the card exists, the prose above it is fine.
    tools.call('ask_researcher', {'question': '抗菌肽是释放还是固定？', 'why_it_matters': '决定载体路线。',
        'options': [{'label': '可释放', 'description': '进入创面液。'},
                    {'label': '表面固定', 'description': '留在材料上。'}],
        'recommendation': '先按可释放起步。'})
    assert asked_in_prose_instead_of_on_a_card(store.snapshot(tid), prose, set(), task) is None
    assert asked_in_prose_instead_of_on_a_card(store.snapshot(tid), listed, set(), task) is None


def test_a_turn_that_ends_by_asking_permission_is_sent_back():
    """A run that had searched, read four sources and given a grounded comparison
    still closed with 如果你愿意，我下一步可以继续把…给你比出来. The opening sentence
    was the request. The contract says end with the result and what is open, not a
    request for permission for work already asked for."""
    from studio.input_needs import offered_instead_of_finishing
    # A later turn that had generated and evaluated sixteen candidates closed with the
    # same offer one character outside the pattern: 如果你要 rather than 如果你愿意.
    assert offered_instead_of_finishing('这批已经评估完。\n'
        '如果你要，我下一步可以直接把这批整理成一个简短的候选比较表，并把后续水凝胶路线一起接上。')
    assert offered_instead_of_finishing('有需要我可以再补一轮对照。')
    # And with slack on both sides: 现在 between 你 and 要, and 我会 rather than 我可以.
    assert offered_instead_of_finishing('首批已生成。\n如果你现在要继续，我会优先把制剂路线和实验参数压实。')
    # A conditional that is not an offer of work stays a conditional.
    assert offered_instead_of_finishing('如果你要做 MIC，请用 RPMI-1640 而不是 MHB。') is None
    closing = ('没有更多材料信息前，我会把持续释放当主路线。\n'
               '如果你愿意，我下一步可以继续把这条主路线下更适合敷料的抗菌肽类型和载入方式给你比出来。')
    note = offered_instead_of_finishing(closing)
    assert note and 'not theirs to approve again' in note
    # It hands the judgement back rather than making it: a genuinely new offer is
    # named as one worth keeping.
    assert 'genuinely new' in note

    for english in ['If you want, I can next compare the loading routes for you.',
                    "If you'd like, I could then draft the experiment plan."]:
        assert offered_instead_of_finishing(english), english
    # An ending that carries the result and the open question is left alone.
    assert offered_instead_of_finishing(
        '把持续释放当主路线，表面固定当备选对照。还没定的是你们有没有成熟的接枝工艺。') is None
    # And an offer that is not the closing line is not the closing shape.
    assert offered_instead_of_finishing(
        '如果你愿意我可以先查文献。\n\n结论：持续释放更适合渗出液多的创面。') is None


def test_a_report_that_cannot_clear_review_is_saved_carrying_the_objections():
    """One run spent eight minutes searching, reading and drafting, could not get the
    draft past the check, and delivered nothing -- while the researcher, who reads
    every turn, could have judged a flagged sentence themselves. What they cannot
    judge is a document they never receive."""
    from studio.claim_review import unresolved_findings_section
    findings = [
        {'kind': 'decision_invention',
         'quote': '当前工作集为 AMP-d9ae6f-013（主构建）和 AMP-d9ae6f-015（长度对照）。',
         'correction': '当前工作集仅为 AMP-d9ae6f-013（主构建）。',
         'basis': '已记录的研究者决定是“只保留 013”。'},
        {'kind': 'provenance_invention', 'quote': 'trypsin-like 5、elastase-like 4、chymotrypsin-like 2',
         'correction': 'trypsin-like 5、elastase-like 4', 'basis': '未见 chymotrypsin-like 2 这一已保存证据。'}]
    section = unresolved_findings_section(findings, chinese=True)
    assert section and '2 处' in section['content']
    assert '不要当成已核对的结论引用' in section['content']
    for finding in findings:
        assert finding['quote'] in section['content'], 'every objection is quoted'
        assert finding['basis'] in section['content'], 'with the reason given'
    assert '待你复核' in section['heading']

    english = unresolved_findings_section([{'kind': 'causal_overclaim', 'quote': 'lower aggregation risk',
                                            'correction': 'the descriptor is higher, not lower',
                                            'basis': 'saved value is 0.32 against 0.242'}], chinese=False)
    assert 'did not clear' in english['content'] and 'not verified' in english['content']
    assert unresolved_findings_section([], chinese=True) is None
    assert unresolved_findings_section([{'kind': 'x', 'quote': ''}], chinese=True) is None

    # An objection whose sentence a later round already corrected is not printed: a live
    # report was saved flagging "cation-adjusted Mueller-Hinton broth" with that phrase
    # nowhere in the document, and the researcher had nothing to go and look at.
    draft = '当前工作集为 AMP-d9ae6f-013（主构建）和 AMP-d9ae6f-015（长度对照）。已改为经阴离子交换处理的 MHB。'
    filtered = unresolved_findings_section(findings, chinese=True, present_in=draft)
    assert '2 处' not in filtered['content'] and '1 处' in filtered['content']
    assert findings[0]['quote'] in filtered['content']
    assert 'chymotrypsin-like' not in filtered['content']
    assert unresolved_findings_section(findings, chinese=True, present_in='没有一句对得上。') is None


def test_saving_for_review_is_not_the_same_as_publishing_it_as_checked():
    """The rule that matters is unchanged: nothing is presented as verified. The
    delivery is recorded as review_required and the runner is told not to describe
    it as checked."""
    import inspect
    from studio.agent import StudioRunner
    source = inspect.getsource(StudioRunner._run_turn)
    assert 'quality.review_unresolved' in source
    assert '"requires_review":True' in source
    assert 'do not describe it as checked' in source


def test_the_report_narrative_is_separated_from_the_generated_appendix(tmp_path):
    """Eight blocks generated from saved records used to follow the narrative at the
    same heading level, so a reader scrolling for the experiment plan could not tell
    where the argument ended and the data began."""
    store, tid, task, tools = workspace(tmp_path)
    tools.call('update_research_plan', {'objective': '为烧伤创面浸润液设计抗菌肽',
        'work_items': [], 'required_outputs': ['illustrated_report']})
    saved = tools.call('assemble_research_report', {
        'title': '烧伤创面浸润液设计报告',
        'sections': [{'heading': '目标与约束', 'content': '打耐药铜绿假单胞菌，HC50/MIC ≥ 10。'},
                     {'heading': '实验计划', 'content': '肉汤微量稀释法测 MIC，含生长对照与溶剂对照。'}]})
    body = store.snapshot(tid)['artifacts'][-1]['content']
    assert '## 附录 · 已保存记录' in body
    assert body.index('实验计划') < body.index('## 附录'), 'the narrative comes first'
    assert '正文已经结束' in body


def test_the_sections_field_states_the_order_a_design_study_is_written_in():
    """It had no description at all, so the model ordered sections by whichever tool
    had produced output, and the report read as a pile of results."""
    from studio.tools import TOOL_SPECS
    spec = next(s for s in TOOL_SPECS if s['name'] == 'assemble_research_report')
    described = spec['parameters']['properties']['sections']['description']
    for expected in ['Objective and constraints', 'Design rationale', 'Generation and screening',
                     'Candidate characterisation', 'Selection and grounds', 'Production route',
                     'Experiment plan', 'What would change this', 'Limitations']:
        assert expected in described, expected
    # The four a peptide paper always tabulates, and the appendix boundary.
    assert 'net charge' in described and 'amphipathicity' in described
    assert 'appended automatically' in described


def test_a_questions_decision_context_sent_to_the_plan_is_dropped_not_refused(tmp_path):
    """Regression: told to link its saved results into the plan before presenting a
    question, a live turn built the plan update out of the question it was holding and
    carried decision_context across. additionalProperties:false rejected the call twice
    and cost a third round-trip besides, because the model had bumped the plan version
    for a save that never happened. The plan has no field for it, so drop it.
    """
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Pick a coating route', 'work_items': []})
    saved = tools.call('update_research_plan', {'item_id': first['id'], 'version': first['version'],
        'focus': 'The immobilisation route', 'decision_context': 'Two precedents, one with a hydrophilic underlayer.'})
    assert saved['version'] == first['version'] + 1
    assert 'decision_context' not in store.snapshot(tid)['plan']
    assert store.snapshot(tid)['plan']['focus'] == 'The immobilisation route'


def test_a_report_update_inherits_the_handoff_it_does_not_restate(tmp_path):
    """Regression: a live turn saved a complete plan -- three handed-off candidates and
    three proposed comparisons -- then re-saved the same report to link the formulation
    review and left `handoff` out. The second save came back a discussion_draft with no
    candidate scope, and the delivery notice the researcher read said "尚未明确交接候选"
    about the three candidates they had chosen two messages earlier.
    """
    # They named the route themselves, so it survives the save and inheritance is what is
    # being tested. A route nobody chose is repaired to undecided, which is its own rule.
    store, tid, task, tools = workspace(tmp_path, 'Compare existing work. 这批就走化学合成，不做重组。')
    handoff = {'candidate_ids': [], 'molecular_form': 'Purchased linear peptide',
               'production_route': 'chemical_synthesis', 'formulation': 'Preserved multi-dose solution',
               'experiments': [{'question': 'Does the preservative change the readout?',
                                'comparison': 'Peptide with and without preservative',
                                'controls': ['Preservative only'], 'readout': 'MIC and epithelial viability',
                                'interpretation': 'Interference is not degradation.'}]}
    first = tools.call('assemble_research_report', {'title': 'Plan', 'sections': [{'heading': 'Scope', 'content': 'Proposed work.'}],
                                                    'handoff': handoff})
    assert 'Does the preservative change the readout?' in store.snapshot(tid)['artifacts'][0]['content']
    # The update restates neither the handoff nor the dispositions, as the live turn did.
    args = tools.resolve_report_inputs({'artifact_id': first['artifact_id'],
                                        'sections': [{'heading': 'Scope', 'content': 'Proposed work, with the matrix review linked.'}]})
    assert args['handoff'] == handoff
    tools.call('assemble_research_report', args)
    saved = next(a for a in store.snapshot(tid)['artifacts'] if a['id'] == first['artifact_id'])
    assert saved['version'] == 2 and 'the matrix review linked' in saved['content']
    assert 'Does the preservative change the readout?' in saved['content'], 'the handoff survived the update'
    # An update that restates its own handoff still wins over the inherited one.
    replaced = tools.resolve_report_inputs({'artifact_id': first['artifact_id'], 'sections': args['sections'],
                                            'handoff': {**handoff, 'formulation': 'Unpreserved unit dose'}})
    assert replaced['handoff']['formulation'] == 'Unpreserved unit dose'


def test_the_plans_required_outputs_sent_to_the_report_is_dropped_not_refused(tmp_path):
    """Regression: saving the report its plan had declared required, a live turn sent the
    plan's own required_outputs along with the report -- and was refused for it twice in
    a row before dropping it itself. The report has no field for it.
    """
    store, tid, task, tools = workspace(tmp_path)
    saved = tools.call('assemble_research_report', {'title': 'Plan', 'required_outputs': ['illustrated_report'],
                                                    'sections': [{'heading': 'Scope', 'content': 'Proposed work.'}]})
    assert saved['artifact_id'] and 'Proposed work.' in store.snapshot(tid)['artifacts'][0]['content']


def test_updating_one_field_of_a_recorded_need_keeps_its_question(tmp_path):
    """Regression: a live plan update carrying an input need with only its id and a new
    status was refused with a bare "'question' is a required property" from the schema,
    before the merge that would have supplied it from the recorded need. The rule itself
    is unchanged -- it is checked on the merged result, where it can be satisfied.
    """
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Decide the preservative', 'work_items': [],
        'input_needs': [{'id': 'sorbate', 'question': 'What starting sorbate concentration?',
                         'why_it_matters': 'It changes recovery and tolerability.',
                         'options': [{'label': '0.1%', 'description': 'The usual starting point.'},
                                     {'label': '0.2%', 'description': 'More preservative margin.'}],
                         'recommendation': 'Start at 0.1%.'}]})
    moved = tools.call('update_research_plan', {'item_id': first['id'], 'version': first['version'],
        'input_needs': [{'id': 'sorbate', 'status': 'deferred', 'note': 'Parked until the buffer is fixed.'}]})
    need = store.snapshot(tid)['plan']['input_needs'][0]
    assert need['question'] == 'What starting sorbate concentration?' and need['status'] == 'deferred'
    assert need['recommendation'] == 'Start at 0.1%.' and len(need['options']) == 2
    # A genuinely new need still has to carry one, and the message says where to put it.
    with pytest.raises(ValueError, match='a new need has to carry one'):
        tools.call('update_research_plan', {'item_id': first['id'], 'version': moved['version'],
            'input_needs': [{'id': 'osmolality', 'why_it_matters': 'It changes tolerability.'}]})


def test_a_dangling_work_item_reference_is_dropped_and_the_need_kept(tmp_path):
    """Regression: a plan update whose input need pointed at a work item the update no
    longer carried was refused outright, and the retry then hit a version conflict from
    the save that never happened -- two round-trips over a cross-reference, while the
    question, its reason and its options were all intact.
    """
    store, tid, task, tools = workspace(tmp_path)
    first = tools.call('update_research_plan', {'objective': 'Fix the milk assay', 'work_items': [
        {'id': 'w1', 'title': 'Milk killing assay', 'status': 'in_progress'}]})
    moved = tools.call('update_research_plan', {'item_id': first['id'], 'version': first['version'],
        'work_items': [{'id': 'w2', 'title': 'MAC-T toxicity', 'status': 'planned'}],
        'input_needs': [{'id': 'milk-source', 'question': 'Which milk source?',
                         'why_it_matters': 'It changes the blank and the carryover control.',
                         'work_item_ids': ['w1', 'w2'],
                         'options': [{'label': 'Bulk tank', 'description': 'Closest to the real matrix.'},
                                     {'label': 'Single cow', 'description': 'Less batch variation.'}],
                         'recommendation': 'Start from bulk tank.'}]})
    assert 'w1' in ' '.join(moved['auto_repaired']) and 'milk-source' in ' '.join(moved['auto_repaired'])
    need = store.snapshot(tid)['plan']['input_needs'][0]
    assert need['work_item_ids'] == ['w2'] and need['question'] == 'Which milk source?'
    # Every reference dangling leaves the need with none, and it is still kept.
    cleared = tools.call('update_research_plan', {'item_id': first['id'], 'version': moved['version'],
        'work_items': [{'id': 'w3', 'title': 'Recovery check', 'status': 'planned'}],
        'input_needs': [{'id': 'milk-source', 'work_item_ids': ['w2']}]})
    assert 'w2' in ' '.join(cleared['auto_repaired'])
    assert store.snapshot(tid)['plan']['input_needs'][0]['work_item_ids'] == []


def test_an_experiment_field_written_one_level_too_high_is_moved_into_the_experiment(tmp_path):
    """Regression: a live report put its experiment's `interpretation` and
    `parameters_to_confirm` beside the sections instead of inside
    handoff.experiments[0], was refused, and the correction then dropped
    `interpretation` altogether -- two round-trips and the decision rule nearly lost.
    """
    from studio.tools import StudioTools
    args = {'title': 'Plan', 'sections': [{'heading': 'Scope', 'content': 'Proposed work.'}],
            'interpretation': 'Interference is not degradation.',
            'parameters_to_confirm': ['Milk source'],
            'notes': 'Written beside the sections, not in one.',
            'handoff': {'candidate_ids': [], 'molecular_form': 'Purchased linear peptide',
                        'production_route': 'chemical_synthesis', 'formulation': 'Aqueous infusion',
                        'experiments': [{'question': 'Does milk change the readout?',
                                         'comparison': 'Peptide in broth and in whole milk',
                                         'controls': ['Milk only'], 'readout': 'CFU log reduction'}]}}
    fixed = StudioTools.normalize_arguments('assemble_research_report', args)
    experiment = fixed['handoff']['experiments'][0]
    assert experiment['interpretation'] == 'Interference is not degradation.'
    assert experiment['parameters_to_confirm'] == ['Milk source']
    assert 'interpretation' not in fixed and 'parameters_to_confirm' not in fixed
    # A note beside the sections joins the last one rather than being dropped.
    assert fixed['sections'][-1]['content'].endswith('Written beside the sections, not in one.')
    assert 'notes' not in fixed
    # With two experiments there is no unambiguous home, so nothing is moved.
    two = {**args, 'handoff': {**args['handoff'],
           'experiments': args['handoff']['experiments'] + [{'question': 'And in skim milk?'}]}}
    assert 'interpretation' in StudioTools.normalize_arguments('assemble_research_report', two)


def test_an_argument_error_says_which_rule_broke_and_where():
    """The reason used to be truncated away.

    jsonschema puts the offending value first and the rule last, and the message kept the first
    250 characters: a report refused for having too many sections came back as "Invalid tool
    arguments: [{'heading': '1. 目标与约束', 'content': '目标是为猪渗出性皮炎…" with "is too long" cut
    off the end. The model guessed twice before recovering.
    """
    import pytest
    from studio.tools import StudioTools

    with pytest.raises(ValueError, match=r"at sections: maxItems=16, got 20"):
        StudioTools.validate_arguments('assemble_research_report',
                                       {'title': 'x', 'sections': [{'heading': f'h{i}', 'content': 'c'} for i in range(20)]})
    with pytest.raises(ValueError, match=r"at sections/0: required="):
        StudioTools.validate_arguments('assemble_research_report', {'title': 'x', 'sections': [{'heading': 'h'}]})
    with pytest.raises(ValueError, match=r"at options/1/label: minLength=3, got 2"):
        StudioTools.validate_arguments('ask_researcher', {'question': 'q', 'options': [
            {'label': 'abc', 'description': 'd'}, {'label': 'cd', 'description': 'd'}]})


def _stops_after(tmp_path, name, outcome, calls=5):
    """Run the turn with `prepare_candidates` always returning `outcome`."""
    from studio.agent import StudioRunner
    from runtime.studio_store import StudioStore
    store = StudioStore(tmp_path / (name + '.sqlite'))
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '生成一批 18-22 残基、第 4 和第 18 位固定半胱氨酸的候选', 'req-' + name, [])
    seen = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            for attempt in range(calls):
                seen.append(invoke('prepare_candidates', {
                    'count': 16, 'min_length': 18, 'max_length': 22,
                    'research_context': '创面敷料',
                    'design_constraints': {'net_charge': [4 + attempt, 6]}}))
            answer('done', True)

    class Tools:
        def __init__(self, *a, **k): pass
        normalize_arguments = staticmethod(lambda n, a: a)
        validate_arguments = staticmethod(lambda n, a: None)
        def call(self, n, a): return outcome
        def recovery_info(self, n, a): return {}
        def saved_analysis_previews(self): return []

    import studio.agent as agent
    original = agent.StudioTools
    agent.StudioTools = Tools
    try:
        StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    finally:
        agent.StudioTools = original
    return seen, store.snapshot(tid)['tasks'][-1]


def test_an_impossible_constraint_set_stops_the_turn_with_the_opposite_advice(tmp_path):
    """The guard above says relaxing the constraints will not help. Here it is the only thing
    that helps, and the two must not share a sentence.

    A generator that drew and produced nothing is a fault to fix. A constraint set nothing
    could satisfy is a requirement to drop -- nothing was drawn, so no candidate was
    rejected and the generator is fine. Reported as the same thing, the researcher would be
    told their requirements were reasonable and the software was broken, which is backwards.
    """
    seen, failed = _stops_after(tmp_path, 'unsat', {
        'status': 'unsatisfiable',
        'reason': 'No sequence of any length this generator can emit satisfies the stated constraints.',
        'requested_constraints': {'length': [18, 22], 'counts': {'cysteine': [20, 20]}}})
    assert len(seen) == 2, f'it must stop on the third impossible set, got {len(seen)}'
    assert failed['status'] == 'failed'
    assert 'this IS the constraints' in failed['error']
    assert 'which requirement to drop' in failed['error'], 'truncated away the instruction'
    # And it must not carry the other guard's advice, which is the opposite of true here.
    assert 'not the constraints being too tight' not in failed['error']


def test_a_decoder_that_refuses_every_sample_is_counted_with_the_impossible_sets(tmp_path):
    """No sequence came out, so nothing violated anything, and redrawing changes none of it."""
    seen, failed = _stops_after(tmp_path, 'refused', {
        'status': 'no_admissible_candidates',
        'reason': 'The constrained decoder declined to emit on every sample.',
        'requested_constraints': {'length': [18, 22]}})
    assert len(seen) == 2
    assert 'this IS the constraints' in failed['error']


def test_a_generator_that_cannot_apply_constraints_at_all_stops_on_the_first_call(tmp_path):
    """Retrying cannot install software, so there is nothing to learn from a second call.

    What it must not do is let a freely drawn batch stand in: a batch that ignored the
    stated requirement and came back looking complete is worse than no batch.
    """
    seen, failed = _stops_after(tmp_path, 'unsupported', {
        'status': 'constraints_unsupported',
        'reason': 'The installed generator entry point has no --constraints option.'})
    assert seen == [], 'the first call must raise, not the third'
    assert failed['status'] == 'failed'
    assert 'installation to fix' in failed['error']
    # This sentence has to survive where the message is truncated, which it did not when it
    # sat at the end: a freely drawn batch presented as a constrained one is the one outcome
    # worse than no batch.
    assert 'Do NOT substitute a freely drawn batch' in failed['error']


def test_a_prepared_batch_clears_both_counters(tmp_path):
    """A run that succeeds in the middle is not two thirds of the way to being stopped."""
    seen, task = _stops_after(tmp_path, 'mixed', {
        'status': 'prepared', 'attachment_id': 'f1', 'manifest': {}, 'count': 16}, calls=5)
    assert len(seen) == 5, 'nothing should have stopped a run that kept producing batches'
    assert task['status'] != 'failed'
