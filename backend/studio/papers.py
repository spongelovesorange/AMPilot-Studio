"""Focused, provenance-preserving reading of public Europe PMC articles."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

from studio.files import redacted


def scoped_paper_query(query, provider, search_scope="title_abstract"):
    """Restrict plain keywords without rewriting an explicit fielded query.

    Europe PMC TITLE_ABS scopes a parenthesized expression. PubMed needs a
    [tiab] tag on each term/quoted phrase; tagging a multiword string as one
    phrase would silently narrow a plain keyword search too far.
    """
    if search_scope not in {"title_abstract","all_text"}:
        raise ValueError("Choose title_abstract or all_text for the paper search scope.")
    if not query.strip():
        raise ValueError("Enter public scientific keywords for paper search.")
    fielded=bool(re.search(r"\[[^\]]+\]|\b[A-Za-z_][A-Za-z0-9_]*\s*:",query))
    if fielded:
        return {"effective_query":query,"requested_search_scope":search_scope,"search_scope":"custom_query",
            "scope_note":"Advanced field syntax was preserved. The explicit query defines the search scope."}
    if search_scope=="all_text":
        return {"effective_query":query,"requested_search_scope":search_scope,"search_scope":search_scope,
            "scope_note":"Searching all text indexed by this provider; PubMed does not index article full text."}
    if provider=="europe_pmc":
        effective="TITLE_ABS:("+query+")"
    else:
        tokens=re.findall(r'"[^\"]*"|[()]|[^\s()"]+',query)
        effective=" ".join(token.upper() if token.upper() in {"AND","OR","NOT"} else token if token in {"(",")"} else token+"[tiab]" for token in tokens)
    return {"effective_query":effective,"requested_search_scope":search_scope,"search_scope":search_scope,
        "scope_note":"Searching titles and abstracts"+(" (PubMed also includes author keywords)." if provider=="pubmed" else ".")}


def formulation_study(source, query):
    """Keep study evidence inspectable without inferring efficacy from keywords.

    These are text-selection aids, not extracted experimental observations or a
    transferability score. The researcher/agent still interprets the passages.
    """
    row=source.get("record") or {}
    reading=row.get("focused_reading") or {}
    full_passages=reading.get("passages") or []
    terms=list(dict.fromkeys(t for t in re.findall(r"[a-z0-9-]+",query.lower()) if len(t)>2 and t not in {"and","the","for","with","from","peptide","peptides","antimicrobial","formulation"}))
    if full_passages:
        passages=[{"section":p.get("section","Article"),"text":p.get("text",""),"truncated":p.get("truncated",False)} for p in full_passages]
    else:
        excerpt=source.get("excerpt") or ""
        passages=[{"section":"Abstract" if source.get("coverage")=="abstract" else "Source excerpt","text":excerpt,"truncated":False}] if excerpt else []
    passages=sorted(passages,key=lambda p:sum(term in p["text"].lower() for term in terms),reverse=True)[:3]
    passages=[{**p,"text":p["text"][:1600],"truncated":p["truncated"] or len(p["text"])>1600} for p in passages]
    blob=" ".join([source.get("title","")]+[p["text"] for p in passages]).lower()
    publication_type=source.get("publication_type") or row.get("publication_type") or ""
    checks=[]
    if source.get("coverage")!="full_text_excerpts":
        checks.append("Verify material/peptide chemistry, comparator and reported conditions in the primary paper before transferring a finding.")
    if not passages:
        checks.append("Metadata only: retrieve an abstract or article before using this as evidence for an idea.")
    if "review" in str(publication_type).lower() or source.get("evidence_level")=="review":
        checks.append("Review article: use it to locate the underlying experimental study; it is not itself a direct formulation comparison.")
    return {"source_id":source["id"],"title":source.get("title",""),"year":source.get("year",""),
        "url":source.get("url",""),"coverage":source.get("coverage","metadata"),"publication_type":publication_type,
        "evidence_level":source.get("evidence_level","unclassified"),"query_terms_in_text":[term for term in terms if term in blob],
        "reported_library_tags":{"materials":row.get("carrier_or_matrix_terms") or [],"peptide_references":row.get("amp_or_candidate_refs") or [],
            "applications":row.get("application_contexts") or [],"environments":row.get("environment_contexts") or []},
        "passages":passages,"reading_gaps":checks,"limitation":source.get("limitation",""),
        "more_detail":"read_source returns the saved paper; read_paper_full_text with a focused question retrieves different passages."}


def paper_passages(xml_text, focus, limit=5):
    root=ET.fromstring(xml_text)
    terms=[w for w in re.findall(r"[a-z0-9-]+",focus.lower()) if len(w)>2 and w not in {"the","and","for","with","from","this","that"}]
    if not terms:
        raise ValueError("Describe the paper detail to verify, such as peptide identity, terminal chemistry or surface retention.")
    passages=[];seen=set()
    def visit(node,section="Article"):
        tag=node.tag.split("}")[-1]
        if tag in {"ref-list","ack","supplementary-material"}:
            return
        if tag in {"sec","abstract"}:
            title=next((c for c in node if c.tag.split("}")[-1]=="title"),None)
            section=" ".join(title.itertext()).strip() if title is not None else ("Abstract" if tag=="abstract" else section)
        if tag in {"p","table-wrap"}:
            text=re.sub(r"\s+"," "," ".join(node.itertext())).strip()
            score=sum(1 for term in terms if term in text.lower())
            if score and text and text not in seen:
                seen.add(text)
                passages.append({"section":section,"text":redacted(text[:2200]),"truncated":len(text)>2200,"score":score})
            return
        for child in node:
            visit(child,section)
    visit(root)
    ranked=sorted(passages,key=lambda p:p["score"],reverse=True)
    # A single dense discussion section should not crowd out a relevant
    # methods/table passage. Take the best passage per section, then fill.
    chosen=[];sections=set()
    for passage in ranked:
        if passage["section"] not in sections:
            chosen.append(passage);sections.add(passage["section"])
        if len(chosen)==limit:
            break
    if len(chosen)<limit:
        chosen.extend(p for p in ranked if p not in chosen)
    return [{k:v for k,v in p.items() if k!="score"} for p in chosen[:limit]]


def read_focused_paper(pmcid,focus):
    from amp.tools.literature_mcp import _get_text
    import requests
    if not re.fullmatch(r"PMC\d+",pmcid,re.I):
        raise ValueError("A verified PMCID is required.")
    pmcid=pmcid.upper()
    try:
        response=_get_text(f"https://www.ebi.ac.uk/europepmc/webservices/rest/{pmcid}/fullTextXML",cache_prefix="europe_pmc_fulltext",cache_payload={"pmcid":pmcid})
    except requests.HTTPError as exc:
        status=exc.response.status_code if exc.response is not None else None
        return {"status":"unavailable","reason":f"Europe PMC does not provide readable full text for this article through its API (HTTP {status or 'error'}). A PMCID alone does not guarantee API full-text access. Keep the existing abstract and report the verification gap."}
    except requests.RequestException:
        return {"status":"unavailable","reason":"The paper service could not be reached. Existing evidence is saved; no full-text verification was performed."}
    xml_text=str(response.get("text") or "")
    if not xml_text:
        return {"status":"unavailable","reason":"The open-access full text was not returned."}
    try:
        passages=paper_passages(xml_text,focus)
    except ET.ParseError:
        return {"status":"unavailable","reason":"The article response was not readable XML."}
    return {"status":"ok" if passages else "no_matching_passages","pmcid":pmcid,"focus":focus,"passages":passages,
        "retrieved_at":response.get("retrieved_at",""),"provenance":"Europe PMC fullTextXML; focused paragraphs and table text",
        "limitation":"Only the returned passages were reviewed. Numeric conditions describe the published study, not a validated recipe for this project. Figures and supplements were not read. Raw sequence strings stay hidden; molecular identity still requires exact record and chemistry verification."}


# Two attempts at a shorter query and no more. Each one is a live call to a public API, and a
# result four terms away from what was asked is no longer an answer to the question.
FEWER_TERM_ATTEMPTS = 2
# Below this the query has stopped being specific enough to cite from.
FEWEST_TERMS_WORTH_TRYING = 2
# And below this the query was never over-constrained to begin with: three terms returning nothing
# is a real absence, not five concepts ANDed together, and two more calls would find nothing twice.
ENOUGH_TERMS_TO_BE_OVER_CONSTRAINED = 5


def fewer_terms(query):
    """The query with trailing qualifiers removed, one at a time, most specific first.

    Widening the field scope does not help a query that ANDs five concepts: every provider
    requires all the terms, so "(ultrashort OR short) antimicrobial peptide Gram-negative oral
    stability" returned nothing in titles and abstracts and nothing across all indexed fields
    either. It was the one retrieval that decided whether a whole project was possible, and the
    turn moved on from a blank result.

    Terms come off the end because that is where a written query puts its qualifiers: the topic
    leads, the narrowing follows. Anything carrying field syntax -- brackets, quotes, parentheses,
    a colon tag -- is left alone, so a deliberately fielded query is never mangled into a
    different question. The caller has to say which terms were dropped; a broader match cited as
    if it answered the narrow question is worse than no result.
    """
    text = str(query or "").strip()
    if not text or re.search(r"\[[^\]]+\]|\b[A-Za-z_][A-Za-z0-9_]*\s*:", text):
        return []
    tokens = text.split()
    if len(tokens) < ENOUGH_TERMS_TO_BE_OVER_CONSTRAINED:
        return []
    attempts = []
    while len(tokens) > FEWEST_TERMS_WORTH_TRYING and len(attempts) < FEWER_TERM_ATTEMPTS:
        # Stop at anything that is part of a grouped expression rather than a plain qualifier.
        if re.search(r'[()"\'\[\]]', tokens[-1]):
            break
        dropped = tokens[-1]
        tokens = tokens[:-1]
        attempts.append({"effective_query": " ".join(tokens), "dropped": dropped,
                         "terms_remaining": len(tokens)})
    return attempts
