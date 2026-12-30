"""A reviewable experiment brief, never an automatic scientific approval."""
from __future__ import annotations

import json
import re

_SOURCE_LINK = re.compile(r"\[([^\]\n]{1,200})\]\(source:(s_[a-f0-9]{12})\)")


def _escape(value):
    return re.sub(r"([\\`*_{}\[\]<>#+!|])", r"\\\1", str(value))


def text(value, citable=()):
    """Escape Markdown, but keep a citation to a retrieved source clickable.

    Every handoff field is model-authored prose going into a saved document, so it is
    escaped: it must not become a heading, a table row or an image. Escaping the
    source markers along with it made every citation written into a free-text field
    inert. A live report's formulation paragraph named the two precedent coating
    papers its whole recommendation rested on and neither was clickable -- they
    rendered as bracket text -- while the structured source_ids in the comparisons
    directly below were proper links. Reaching the passage is the entire point of
    citing it, so a marker whose ID was actually retrieved in this research stays a
    link and everything around it is escaped as before.
    """
    raw = str(value or "")
    parts = []
    last = 0
    for match in _SOURCE_LINK.finditer(raw):
        if match.group(2) not in citable:
            continue
        parts.append(_escape(raw[last:match.start()]))
        parts.append("[" + _escape(match.group(1)) + "](source:" + match.group(2) + ")")
        last = match.end()
    parts.append(_escape(raw[last:]))
    return "".join(parts).replace("\n", " ")


_FINDINGS_EN = {
    "candidate_scope": ("No evaluated candidate IDs were included in this handoff. A literature-based recommendation can stand on its own; a candidate handoff needs a recorded selection.", "Candidate scope recorded."),
    "candidate_identity": ("The link between candidates and their original sequences has not been recorded.", "Sequence fingerprints are recorded; check the original files at handoff."),
    "predictive_evidence": ("The predictions do not support ranking biological performance; treat the candidates as an exploratory comparison panel.", "Computational predictions passed the project checks; these are not experimental results."),
    "molecular_form": ("Termini, modifications and intended product form are not recorded; computational defaults are not preparation decisions.", "Molecular form proposed for researcher review."),
    "production_route": ("The production route remains to be compared; this does not prevent delivery of existing results.", "Production route proposed; adoption remains the researcher's decision."),
    "candidate_dna": ("No complete candidate construct DNA is recorded. A reference backbone map does not establish that the AMP was inserted.", "Proposed construct DNA is recorded with computational checks, not experimental validation; verify the coding and junctions."),
    "formulation": ("A saved formulation review assessing at least one candidate is still needed; prose in the handoff field does not count as that review.", "A formulation review is saved; its performance has not been experimentally validated."),
    "experiment_brief": ("The experiment handoff needs comparisons, controls, readouts and criteria for continuing or stopping.", "Comparisons, controls, readouts and decision criteria recorded; confirm the conditions before execution."),
}


def handoff_review(snapshot, linked, dispositions, handoff=None, chinese=True):
    h = handoff or {}
    evaluations = [i for i in linked if i["kind"] == "evaluation"]
    all_rows = {r["candidate_id"]: r for i in evaluations for r in i["payload"].get("summary", [])}
    # Scope of a comparison includes deferred candidates. Inclusion is not a
    # claim that the researcher selected a biological winner or approved a build.
    selected = h.get("candidate_ids") or [cid for cid, d in dispositions.items() if d.get("status") != "not_selected"]
    if len(selected) != len(set(selected)) or set(selected) - set(all_rows):
        raise ValueError("Handoff candidates must be unique IDs in the linked evaluations; reuse the actual saved comparison.")
    if any(dispositions.get(cid, {}).get("status") == "not_selected" for cid in selected):
        raise ValueError("A handoff candidate is marked not_selected. Resolve this report's inconsistent candidate scope.")
    known_sources = {s["id"] for s in snapshot.get("sources", [])}
    for experiment in h.get("experiments", []):
        if set(experiment.get("source_ids", [])) - known_sources:
            raise ValueError("Handoff experiment cites an unknown source. Retrieve it in this research or remove that link.")
    # A citation written inside a free-text field is held to the same rule as a
    # structured source_id: it has to be something this research retrieved.
    citable = set()
    for _, sid in _SOURCE_LINK.findall(json.dumps(h, ensure_ascii=False)):
        if sid not in known_sources:
            raise ValueError("A handoff field cites source:" + sid + ", which was not retrieved in this research. "
                             "Cite a source this research actually holds, or write the reference without a link.")
        citable.add(sid)
    checks = []
    # Nothing is being handed off. A feasibility answer that concludes against proceeding is a
    # complete answer, and listing what a handoff would still need reads as five failures: a
    # report recommending against a peptide whose measured HC50 is 0.6 uM was published under
    # "尚未明确交接候选 / 制剂方案尚未写入交接", which is not what was missing from it. Same
    # rule as the stage list: out of scope is not the same as outstanding.
    nothing_handed_off = not selected
    def check(code, ok, finding, owner):
        status = "recorded" if ok else "open"
        english = _FINDINGS_EN[code][1 if ok else 0]
        # Literature recommendations have no locally evaluated candidate IDs to
        # select. Do not turn that valid report scope into an outstanding failure.
        if nothing_handed_off and not ok and (code != "candidate_scope" or not all_rows):
            status = "not_applicable"
            finding = "这一轮没有交接任何已评估候选，所以这一项不适用"
            english = "No evaluated candidates are handed off in this report, so this check does not apply."
        checks.append({"code": code, "status": status, "owner": owner,
                       "finding": finding if chinese else english,
                       "finding_zh": finding, "finding_en": english})
    check("candidate_scope", bool(selected), "候选范围已记录" if selected else
          "这一轮没有把任何候选交接下去——如果这是可行性判断的结论，那它本身就是答案；"
          "如果你要推进某一条，在报告里记下它的处置即可", "researcher")
    identity_ok = bool(selected) and all(all_rows[cid].get("sequence_sha256") for cid in selected)
    check("candidate_identity", identity_ok, "候选关联已有序列指纹；原文件仍需在交接时核对" if identity_ok else "缺少候选与原始序列的一致性记录", "software")
    counts = [all_rows[cid].get("qualified_model_count", 0) for cid in selected]
    check("predictive_evidence", bool(counts) and all(counts), "存在通过项目检查的计算预测；仍不是实验结果" if counts and all(counts) else "未得到足以支持生物性能排序的预测；候选应作为探索性比较组", "software")
    check("molecular_form", bool(h.get("molecular_form", "").strip()), "分子形式已提出，需研究者审阅" if h.get("molecular_form") else "末端、修饰及目标产物形式尚未记录；计算默认值不等于制备决定", "researcher")
    route = h.get("production_route", "undecided")
    check("production_route", route != "undecided", "已提出制备路线；采用与否以研究者决定为准" if route != "undecided" else "制备路线待比较；此项不阻止已有结果交付", "researcher")
    constructs = [i for i in linked if i["kind"] == "construct"]
    linked_dna = any(i["payload"].get("sequence_record") and
                     (i["payload"].get("sequence_link") or {}).get("role") == "candidate_construct" for i in constructs)
    # design_expression_insert saves its assembled plasmid as a GenBank attachment
    # carrying its own provenance, not as a construct item, so a completed design read
    # as "尚无完整候选构建 DNA" here. A live round built a 5,790 bp His6-SUMO-TEV vector
    # for AMP-c3afdc-012, with the TEV site confirmed by re-translating the backbone's
    # own fusion region, and was told in the same message that no candidate DNA existed
    # and that a reference map does not mean the AMP was inserted. It was inserted.
    # The provenance names the candidate, so only DNA for a handed-off one counts.
    if not linked_dna:
        linked_dna = any(str((a.get("payload") or {}).get("expression_design_provenance", {})
                             .get("parent_candidate_id") or "") in set(selected)
                         for a in snapshot.get("attachments", [])
                         if (a.get("payload") or {}).get("expression_design_provenance"))
    if route in {"recombinant_expression", "both"}:
        check("candidate_dna", linked_dna, "已有拟议构建 DNA（计算自校验、未做实验），仍需核对编码与连接关系" if linked_dna else "尚无完整候选构建 DNA；参考骨架地图不代表 AMP 已插入，当前软件不自动完成 DNA 组装", "software")
    # A saved review that assessed at least one candidate, not a sentence in the proposal.
    #
    # Every other check on this list is grounded in state -- the scope comes from the saved
    # dispositions, the evidence from the linked evaluations, the DNA from the linked
    # construct. This one read `handoff["formulation"]`, which is the model's own prose, so
    # writing "制剂：冻干粉" into the field was enough to mark the formulation recorded while
    # nothing had been assessed. The stage list already refuses a review that assessed zero
    # candidates; the handoff was still taking the model's word for it.
    #
    # `assessments` rather than the item's existence: a review can be saved having looked at
    # nothing, and that is exactly the case the pipeline learned to withhold.
    assessed = [item for item in linked if item.get("kind") == "formulation"
                and (item.get("payload") or {}).get("assessments")]
    check("formulation", bool(assessed),
          "已保存的制剂评审记录在册（评审了 %d 条候选），未验证其性能" % len(
              (assessed[0].get("payload") or {}).get("assessments") or []) if assessed else
          "制剂方案尚未写入交接：需要一次保存过的、至少评审了一条候选的制剂评审，"
          "写在交接字段里的说明不计入", "researcher")
    experiments = h.get("experiments", [])
    complete = bool(experiments) and all(all(str(e.get(k, "")).strip() for k in ("question", "comparison", "readout", "interpretation")) and e.get("controls") for e in experiments)
    check("experiment_brief", complete, "比较、对照、读数与判断逻辑已记录；需核对具体条件后执行" if complete else "实验交接需要写明比较、对照、读数和继续/淘汰依据", "researcher")
    return {"schema": "research_handoff_review_v1", "status": "review_packet" if complete and identity_ok else "discussion_draft",
            "execution_ready": False, "experimentally_validated": False,
            "candidate_ids": selected, "candidate_scope_applicable": bool(all_rows),
            "checks": checks, "proposal": h, "citable_source_ids": sorted(citable),
            "basis": "Completeness and saved-record checks only; not scientific certification, researcher approval or a validated protocol."}


# Named so the table can say which checks it skipped without reprinting a row for each.
CHECK_LABELS = {
    "candidate_scope": ("候选范围", "candidate scope"),
    "candidate_identity": ("候选一致性", "candidate identity"),
    "predictive_evidence": ("计算预测依据", "predictive evidence"),
    "molecular_form": ("分子形式", "molecular form"),
    "production_route": ("制备路线", "production route"),
    "candidate_dna": ("候选构建 DNA", "candidate DNA"),
    "formulation": ("制剂方案", "formulation"),
    "experiment_brief": ("实验交接", "experiment brief"),
}


def handoff_markdown(review, chinese=True):
    # Narrative remains authored in the user's language; factual status is generated.
    h = review["proposal"]
    citable = set(review.get("citable_source_ids") or ())

    def field(value):
        return text(value, citable)
    # A not_applicable check has no basis and no gap, so it is not a row in a table whose
    # two columns are basis and gap. Suppressing them individually printed four identical
    # lines of "this does not apply this round" under a heading promising findings. The
    # checks still exist in the review payload, and the one line after the table names
    # them, so an auditor can still see which checks went unevaluated and why.
    scoped = [r for r in review["checks"] if r["status"] != "not_applicable"]
    out_of_scope = [CHECK_LABELS[r["code"]][0 if chinese else 1]
                    for r in review["checks"] if r["status"] == "not_applicable"]
    if not chinese:
        result = "\n\n## Research handoff · review status\n\nThis is a proposed review packet, not an experimentally validated design or approved protocol.\n\n"
        result += "| Check | Record status | Responsible role |\n| --- | --- | --- |\n"
        for row in scoped:
            result += f"| {field(row['code'])} | {row['status']} | {row['owner']} |\n"
        if out_of_scope:
            result += ("\nNot evaluated this round, because nothing was handed off: "
                       + ", ".join(out_of_scope) + ".\n")
    else:
        result = "\n\n## 实验交接审阅\n\n这是拟议研究方案；文档已保存不代表候选、制剂或构建经过实验验证。以下检查区分已记录内容和仍需处理的事项。\n\n"
        result += "| 当前依据与缺项 | 处理方 |\n| --- | --- |\n"
        owners = {"software": "软件/数据", "researcher": "研究者", "wetlab": "实验验证"}
        for row in scoped:
            result += f"| {field(row.get('finding_zh', row['finding']))} | {owners[row['owner']]} |\n"
        if out_of_scope:
            result += ("\n这一轮没有交接候选，以下检查因此不适用，未做评估：" + "、".join(out_of_scope) + "。\n")
    fields = [("目的" if chinese else "Purpose", h.get("purpose")),
              ("交接候选" if chinese else "Candidates", ", ".join(review["candidate_ids"])),
              ("拟议分子形式" if chinese else "Proposed molecular form", h.get("molecular_form")),
              ("拟议制剂/比较方案" if chinese else "Proposed formulation/comparison", h.get("formulation"))]
    for label, value in fields:
        if value:
            result += f"\n**{label}：** {field(value)}\n"
    for index, e in enumerate(h.get("experiments", []), 1):
        result += f"\n### {'拟议比较' if chinese else 'Proposed comparison'} {index} · {field(e['question'])}\n\n"
        labels = [("comparison", "比较", "Comparison"), ("controls", "对照", "Controls"), ("readout", "读数", "Readout"), ("interpretation", "继续/淘汰与解释边界", "Decision criteria and interpretation"), ("parameters_to_confirm", "待核对条件", "Conditions to confirm")]
        for key, zh, en in labels:
            value = e.get(key)
            if value:
                result += f"- {zh if chinese else en}：{field('; '.join(value) if isinstance(value, list) else value)}\n"
        if e.get("source_ids"):
            result += "- " + ("方案依据（需核对适用条件）" if chinese else "Basis (check transferability)") + ": " + ", ".join(f"[{'来源' if chinese else 'Source'} {i+1}](source:{sid})" for i, sid in enumerate(e["source_ids"])) + "\n"
    for gap in h.get("open_items", []):
        result += f"\n- {field(gap['item'])} · {field(gap['owner'])} · {field(gap['next_action'])}\n"
    return result
