"""User-supplied observations need the same evidence checks as retrieved data."""
import pytest

from studio.claim_review import answer_needs_claim_review, review_context


OBSERVATIONS = (
    'I am reviewing fictional teaching data, not a real experiment. Coating A has '
    'a coupon count of 3.2 log10 CFU/cm² and coating B has 4.0 log10 CFU/cm² under '
    'the same hypothetical conditions. There are no replicates, error bars, '
    'untreated baseline, migration measurements or toxicity measurements.'
)
FOLLOWUP = (
    'For A versus B, explain the numerical contrast on the log10 scale and as an '
    'approximate ratio of counts. Does this alone show that A is bactericidal, '
    'safe for food contact, or more suitable for packaging?'
)
# Actual failing paragraph from the isolated, wholly fictional conversation QA.
FAILED_DRAFT = (
    'On the log10 scale the contrast is additive: 4.0 − 3.2 = 0.8 log10 CFU/cm². '
    'On the count scale it is multiplicative, because a difference of log10 values '
    'is a ratio of counts: 10^0.8 ≈ 6.3. So under these hypothetical conditions '
    'coating B yielded about 6.3 times as many recoverable bacteria per cm² as '
    "coating A, and A's figure is about 16% of B's (10^−0.8 ≈ 0.16). Both values "
    'are already area-normalised, so this is a ratio of densities; if the coupons '
    'differ in area, the ratio of total counts on a whole coupon is the same 6.3 '
    'but the absolute numbers are not fixed by these two figures.'
)


def snapshot(*user_texts):
    return {'messages': [{'id': f'u{i}', 'role': 'user', 'text': text}
                         for i, text in enumerate(user_texts)],
            'research_items': [], 'activity': [], 'sources': [], 'attachments': []}


def test_actual_no_tool_numerical_answer_is_reviewed():
    assert answer_needs_claim_review(FAILED_DRAFT, snapshot(OBSERVATIONS, FOLLOWUP), 't1')


@pytest.mark.parametrize('answer', [
    'The density ratio is 6.3, so the total count ratio is also 6.3 even for different coupon areas.',
    'Coating A is safe for food contact.',
    'Coating A is bactericidal.',
    'A is safer than B.',
    'These observations prove that A is safe.',
    'This supports food-contact safety.',
    'This supports bactericidal activity.',
    '这些结果支持食品接触安全性。',
    'No viability readout was supplied.',
    '0.8 log10 sits within the range where methodological differences routinely dominate.',
    'A比B低0.8 log10 CFU/cm²。你还想了解什么？',
    '涂层A是安全的。',
    'Recorded. The total count ratio is 6.3 for different coupon areas.',
    'Recorded that A is safe for food contact.',
])
def test_short_scientific_assertions_do_not_get_the_receipt_exemption(answer):
    assert len(answer) < 500
    assert answer_needs_claim_review(answer, snapshot(OBSERVATIONS, FOLLOWUP), 't1')


@pytest.mark.parametrize('answer', [
    'Hello! I can help you compare evidence and plan research.',
    'A logarithmic scale expresses multiplicative relationships as additive differences.',
    'Food-contact safety requires assessment of migration and toxicological evidence.',
    "Thanks. I've saved your 2 observations.",
    'Saved 3.2 log10 CFU/cm².',
    '已记录。',
    'Would you like me to compare 3.2 and 4.0 log10 CFU/cm²?',
    '你想比较3.2和4.0 log10 CFU/cm²吗？',
    'Your 3 files are ready.',
    'The meeting is at 4:30.',
    '2 + 2 = 4.',
    'Happy to support your research.',
    'I can support you with 2 workflow options.',
    '你好，我可以支持你整理资料。',
])
def test_routine_and_conceptual_answers_stay_fast_even_after_measurements(answer):
    assert not answer_needs_claim_review(answer, snapshot(OBSERVATIONS), 't1')


@pytest.mark.parametrize(('observations', 'answer'), [
    ('Our assay measured MIC of 4 µM for sample X and 8 µM for Y.',
     'The MIC for X is twice that for Y.'),
    ('Sample A concentration is 2 mg/mL; B is 4 mg/mL.',
     'A has twice the concentration of B.'),
    ('Cell viability was measured as 80% in sample A and 90% in B.',
     'The viability difference is 10 percentage points.'),
    ('CFU/cm²\nA | 100\nB | 200', 'B has twice the recovered count density of A.'),
    ('样品A的溶血率是5%，B是10%。', 'A的溶血率比B低5个百分点。'),
])
def test_scientific_units_labels_and_tables_cover_multiple_measurement_types(observations, answer):
    assert answer_needs_claim_review(answer, snapshot(observations), 't1')


@pytest.mark.parametrize(('user_text', 'answer'), [
    ('Website A had 100 visits and B had 200.', 'B had twice as many visits as A.'),
    ('We bought 5 mm screws and 10 mm screws.', 'The larger screws are twice as long.'),
    ('What is pH? Give 2 examples.', 'A logarithmic scale expresses multiplicative relationships.'),
    ('Hello, what can you do?', 'I can compare 2 or more experimental designs.'),
])
def test_ordinary_numbers_or_concepts_are_not_supplied_measurements(user_text, answer):
    assert not answer_needs_claim_review(answer, snapshot(user_text), 't1')


def test_assistant_invented_measurements_do_not_count_as_user_evidence():
    state = snapshot('Hello, what can you do?')
    state['messages'].append({'id': 'a1', 'role': 'assistant', 'text': OBSERVATIONS})
    assert not answer_needs_claim_review('A is safer than B.', state, 't1')


def test_gate_uses_the_same_evidence_window_as_the_reviewer():
    state = snapshot(OBSERVATIONS, FOLLOWUP)
    class Store:
        def snapshot(self, thread_id):
            return state
    context = review_context(Store(), 'synthetic', 'chat_answer', {'content': FAILED_DRAFT})
    assert context['latest_request'] == FOLLOWUP
    assert [m['text'] for m in context['recent_user_messages']] == [OBSERVATIONS, FOLLOWUP]
    assert context['draft'] == FAILED_DRAFT
    # No routing based on observations the bounded review packet will not contain.
    old = snapshot(OBSERVATIONS, *['Thank you.'] * 6)
    assert not answer_needs_claim_review('The ratio is 6.3.', old, 't1')
