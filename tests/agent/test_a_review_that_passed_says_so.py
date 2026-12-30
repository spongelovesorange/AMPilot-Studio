"""A check that ran and passed has to reach the model, or the turn reports it as not run.

Every other way out of the report review loop tells the model what happened: an
unavailable review comes back as quality_review with requires_review, a revise comes
back with its findings. A pass came back as nothing at all, so a turn had no positive
evidence that its own evidence check had run.

That is not a harmless silence. Retrying a turn whose earlier attempt had failed its
review -- the account had briefly run out of credit, and two review calls returned HTTP
403 -- the model carried the old disclaimer forward. The retry's review passed in 88.7
seconds with no findings, and the published message told the researcher "this save
returned no evidence review conclusion, the numbers and citations in the document should
still be treated as unverified". Telling a researcher that checked numbers are unchecked
teaches them to stop reading that sentence on the turns where it is true.
"""
import pytest
from runtime.studio_store import StudioStore
from studio.agent import StudioRunner

SECTIONS = [{'heading': '目标与约束', 'content': '导尿管表面共价固定，目标菌为大肠杆菌。'},
            {'heading': '局限', 'content': '预测值不是实测值。'}]


def run_with_review(tmp_path, verdict):
    """One report save, with the claim review stubbed to the given verdict."""
    import studio.claim_review as cr
    store = StudioStore(tmp_path / 'isolated.sqlite')
    tid = store.create_thread()['id']
    task, _ = store.submit(tid, '帮我写一份涂层设计报告。', 'request', [])
    seen = {}

    class Engine:
        def run(self, messages, specs, invoke, answer, progress, active, config):
            seen['result'] = invoke('assemble_research_report',
                                    {'title': '涂层设计报告（讨论稿）', 'sections': SECTIONS})
            answer('saved', True)

    original = cr.review_claims
    cr.review_claims = lambda context, config: dict(verdict)
    try:
        StudioRunner(store, engine_factory=Engine, reviews_claims=True).run(tid, task["id"])
    finally:
        cr.review_claims = original
    return seen.get('result') or {}


def test_a_passing_review_reaches_the_model(tmp_path, monkeypatch):
    monkeypatch.setattr('studio.claim_review.requires_claim_review', lambda name, args: True)
    result = run_with_review(tmp_path, {'status': 'pass', 'findings': [],
                                        'scope': 'Automated claim consistency review, not experimental validation.'})
    review = result.get('quality_review')
    assert review, 'a review that passed told the model nothing: ' + str(sorted(result))[:160]
    assert review['status'] == 'pass'


def test_the_passing_note_forbids_both_wrong_sentences(tmp_path, monkeypatch):
    # It must stop the turn claiming the document is verified, AND stop it claiming the
    # check did not run. The second is the one that actually happened.
    monkeypatch.setattr('studio.claim_review.requires_claim_review', lambda name, args: True)
    say = run_with_review(tmp_path, {'status': 'pass', 'findings': [], 'scope': 'x'})['quality_review']['say']
    assert 'not experimental validation' in say, say
    assert 'did not run' in say, say
    assert 'passed that check' in say, say


def test_a_save_with_no_review_configured_carries_no_claim(tmp_path, monkeypatch):
    # The absence of a review must not look like a passing one.
    monkeypatch.setattr('studio.claim_review.requires_claim_review', lambda name, args: False)
    result = run_with_review(tmp_path, {'status': 'pass', 'findings': [], 'scope': 'x'})
    assert not result.get('quality_review'), result.get('quality_review')


def test_a_review_that_passed_only_on_the_retry_says_so_too(tmp_path, monkeypatch):
    # There are two ways out of the loop on a pass: the first call, and the retry after
    # an unavailable one. Only the first was obvious, and the retry is the path the live
    # failure went through -- the first call had failed, so a fix covering one exit would
    # have left exactly the reported case broken.
    import studio.claim_review as cr
    monkeypatch.setattr('studio.claim_review.requires_claim_review', lambda name, args: True)
    monkeypatch.setattr('studio.claim_review.retry_unavailable_review',
                        lambda review, context, config, progress: {
                            'status': 'pass', 'findings': [],
                            'scope': 'Automated claim consistency review. Reduced-effort retry.'})
    result = run_with_review(tmp_path, {'status': 'unavailable', 'failure_kind': 'HTTPStatusError',
                                        'failure_reason': 'transport', 'findings': ['could not complete']})
    review = result.get('quality_review')
    assert review and review['status'] == 'pass', str(sorted(result))[:200]
    assert 'did not run' in review['say']
