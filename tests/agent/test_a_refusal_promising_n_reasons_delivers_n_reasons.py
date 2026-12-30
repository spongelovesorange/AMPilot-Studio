"""A refusal is an instruction, and an instruction cut in half cannot be followed.

Every guard in this engine raises text for the model to read and act on, and the
delivery of that text was the one step no test covered: the suite calls the guards
directly and asserts on the exception, which is always whole. On the way to the model
it passed through a 400-character cap meant for opaque error strings, and 32% of
refusals in production arrived cut off, most of them mid-word.

The assertions here are on structure rather than wording, because the wording of every
guard message changes: a refusal that announces three reasons has to carry three
reasons, and a sentence has to end.
"""
import re
import pytest
from runtime.studio_store import StudioStore
from studio.agent import GUIDANCE_LIMIT, StudioRunner, _safe_error

# What the researcher asked for, in their own words, naming deliverables that cannot be
# produced before a candidate exists. This is the shape that composes the longest
# refusal the guards can build: auto-repair notes for the deliverable list, then a
# numbered list of what still has to be fixed.
PROMPT = ('帮我设计一个抗菌肽涂层，用于导尿管表面，共价固定。我要大肠杆菌重组表达路线、'
          '质粒图谱、可交互的构建体图、制剂方案，以及带插图的完整报告和验证计划。')

BRIEF = {'batch_size': 40, 'length_range': [12, 20],
         'generator_constraints': 'Length 12-20 aa enforced; charge_bin=positive, cys_bin=low',
         'post_generation_checks': 'MRSA MIC vs your clinical isolate, hemolysis, cytotoxicity',
         'deliverables': ['interactive_map', 'formulation']}

CALL = {'question': '先按哪个方向做？',
        'why_it_matters': '决定第一批走哪条固定化路线。',
        'options': [{'label': 'Covalent coupling', 'description': 'Silane then NHS ester to the amine.'},
                    {'label': 'Layer-by-layer', 'description': 'Polyelectrolyte with the peptide on top.'}],
        'design_brief': BRIEF}


def refusal(tmp_path, name, args):
    """The error dict the model receives, not the exception the guard raised."""
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, PROMPT, 'request', [])
    got = {}

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            got['result'] = invoke(name, args)
            answer('done', True)

    StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    return str((got.get('result') or {}).get('error') or '')


def test_a_refusal_announcing_three_reasons_delivers_three(tmp_path):
    text = refusal(tmp_path, 'ask_researcher', CALL)
    announced = re.search(r'for (\d+) reasons', text)
    assert announced, 'this call is meant to compose a multi-problem refusal: ' + text[:200]
    delivered = re.findall(r'(?:^|\n)(\d+)\. ', text)
    assert [int(n) for n in delivered] == list(range(1, int(announced.group(1)) + 1)), (
        f'announced {announced.group(1)} reasons, delivered {len(delivered)}')


def test_the_repair_notes_do_not_consume_the_problem_list(tmp_path):
    # The notes are prepended, so they were what fitted inside the old cap while the
    # problems they were attached to never arrived. Both have to be present.
    text = refusal(tmp_path, 'ask_researcher', CALL)
    assert 'The server already changed this call:' in text
    assert re.search(r'(?:^|\n)1\. ', text), 'the repair notes left no room for the problems'


def test_a_delivered_refusal_ends_on_a_finished_sentence(tmp_path):
    text = refusal(tmp_path, 'ask_researcher', CALL)
    assert text.rstrip()[-1] in '.。!?]', 'refusal ends mid-sentence: ...' + repr(text[-60:])


def test_an_instruction_too_long_to_deliver_says_it_was_cut():
    whole = _safe_error(ValueError('x' * (GUIDANCE_LIMIT - 10)))
    assert whole == 'x' * (GUIDANCE_LIMIT - 10), 'a message inside the limit must arrive verbatim'
    cut = _safe_error(ValueError('y' * (GUIDANCE_LIMIT + 500)))
    assert 'was cut here' in cut, 'a cut instruction must say it was cut'
    assert len(cut) < GUIDANCE_LIMIT + 400


def test_the_longest_refusal_the_guards_compose_fits_the_limit(tmp_path):
    # If a new guard pushes the worst case past the limit, this fails rather than
    # silently going back to delivering fragments.
    text = refusal(tmp_path, 'ask_researcher', CALL)
    assert 400 < len(text) <= GUIDANCE_LIMIT, len(text)
    assert 'was cut here' not in text


def test_an_unexpected_field_is_told_which_fields_exist(tmp_path):
    # additionalProperties=false named the invented key and not the usable ones.
    text = refusal(tmp_path, 'update_research_plan', {
        'objective': 'Design a coating', 'work_items': [],
        'input_needs': [{'id': 'coating', 'question': 'Which chemistry?',
                         'why_it_matters': 'It sets the surface route.',
                         'question_kind': 'clarification', 'status': 'open',
                         'affected_work_item_ids': ['w1']}],
        'required_outputs': ['illustrated_report']})
    assert 'takes only these fields' in text, text[:300]
    assert 'question_kind' in text and 'why_it_matters' in text, text[:300]
