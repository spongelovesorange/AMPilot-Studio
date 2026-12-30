"""Conservative document updates with durable recovery of concurrent drafts."""
from __future__ import annotations

from difflib import SequenceMatcher
from runtime.studio_store import Conflict


def merge_text(base, proposed, current):
    """Merge disjoint line edits; overlapping edits require human review."""
    if current == base or proposed == current:
        return proposed
    if proposed == base:
        return current
    original = base.splitlines(keepends=True)
    def edits(text):
        lines = text.splitlines(keepends=True)
        return [(i, j, lines[a:b]) for tag, i, j, a, b in
                SequenceMatcher(None, original, lines, autojunk=False).get_opcodes() if tag != 'equal']
    mine, theirs = edits(proposed), edits(current)
    for a, b, x in mine:
        for c, d, y in theirs:
            if (a, b, x) == (c, d, y):
                continue
            if max(a, c) < min(b, d) or (a == b and c <= a <= d) or (c == d and a <= c <= b):
                return None
    combined = theirs + [e for e in mine if e not in theirs]
    for a, b, replacement in sorted(combined, key=lambda e: (e[0], e[1]), reverse=True):
        original[a:b] = replacement
    return ''.join(original)


def assay_conditions_section(store, thread_id, content):
    """Keep the testing conditions on a research document however it was saved.

    The section is generated inside assemble_research_report, so a document
    updated through update_document lost it: a live report went to version 4
    without it after an edit. A researcher who runs routine susceptibility
    testing on a cationic peptide gets a systematically wrong number, and that
    warning should not depend on which code path last wrote the file.
    """
    heading_zh, heading_en = "## 测试条件 · 与常规药敏不同的地方", "## Testing conditions · where routine"
    if heading_zh in content or heading_en in content:
        return content
    try:
        snapshot = store.snapshot(thread_id)
        evaluations = [i for i in snapshot["research_items"] if i["kind"] == "evaluation"]
        if not evaluations:
            return content
        from amp.bench.assay_conditions import condition_set
        from amp.formulation.matrices import PROFILES
        from studio.descriptors import batch_profiles
        matrix = None
        for item in snapshot["research_items"]:
            if item["kind"] != "formulation":
                continue
            keys = [m.get("key") for m in (store.item(thread_id, item["id"])["payload"].get("matrices") or [])]
            matrix = next((PROFILES[k] for k in keys if k in PROFILES), None)
        descriptors = []
        for profile in batch_profiles(store.item(thread_id, evaluations[-1]["id"])["payload"]):
            flat = {}
            for axis in profile.get("axes") or []:
                for metric in axis.get("metrics") or []:
                    flat.setdefault(metric["name"], metric.get("value"))
            descriptors.append(flat)
        built = condition_set(matrix, descriptors)
    except Exception:
        return content
    import re as _re
    chinese = bool(_re.search(r"[\u4e00-\u9fff]", content[:600]))
    block = ("\n\n## 测试条件 · 与常规药敏不同的地方\n\n" if chinese
             else "\n\n## Testing conditions · where routine susceptibility testing differs\n\n")
    block += (built.headline_zh if chinese else built.headline_en) + "\n\n"
    block += (built.comparability_zh if chinese else built.comparability_en) + "\n\n"
    block += ("| 项目 | 适用于 | 常规做法 | 对 AMP 应该 | 不改的后果 |\n| --- | --- | --- | --- | --- |\n" if chinese
              else "| Item | Applies to | Routine | For a peptide | Cost of leaving it |\n"
                   "| --- | --- | --- | --- | --- |\n")
    for condition in built.conditions:
        cost = condition.cost_zh if chinese else condition.cost_en
        extra = condition.from_context_zh if chinese else condition.from_context_en
        cells = [condition.topic_zh if chinese else condition.topic_en,
                 condition.scope_zh if chinese else condition.scope_en,
                 condition.routine_zh if chinese else condition.routine_en,
                 condition.peptide_zh if chinese else condition.peptide_en,
                 cost + (" " + extra if extra else "")]
        block += "| " + " | ".join(str(c).replace("|", "\\|").replace("\n", " ") for c in cells) + " |\n"
    block += ("\n以上条件来自 AMP 药敏测试标准化文献，不是本研究的实验结果。\n" if chinese
              else "\nThese conditions come from the AMP susceptibility-testing standardization literature, "
                   "not from results in this research.\n")
    # Before the appendix when there is one, so it stays with the argument.
    for divider in ("\n---\n\n## 附录 · 已保存记录", "\n---\n\n## Appendix · saved records"):
        if divider in content:
            return content.replace(divider, block + divider, 1)
    return content + block


def save_research_document(store, thread_id, title, content, *, artifact_id=None, version=None, task_id=None):
    from studio.links import normalize_local_document_links
    content=normalize_local_document_links(store,thread_id,content)
    content=assay_conditions_section(store,thread_id,content)
    if not artifact_id:
        return store.save_artifact(thread_id, title, content, author='agent', task_id=task_id)
    with store.connect() as db:
        current = store.require(db, 'artifacts', artifact_id, thread_id)
        base = db.execute('SELECT content FROM artifact_versions WHERE artifact_id=? AND version=?',
                          (artifact_id, version)).fetchone() if version else None
    if not base:
        raise ValueError(f'Read document {artifact_id} before updating. Current document version is {current["version"]}; do not use a research-item or thread version.')
    for _ in range(2):
        # Check removed-figure rules even for a proposed merge.
        if current['version'] == version:
            merged = content
        else:
            merged = merge_text(base['content'], content, current['content'])
        if merged is None:
            break
        try:
            saved = store.save_artifact(thread_id, title if current['version'] == version else current['title'], merged,
                artifact_id=artifact_id, version=current['version'], author='agent', task_id=task_id)
            if current['version'] != version:
                saved['save_status'] = 'merged_non_overlapping_edits'
            return saved
        except Conflict as exc:
            if 'newer version' not in str(exc):
                raise
            with store.connect() as db:
                current = store.require(db, 'artifacts', artifact_id, thread_id)
    # Never discard the generated work or overwrite a researcher's edits.
    with store.connect() as db:
        removed = store._researcher_removed_figures(db, artifact_id) & store._document_figures(content)
    if removed:
        raise Conflict('Keep researcher-removed figures out of this update: ' + ', '.join(sorted(removed)))
    notice = ('> Proposed update: the original document has concurrent edits. This separate draft preserves the proposed work; '
              'the original has not been overwritten. Review both before adopting changes.\n\n'
              f'[Original document](document:{artifact_id})\n\n')
    # A retry of the same request returns the already preserved proposal.
    for doc in store.snapshot(thread_id)['artifacts']:
        if doc['title'] == 'Proposed update · ' + title and doc['content'] == notice + content:
            saved = doc
            break
    else:
        saved = store.save_artifact(thread_id, 'Proposed update · ' + title, notice + content, author='agent', task_id=task_id)
    return {**saved, 'save_status': 'proposal_saved_conflict', 'original_artifact_id': artifact_id,
            'original_version': current['version'], 'requires_review': True,
            'next_action': 'Link this saved proposal and the original. Explain the concurrent edits; do not claim the original was updated.'}
