"""An empty literature search must be an answer, not a dead end.

Both providers AND every term of a title/abstract search. The live query
"cystic fibrosis airway antimicrobial peptide Pseudomonas aeruginosa sputum salt"
returned 0 on PubMed and 0 on Europe PMC; the same words unscoped return 2 and 374.
Two independent providers finding nothing on an obviously studied topic is the scope,
not the literature, and the turn that hit it simply moved on without the evidence.
"""
import pytest

from runtime.studio_store import StudioStore
from studio.tools import StudioTools
from studio.papers import scoped_paper_query

NARROW = "cystic fibrosis airway antimicrobial peptide Pseudomonas aeruginosa sputum salt"


@pytest.fixture
def tools(tmp_path, monkeypatch):
    monkeypatch.setenv("AMPILOT_ONLINE_RESEARCH", "1")
    store = StudioStore(tmp_path / "papers.sqlite")
    thread = store.create_thread()["id"]
    return StudioTools(store, thread)


def provider(monkeypatch, responses):
    """Scripted provider keyed by the effective query it is handed."""
    asked = []
    def search(effective_query, max_results=6):
        asked.append(effective_query)
        return responses.get(effective_query, [])
    monkeypatch.setattr("amp.tools.literature_mcp.search_pubmed", search)
    monkeypatch.setattr("amp.tools.literature_mcp.search_europe_pmc", search)
    return asked


def test_a_scoped_search_that_finds_nothing_is_retried_across_all_fields(tools, monkeypatch):
    broad = scoped_paper_query(NARROW, "europe_pmc", "all_text")["effective_query"]
    paper = {"title": "Salt and sputum effects on airway antimicrobial peptides",
             "url": "https://europepmc.org/article/MED/1", "id": "MED1", "year": "2024",
             "abstract": "Measured activity in sputum.", "source": "europe_pmc"}
    asked = provider(monkeypatch, {broad: [paper]})
    result = tools.search_papers_online(NARROW, "europe_pmc", limit=3)
    assert result["status"] == "ok" and len(result["sources"]) == 1
    # It tried the narrow scope first, then the broad one -- exactly twice.
    assert len(asked) == 2 and asked[0].startswith("TITLE_ABS:")
    assert result["search_scope"] == "all_text"
    assert result["requested_search_scope"] == "title_abstract"
    assert result["narrow_query_returned_nothing"].startswith("TITLE_ABS:")
    # The researcher is told the match may sit outside the title and abstract.
    assert "all indexed fields" in result["scope_note"]


def test_a_search_that_works_is_not_broadened(tools, monkeypatch):
    narrow = scoped_paper_query(NARROW, "pubmed", "title_abstract")["effective_query"]
    paper = {"title": "Direct hit", "url": "https://pubmed.ncbi.nlm.nih.gov/2/", "id": "2",
             "year": "2023", "abstract": "Found in title and abstract.", "source": "pubmed"}
    asked = provider(monkeypatch, {narrow: [paper]})
    result = tools.search_papers_online(NARROW, "pubmed", limit=3)
    assert result["status"] == "ok" and len(asked) == 1
    assert result["search_scope"] == "title_abstract"
    assert "narrow_query_returned_nothing" not in result


def test_a_genuinely_empty_topic_says_both_scopes_were_tried(tools, monkeypatch):
    asked = provider(monkeypatch, {})
    result = tools.search_papers_online("qwertyuiop asdfghjkl peptide", "pubmed", limit=3)
    assert result["status"] == "no_results" and len(asked) == 2
    assert "across all indexed fields" in result["note"]
    assert "does not establish absence" in result["note"]


def test_an_explicit_all_text_search_is_not_retried(tools, monkeypatch):
    asked = provider(monkeypatch, {})
    result = tools.search_papers_online(NARROW, "pubmed", limit=3, search_scope="all_text")
    assert result["status"] == "no_results" and len(asked) == 1


def test_an_explicit_fielded_query_is_never_rewritten(tools, monkeypatch):
    asked = provider(monkeypatch, {})
    result = tools.search_papers_online('antimicrobial peptide[ti] AND sputum[tiab]', "pubmed", limit=3)
    # A researcher's own field syntax defines the scope; broadening would discard it.
    assert len(asked) == 1 and asked[0] == 'antimicrobial peptide[ti] AND sputum[tiab]'
    assert result["search_scope"] == "custom_query"
