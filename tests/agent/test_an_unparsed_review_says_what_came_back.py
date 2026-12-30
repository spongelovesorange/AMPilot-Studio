"""A review that fails to parse has to record what it was handed.

The evidence review is the check that stops an unsupported claim reaching the
researcher, and when it fails the turn is withheld or published unchecked. Twice now
it has failed with 'invalid_response' and nothing else: a failure_kind of
JSONDecodeError, which names the model, while the same symptom is produced by a
stream ending before the closing brace, a relay ignoring json_object, and a reply in
a markdown fence. Each investigation had to reproduce the call to tell them apart.
"""
import json
import pytest
from studio.claim_review import UnparsedReview


def test_the_receipt_separates_a_cut_stream_from_prose_and_from_a_fence():
    cut = UnparsedReview('{"findings": [{"kind": "numeric_contradiction", "quote": "0.49 ', None)
    assert cut.receipt['braces_balanced'] is False
    assert cut.receipt['fenced'] is False
    assert cut.receipt['finish_reason'] is None

    fenced = UnparsedReview('```json\n{"findings": []}\n```', 'stop')
    assert fenced.receipt['fenced'] is True
    assert fenced.receipt['braces_balanced'] is True

    prose = UnparsedReview('I reviewed the draft and found no contradictions.', 'stop')
    assert prose.receipt['fenced'] is False
    assert prose.receipt['braces_balanced'] is True   # no braces at all
    assert 'I reviewed the draft' in prose.receipt['head']


def test_the_receipt_keeps_both_ends_and_stays_small():
    # The head alone cannot show where a long reply stopped, which is the one thing a
    # cut stream is diagnosed by.
    body = '{"findings": [' + 'x' * 40000
    receipt = UnparsedReview(body, 'stop').receipt
    assert receipt['characters'] == len(body)
    assert receipt['head'].startswith('{"findings"')
    assert receipt['tail'].endswith('x')
    assert len(json.dumps(receipt)) < 700, 'a receipt on every failure must stay small'


def test_it_is_still_a_value_error_the_review_handler_classifies():
    # The handler catches ValueError and maps the message to a failure_reason; a new
    # exception type that escapes that net would fail the turn instead of the review.
    assert isinstance(UnparsedReview('x', 'stop'), ValueError)
    assert str(UnparsedReview('x', 'stop')) == 'Unparsed review'


# --- and the receipt has to survive the call site, not just the exception ----------

CONTEXT = {'save_tool': 'chat_answer', 'draft': 'The coating reduced counts.',
           'cited_sources': [{'id': 's_0123456789ab', 'excerpt': 'Counts were reduced.'}]}
CONFIG = {'model': 'test', 'base_url': 'https://test.invalid'}


def unparseable(content, finish_reason='stop'):
    def model(body, config):
        return {'choices': [{'message': {'content': content}, 'finish_reason': finish_reason}],
                'usage': {'completion_tokens': 8938}}
    return model


def test_the_review_result_carries_the_receipt_out_to_the_event(monkeypatch):
    cut = '{"findings": [{"kind": "numeric_contradiction", "quote": "0.49 '
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable(cut, None))
    from studio.claim_review import review_claims
    result = review_claims(CONTEXT, CONFIG)
    assert result['status'] == 'unavailable'
    assert result['failure_reason'] == 'unparsed_response', result.get('failure_reason')
    receipt = result.get('response_receipt')
    assert receipt and receipt['braces_balanced'] is False and receipt['finish_reason'] is None
    assert receipt['tail'].endswith('0.49 ')


def test_a_review_that_parses_carries_no_receipt(monkeypatch):
    monkeypatch.setattr('studio.claim_review._review_completion',
                        unparseable('{"findings": []}'))
    from studio.claim_review import review_claims
    result = review_claims(CONTEXT, CONFIG)
    assert result['status'] == 'pass'
    assert not result.get('response_receipt')


# --- and the fence the receipt identified is now got past --------------------------

# Both strings are the shape of what two consecutive live reviews actually returned,
# which the receipt above is what established.
FENCED = '```json\n{\n  "findings": [\n    {"kind": "numeric_contradiction", "quote": "the draft says X",\n     "correction": "it is Y", "basis": "the saved evaluation gives Y"}\n  ]\n}\n```'
FENCED_THEN_PROSE = ('```json\n{"findings":[]}\n```\n\nI checked the draft against the saved '
                     'evidence and found no concrete error.\n\n- **Ranking table:** consistent.')


def test_a_fenced_verdict_is_read_rather_than_thrown_away(monkeypatch):
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable(FENCED))
    from studio.claim_review import review_claims
    result = review_claims({**CONTEXT, 'draft': 'the draft says X'}, CONFIG)
    assert result['status'] == 'revise', result
    assert result['findings'][0]['quote'] == 'the draft says X'


def test_prose_after_the_closing_fence_does_not_stop_the_verdict(monkeypatch):
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable(FENCED_THEN_PROSE))
    from studio.claim_review import review_claims
    assert review_claims(CONTEXT, CONFIG)['status'] == 'pass'


def test_prose_with_no_object_is_still_refused(monkeypatch):
    # A reviewer that only talks has returned no verdict, and mining prose for one
    # would invent a pass. This must stay a refusal, with the receipt that says why.
    monkeypatch.setattr('studio.claim_review._review_completion',
                        unparseable('I reviewed the draft and found no contradictions.'))
    from studio.claim_review import review_claims
    result = review_claims(CONTEXT, CONFIG)
    assert result['status'] == 'unavailable' and result['failure_reason'] == 'unparsed_response'
    assert result['response_receipt']['fenced'] is False


def test_a_fence_holding_no_object_is_refused_too(monkeypatch):
    monkeypatch.setattr('studio.claim_review._review_completion',
                        unparseable('```\nno findings\n```'))
    from studio.claim_review import review_claims
    assert review_claims(CONTEXT, CONFIG)['status'] == 'unavailable'


def test_the_nested_object_is_kept_whole(monkeypatch):
    # First-brace-to-last-brace inside the fence; a non-greedy match would stop at the
    # first inner closing brace and lose every finding after it.
    nested = ('```json\n{"findings": ['
              '{"kind": "causal_overclaim", "quote": "A causes B", "correction": "no",'
              ' "basis": "the saved evidence lists competing explanations"},'
              '{"kind": "numeric_contradiction", "quote": "the draft says X",'
              ' "correction": "it is Y", "basis": "saved"}]}\n```')
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable(nested))
    from studio.claim_review import review_claims
    result = review_claims({**CONTEXT, 'draft': 'A causes B and the draft says X'}, CONFIG)
    assert len(result['findings']) == 2, result['findings']


def test_an_object_quoted_inside_prose_is_not_taken_as_the_verdict(monkeypatch):
    # Mining any text for its outermost braces passes every other test here, and turns
    # a reviewer that merely mentions a JSON shape into a pass the reviewer never gave.
    # A verdict comes from the model's own structured answer or from nothing.
    talks = 'I could not complete the review. The draft quotes {"findings": []} in section 3.'
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable(talks))
    from studio.claim_review import review_claims
    result = review_claims(CONTEXT, CONFIG)
    assert result['status'] == 'unavailable', 'a sentence about JSON is not a verdict'
    assert result['response_receipt']['fenced'] is False


def test_an_empty_reply_is_not_blamed_on_its_json(monkeypatch):
    # Once the fence was handled, a third cause appeared on its first occurrence and the
    # receipt named it without a reproduction: finish_reason "tool_calls" with 0
    # characters, from a review request that offers no tools. Nothing came back to parse,
    # so calling it invalid_response blames the model's JSON for a reply it never sent.
    monkeypatch.setattr('studio.claim_review._review_completion', unparseable('', 'tool_calls'))
    from studio.claim_review import review_claims
    result = review_claims(CONTEXT, CONFIG)
    assert result['failure_reason'] == 'empty_response', result.get('failure_reason')
    receipt = result['response_receipt']
    assert receipt['characters'] == 0 and receipt['finish_reason'] == 'tool_calls'
