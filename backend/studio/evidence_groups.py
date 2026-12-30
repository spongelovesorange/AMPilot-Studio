"""Publication-level research views without discarding indexed evidence rows."""
from __future__ import annotations

import copy
import html
import re


def _normalized_title(value):
    return re.sub(r"[\W_]+", "", html.unescape(str(value or "")).casefold())


def normalize_source_coverage(source):
    source=copy.deepcopy(source)
    text=str(source.get("excerpt") or "").strip()
    record=source.get("record") or {}
    title=record.get("paper_title") or record.get("title") or source.get("title")
    if source.get("coverage")=="full_text_excerpts":
        return source
    if not text or _normalized_title(text)==_normalized_title(title):
        source.update({"coverage":"metadata","excerpt":"",
            "content_note":"The retrieved content is a title or citation record, not an abstract or experimental passage. An abstract-available flag alone is not evidence that the abstract was read."})
    elif isinstance(record.get("provenance"),dict) and record["provenance"].get("kind")=="user_supplied_embedding_corpus":
        source.update({"coverage":"excerpt",
            "content_note":"Original imported passage, not a generated knowledge summary. Document type and source provenance remain attached; full-text completeness and independent validation are not implied."})
    elif source.get("collection")=="knowledge":
        source.update({"coverage":"knowledge_summary",
            "content_note":"Searchable knowledge summary; verify the original paper before treating its indexed material tags or claims as experimental observations."})
    elif text.startswith("Literature metadata/abstract links"):
        source.update({"coverage":"index_summary",
            "content_note":"Generated library index description, not a passage from the paper. Carrier tags and the search query do not establish the materials actually studied."})
    return source


def _identity(source):
    record=source.get("record") or {}
    doi=str(source.get("doi") or record.get("doi") or "").lower().strip()
    doi=re.sub(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", "", doi).rstrip(" .")
    pmid=str(source.get("pmid") or record.get("pmid") or "").strip()
    pmcid=str(source.get("pmcid") or record.get("pmcid") or "").upper().strip()
    url=str(source.get("url") or record.get("source_url") or record.get("url_or_ref") or "")
    if not pmid:
        found=re.search(r"(?:pubmed\.ncbi\.nlm\.nih\.gov/|europepmc\.org/article/MED/)(\d+)",url,re.I)
        if found:pmid=found.group(1)
    if not pmcid:
        found=re.search(r"\bPMC\d+\b",url,re.I)
        if found:pmcid=found.group(0).upper()
    if not doi:
        found=re.search(r"doi\.org/(10\.[^?#\s]+)",url,re.I)
        if found:doi=found.group(1).lower().rstrip(" .")
    title=record.get("paper_title") or record.get("title") or source.get("title") or ""
    return {"doi":doi,"pmid":pmid,"pmcid":pmcid,"title":_normalized_title(title),"url":url.rstrip("/"),"corpus_doc":str(record.get("doc_id") or "")}


def _same_publication(a,b):
    # Conflicting persistent identifiers are never resolved by a similar title.
    for key in ("doi","pmid","pmcid"):
        if a[key] and b[key] and a[key]!=b[key]:return False
    if any(a[k] and a[k]==b[k] for k in ("doi","pmid","pmcid")):return True
    if a.get("corpus_doc") and a["corpus_doc"]==b.get("corpus_doc"):return True
    if a["url"] and a["url"]==b["url"]:return True
    if not any(a[k] or b[k] for k in ("doi","pmid","pmcid")):
        return bool(a["title"] and len(a["title"])>25 and a["title"]==b["title"])
    return False


def group_evidence_sources(sources,limit=None):
    """One view per publication, retaining all source IDs and record contexts.

    Indexed records may describe different conditions or merely duplicate an
    import. They are not counted as independent papers or proven experiments.
    """
    groups=[]
    seen=set()
    for raw in sources:
        if raw["id"] in seen:continue
        seen.add(raw["id"])
        source=normalize_source_coverage(raw)
        identity=_identity(source)
        group=next((g for g in groups
            if not any(identity[k] and x[k] and identity[k]!=x[k] for x in g["identities"] for k in ("doi","pmid","pmcid"))
            and any(_same_publication(identity,x) for x in g["identities"])),None)
        if group is None:
            group={"identities":[],"sources":[]};groups.append(group)
        group["identities"].append(identity);group["sources"].append(source)
    result=[]
    rank={"full_text_excerpts":5,"abstract":4,"excerpt":3,"knowledge_summary":2,"index_summary":1,"metadata":0}
    for group in groups[:limit]:
        rows=group["sources"]
        identified=any(identity[k] for identity in group["identities"] for k in ("doi","pmid","pmcid"))
        corpus_rows=[s.get("record",{}) for s in rows if isinstance(s.get("record",{}).get("provenance"),dict) and s["record"]["provenance"].get("kind")=="user_supplied_embedding_corpus"]
        corpus_document=bool(corpus_rows)
        corpus_paper=any(r.get("type")=="paper" for r in corpus_rows)
        titled_paper=any((s.get("record") or {}).get("paper_title") for s in rows)
        representative=copy.deepcopy(max(rows,key=lambda s:(rank.get(s.get("coverage"),0),len(s.get("excerpt") or ""))))
        records=[]
        for source in rows:
            row=source.get("record") or {}
            records.append({"source_id":source["id"],"record_id":row.get("evidence_id") or row.get("chunk_id") or row.get("id") or source["id"],
                "coverage":source.get("coverage"),"assay_context":row.get("assay_context"),
                "formulation_context":row.get("formulation_context"),"formulation_type":row.get("formulation_type"),
                "materials":row.get("carrier_or_matrix_terms") or [],"environment_contexts":row.get("environment_contexts") or [],
                "source_query":row.get("source_query"),
                "interpretation":"Indexed record context; distinct entries do not establish distinct experiments or independent replication."})
        representative["paper_group"]={"source_ids":[s["id"] for s in rows],"record_ids":[r["record_id"] for r in records],
            "record_count":len(records),"publication_count":(1 if corpus_paper else 0) if corpus_document else (1 if identified or titled_paper else None),"document_count":1,"document_type":corpus_rows[0].get("type") if corpus_rows else "paper" if identified or titled_paper else "unclassified","studies":records,
            "identity_basis":"corpus_document_id" if corpus_document else "persistent_identifier" if identified else "paper_title" if titled_paper else "unresolved_source_record",
            "counting_note":("One imported document, regardless of matching chunk count. Its document type does not establish peer review, completed trial results or independent replication." if corpus_document else "One publication. All matching indexed contexts are retained; do not count multiple imported records as independent supporting papers." if identified or titled_paper else "Source record without verified publication identity; do not count it as an independently identified paper.")}
        result.append(representative)
    return result
