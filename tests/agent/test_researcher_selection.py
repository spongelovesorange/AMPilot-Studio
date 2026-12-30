"""Which peptides get synthesised is the researcher's decision.

Their words: the sequences come out, each one carries its detail, the agent gives an opinion,
and then the researcher picks the one or several they want -- and only then does it go on to
environment, formulation and production.

Two live runs did it the other way: generated sixteen, picked three, and carried those three
into formulation, exposure, a construct and a handoff in the same turn. The pipeline counted
that as a shortlist because it counted the model's own report dispositions as one.
"""
import pytest
from runtime.studio_store import StudioStore
from studio.input_needs import researcher_chose_candidates, a_batch_nobody_chose_from
import json

from studio.tools import StudioTools

GENERATED = ['AMP-68b710-005', 'AMP-68b710-011', 'AMP-68b710-016']


def workspace(tmp_path, with_evaluation=True):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, '设计一条创面用抗菌肽。', 'request', [])
    store.start(task['id'])
    if with_evaluation:
        store.save_item(thread, task['id'], 'evaluation', 'Candidate evaluation · pH 7.4', '16 candidates',
                        {'schema': 'studio_evaluation_v1', 'summary': [{'candidate_id': c} for c in GENERATED]})
    return store, thread, task['id']


def test_formulation_for_generated_candidates_waits_for_the_choice(tmp_path):
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    with pytest.raises(ValueError, match='waits for the researcher to choose'):
        tools.call('review_formulation', {'query': '创面凝胶', 'application_context': 'wound',
                                          'candidate_ids': GENERATED})


def test_a_review_that_names_no_candidate_does_not_wait(tmp_path):
    """A matrix or literature comparison is cheap groundwork, and researchers ask for it first."""
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    assert tools._candidates_the_researcher_has_not_chosen([]) == []
    assert tools._candidates_the_researcher_has_not_chosen(None) == []


def test_a_peptide_the_researcher_brought_is_already_their_choice(tmp_path):
    """Their own uploaded material is not gated: only generated IDs are."""
    store, thread, task = workspace(tmp_path)
    tools = StudioTools(store, thread, task)
    assert tools._candidates_the_researcher_has_not_chosen(['LAB-01', 'KR-12']) == []


def test_naming_the_candidates_in_a_reply_opens_the_gate(tmp_path):
    store, thread, task = workspace(tmp_path)
    store.ask_question(thread, task, '这批里先做哪几条？', '决定合成清单。', [])
    question = store.snapshot(thread)['questions'][-1]
    store.submit(thread, '就做 AMP-68b710-005 和 AMP-68b710-016', 'reply', [], question_id=question['id'])
    assert researcher_chose_candidates(store.snapshot(thread)) == {'AMP-68b710-005', 'AMP-68b710-016'}
    tools = StudioTools(store, thread, task)
    assert tools._candidates_the_researcher_has_not_chosen(GENERATED) == ['AMP-68b710-011']


def test_picking_an_option_that_names_them_counts_as_choosing(tmp_path):
    """A reply of "按你建议的两条" names no IDs; the option it picked has to."""
    store, thread, task = workspace(tmp_path)
    store.ask_question(thread, task, '这批里先做哪几条？', '决定合成清单。',
                       [{'label': '按我建议的 AMP-68b710-005 / AMP-68b710-016', 'description': '两条比较臂。'},
                        {'label': '我自己再挑', 'description': '你给我全部 16 条的对比。'}])
    question = store.snapshot(thread)['questions'][-1]
    store.submit(thread, '按我建议的 AMP-68b710-005 / AMP-68b710-016', 'reply', [], question_id=question['id'])
    assert researcher_chose_candidates(store.snapshot(thread)) == {'AMP-68b710-005', 'AMP-68b710-016'}


def test_deferring_is_not_choosing(tmp_path):
    from studio.input_needs import DEFERRED_ANSWERS
    store, thread, task = workspace(tmp_path)
    store.ask_question(thread, task, '这批里先做哪几条？', '决定合成清单。',
                       [{'label': '按我建议的 AMP-68b710-005', 'description': '一条。'}])
    question = store.snapshot(thread)['questions'][-1]
    store.submit(thread, sorted(DEFERRED_ANSWERS)[0], 'reply', [], question_id=question['id'])
    assert researcher_chose_candidates(store.snapshot(thread)) == set()


def test_a_turn_may_not_end_on_an_evaluated_batch_nobody_chose_from(tmp_path):
    store, thread, task = workspace(tmp_path)
    snapshot = store.snapshot(thread)
    assert a_batch_nobody_chose_from(snapshot, task, ['prepare_candidates', 'review_formulation'])
    assert a_batch_nobody_chose_from(snapshot, task, ['ask_researcher']) is None
    store.ask_question(thread, task, '这批里先做哪几条？', '决定合成清单。', [])
    assert a_batch_nobody_chose_from(store.snapshot(thread), task, ['prepare_candidates']) is None
    # A turn that evaluated nothing is not this rule's business.
    other, _ = store.submit(thread, '再问一句', 'request', [])
    assert a_batch_nobody_chose_from(store.snapshot(thread), other['id'], []) is None


def test_a_choice_typed_in_the_conversation_counts(tmp_path):
    """The candidate picker fills the composer rather than sending for them, so the choice
    arrives as an ordinary message: "就用这几条继续：AMP-68b710-005、AMP-68b710-016。其余的先不做。"
    """
    store, thread, task = workspace(tmp_path)
    store.submit(thread, '就用这几条继续：AMP-68b710-005、AMP-68b710-016。其余的先不做。', 'reply', [])
    assert researcher_chose_candidates(store.snapshot(thread)) == {'AMP-68b710-005', 'AMP-68b710-016'}


def test_asking_about_a_candidate_is_not_choosing_it(tmp_path):
    store, thread, task = workspace(tmp_path)
    store.submit(thread, 'AMP-68b710-011 为什么这么弱？它的 GRAVY 是不是太低了。', 'reply', [])
    assert researcher_chose_candidates(store.snapshot(thread)) == set()
    tools = StudioTools(store, thread, task)
    assert tools._candidates_the_researcher_has_not_chosen(['AMP-68b710-011']) == ['AMP-68b710-011']


def test_a_later_turn_that_plans_around_its_own_picks_is_sent_back_to_ask(tmp_path):
    """A live turn evaluated nothing itself -- the batch was two turns old -- and wrote the
    exposure reasoning and the production route around three candidates it had picked, in prose.
    As far as the researcher is concerned that is the same act: the work moved on without them.
    """
    store, thread, task = workspace(tmp_path)
    later, _ = store.submit(thread, '接着做制剂和生产路线。', 'reply', [])
    store.start(later['id'])
    # Nothing candidate-shaped saved yet: an ordinary discussion turn is not this rule's business.
    assert a_batch_nobody_chose_from(store.snapshot(thread), later['id'], ['search_evidence']) is None
    store.save_item(thread, later['id'], 'formulation', 'Formulation review · 肉表面', '3 candidates', {'schema': 'x'})
    assert a_batch_nobody_chose_from(store.snapshot(thread), later['id'], ['review_formulation'])
    # And a report naming candidates counts even when no research item was saved.
    another, _ = store.submit(thread, '写成文档。', 'reply', [])
    store.start(another['id'])
    doc = store.save_document(thread, '方案草稿', '推荐 AMP-68b710-005 与 AMP-68b710-016 作为首轮。',
                              task_id=another['id']) if hasattr(store, 'save_document') else None
    if doc:
        assert a_batch_nobody_chose_from(store.snapshot(thread), another['id'], ['create_document'])


def test_a_reply_in_short_form_resolves_against_the_batch(tmp_path):
    """The card's options are written the way people talk -- 只带 007, 带 007 + 008 -- and the
    reply that comes back is the label. Requiring the full AMP-f995d2-007 meant a researcher who
    had just chosen on a card still counted as having chosen nothing.
    """
    from studio.input_needs import _short_forms
    batch = {f'AMP-f995d2-{i:03d}' for i in range(1, 17)} | {'AMP-f995d2-024'}
    assert _short_forms('带 007 + 008', batch) == {'AMP-f995d2-007', 'AMP-f995d2-008'}
    assert _short_forms('只带 007 先把模型型 lead 推进到合成和制剂验证', batch) == {'AMP-f995d2-007'}
    assert _short_forms('就做 005 和 011', batch) == {'AMP-f995d2-005', 'AMP-f995d2-011'}


def test_batch_sizes_and_length_windows_are_not_candidates(tmp_path):
    """Three live cards resolved candidate 012 out of "12–18 aa" and "12–24 aa" before the range
    was excluded, and 016 out of "16 条" before the unit was."""
    from studio.input_needs import _short_forms
    batch = {f'AMP-f995d2-{i:03d}' for i in range(1, 17)} | {'AMP-f995d2-024'}
    for quantity in ('收紧到更短一点 16 条，12–18 aa，还是偏阳离子',
                     '保持长度窗不变，但先多给一些 32 条，12–24 aa，后面继续做对比',
                     '可以，按这版开始 按 16 条、12–24 aa 直接生成并评估，然后继续做 nisin 对比',
                     '保质期要 28 天，耐 72°C 短时加热'):
        assert _short_forms(quantity, batch) == set(), quantity


def test_an_ambiguous_short_form_resolves_to_nothing(tmp_path):
    """Two batches in one research can both end in -007; a bare 007 then names neither."""
    from studio.input_needs import _short_forms
    assert _short_forms('带 007', {'AMP-f995d2-007', 'AMP-9ba63a-007'}) == set()


def approved_brief(store, thread, task, deliverables):
    store.ask_question(thread, task, '这次首批就按这个设计任务开始吗？', '首批生成受这些条件影响。',
                       [{'label': '按这个开始', 'description': '16 条，12–24 aa。'},
                        {'label': '再收紧一点', 'description': '更短。'}],
                       question_kind="decision", design_brief={'batch_size': 16, 'length_range': [12, 24],
                                     'generator_constraints': '偏阳离子、少 Cys',
                                     'post_generation_checks': '盐、蛋白酶、溶血、制剂相容性',
                                     'deliverables': deliverables})
    question = store.snapshot(thread)['questions'][-1]
    # A reply ends the task that asked, so the caller works with the one it opened.
    answered, _ = store.submit(thread, '按这个开始', 'reply', [], question_id=question['id'])
    store.start(answered['id'])
    return answered['id']


def test_required_outputs_has_to_cover_the_brief_the_researcher_approved(tmp_path):
    """A researcher approved a brief promising candidates, evaluation, formulation and an
    illustrated report. The plan for the delivering turn declared illustrated_report alone, so the
    missing-output check had nothing to enforce and the formulation step was narrated, not saved.

    The omission is repaired rather than refused: the approved list is already on record,
    so the answer is known without another round-trip. Refusing cost three of them in the
    run that finally produced a document.
    """
    store, thread, task = workspace(tmp_path, with_evaluation=False)
    task = approved_brief(store, thread, task, ['candidates', 'evaluation', 'formulation', 'illustrated_report'])
    tools = StudioTools(store, thread, task)
    saved = tools.call('update_research_plan', {'objective': '肉表面喷涂抗菌肽',
                                                'required_outputs': ['illustrated_report']})
    # Added back, so the missing-output check still holds this turn to everything approved.
    assert store.item(thread, saved['id'])['payload']['required_outputs'] == [
        'evaluation', 'formulation', 'generation', 'illustrated_report']
    assert any('left out evaluation, formulation, generation' in note for note in saved['auto_repaired'])
    # Declaring them all is unchanged and reports nothing.
    complete = tools.call('update_research_plan',
                          {'objective': '肉表面喷涂抗菌肽', 'item_id': saved['id'], 'version': saved['version'],
                           'required_outputs': ['generation', 'evaluation', 'formulation', 'illustrated_report']})
    assert 'auto_repaired' not in complete


def test_the_plan_cannot_say_a_review_is_saved_when_none_exists(tmp_path):
    """A live plan recorded "正式制剂评审已保存" in a turn that called review_formulation zero times,
    and the answer told the researcher the same thing.

    The claim is corrected rather than refused. Refusing it deadlocked a researcher who
    asked for a document: assemble_research_report requires a plan refreshed for the current
    request, and update_research_plan refused because the model -- having drafted the report
    -- described it as saved. Neither call could succeed without the other.
    """
    store, thread, task = workspace(tmp_path, with_evaluation=False)
    tools = StudioTools(store, thread, task)
    saved = tools.call('update_research_plan', {'objective': '肉表面喷涂抗菌肽',
                                                'current_deliverable': '正式制剂评审已保存；等研究者选候选。'})
    # The plan is recorded rather than refused, and the correction is reported back.
    assert any('was saved and nothing in this research holds it' in note
               for note in saved['auto_repaired'])
    # And the sentence the researcher reads no longer says the review is done.
    stored = store.item(thread, saved['id'])['payload']['current_deliverable']
    assert '已保存' not in stored
    assert '尚未保存' in stored
    # Saying it is still to do is fine, and so is claiming it once the record exists.
    tools.call('update_research_plan', {'objective': '肉表面喷涂抗菌肽',
                                        'current_deliverable': '制剂评审还没做，等候选定下来。'})
    store.save_item(thread, task, 'formulation', 'Formulation review · 肉表面', '2 candidates', {'schema': 'x'})
    tools.call('update_research_plan', {'objective': '肉表面喷涂抗菌肽',
                                        'current_deliverable': '正式制剂评审已保存；等研究者选候选。'})


def test_the_choice_gate_asks_for_something_ask_researcher_can_accept():
    """A gate whose instructions the next tool rejects stops the run without saying why.

    Measured end to end, driving the interface: after screening, the run reached the
    production stage and tried both routes. `synthesis_order_form` and `preview_construct`
    were both refused -- correctly, because which peptides get synthesised costs the
    researcher money and is theirs to choose. The refusal told the model to ask with
    ask_researcher "putting the candidate IDs in the options".

    `ask_researcher.options` takes at most three entries with labels of at most 70
    characters, and there were four candidates per route. So the model tried five options
    (refused: maxItems), then a 279-character label (refused: maxLength), and after six
    refusals neither the order form nor the construct existed. The gate was right and its
    instructions were impossible.

    This pins the two limits into the message, so the instruction can be followed.
    """
    from studio.tools import ask_researcher_spec_options_limits, choice_gate_message

    maximum_options, maximum_label = ask_researcher_spec_options_limits()
    message = choice_gate_message("A synthesis order sized for 4 candidate(s)",
                                  ["AMP-59b7c5-008", "AMP-59b7c5-001",
                                   "AMP-59b7c5-002", "AMP-59b7c5-007"])

    assert str(maximum_options) in message, (
        f"the message must state the real options limit ({maximum_options}); the model "
        f"cannot see the schema when it reads a refusal")
    assert str(maximum_label) in message, "and the real label length limit"
    assert "GROUPING" in message.upper(), (
        "with more candidates than option slots, grouping is the only way to comply")
    assert "AMP-59b7c5-008" in message, "the example names a real candidate from this batch"
    assert "decision_context" in message, (
        "the per-candidate numbers have to go somewhere that has room for them")


# -- the two gates that spend the researcher's money, through the real tools ---------

def batch_nobody_chose(tmp_path):
    """A saved GENERATION and no researcher choice: what the two money gates fire on."""
    store = StudioStore(tmp_path / 'order.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, '设计一批创面用抗菌肽，然后帮我订肽。', 'request', [])
    store.start(task['id'])
    store.save_item(thread, task['id'], 'generation', 'Candidate generation · 59b7c5',
                    '16 candidates', {'schema': 'studio_generation_v1',
                                      'candidates': [{'candidate_id': c} for c in GENERATED]})
    return store, thread, task['id']


def test_the_synthesis_order_gate_quotes_the_limits_the_next_call_is_validated_against(tmp_path):
    """The reviewer's point, and the one the earlier test could not make.

    That test called `choice_gate_message` directly, so it proved the STRING was right
    and said nothing about whether the order form used it. It did not: this branch kept
    the older "putting the candidate IDs in the options" wording -- the exact instruction
    that sent a live run into six refusals against maxItems and maxLength. The generic
    gate had been fixed and the gate in front of the researcher's money had not.

    This one executes `synthesis_order_form`.
    """
    from studio.tools import ask_researcher_spec_options_limits

    store, thread, task = batch_nobody_chose(tmp_path)
    maximum_options, maximum_label = ask_researcher_spec_options_limits()
    with pytest.raises(ValueError) as raised:
        StudioTools(store, thread, task).call('synthesis_order_form', {'candidate_count': 4})
    said = str(raised.value)

    assert 'waits for the researcher to choose' in said, 'the gate still holds'
    assert str(maximum_options) in said and str(maximum_label) in said, (
        f'the refusal must carry the real options limits ({maximum_options} entries, '
        f'{maximum_label} characters) -- the model cannot see the schema from a refusal')
    assert 'GROUPING' in said.upper(), 'with more candidates than slots, grouping is the way'
    assert 'decision_context' in said, 'the per-candidate numbers need somewhere with room'
    assert 'IDs in the options' not in said, (
        'the instruction that collided with maxItems must be gone from THIS branch, '
        'not only from the generic one')


def test_the_whole_batch_formulation_gate_quotes_them_too(tmp_path):
    """Same older wording, same fix, and it fired in a live run three minutes in."""
    from studio.tools import ask_researcher_spec_options_limits

    store, thread, task = batch_nobody_chose(tmp_path)
    maximum_options, maximum_label = ask_researcher_spec_options_limits()
    with pytest.raises(ValueError) as raised:
        StudioTools(store, thread, task).call(
            'review_formulation', {'query': '创面凝胶', 'application_context': 'wound'})
    said = str(raised.value)

    assert str(maximum_options) in said and str(maximum_label) in said
    assert 'IDs in the options' not in said
    assert '使用环境' in said or 'use environment' in said, (
        'the escape hatch stays: a use-environment review needs no batch and is not blocked')


def test_a_gate_with_no_shortlist_to_name_still_reads_as_a_sentence(tmp_path):
    """These two fire when NOBODY has chosen, so there are no IDs to list."""
    from studio.tools import choice_gate_message

    message = choice_gate_message('A synthesis order sized for 4 candidate(s)')
    assert 'for  waits' not in message, 'an empty list must not leave a hole in the sentence'
    assert message.startswith('A synthesis order sized for 4 candidate(s) over this batch waits')
