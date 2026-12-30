"""Check explicit document-save claims against durable workspace receipts."""
from __future__ import annotations

import re


_SAVE_CLAIM = re.compile(
    r"\b(?:I(?:['’]ve| have)?|we(?:['’]ve| have)?)\s+(?:now\s+)?(?:saved|updated|revised)\b[^.!?\n]{0,100}\b(?:report|document|draft)\b"
    r"|\b(?:the|your|this)\s+(?:same\s+)?(?:report|document|draft)\s+(?:is|has been)\s+(?:(?:now\s+)?(?:updated|revised)|now saved|saved as version)\b"
    r"|(?:^|\n)(?:updated|revised|saved)\s+(?:the\s+)?(?:same\s+)?(?:report|document|draft)\b"
    r"|(?:已经|已)(?:为你|为您)?(?:保存|更新|修改|修订)[^。！？\n]{0,30}(?:报告|文档)"
    r"|(?:报告|文档)[^。！？\n]{0,15}(?:已保存|已更新|已修改|已修订)", re.I)


def unsaved_document_claim(snapshot, task_id, answer, ancestors=()):
    """A read, a plan update, or a promised version is not a successful write.

    This intentionally checks explicit completion claims only. Discussion of an
    old report, a refusal to change it, and proposed edits remain valid answers.
    """
    prose = re.sub(r"```.*?```", "", str(answer or ""), flags=re.S)
    prose = "\n".join(line for line in prose.splitlines() if not line.lstrip().startswith(">"))
    prose = re.sub(r"[*`]", "", prose)
    claims = [block for block in re.split(r"\n\s*\n", prose) if _SAVE_CLAIM.search(block)]
    if not claims:
        return None
    documents = snapshot.get("artifacts") or []
    saved = {d["id"] for d in documents if d.get("agent_task_id") == task_id}
    saved.update(d.get("artifact_id") for d in snapshot.get("deliveries", [])
                 if d.get("task_id") == task_id and d.get("status") == "saved")
    if ancestors:
        from studio.resume import saved_versions
        saved.update(row["id"] for row in saved_versions(snapshot, ancestors).values()
                     if row.get("status") == "saved")
    # Resolve cited documents rather than accepting a write to an unrelated one.
    linked = set(re.findall(r"artifact_[a-f0-9]{20}\b", "\n".join(claims)))
    targets = linked
    if saved and (not targets or targets <= saved):
        return None
    versions = "; ".join(f'{d["id"]}: version {d.get("version", "unknown")}' for d in documents
                         if not targets or d["id"] in targets)
    return ("Your answer says a report was saved or revised, but this turn has no successful save receipt "
            "for that document. Actual saved versions: " + (versions or "none") + ". "
            "Read and update the requested document using its current version, preserving existing citations. "
            "Only claim completion after a successful save. If no change is warranted, say clearly that the "
            "document remains unchanged and why; do not invent a new version or a download link.")
