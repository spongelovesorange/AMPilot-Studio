"""A work item that says it waits on the researcher when nothing is waiting for them.

A design turn on 2026-09-29 ended with one work item, "009 后续推进", at
waiting_for_user. Every question on that thread was answered; nothing was pending and
there was nowhere to reply. Its own note read "主线候选已确定为 009；当前报告仍然有效且
未改动" -- the agent had settled the matter and said so, and left the status claiming
otherwise. The delivery loop read it as work in progress, failed the turn on its third
pass, and the researcher got no answer at all for a request that had already saved two
results.

waiting_for_user is a claim about a person, and whether that person is being waited on
is not the model's to assert. But the line is finer than "is anything pending", because
a status set with nothing behind it is a different failure: a turn that owes the
researcher a question it never asked must still be stopped, and test_input_needs.py
holds that. The evidence separating them is whether anything was ever put to them.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.input_needs import input_state, park_work_waiting_on_nobody
from studio.agent import StudioRunner
from studio.tools import StudioTools


def workspace(tmp_path):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    thread = store.create_thread()['id']
    task, _ = store.submit(thread, '请用中文讨论针对 E. coli 的抗菌肽设计。', 'request-id', [])
    store.start(task['id'])
    return store, thread, task['id'], StudioTools(store, thread, task['id'])


def consulted_and_answered(store, thread, tools):
    """Put a question to the researcher, then let them reply to it.

    A reply arrives the only way one can -- as a message carrying the question's id --
    which closes the question and opens the follow-up task. That is the shape the live
    thread was in: three questions, all answered, the turn running on the task their
    last answer started.
    """
    question = tools.ask_researcher(
        '你想把这条抗菌肽用在什么场景？',
        '场景决定长度、电荷、耐盐和生产路线的优先次序。',
        [{'label': '液体里直接杀菌', 'description': '更偏可溶的游离肽。'},
         {'label': '表面涂层', 'description': '要考虑载体与释放。'}],
        recommendation='液体里直接杀菌，最接近当前用途，也最容易解释结果。')
    follow, _ = store.submit(thread, '液体里直接杀菌', 'answer', [], question['id'])
    return follow['id'], StudioTools(store, thread, follow['id'])


def waiting_item(tools, status='waiting_for_user'):
    return tools.update_research_plan(
        'Design a peptide against E. coli',
        work_items=[{'id': 'w4', 'title': '009 后续推进', 'status': status}])


def statuses(store, thread):
    return [w['status'] for w in store.snapshot(thread)['plan']['work_items']]


def settled(tmp_path):
    """A thread whose open question has been put and answered, running the turn that
    the answer started -- the state the failed design run was actually in."""
    store, thread, _, tools = workspace(tmp_path)
    task, tools = consulted_and_answered(store, thread, tools)
    store.start(task)        # these cases call the repair directly, in place of the turn
    return store, thread, task, tools


def test_a_stale_claim_on_the_researcher_does_not_cost_the_turn(tmp_path):
    """The incident: consulted, replied, nothing pending, status never updated."""
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools)
    assert statuses(store, thread) == ['waiting_for_user']

    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == ['009 后续推进']
    assert statuses(store, thread) == ['deferred']


def test_the_reason_is_written_where_the_researcher_reads_it(tmp_path):
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools)
    park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task)
    plan = store.snapshot(thread)['plan']
    assert 'no question was open' in plan['work_items'][0]['note']
    assert any('waiting on the researcher' in change for change in plan['recent_changes'])


def test_work_is_deferred_and_never_reported_as_done(tmp_path):
    """Nothing here knows whether the work happened, only that nobody is being waited
    on. Clearing a gate by claiming progress is how the gate stops meaning anything."""
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools)
    park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task)
    assert set(statuses(store, thread)).isdisjoint({'completed', 'done'})


def test_a_researcher_who_really_is_being_waited_on_still_stops_the_turn(tmp_path):
    """With a question open, the status is true and nothing moves."""
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools)
    tools.ask_researcher(
        'Which production route should 009 take?',
        'It changes the order, the construct and the downstream work.',
        [{'label': 'Chemical synthesis', 'description': 'Fastest for a 16-mer.'},
         {'label': 'Recombinant expression', 'description': 'Better if scale matters later.'}],
        recommendation='Chemical synthesis for a first round: 009 is 16 residues with no extra '
                       'cysteine, so it is the shortest path to something testable.')
    assert any(q['status'] == 'pending' for q in store.snapshot(thread)['questions'])

    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == []
    assert statuses(store, thread) == ['waiting_for_user']


def test_a_status_with_nothing_behind_it_is_left_to_the_delivery_gate(tmp_path):
    """The case test_input_needs.py protects. Nothing was ever asked and no need was
    recorded, so the claim is not stale -- it is unfounded, and the turn owes the
    researcher a question. Clearing it here would publish an answer over the top."""
    store, thread, task, tools = workspace(tmp_path)      # deliberately not consulted
    waiting_item(tools)
    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == []
    assert statuses(store, thread) == ['waiting_for_user']


def test_in_progress_is_left_alone(tmp_path):
    """in_progress makes no claim about a person, so this has no evidence about it."""
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools, status='in_progress')
    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == []
    assert statuses(store, thread) == ['in_progress']


def test_a_plan_with_nothing_waiting_is_not_rewritten(tmp_path):
    store, thread, task, tools = settled(tmp_path)
    waiting_item(tools, status='completed')
    before = store.snapshot(thread)['plan']
    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == []
    assert store.snapshot(thread)['plan'] == before


def test_the_shape_the_live_turn_actually_left_behind(tmp_path):
    """The work item from the failed run, field for field, including its own note."""
    store, thread, task, tools = settled(tmp_path)
    tools.update_research_plan('为大肠杆菌设计一条抗菌肽', work_items=[{
        'id': 'w4', 'title': '009 后续推进', 'scope': 'current_request',
        'status': 'waiting_for_user',
        'done_when': '给出 009 的下一步推进建议，并把需要先验证的比较、控制和剩余不确定性说清楚',
        'note': '主线候选已确定为 009；当前报告仍然有效且未改动。',
    }])
    assert park_work_waiting_on_nobody(store, thread, store.snapshot(thread), task) == ['009 后续推进']
    item = store.snapshot(thread)['plan']['work_items'][0]
    assert item['status'] == 'deferred'
    assert '主线候选已确定为 009' in item['note'], "the agent's own note must survive the park"
    assert not any(w['status'] in {'in_progress', 'waiting_for_user'}
                   and w.get('scope', 'current_request') == 'current_request'
                   for w in store.snapshot(thread)['plan']['work_items']), \
        'the delivery loop would still have failed this turn'


def test_a_need_recorded_but_not_yet_put_to_them_still_stops_the_turn(tmp_path):
    """Not every claim on the researcher has a question card behind it.

    A turn can settle one question and then record a second need in the plan that it
    has not yet asked. No question is pending, but the researcher is genuinely owed
    one, and waiting_for_user is true. Reading only the questions table would park it
    and publish an answer over a decision nobody has made.
    """
    store, thread, task, tools = settled(tmp_path)
    tools.update_research_plan(
        'Design a peptide against E. coli',
        work_items=[{'id': 'w4', 'title': '009 后续推进', 'status': 'waiting_for_user'}],
        input_needs=[{'id': 'salt-tolerance', 'status': 'open', 'question_kind': 'clarification',
                      'question': 'Does the assay buffer carry physiological salt?',
                      'why_it_matters': 'Salt suppresses cationic activity, so it decides which '
                                        'candidates are comparable at all.',
                      'options': [{'label': 'Physiological salt', 'description': '150 mM NaCl.'},
                                  {'label': 'Low salt', 'description': 'Dilute broth only.'}],
                      'recommendation': 'Physiological salt, since it is the condition the '
                                        'result has to hold under.'}])
    snapshot = store.snapshot(thread)
    assert not any(q['status'] == 'pending' for q in snapshot['questions']), \
        'the point of this case: nothing is pending, yet the researcher is still owed a question'
    assert input_state(snapshot['plan']['input_needs'][0], snapshot) == 'open'

    assert park_work_waiting_on_nobody(store, thread, snapshot, task) == []
    assert statuses(store, thread) == ['waiting_for_user']


def test_the_turn_delivers_instead_of_failing_over_the_stale_status(tmp_path):
    """The whole point, through the real delivery loop rather than the repair alone.

    This is the positive twin of test_input_needs.py's
    test_report_does_not_complete_unresolved_current_work: same shape, same engine, and
    the one difference that decides it -- here the researcher was asked and answered, so
    nobody is waiting. That test asserts the turn must fail; this one asserts it must
    not, and together they pin the line rather than either direction alone.
    """
    store, thread, _, tools = workspace(tmp_path)
    task, _ = consulted_and_answered(store, thread, tools)
    runs = []

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            runs.append(True)
            if len(runs) == 1:
                invoke('update_research_plan', {
                    'objective': '为大肠杆菌设计一条抗菌肽',
                    'work_items': [{'id': 'w4', 'title': '009 后续推进',
                                    'status': 'waiting_for_user'}]})
            answer('009 的下一步是化学合成与首个验证比较。', True)

    StudioRunner(store, engine_factory=Engine).run(thread, task)

    snapshot = store.snapshot(thread)
    ran = [t for t in snapshot['tasks'] if t['id'] == task][0]
    assert ran['status'] == 'completed', \
        'the researcher lost a finished turn to a status field about themselves'
    assert any(m['role'] == 'assistant' and m['text'].startswith('009 的下一步')
               for m in snapshot['messages']), 'the answer has to actually reach them'
    assert [w['status'] for w in snapshot['plan']['work_items']] == ['deferred'], \
        'and the work stays visibly outstanding rather than being called done'
