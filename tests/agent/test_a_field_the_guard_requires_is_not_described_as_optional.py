"""The schema has to state the rule the guard enforces, or the guard teaches it one call at a time.

`recommendation` is refused when missing: by input_needs.py for an open entry, and by
tools.py for an ask_researcher call that offers two or more options. The schema said
otherwise in both places. On ask_researcher the text stating the rule was overwritten a
few lines below by one beginning "Optional plain-language recommendation", so the model
read the opposite of the rule; on an input_needs entry the field had no description at all.

Measured over the two live databases before this was fixed, 58 tool refusals were this one
rule -- 10 in production and 48 in dev -- and 42 of them were on the field with no
description. Each was a model call spent being told something the schema could have said.

The assertions tie the wording to the guard rather than to itself: if the trigger in
input_needs.py or tools.py changes, the behavioural tests below fail and the description
has to be rewritten with it.
"""
import pytest
from studio.tools import TOOL_SPECS, INPUT_NEED, StudioTools
from runtime.studio_store import StudioStore
from studio.agent import StudioRunner

ASK = next(t for t in TOOL_SPECS if t['name'] == 'ask_researcher')
ASK_FIELD = ASK['parameters']['properties']['recommendation']
NEED_FIELD = INPUT_NEED['properties']['recommendation']

OPTIONS = [{'label': 'Covalent coupling', 'description': 'Silane then NHS ester to the amine.'},
           {'label': 'Layer-by-layer', 'description': 'Polyelectrolyte with the peptide on top.'}]


def test_neither_copy_of_the_field_is_described_as_optional():
    for name, field in (('ask_researcher', ASK_FIELD), ('input_needs', NEED_FIELD)):
        text = field.get('description') or ''
        assert text, f'{name}: the field the guard refuses you for omitting has no description'
        assert 'optional' not in text.lower(), f'{name} calls a required field optional: {text[:90]}'
        assert text.lower().startswith('required'), f'{name} does not state the rule first: {text[:90]}'


def test_both_copies_say_the_same_thing_about_what_to_write():
    # The triggers differ and are written out separately; everything after them is one
    # string, so the two cannot drift apart again the way they did.
    tail = ' Give which one you would start from'
    assert tail in ASK_FIELD['description'] and tail in NEED_FIELD['description']
    assert ASK_FIELD['description'].split(tail)[1] == NEED_FIELD['description'].split(tail)[1]


def test_both_copies_warn_that_the_call_is_refused():
    for field in (ASK_FIELD, NEED_FIELD):
        assert 'refused' in field['description'], field['description']


# --- and the stated trigger is the one the guard actually applies --------------------

def refusal(tmp_path, name, args):
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, 'Design an AMP coating for a catheter.', 'request', [])
    got = {}

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            got['result'] = invoke(name, args)
            answer('done', True)

    StudioRunner(store, engine_factory=Engine).run(tid, task['id'])
    return str((got.get('result') or {}).get('error') or '')


def test_an_ask_with_two_options_and_no_recommendation_is_refused(tmp_path):
    # What ASK_FIELD's trigger claims: required once two or more options are offered.
    text = refusal(tmp_path, 'ask_researcher', {
        'question': 'Which immobilisation route should the first round use?',
        'why_it_matters': 'It sets the surface chemistry for every later batch.',
        'decision_context': 'Two coupling routes are open and nothing has been run yet.',
        'options': OPTIONS})
    assert 'recommends none of them' in text, text[:200]


def test_the_input_needs_wording_states_the_open_entry_trigger():
    # The behavioural test below proves the guard refuses an open entry with no options.
    # Nothing proved that the FIELD says so, and narrowing this description to "two or
    # more options" -- the wording I first wrote -- passed every other test in this file
    # while understating the rule by exactly the margin that causes the refusals.
    text = NEED_FIELD['description']
    assert 'open' in text.lower(), text[:120]
    assert 'two or more options' in text, 'it owes both triggers, not just the open one'


def test_an_open_need_with_no_options_still_owes_one(tmp_path):
    # What NEED_FIELD's trigger claims, and the part a "two or more options" wording
    # would have understated: input_needs.py refuses an OPEN entry either way.
    text = refusal(tmp_path, 'update_research_plan', {
        'objective': 'Design a catheter coating',
        'work_items': [],
        'input_needs': [{'id': 'strain', 'question': 'Which strain is this for?',
                         'why_it_matters': 'It sets which assays are comparable.',
                         'question_kind': 'clarification', 'status': 'open'}],
        'required_outputs': ['illustrated_report']})
    assert 'recommends none of them' in text, text[:200]
