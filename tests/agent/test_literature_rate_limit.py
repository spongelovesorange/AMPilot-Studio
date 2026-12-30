"""E-utilities answers a burst with an error or an empty list, not a queue.

NCBI allows three requests per second without an API key. One paper search is already
an esearch plus an efetch; an empty title/abstract search adds a second esearch, and
an agent runs several searches in a row. A live turn logged "PubMed · 0 papers" for a
query that returns 21 when asked directly, with "this literature service could not be
reached" beside it -- the searches were fine, the rate was not.
"""
import time

import pytest

from amp.tools import literature_mcp


class Response:
    def __init__(self, status=200):
        self.status_code = status
        self.text = "{}"

    def json(self):
        return {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


NCBI = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/esearch.fcgi?db=pubmed"


def test_consecutive_ncbi_calls_are_spaced(monkeypatch):
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    monkeypatch.setattr(literature_mcp, "_NCBI_LAST", 0.0)
    monkeypatch.setattr(literature_mcp.requests, "get", lambda *a, **k: Response())
    started = time.monotonic()
    for _ in range(3):
        literature_mcp._fetch(NCBI)
    # Three calls need two gaps of ~0.36s; allow slack for a slow machine.
    assert time.monotonic() - started >= 0.6


def test_a_non_ncbi_host_is_not_slowed_down(monkeypatch):
    monkeypatch.setattr(literature_mcp, "_NCBI_LAST", 0.0)
    monkeypatch.setattr(literature_mcp.requests, "get", lambda *a, **k: Response())
    started = time.monotonic()
    for _ in range(3):
        literature_mcp._fetch("https://www.ebi.ac.uk/europepmc/webservices/rest/search")
    assert time.monotonic() - started < 0.2


def test_a_throttled_response_is_retried_once(monkeypatch):
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    monkeypatch.setattr(literature_mcp, "_NCBI_LAST", 0.0)
    monkeypatch.setattr(literature_mcp.time, "sleep", lambda seconds: None)
    seen = []

    def get(url, **kwargs):
        seen.append(url)
        return Response(429 if len(seen) == 1 else 200)

    monkeypatch.setattr(literature_mcp.requests, "get", get)
    assert literature_mcp._fetch(NCBI).status_code == 200
    assert len(seen) == 2


def test_a_persistent_failure_still_raises(monkeypatch):
    monkeypatch.delenv("NCBI_API_KEY", raising=False)
    monkeypatch.setattr(literature_mcp, "_NCBI_LAST", 0.0)
    monkeypatch.setattr(literature_mcp.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(literature_mcp.requests, "get", lambda *a, **k: Response(503))
    with pytest.raises(RuntimeError, match="503"):
        literature_mcp._fetch(NCBI)


def test_an_api_key_is_attached_and_raises_the_rate(monkeypatch):
    monkeypatch.setenv("NCBI_API_KEY", "secret-key")
    assert "api_key=secret-key" in literature_mcp._ncbi_url(NCBI)
    # Never sent to a host that did not issue it.
    assert "api_key" not in literature_mcp._ncbi_url("https://www.ebi.ac.uk/x")
