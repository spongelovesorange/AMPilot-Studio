"""Document context comparisons and researcher-owned review records.

This records what was available, not whether a claim is true or a build is ready.
No model score, timestamp inference or chat wording can certify a document.
"""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone


SCOPE = "Review of this saved document and available research context; not experimental validation or approval to build."


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def context_basis(db, thread_id, content):
    """Metadata only: never copy raw sequence files into a review or model context."""
    records = []

    def add(kind, ident, title, detail, value, **extra):
        records.append({"kind": kind, "id": ident, "title": title, "detail": detail,
                        "fingerprint": fingerprint(value), **extra})

    project = db.execute("SELECT p.* FROM projects p JOIN threads t ON t.project_id=p.id WHERE t.id=?", (thread_id,)).fetchone()
    if project:
        add("project", project["id"], project["title"], project["notes"] or "No shared project notes are saved.",
            {"title": project["title"], "notes": project["notes"]}, version=project["version"])
    for row in db.execute("SELECT id,name,payload FROM attachments WHERE thread_id=? ORDER BY id", (thread_id,)):
        payload = json.loads(row["payload"])
        add("file", row["id"], row["name"], str(payload.get("format") or "research file").upper() + " · original file stored in this research",
            {"name": row["name"], "payload": payload})

    for row in db.execute("SELECT * FROM researcher_notes WHERE thread_id=? AND status='active' ORDER BY id", (thread_id,)):
        add("note", row["id"], row["title"], row["text"], dict(row), version=row["version"], basis=row["basis"])
    for row in db.execute("SELECT * FROM decisions WHERE thread_id=? AND revoked=0 ORDER BY id", (thread_id,)):
        payload = json.loads(row["payload"])
        add("decision", row["id"], row["title"], payload.get("answer") or payload.get("rationale") or "Recorded choice",
            dict(row), basis=payload.get("rationale", ""))
    for row in db.execute("SELECT * FROM research_items WHERE thread_id=? AND kind!='figure' ORDER BY id", (thread_id,)):
        add("analysis", row["id"], row["title"], row["summary"],
            {"version": row["version"], "payload": row["payload"], "title": row["title"]},
            version=row["version"], analysis_kind=row["kind"])
    cited = sorted(set(re.findall(r"source:(s_[a-f0-9]{12})", content)))
    for ident in cited:
        row = db.execute("SELECT payload FROM sources WHERE thread_id=? AND id=?", (thread_id, ident)).fetchone()
        from studio.evidence_groups import normalize_source_coverage
        source = normalize_source_coverage(json.loads(row[0])) if row else {}
        # Search ranks and fetch timestamps do not change scientific evidence.
        meaningful = {k: source.get(k) for k in ("title", "url", "coverage", "excerpt", "limitation", "full_text", "evidence_type", "doi", "pmid", "pmcid")}
        excerpt = str(source.get("excerpt") or "")
        add("source", ident, source.get("title") or "Unavailable cited source", excerpt[:1200] + ("… [excerpt; open source for full saved context]" if len(excerpt)>1200 else "") or "No source text is saved.",
            meaningful, coverage=str(source.get("coverage") or "unavailable").replace("_", " "), basis=source.get("limitation", ""))
    for ident in sorted(set(re.findall(r"figure:(research_[a-f0-9]{20})", content))):
        row = db.execute("SELECT title,version,payload FROM research_items WHERE id=? AND thread_id=? AND kind='figure'", (ident,thread_id)).fetchone()
        add("figure", ident, row["title"] if row else "Unavailable cited figure", "Saved illustration" if row else "This figure is unavailable.", dict(row) if row else {}, version=row["version"] if row else None)
    grouped = {}
    for row in db.execute("SELECT m.*,a.name FROM measurements m LEFT JOIN attachments a ON a.id=m.attachment_id WHERE m.thread_id=? ORDER BY m.id", (thread_id,)):
        grouped.setdefault(row["attachment_id"], {"name": row["name"], "rows": []})["rows"].append(json.loads(row["payload"]))
    for ident, group in grouped.items():
        add("observations", ident, group["name"] or "Imported observations", f"{len(group['rows'])} saved observations", group["rows"])
    message = db.execute("SELECT id,text,seq FROM messages WHERE thread_id=? AND role='user' ORDER BY seq DESC LIMIT 1", (thread_id,)).fetchone()
    if message:
        add("direction", "latest-researcher-message", "Latest researcher message", message["text"][:1000],
            {"id": message["id"], "text": message["text"]}, message_id=message["id"])
    return {"records": records, "scope": "Shared project context, active researcher input, research files, saved analyses, imported observations, latest researcher message and sources cited by this document. Uncited search results are excluded."}


def _not_the_plan(basis):
    """The records a document is compared against, which are not its run's own plan.

    The plan is the model's account of the work, rewritten in its own words every turn. Read
    off a live run's ten plan versions: v10 changed "Reuse existing batch and evaluation
    without regeneration" to "Reuse existing batch and evaluation; no regeneration", and
    "Previously used 128 ug/mL ceiling" to "The earlier 128 ug/mL ceiling". Not one fact
    moved. No fingerprint over prose like that can hold still, and the engine REQUIRES the
    rewrite to land in the same response as the work -- `the_previous_response_only_updated_
    the_plan` refuses a bookkeeping-only round trip and says to send the plan update beside
    the tool that moves the work.

    So every report was stale the moment it was written. Twice end to end: the last turn
    called assemble_research_report, then update_research_plan, and the handoff stage stayed
    open on "A document was saved. No current report has a confirmed delivery". The run ended
    at 11 of 12 steps with no question pending, no next step, and nothing offered to the
    researcher but a box asking what they would like to discuss.

    Nothing is lost by leaving it out. What a report has to reflect is the research, and the
    research is here in its own right: the project, the researcher's files and notes, their
    recorded decisions, the evaluation, generation and formulation items, imported
    observations, the sources the document cites, and their latest message. The plan is
    derived from those. It was the one record that changed when nothing had.
    """
    return [record for record in basis.get("records", []) if record.get("analysis_kind") != "plan"]


def compare(before, after):
    # Dropped from BOTH sides, and `analysis_kind` was already on every record before this,
    # so a baseline written earlier filters the same way and no settled document is reopened.
    old = {(r["kind"], r["id"]): r for r in _not_the_plan(before)}
    new = {(r["kind"], r["id"]): r for r in _not_the_plan(after)}
    changes = []
    for key in dict.fromkeys([*new, *old]):
        a, b = old.get(key), new.get(key)
        if a and b and a["fingerprint"] == b["fingerprint"]:
            continue
        changes.append({"kind": key[0], "id": key[1], "change": "added" if not a else "removed" if not b else "updated",
                        "title": (b or a)["title"], "before": a, "after": b})
    return changes


def document_review(db, thread_id, doc, *, details=False, current=None):
    current = current or context_basis(db, thread_id, doc["content"])
    baseline = db.execute("SELECT * FROM document_review_baselines WHERE artifact_id=?", (doc["id"],)).fetchone()
    previous = db.execute("SELECT * FROM document_reviews WHERE artifact_id=? ORDER BY seq DESC LIMIT 1", (doc["id"],)).fetchone()
    basis = json.loads(previous["basis"]) if previous else json.loads(baseline["basis"]) if baseline else None
    changes = compare(basis, current) if basis is not None else []
    state = "context_changed" if changes else "legacy_unknown" if basis is None else "document_changed" if previous and previous["document_version"] != doc["version"] else "reviewed" if previous else "unreviewed"
    labels = {"context_changed": "Research changes to review", "legacy_unknown": "Earlier draft · context comparison unavailable", "document_changed": "Document changed since your review", "reviewed": "Researcher review recorded", "unreviewed": "Draft · not yet reviewed"}
    review = {"status": state, "label": labels[state], "change_count": len(changes), "scope": SCOPE,
              "baseline_known": basis is not None, "document_version": doc["version"],
              "context_token": fingerprint(current), "last_review": None,
              "baseline_version": previous["document_version"] if previous else baseline["document_version"] if baseline else None}
    review["change_summaries"] = [{"kind": c["kind"], "title": c["title"], "change": c["change"],
        "before_version": (c["before"] or {}).get("version"), "after_version": (c["after"] or {}).get("version"),
        "before_coverage": (c["before"] or {}).get("coverage"), "after_coverage": (c["after"] or {}).get("coverage")}
        for c in changes[:30]]
    if previous:
        review["last_review"] = {k: previous[k] for k in ("id", "document_version", "note", "created")}
    if details:
        review.update({"changes": changes, "current_context": current,
                       "history": [{k: r[k] for k in ("id", "document_version", "note", "created")} for r in db.execute("SELECT * FROM document_reviews WHERE artifact_id=? ORDER BY seq DESC", (doc["id"],))]})
    return review


def review_markdown(doc):
    """Export the human record with its exact version and current comparison."""
    review = doc.get("review")
    if not review:
        return ""
    def literal(value):
        return re.sub(r"([\\`*_{}\[\]<>#+!|])", r"\\\1", str(value))
    text = "\n\n## Document review record\n\n**" + review["label"] + ".** "
    if review["change_count"]:
        text += str(review["change_count"]) + " saved research changes await review. "
    if not review["baseline_known"]:
        text += "No input snapshot was saved with this earlier draft. Its original basis has not been reconstructed. "
    text += "\n\n" + SCOPE + "\n"
    labels = {"project": "Project context", "file": "Research file", "note": "Researcher input", "decision": "Researcher choice", "analysis": "Saved analysis", "source": "Cited source", "observations": "Imported observations", "direction": "Research direction", "figure": "Cited figure"}
    for change in review.get("change_summaries", []):
        text += "\n- " + labels[change["kind"]] + " · " + literal(change["title"]) + " — " + change["change"]
        if change.get("before_version") and change.get("after_version"):
            text += f" (version {change['before_version']} → {change['after_version']})"
        if change.get("before_coverage") and change.get("after_coverage"):
            text += " (" + literal(change["before_coverage"]) + " → " + literal(change["after_coverage"]) + ")"
        text += ".\n"
    if review["change_count"] > len(review.get("change_summaries", [])):
        text += "\nAdditional changes remain in the workspace comparison.\n"
    last = review.get("last_review")
    if last:
        try:
            date = datetime.fromisoformat(last["created"]).astimezone(timezone.utc).strftime("%d %b %Y, %H:%M UTC")
        except (ValueError, TypeError):
            date = last["created"]
        text += f"\nResearcher reviewed document version {last['document_version']} · {date}\n\n"
        text += "\n".join("> " + literal(line) for line in last["note"].splitlines()) + "\n"
    return text
