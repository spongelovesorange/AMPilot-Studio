import httpx

from studio.claim_review import review_claims, review_target
from studio.agent import CompatibleEngine
from test_runtime import Stream, event, provider


def config():
    return {"model": "gpt-5.4-mini", "base_url": "https://primary.invalid/v1", "api_key": "primary-fixture",
            "reasoning_effort": "high", "allowed_models": ["gpt-5.4-mini", "claude-test@backup"],
            "endpoints": {"backup": {"base_url": "https://backup.invalid/v1", "api_key": "backup-fixture"}},
            "_last_answered_spec": "claude-test@backup"}


def test_review_uses_the_successful_allowed_route_and_matching_credentials(monkeypatch):
    calls = []
    def complete(body, target):
        calls.append((body, target))
        return {"choices": [{"message": {"content": '{"findings":[]}'}, "finish_reason": "stop"}]}
    monkeypatch.setattr("studio.claim_review._review_completion", complete)
    original = config()
    result = review_claims({"draft": "An exploratory proposal, requiring experiments."}, original)
    assert result["status"] == "pass"
    body, target = calls[0]
    assert body["model"] == "claude-test" and "reasoning_effort" not in body
    assert target["base_url"] == "https://backup.invalid/v1"
    assert target["api_key"] == "backup-fixture"
    assert original["model"] == "gpt-5.4-mini" and original["api_key"] == "primary-fixture"
    assert result["model"] == "claude-test"


def test_an_unapproved_route_cannot_be_used_for_review():
    original = config(); original["allowed_models"] = ["gpt-5.4-mini"]
    assert review_target(original)["model"] == "gpt-5.4-mini"
    assert review_target(original)["base_url"] == original["base_url"]


def test_missing_endpoint_cannot_borrow_the_default_key(monkeypatch):
    original = config(); original["endpoints"] = {}
    monkeypatch.setattr("studio.claim_review._review_completion", lambda *args: (_ for _ in ()).throw(AssertionError("must not send")))
    assert review_claims({"draft": "Test"}, original)["status"] == "unavailable"


def test_engine_preserves_the_named_route_for_its_private_review(monkeypatch):
    requests = provider(monkeypatch, [Stream([(0, event({"content": "Finished answer."}))])])
    original = config(); original["model"] = "claude-test@backup"; original.pop("_last_answered_spec")
    CompatibleEngine().run([{"role":"user","content":"Say hello"}], [], lambda *args:{}, lambda *args:None,
                           lambda *args:None, lambda:True, original)
    assert requests[0]["model"] == "claude-test"
    assert original["_last_answered_spec"] == "claude-test@backup"


def test_http_failure_reports_status_without_provider_body_or_credentials(monkeypatch):
    def fail(*args):
        response=httpx.Response(503,request=httpx.Request("POST","https://private.invalid"),text="secret provider body")
        response.raise_for_status()
    monkeypatch.setattr("studio.claim_review._review_completion", fail)
    result=review_claims({"draft":"An exploratory proposal."}, config())
    assert result["http_status"] == 503 and result["status"] == "unavailable"
    assert "secret" not in str(result) and "fixture" not in str(result)
