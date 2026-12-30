"""The library page is one entrance to collections this deployment already holds.

Its whole justification is that nothing is duplicated: the sequence card opens the AMP
Database that already exists, and the documents are the corpus research search answers
from. What the curated index adds is the collection author's own fields over those same
documents -- a phase, a topic, a reason a record was excluded -- so a figure on the page
is one that was recorded rather than guessed from a record's prose.

These cover the places where that could quietly stop being true, and the places a
number could be invented.
"""

import pytest
from fastapi.testclient import TestClient

from backend import server

client = TestClient(server.app, client=("127.0.0.1", 40100))


@pytest.fixture(autouse=True)
def _local_mode(monkeypatch):
    """These read public collection counts; the sign-in path has its own tests."""
    monkeypatch.setenv("AMPILOT_AUTH_MODE", "local")


@pytest.fixture()
def overview():
    response = client.get("/api/library/overview")
    assert response.status_code == 200
    return response.json()


@pytest.fixture()
def documents(overview):
    if overview["documents"]["status"] != "ready":
        pytest.skip("the curated document index is not present in this environment")
    return overview["documents"]


@pytest.fixture()
def corpus(overview):
    if overview["documents"].get("corpus", {}).get("status") != "ready":
        pytest.skip("the research corpus is not present in this environment")
    return overview["documents"]["corpus"]


def test_the_sequence_count_is_the_catalog_the_amp_database_page_already_serves(overview):
    if overview["sequences"]["status"] != "ready":
        pytest.skip("the sequence catalogue is not present in this environment")
    catalog = client.get("/api/ampdb/status").json()
    assert overview["sequences"]["total"] == catalog["total_records"]


# The in-app knowledge base is gone: the four explorers are standalone HTML again, each a
# snapshot with its data embedded, which is what they were asked to stay. The test that
# guarded KnowledgeBase.vue, LibraryDashboard.vue and CorpusLibrary.vue against baked-in
# counts went with those files. Everything below tests the API those pages read from, and
# the agent's own corpus tools still read it.


def test_the_length_distribution_adds_up_to_the_sequence_total(overview):
    if overview["sequences"]["status"] != "ready":
        pytest.skip("the sequence catalogue is not present in this environment")
    sequences = overview["sequences"]
    assert sum(row["count"] for row in sequences["length_bins"]) == sequences["total"]


def test_the_curated_totals_are_the_curated_files_own_counts(documents):
    """Every collection total is the number in the imported payload's manifest, not a
    figure this deployment recomputed differently and could drift from."""
    from amp.datahub.curated_library import get_library
    counts = get_library().manifest["counts"]
    assert documents["papers"]["total"] == counts["papers"]["total"]
    assert documents["drugs"]["total"] == counts["drugs"]["kept"]
    assert documents["drugs"]["excluded_total"] == counts["drugs"]["dropped"]
    assert documents["trials"]["total"] == counts["trials"]["total"]
    assert documents["patents"]["total"] == counts["drugs"]["patents_described"]


def test_the_curated_set_and_the_corpus_are_both_reported_rather_than_conflated(documents, corpus):
    """The curated set is a pass over the corpus, so it is the smaller one. Presenting
    either number as the other would be the page's one real lie."""
    assert documents["papers"]["total"] <= corpus["documents"]["paper"]
    assert documents["drugs"]["total"] + documents["drugs"]["excluded_total"] \
        == corpus["documents"]["drug"]


def test_an_excluded_drug_keeps_the_reason_and_stays_out_of_the_catalogue(documents):
    reasons = documents["drugs"]["excluded"]
    assert reasons and all(row["count"] and row["reason"] and row["why"] for row in reasons)
    assert sum(row["count"] for row in reasons) == documents["drugs"]["excluded_total"]
    kept = client.get("/api/library/documents", params={"kind": "drug", "page_size": 1}).json()
    assert kept["total"] == documents["drugs"]["total"]
    dropped = client.get("/api/library/documents",
                         params={"kind": "drug", "kept": 0, "page_size": 60}).json()
    assert dropped["total"] == documents["drugs"]["excluded_total"]
    # The excluded records are still readable, with the reason on the record itself.
    assert all(row["kept"] == 0 and row["drop_reason"] for row in dropped["records"])


def test_a_collection_reports_its_records_and_one_can_be_opened(documents):
    listing = client.get("/api/library/documents", params={"kind": "drug", "page_size": 3}).json()
    assert listing["total"] == documents["drugs"]["total"]
    assert len(listing["records"]) == 3 and listing["total_is_a_floor"] is False
    document = client.get("/api/library/documents/" + listing["records"][0]["doc_id"])
    assert document.status_code == 200
    body = document.json()
    # A record arrives with its curated fields and the caveat its type carries.
    assert body["passages"] and body["limitation"]
    assert body["curated"]["acc"] == listing["records"][0]["acc"]
    assert body["curated"]["facets"]["treats"]


def test_a_curated_count_is_exact_where_the_old_keyword_lookup_could_only_give_a_floor(documents):
    """The curated index is searched with SQL over one row per record, so a wide term
    has an exact count. The corpus full-text path, which capped at 600 and reported a
    floor, is only used for the collections with no curated index."""
    wide = client.get("/api/library/documents", params={"kind": "paper", "q": "peptide"}).json()
    assert wide["total"] > 600 and wide["total_is_a_floor"] is False
    assert wide["total"] < documents["papers"]["total"]
    pages = client.get("/api/library/documents",
                       params={"kind": "paper", "q": "peptide", "page": 4, "page_size": 10}).json()
    assert pages["total"] == wide["total"] and len(pages["records"]) == 10


def test_a_curated_field_narrows_the_listing_to_the_count_it_advertises(documents):
    listing = client.get("/api/library/documents", params={"kind": "trial", "page_size": 1}).json()
    phases = {row["label"]: row["count"] for row in listing["options"]["phase"]}
    label, count = next(iter(phases.items()))
    narrowed = client.get("/api/library/documents",
                          params={"kind": "trial", "phase": label, "page_size": 1}).json()
    assert narrowed["total"] == count
    assert narrowed["records"][0]["phase_short"] == label


def test_a_filter_a_collection_does_not_have_is_refused_rather_than_ignored():
    """A control that silently does nothing is worse than one that is not offered."""
    assert client.get("/api/library/documents",
                      params={"kind": "drug", "topic": "抗生物膜"}).status_code == 400
    assert client.get("/api/library/documents",
                      params={"kind": "gene", "year": 2020}).status_code == 400


def test_an_uncurated_collection_still_browses_from_the_corpus(corpus):
    listing = client.get("/api/library/documents", params={"kind": "gene", "page_size": 5}).json()
    assert listing["curated"] is False
    assert listing["total"] == corpus["documents"]["gene"]
    assert len(listing["records"]) == 5


def test_an_unknown_collection_is_refused_rather_than_answered_empty():
    assert client.get("/api/library/documents", params={"kind": "sequences"}).status_code == 400
    assert client.get("/api/library/documents", params={"kind": "../etc"}).status_code == 400


def test_a_missing_document_is_a_miss_not_an_empty_record(corpus):
    assert client.get("/api/library/documents/doi:10.0000/not-in-this-snapshot").status_code == 404


def test_a_curated_record_whose_document_is_missing_says_so_instead_of_inventing_one(documents):
    """The curated trial set is newer than the imported corpus, so a few trials have no
    document here. Those rows are marked, not dropped and not filled in."""
    from amp.datahub.curated_library import get_library
    library = get_library()
    with library.connect() as db:
        rows = [row["doc_id"] for row in db.execute("SELECT doc_id FROM trials")]
    from amp.literature.semantic_corpus import get_corpus
    with get_corpus().connect() as db:
        present = {row["doc_id"] for row in db.execute(
            "SELECT DISTINCT doc_id FROM chunks WHERE kind='trial'")}
    missing = [doc for doc in rows if doc not in present]
    if not missing:
        pytest.skip("every curated trial has its document in this snapshot")
    body = client.get("/api/library/documents/" + missing[0]).json()
    assert body["passages"] == [] and body["curated"]["acc"]
    assert "does not carry its document" in body["note"]


def test_the_spectrum_counts_only_readings_that_carry_a_definite_value(overview):
    """A censored reading (">128") has no number to classify, so it is left out -- and
    the total it is left out of is reported next to the one it belongs to."""
    if overview["sequences"]["status"] != "ready":
        pytest.skip("the sequence catalogue is not present in this environment")
    sequences = overview["sequences"]
    assert sum(row["count"] for row in sequences["spectrum"]) == sequences["readings"]
    assert sequences["readings"] < sequences["mic_records"]
