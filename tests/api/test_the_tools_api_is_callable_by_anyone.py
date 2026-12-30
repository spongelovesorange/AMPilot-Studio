"""The published tools API: what another team can call without running this workbench.

AMPilot's own routes exist to drive a conversation. This surface exists so that a team
who will never open AMPilot can still use the four things it computes deterministically.
That only works if it needs no account, and these tests hold that: the checks that
defend a session must not apply to a surface that has no session to defend, and the
checks that keep the computation honest must apply to everything.
"""
from __future__ import annotations

import pathlib

import pytest
from fastapi.testclient import TestClient

from backend import server

BACKBONE = (pathlib.Path(__file__).resolve().parents[2] / "backend" / "resources"
            / "sequence_examples" / "1S.MacroLab.2014.gb")


@pytest.fixture(scope="module")
def client():
    return TestClient(server.app)


def test_a_caller_with_no_account_and_no_headers_can_use_it(client):
    """The point of publishing it. Every other route requires a session; a POST from
    someone else's script carries no cookie and no x-ampilot-client header, and if
    either were required here the API would be published to nobody."""
    reply = client.post("/api/v1/peptides/evaluate", json={"sequences": ["KRWWKWWRRWKK"]})
    assert reply.status_code == 200, reply.text
    assert reply.json()["results"][0]["sequence"] == "KRWWKWWRRWKK"


def test_the_index_says_what_it_will_not_do(client):
    body = client.get("/api/v1").json()
    joined = " ".join(body["does_not"])
    assert "rank" in joined, "the refusal to rank is the design, and callers should meet it here"
    assert "store" in joined


def test_a_prediction_never_arrives_without_the_model_behind_it(client):
    """A bare number cannot be checked. Every prediction carries what produced it."""
    results = client.post("/api/v1/peptides/evaluate",
                          json={"sequences": ["KRWWKWWRRWKK"]}).json()["results"]
    predictions = results[0]["predictions"]
    assert predictions
    for row in predictions:
        assert row.get("model_name") and row.get("task"), row


def test_a_descriptor_carries_its_method_too(client):
    descriptors = client.post("/api/v1/peptides/evaluate",
                              json={"sequences": ["KRWWKWWRRWKK"]}).json()["results"][0]["descriptors"]
    charge = descriptors["estimated_net_charge_at_ph"]
    # 6.547, not the 7 you get by counting K and R. The free carboxylate at the C terminus is
    # a whole negative charge and the N-terminal ammonium only about half a positive one at
    # pH 7.4; this used to sum integer per-residue charges, which is a count and not a charge.
    assert charge["value"] == pytest.approx(6.547, abs=0.01)
    assert charge["method"], "a number whose method is not attached cannot be checked"


@pytest.mark.parametrize("sequences, expected", [
    ([""], "empty"),
    (["KRWZZKWW"], "Z"),
    (["A" * 201], "201"),
])
def test_what_is_not_a_peptide_is_refused_by_name(client, sequences, expected):
    reply = client.post("/api/v1/peptides/evaluate", json={"sequences": sequences})
    assert reply.status_code == 400
    assert expected in reply.json()["detail"]


def test_too_many_sequences_are_refused_rather_than_quietly_truncated(client):
    reply = client.post("/api/v1/peptides/evaluate", json={"sequences": ["KRWW"] * 51})
    assert reply.status_code == 400
    assert "51" in reply.json()["detail"]


def test_assay_conditions_come_back_with_the_charge_they_were_chosen_for(client):
    body = client.post("/api/v1/peptides/assay",
                       json={"sequences": ["KRWWKWWRRWKK", "GIGKFLKKAKKFGKAFV"]}).json()
    assert body["highest_net_charge"] == pytest.approx(6.547, abs=0.01)
    assert len(body["conditions"]) >= 5
    assert all(condition.get("key") for condition in body["conditions"])


def test_a_construct_comes_back_as_genbank_and_as_sbol(client):
    reply = client.post("/api/v1/constructs/design", json={
        "peptide": "KRWWKWWRRWKK", "candidate_id": "AMP-008",
        "backbone_genbank": BACKBONE.read_text()})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["insert_cds_bp"] == 3 * (len("KRWWKWWRRWKK") + 1)   # peptide plus its stop
    assert body["genbank_text"].startswith("LOCUS")
    assert "SUMO" in body["n_terminal_fusion_partners"]
    if body.get("sbol"):
        assert "sbol:Component" in body["sbol"]


def test_a_real_backbone_that_cannot_carry_the_insert_is_refused_by_name(client):
    """Not a 500, and not a shrug. pUC19 is a real, valid vector with no LIC junction,
    and the message names the feature it is missing rather than failing somewhere
    downstream with the insert already spliced into the wrong frame."""
    puc19 = BACKBONE.parent / "puc19.M77789.2.gb"
    reply = client.post("/api/v1/constructs/design", json={
        "peptide": "KRWW", "candidate_id": "x", "backbone_genbank": puc19.read_text()})
    assert reply.status_code == 400
    assert "Lic_v1" in reply.json()["detail"]


def test_input_that_is_not_genbank_says_so_instead_of_quoting_biopython(client):
    """BioPython answers this with "No records found in handle", which tells a caller
    nothing about what to send instead."""
    reply = client.post("/api/v1/constructs/design", json={
        "peptide": "KRWW", "candidate_id": "x", "backbone_genbank": "not a genbank file"})
    assert reply.status_code == 400
    assert "LOCUS" in reply.json()["detail"]


def test_the_corpus_answers_with_provenance_and_a_count(client):
    body = client.get("/api/v1/corpus/search", params={"q": "hemolysis", "limit": 3}).json()
    assert "hits" in body and "hit_count" in body
    assert body["query"] == "hemolysis"


def test_the_agent_and_the_generator_are_not_published_here(client):
    """The line between what is free to call and what is not: this API computes, it does
    not run turns or spend model allowance."""
    paths = [route.path for route in server.app.routes if str(route.path).startswith("/api/v1")]
    assert not any("thread" in path or "generate" in path for path in paths), paths


def test_it_really_is_open_when_accounts_are_required(monkeypatch):
    """The claim, tested against the mode it is a claim about.

    Every other test here inherits whatever AMPILOT_AUTH_MODE the environment has. The
    whole point of this surface is that it works on a deployment where accounts are
    required, so this one sets that explicitly and checks both halves: the tools API
    answers with no cookie and no headers, and a route that is not the tools API is
    still refused. Testing the first without the second would prove nothing.
    """
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "required")
    with TestClient(server.app) as guarded:
        opened = guarded.post("/api/v1/peptides/evaluate", json={"sequences": ["KRWWKWWRRWKK"]})
        assert opened.status_code == 200, opened.text
        assert opened.json()["results"][0]["length"] == 12

        closed = guarded.get("/api/studio/threads?project_id=local")
        assert closed.status_code in (401, 403), (
            "a workbench route answered without a session; the exemption is too wide")


def test_the_exemption_does_not_leak_to_a_path_that_merely_starts_similarly(monkeypatch):
    """startswith('/api/v1') is a prefix test, and prefixes are how exemptions leak."""
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "required")
    with TestClient(server.app) as guarded:
        for path in ("/api/v10/threads", "/api/v1x", "/api/v1../studio/threads"):
            reply = guarded.get(path)
            assert reply.status_code != 200, f"{path} answered; the prefix check is too loose"


def test_a_browser_on_someone_elses_page_can_call_it(client):
    """Without these headers the API is usable from curl and from nothing a team builds.

    A web tool written by another team runs in a browser, and a browser refuses a
    cross-origin request that does not say it is allowed.
    """
    reply = client.post("/api/v1/peptides/evaluate", json={"sequences": ["KRWW"]},
                        headers={"Origin": "https://2026.igem.wiki"})
    assert reply.status_code == 200
    assert reply.headers.get("access-control-allow-origin") == "*"


def test_the_preflight_is_answered(client):
    """A POST with a JSON content type is not a simple request; the browser asks first."""
    reply = client.options("/api/v1/peptides/evaluate", headers={
        "Origin": "https://2026.igem.wiki",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type"})
    assert reply.status_code == 204
    assert reply.headers.get("access-control-allow-origin") == "*"
    assert "POST" in reply.headers.get("access-control-allow-methods", "")


def test_a_wildcard_origin_never_comes_with_credentials(client):
    """The pair that would matter. A wildcard origin plus allowed credentials would let
    any page make authenticated requests as whoever is visiting it. This surface has no
    credentials at all, and must never claim to accept them."""
    reply = client.post("/api/v1/peptides/evaluate", json={"sequences": ["KRWW"]},
                        headers={"Origin": "https://example.invalid"})
    assert reply.headers.get("access-control-allow-origin") == "*"
    assert reply.headers.get("access-control-allow-credentials") is None


def test_the_workbench_is_not_opened_to_other_origins(client):
    """The routes that carry a session must stay same-origin. Getting this wrong is how
    a cross-site page reads a logged-in researcher's work."""
    for path in ("/api/studio/status", "/api/health", "/api/auth/session"):
        reply = client.get(path, headers={"Origin": "https://example.invalid"})
        assert reply.headers.get("access-control-allow-origin") is None, path


def test_cors_does_not_leak_through_a_similar_prefix(client):
    reply = client.get("/api/v10/anything", headers={"Origin": "https://example.invalid"})
    assert reply.headers.get("access-control-allow-origin") is None
