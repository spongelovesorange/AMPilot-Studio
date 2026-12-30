"""Illustrated, editable research reports with locally generated figures."""
from __future__ import annotations

import base64
import html
import hashlib
import json
import math
import re
from pathlib import Path

from amp.literature.source_scope import source_scope
from runtime.deliverable_language import (coverage_phrase, field_label, localise, phrase,
                                          research_card, space_cjk_and_latin)
from studio.files import redacted
from studio.links import public_source_url


def _text(x,y,text,size=14,color="#555866",weight=400,anchor="start"):
    return f'<text x="{x}" y="{y}" font-family="Arial, sans-serif" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{html.escape(str(text))}</text>'


def candidate_figure(rows, dispositions=None):
    # A labeled row per molecule stays readable when candidates have near-identical
    # properties; a scatter plot hid overlapping points and labels in real batches.
    dispositions=dispositions or {}
    shown=rows[:32];height=182+len(shown)*44
    values=[float(r['charge']) for r in shown if isinstance(r.get('charge'),(int,float))]
    lo=min(-1,min(values,default=-1));hi=max(1,max(values,default=1))
    span=hi-lo;lo-=span*.12;hi+=span*.12
    px=lambda value:255+480*(value-lo)/(hi-lo)
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" role="img" aria-label="Calculated candidate charge and length comparison">',
        f'<rect width="960" height="{height}" rx="20" fill="#faf9fd"/>',_text(36,42,"Candidate property comparison",24,"#242332",700),
        _text(36,67,"Calculated descriptors · not antimicrobial performance",13),
        _text(36,103,"Candidate",12,"#555866",600),_text(470,103,"Estimated net charge",12,"#555866",600,"middle"),
        _text(860,103,"Residues",12,"#555866",600,"middle")]
    for i in range(5):
        v=lo+(hi-lo)*i/4;x=px(v)
        parts += [f'<path d="M{x:.2f} 117 V{height-54}" stroke="#e8e3f0"/>',_text(x,height-36,f"{v:.1f}",11,anchor="middle")]
    parts.append(f'<path d="M{px(0):.2f} 116 V{height-54}" stroke="#aaa0bd" stroke-dasharray="3 4"/>')
    for i,row in enumerate(shown):
        y=139+i*44
        parts += [_text(36,y+4,row['candidate_id'],13,"#3f384e",600),_text(860,y+4,row['length'],14,"#3f384e",600,"middle")]
        parts.append(_text(36,y+19,_choice_label(dispositions.get(row['candidate_id'])),9))
        charge=row.get('charge')
        if isinstance(charge,(int,float)):
            color="#397e80" if charge>=0 else "#b27b3d"
            x0,x1=sorted([px(0),px(charge)])
            parts += [f'<rect x="{x0:.2f}" y="{y-8}" width="{max(2,x1-x0):.2f}" height="14" rx="5" fill="{color}" opacity=".78"/>',
                _text(782,y+4,f"{charge:+.2f}",13,color,600,"end")]
        else:
            parts.append(_text(782,y+4,"N/A",12,anchor="end"))
    note=f"pH {shown[0].get('charge_ph',7.4) if shown else 7.4} · Recorded terminal groups. Full chemistry, methods and limitations are in the saved evaluations."
    if len(rows)>len(shown):note+=f" First {len(shown)} of {len(rows)} candidates shown."
    parts += [_text(36,height-12,note,11),"</svg>"]
    return "".join(parts)


def construct_figure(preview):
    mapping=preview.get("circular_plasmid_map") or {}
    if mapping.get("svg"):
        return mapping["svg"]
    from amp.constructs.sequence_review import construct_artifacts
    return construct_artifacts(preview.get("backbone") or {},preview.get("parts") or [],preview.get("candidate_identities") or [],preview.get("sequence_record"),preview.get("expression_concept"),sequence_role=(preview.get("sequence_link") or {}).get("role"))[1]["svg"]


def chemical_handoff_figure(candidate_ids):
    """A labelled procurement workflow, without inventing synthesis parameters."""
    steps = [
        ("Define the molecule", "Sequence, termini and modifications", "Keep each molecular form explicit"),
        ("Agree the synthesis", "Supplier route, amount and salt form", "A specification is not an executed order"),
        ("Purify and verify", "Identity, purity and net peptide content", "Review the supplier's analytical evidence"),
        ("Release for research", "Confirm concentration and stored form", "Measure activity in the intended setting"),
    ]
    ids = list(dict.fromkeys(str(cid) for cid in candidate_ids))
    height = 460 + 24 * math.ceil(len(ids) / 3)
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" role="img" aria-label="Proposed chemical synthesis handoff workflow">',
             f'<rect width="960" height="{height}" rx="20" fill="#faf9fd"/>',
             _text(36,44,"Chemical synthesis · handoff",26,"#242332",700),
             _text(36,72,"Proposed workflow · no synthesis, safety or performance demonstrated",14)]
    for i, (title, line1, line2) in enumerate(steps):
        x = 36 + (i % 2) * 464; y = 100 + (i // 2) * 140
        parts += [f'<rect x="{x}" y="{y}" width="424" height="116" rx="12" fill="#eee9f5"/>',
                  _text(x+20,y+27,f"0{i+1}",12,"#73578a",700),
                  _text(x+20,y+55,title,18,"#242332",700),
                  _text(x+20,y+79,line1,13), _text(x+20,y+99,line2,12)]
    parts += [_text(36,406,"SELECTED PARENT REFERENCES",12,"#73578a",700)]
    for i in range(0,len(ids),3):
        parts.append(_text(36,434+24*(i//3)," · ".join(ids[i:i+3]),14,"#242332"))
    parts += [_text(36,height-20,"Modified or tethered forms need their own identities and verification; this is not an experimental protocol.",12), "</svg>"]
    return "".join(parts)


def _candidate_identities(store, thread_id, candidate_ids):
    from studio.candidates import sequence_rows
    from studio.files import parse_file
    wanted=set(candidate_ids or []);matches={cid:{} for cid in wanted}
    if not wanted:return [],{}
    for item in store.snapshot(thread_id)["research_items"]:
        if item["kind"]!="evaluation":continue
        evaluation=store.item(thread_id,item["id"])["payload"]
        relevant=[r for r in evaluation.get("summary",[]) if r.get("candidate_id") in wanted]
        if not relevant or not evaluation.get("attachment_id"):continue
        attachment=store.attachment(thread_id,evaluation["attachment_id"])
        original=Path(attachment["path"])
        if not original.is_file():raise ValueError("The original candidate file is unavailable: "+attachment["name"])
        blob=original.read_bytes()
        if attachment["payload"].get("sha256") and hashlib.sha256(blob).hexdigest()!=attachment["payload"]["sha256"]:
            raise ValueError("The original candidate file changed since it was attached; re-import and evaluate it before construct review.")
        originals=dict(sequence_rows(parse_file(attachment["name"],blob)))
        for row in relevant:
            cid=row["candidate_id"];seq=originals.get(cid)
            if not seq:raise ValueError("A selected candidate is absent from its evaluated source file: "+cid)
            digest=hashlib.sha256(seq.encode()).hexdigest()
            if row.get("sequence_sha256") and row["sequence_sha256"].removeprefix("sha256:")!=digest:
                raise ValueError("Candidate identity no longer matches its saved evaluation: "+cid)
            matches[cid][digest]=({"candidate_id":cid,"mature_length_aa":len(seq),"peptide_sha256":"sha256:"+digest,
                "identity_status":"matched_original_candidate_file","attachment_id":attachment["id"],"source_filename":attachment["name"],"evaluation_id":item["id"],
                "chemistry":row.get("chemistry_assumption") or "Terminal chemistry and modifications require review."},seq)
    unresolved=[cid for cid in wanted if not matches[cid]]
    ambiguous=[cid for cid in wanted if len(matches[cid])>1]
    if unresolved:raise ValueError("No evaluated original sequence file identifies candidate(s): "+", ".join(sorted(unresolved))+". Evaluate the original file first.")
    if ambiguous:raise ValueError("Candidate IDs refer to different sequences; use unique IDs before a construct preview: "+", ".join(sorted(ambiguous)))
    identities=[];sequences={}
    for cid in dict.fromkeys(candidate_ids or []):
        identity,seq=next(iter(matches[cid].values()));identities.append(identity);sequences[cid]=seq
    return identities,sequences


def _expression_concept(store,thread_id,concept,candidate_ids):
    if concept is None:return None
    if not isinstance(concept,dict):raise ValueError("Expression concept must be a structured object.")
    allowed={"candidate_ids","affinity_tag","fusion_partner","release_strategy","proposed_role_order","product_goal","decision_id","decision_quote","source_message_id","proposal_message_id"}
    if set(concept)-allowed:raise ValueError("Unknown expression-concept fields.")
    selected=concept.get("candidate_ids") or []
    if not isinstance(selected,list) or not selected or len(selected)>8 or not all(isinstance(cid,str) for cid in selected) or len(set(selected))!=len(selected) or set(selected)-set(candidate_ids or []):
        raise ValueError("Expression-concept candidate IDs must be unique and belong to this construct preview.")
    snapshot=store.snapshot(thread_id)
    decision=next((d for d in snapshot["decisions"] if d["id"]==concept.get("decision_id") and not d["revoked"]),None)
    message_id=concept.get("source_message_id")
    revoked_messages={d["payload"].get("source_message_id") for d in snapshot["decisions"] if d["revoked"]}
    message=next((m for m in snapshot["messages"] if m["id"]==message_id and m["role"]=="user" and message_id not in revoked_messages),None) if message_id else None
    if not decision and not message:
        raise ValueError("Expression concept requires an active researcher decision or the source_message_id of their explicit choice. Read history to locate it. Viewing an existing GenBank needs only open_sequence_map; omit expression_concept.")
    answer=" ".join(str((decision["payload"].get("answer") or decision["payload"].get("rationale") or "") if decision else message["text"]).split())
    quote=" ".join(str(concept.get("decision_quote") or answer[:1600]).split())
    if not quote or len(quote)>1600 or quote not in answer:
        raise ValueError("Use an exact excerpt: decision_quote does not match the cited researcher record. Omit it to use the stored text, or read that record; do not ask the user to repeat a phrase.")
    proposal=None
    if concept.get("proposal_message_id"):
        if not message:
            raise ValueError("A conversational approval needs its source_message_id as well as proposal_message_id.")
        previous=next((m for m in reversed(snapshot["messages"]) if m["seq"]<message["seq"] and m["role"] in {"user","assistant"}),None)
        # A published decision card leaves its assistant message in 'waiting'.
        # Its recorded answer proves this is the proposal the researcher saw;
        # running, failed, unrelated and unanswered messages remain ineligible.
        answered_card = previous and previous["status"] == "waiting" and any(
            q.get("status") == "answered" and q.get("task_id") == previous.get("task_id")
            and (q.get("payload") or {}).get("source_message_id") == message["id"]
            for q in snapshot.get("questions", []))
        if not previous or previous["id"]!=concept["proposal_message_id"] or previous["role"]!="assistant" or not (previous["status"]=="completed" or answered_card):
            raise ValueError("Cite the completed proposal immediately preceding this researcher reply, or use an explicit researcher choice. Do not pair unrelated messages.")
        proposal=previous
    # A short button label may omit the tag spelled out in that option's own
    # description. Use only the option actually selected, never its alternatives.
    choice_source = message["id"] if message else decision["payload"].get("source_message_id")
    option_context = ""
    for question in snapshot.get("questions", []):
        payload = question.get("payload") or {}
        if question.get("status") != "answered" or payload.get("source_message_id") != choice_source:
            continue
        for option in payload.get("options") or []:
            if " ".join(str(option.get("label") or "").split()) == answer == " ".join(str(question.get("response") or "").split()):
                option_context = str(option.get("description") or "")
                break
    label_context=answer+("\n"+proposal["text"] if proposal else "")+"\n"+option_context
    labels={}
    for key in ("affinity_tag","fusion_partner"):
        value=str(concept.get(key) or "").strip()
        if len(value)>80:raise ValueError("Use a short expression role label, up to 80 characters.")
        if value and re.sub(r"[^a-z0-9]","",value.lower().replace("6xhis","his6").replace("6×his","his6")) not in re.sub(r"[^a-z0-9]","",label_context.lower().replace("6xhis","his6").replace("6×his","his6")):
            raise ValueError("The "+key.replace("_"," ")+" label is not present in the recorded researcher answer. If their short reply explicitly adopts the immediately preceding proposal, cite both source_message_id and proposal_message_id. Do not ask them to repeat it.")
        if value:labels[key]=value
    labels["mature_peptide"]="Mature AMP candidate"
    order=concept.get("proposed_role_order")
    if not isinstance(order,list) or not all(isinstance(role,str) for role in order) or len(order)!=len(set(order)) or set(order)!=set(labels):
        raise ValueError("Specify each included protein role exactly once in proposed_role_order, including mature_peptide.")
    release=str(concept.get("release_strategy") or "").strip()
    product=str(concept.get("product_goal") or "").strip()
    if len(release)<5 or len(release)>500 or len(product)>500:
        raise ValueError("Describe the proposed release strategy in 5–500 characters; product_goal may be up to 500 characters.")
    return {"candidate_ids":selected,"affinity_tag":labels.get("affinity_tag",""),"fusion_partner":labels.get("fusion_partner",""),
        "release_strategy":release,"proposed_role_order":order,"product_goal":product,
        "decision_id":decision["id"] if decision else None,"source_message_id":message_id if message else decision["payload"].get("source_message_id"),"decision_quote":quote,"decision_title":decision["title"] if decision else "Explicit choice in conversation",
        "proposal_message_id":proposal["id"] if proposal else None,"proposal_context":proposal["text"][:2400] if proposal else "",
        "status":"researcher_selected_concept","order_basis":"Proposed protein role order, not a verified DNA feature order or coordinate map.",
        "validation_status":"Fusion expression, cleavage boundary, mature termini and peptide recovery remain unverified."}


def preview_construct(store,thread_id,task_id,route,candidate_ids=None,part_ids=None,backbone_id=None,formulation_context=None,construct_attachment_id=None,expression_concept=None):
    from amp.constructs.service import construct_preview
    from amp.constructs.schemas import ConstructPreviewRequest
    from amp.constructs.sequence_review import read_genbank_record
    identities,sequences=_candidate_identities(store,thread_id,candidate_ids)
    concept=_expression_concept(store,thread_id,expression_concept,candidate_ids)
    if concept and route not in {"recombinant_expression","both"}:
        raise ValueError("An expression concept belongs to a recombinant-expression or route-comparison review.")
    record=None
    sequence_link=None
    if construct_attachment_id:
        if route not in {"recombinant_expression","both"}:
            raise ValueError("A construct DNA record belongs to an expression review. Choose an expression route before attaching it.")
        attachment=store.attachment(thread_id,construct_attachment_id)
        path=Path(attachment["path"])
        if not path.is_file():raise ValueError("The original construct attachment is unavailable.")
        blob=path.read_bytes()
        checksum=hashlib.sha256(blob).hexdigest()
        expected=attachment["payload"].get("sha256")
        if not expected or checksum!=expected:
            raise ValueError("The original GenBank file changed since it was attached; re-import it before construct review.")
        if attachment["payload"].get("format") != "genbank":
            raise ValueError("Choose a checksummed GenBank file for the construct review.")
        record=read_genbank_record(blob.decode("utf-8-sig"),sequences,attachment["id"],attachment["name"])
        record.update({"attachment_sha256":checksum,"uploaded_file_checksum_verified":bool(expected)})
        from studio.construct_sequences import sequence_checks
        role="backbone_reference" if attachment["payload"].get("reference_source") else "unconfirmed"
        review=sequence_checks(record,candidate_ids or [],role)
        sequence_link={"role":role,"attachment_id":attachment["id"],"target_candidate_ids":[],"author":"import_provenance",
            "file_sha256":checksum,"sequence_sha256":record["sequence_sha256"],"review_status":review["status"],"review":review}
    preview=construct_preview(ConstructPreviewRequest(route=route,selected_candidate_ids=candidate_ids or [],selected_part_ids=part_ids or [],backbone_id=backbone_id,formulation_context=formulation_context),candidate_metadata=identities,sequence_record=record,expression_concept=concept)
    if sequence_link:
        from amp.constructs.sequence_review import construct_artifacts
        preview["sequence_link"]=sequence_link
        validation,mapping=construct_artifacts(preview.get("backbone") or {},preview.get("parts") or [],identities,record,concept,sequence_role=sequence_link["role"])
        preview.update({"structural_validation":validation,"circular_plasmid_map":mapping})
    figure_id=None
    if preview.get("circular_plasmid_map"):
        exact=bool(record)
        is_reference=sequence_link and sequence_link["role"]=="backbone_reference"
        figure=store.save_item(thread_id,task_id,"figure","Backbone reference feature map" if is_reference else "Supplied DNA feature map · role unconfirmed" if exact else "Candidate-linked expression architecture",
            "Coordinates from supplied DNA; biological function unverified" if exact else "Architecture roles; DNA layout and directions undecided",
            {"svg":construct_figure(preview),"alt":"Features mapped to the supplied GenBank coordinates." if exact else "Candidate-linked expression architecture; no DNA coordinates or feature directions assigned.","evidence_type":"SUPPLIED_REFERENCE_SEQUENCE" if is_reference else "SUPPLIED_SEQUENCE_ANNOTATION" if exact else "METADATA_CONCEPT","sequence_link":sequence_link})
        figure_id=figure["id"]
        preview["circular_plasmid_map"].pop("svg",None)
    concept_figure_id=figure_id if concept and not record else None
    if concept and record:
        from amp.constructs.sequence_review import draw_expression_concept
        figure=store.save_item(thread_id,task_id,"figure","Proposed fusion and mature-peptide recovery","Researcher choice; processing performance not yet demonstrated",{"svg":draw_expression_concept(preview.get("backbone") or {},preview["circular_plasmid_map"]),"alt":"Proposed fusion-role order and mature peptide recovery; not a sequence map.","evidence_type":"RESEARCHER_SELECTED_CONCEPT"})
        concept_figure_id=figure["id"]
    preview.update({"candidate_identities":identities,"figure_id":figure_id,"expression_concept_figure_id":concept_figure_id,"plasmid_concept_figure_id":None,"decision_status":"Expression concept linked to researcher decision; no DNA build approved" if concept else "Preview only; no route adopted","build_ready":False})
    saved=store.save_item(thread_id,task_id,"construct","Production review · "+route.replace("_"," "),"Candidate-linked concept and sequence provenance",redacted(preview))
    return {**saved,**preview,"interactive_view_url":f"/#sequence/{thread_id}/{saved['id']}"}


def _cell(value):
    return str(value if value is not None else "Not available").replace("|","/").replace("\n"," ")


def _literal(value):
    return re.sub(r"([\\`*_{}\[\]<>#+!|])", r"\\\1", str(value))


def _number(value, digits=2):
    return f"{value:.{digits}f}" if isinstance(value,(int,float)) and math.isfinite(value) else "Not available"


def _choice_label(disposition):
    if not disposition:return "Choice not recorded"
    label={"selected":"Selected","not_selected":"Not selected","deferred":"Deferred"}[disposition["status"]]
    return label + (" · decision linked" if disposition.get("decision_id") else " · proposed")


def _prediction_value_text(value,chinese):
    """A structured prediction value, as fields a reader can read rather than as a repr."""
    parts=[]
    for key,entry in value.items():
        if entry is None or entry=="":
            continue
        shown=(("是" if entry else "否") if chinese else ("yes" if entry else "no")) if isinstance(entry,bool) \
            else _number(entry,3) if isinstance(entry,(int,float)) else phrase(str(entry),chinese)
        parts.append(field_label(str(key),chinese)+("：" if chinese else ": ")+shown)
    return ("，".join(parts) if chinese else ", ".join(parts)) or ("暂无" if chinese else "none")


def _prediction_text(predictions,chinese=False):
    if not predictions:
        return "没有预测结果；理化性质不能证明活性或安全性。" if chinese else "No prediction result; descriptors do not establish efficacy or safety."
    parts=[]
    for p in predictions:
        endpoint=p.get("prediction_type") or p.get("task") or p.get("model_name")
        value=p.get("value")
        if p.get("status")=="unavailable" or value is None:
            parts.append(phrase(str(endpoint),chinese)+("：计算未完成" if chinese else ": unavailable"));continue
        # Keep actual biological endpoint values; do not present the derived
        # uncalibrated risk transform as a probability of safety/toxicity.
        if isinstance(value,dict) and "hc50_uM" in value:
            endpoint="HC50 (µM)";value=value["hc50_uM"]
        if p.get("ic50_uM") is not None:
            endpoint="IC50 (µM)";value=p["ic50_uM"]
        endpoint=phrase(str(endpoint),chinese)
        # An evaluation runs more than one model per endpoint -- a generic MIC and
        # a Gram-negative one, a local HC50 baseline and HemoPI2 -- and stripping
        # the model name printed them as two anonymous rows with different numbers
        # for the same peptide. A live report showed "predicted MIC uM: 61.577"
        # and "predicted MIC uM: 85.300" for one candidate, one of them the number
        # its own selectivity table was built from, with nothing to tell them apart.
        model=str(p.get("model_name") or "").strip()
        if model:
            endpoint=f"{endpoint} · {model}"
        # A dict reached the cell as its repr: the Macrel row read
        # "{'amp_probability': 0.475, 'is_amp': False, 'amp_family': 'CDP', ...}", a Python
        # literal printed into a report, with its field names and its own caveat sentence in
        # English under a Chinese heading.
        rendered=(_number(value,3) if isinstance(value,(int,float))
                  else _prediction_value_text(value,chinese) if isinstance(value,dict)
                  else str(value))
        status=("探索性基线，验证未通过" if chinese else "exploratory baseline, validation incomplete") if p.get("validation_status")!="qualified_computational_prediction" else ("计算预测，非实测" if chinese else "prediction, not measured")
        parts.append(str(endpoint)+("：" if chinese else ": ")+rendered
                     +(("（"+status+"）") if chinese else (" ("+status+")")))
    return ("；".join(parts) if chinese else "; ".join(parts))


# One headline number per axis: enough to compare candidates on paper without
# a thirty-six column table, and deliberately not led by the assay-dependent MIC.
_PROFILE_COLUMNS = (
    ("length","长度 (aa)","Length (aa)",0),
    ("net_charge","净电荷","Net charge",2),
    ("hydrophobic_moment_alpha","α 疏水矩","Alpha moment",2),
    ("gravy_kyte_doolittle","GRAVY","GRAVY",2),
    ("aliphatic_index","脂肪族指数","Aliphatic index",1),
    # boman_index, not boman_binding_proxy: 478e5ab ("Two blends called themselves Boman.
    # Neither was. Now it is.") renamed the metric and left this column behind. The key
    # stopped matching, _multi_axis_section drops a column with no values, and the
    # serum-protein-binding axis has been missing from every report since -- the one axis
    # SKILL.md tells the agent to raise unprompted past the 2.48 line.
    ("boman_index","Boman 结合倾向 (kcal/mol)","Boman binding (kcal/mol)",2),
    ("trypsin_like_sites","K/R 位点 (胰蛋白酶样)","K/R sites (trypsin-like)",0),
    ("elastase_like_sites","弹性酶位点 (中性粒细胞)","Elastase sites (neutrophil)",0),
    ("extinction_coefficient_280","ε280","e280",0),
    ("neighbour_measured_mic","近邻实测 MIC (µM)","Neighbour measured MIC (uM)",2),
    ("neighbour_measured_hc50","近邻实测 HC50 (µM)","Neighbour measured HC50 (uM)",2),
    ("predicted_mic","预测 MIC (µM)","Predicted MIC (uM)",2),
    ("predicted_hemolysis_percent_at_50um","50 µM 溶血 (%)","Lysis % at 50 uM",1),
    ("selectivity_hc50_over_mic","HC50/MIC","HC50/MIC",2),
    ("selectivity_ic50_over_mic","IC50/MIC","IC50/MIC",2),
)


def _multi_axis_section(payload,candidate_ids,chinese):
    """Compare candidates on every computed axis, not on one predicted endpoint.

    The evaluation already computes composition, charge, amphipathicity, structure
    propensity, manufacturability, protease liabilities, endpoints and novelty. The
    report used to print six columns, which left predicted MIC as the de facto
    ranking even though MIC is the least transferable number in the set.
    """
    from studio.descriptors import comparison_table
    table=comparison_table(payload,candidate_ids)
    if not table["rows"]:
        return ""
    available=[column for column in _PROFILE_COLUMNS
               if any(row["values"].get(column[0]) is not None for row in table["rows"])]
    if len(available)<4:
        return ""
    heading="\n\n## 多维评估 · 每条候选的全部计算轴\n\n" if chinese else "\n\n## Multi-axis comparison\n\n"
    labels=[column[1] if chinese else column[2] for column in available]
    content=heading+"| "+("候选" if chinese else "Candidate")+" | "+" | ".join(labels)+" |\n| --- | "+" | ".join("---:" for _ in available)+" |\n"
    for row in table["rows"]:
        cells=[_cell(row["candidate_id"])]
        for key,_zh,_en,digits in available:
            value=row["values"].get(key)
            cells.append(_number(value,digits) if isinstance(value,(int,float)) and not isinstance(value,bool) else _cell(value))
        content+="| "+" | ".join(cells)+" |\n"
    content+=("\n从左到右依次是实测读数、精确计数、标准公式计算值、启发式指标和模型预测值；实测值优先于任何计算或预测值。预测 MIC 受培养基、接种量、板材和判读规则影响，"
        "不同实验室之间不可直接比较，因此它只是其中一个维度，不能单独用来排序。ε280 为 0 表示该肽缺少 Trp/Tyr/Cys，"
        "无法用 A280 定量，到货后需改用称重或氨基酸分析。\n" if chinese else
        "\nColumns run from measured readings and exact counts through calculated values and heuristics to model predictions; a measured reading supersedes any computed value for the same endpoint. Predicted MIC "
        "depends on medium, inoculum, plate material and reading rule and is not comparable between laboratories, so it "
        "is one axis here rather than the ranking. An e280 of 0 means no Trp/Tyr/Cys, so A280 cannot quantify the "
        "peptide; weigh it out or use amino-acid analysis instead.\n")
    return content


def _leader_processing(record,store=None,thread_id=None):
    """The note the record carries, or one re-derived from the original file.

    Every construct reviewed before this check existed carries no note, and the translation
    it needs is not kept in the payload -- so rather than leave it missing for all of them,
    it is recomputed from the checksum-verified original GenBank, the same file the sequence
    viewer reads.
    """
    from amp.constructs.sequence_review import secretion_leader_processing
    saved=next((feature["secretion_leader_processing"] for feature in (record or {}).get("features",[])
                if isinstance(feature,dict) and feature.get("secretion_leader_processing")),None)
    if saved:return saved
    file_id=(record or {}).get("attachment_id")
    if not (store and thread_id and file_id):return None
    try:
        import hashlib,io
        from pathlib import Path as _Path
        from Bio import SeqIO
        attachment=store.attachment(thread_id,file_id)
        blob=_Path(attachment["path"]).read_bytes()
        if hashlib.sha256(blob).hexdigest()!=(attachment["payload"] or {}).get("sha256"):return None
        for parsed in SeqIO.parse(io.StringIO(blob.decode("utf-8","replace")),"genbank"):
            for feature in parsed.features:
                if feature.type!="CDS":continue
                found=secretion_leader_processing(str((feature.qualifiers.get("translation") or [""])[0]).replace(" ",""))
                if found:
                    return {**found,"basis":"re-read from the original GenBank file's own CDS translation, "
                                            "checksum-verified against the saved attachment"}
    except Exception:
        return None
    return None


def _secretion_processing_section(record,chinese,store=None,thread_id=None):
    """What the backbone's own secretion leader does to the designed N-terminus.

    A live run gave a researcher a Pichia route on pPICZalphaH6E and never mentioned that
    the leader it carries leaves Glu-Ala residues on the secreted product. The catalog's
    own record for recombinant NZ2114 is 42 residues: the designed 40-mer with KR still
    attached. A plasmid map cannot show this, and the researcher was explicit that they do
    not do molecular biology.
    """
    processing=_leader_processing(record,store,thread_id)
    if not processing:return ""
    spacer=processing.get("ste13_spacer_present")
    forms=processing.get("possible_n_terminal_extensions") or []
    if chinese:
        lines=["\n### 分泌前导对 N 端的影响\n",
               "这个骨架带 α-factor 分泌前导（由这份记录自己的翻译识别出来）。**Kex2 在 Lys-Arg 之后切开**，"]
        if spacer:
            lines.append("留下 `"+_literal(spacer)+"` 这段间隔，要靠宿主的 **Ste13** 再切掉。Ste13 经常切不干净，"
                         "所以纯化出来的分子可能在 N 端多带 "+"、".join("`"+_literal(f)+"`" for f in forms)+
                         "——那就不是你设计的那条序列了。已发表的例子：重组 β-乳球蛋白天然 N 端 LIVTQ，实测到 "
                         "EAEALIVTQ、AEALIVTQ、EALIVTQ 三种形式；一个 anti-CD33 scFv 留着 EAEA。\n")
            lines.append("\n**要拿到准确的 N 端**：把基因直接接到 Kex2 位点上，让插入序列自己的第一个残基紧跟 Lys-Arg"
                         "（pPICZα 系列用 XhoI），或者把 Ste13 间隔从前导序列里删掉。\n")
        else:
            lines.append("这份记录里插入位点紧接 Kex2 位点，没有 Glu-Ala 间隔，这正是拿到准确 N 端的做法。\n")
        lines.append("\nKex2 之后第一个残基（P1′，这里是 `"+_literal(str(processing.get("first_residue_after_kex2") or "?"))+
                     "`）是个变量：它同时影响切割和产量，而方向因底物而异——有特异性研究发现某些大侧链 P1′ 切得差，"
                     "也有抗菌肽把 P1′ 换成 Phe 后产量从 2.39 升到 4.81 g/L。这条要做实验定，不预测方向。\n")
        lines.append("\n这里没有确认的：切割效率、你的产物实际的 N 端、表达产量、Ste13 在你这个构建上切不切得完。\n")
        return "".join(lines)
    lines=["\n### What the secretion leader does to the N-terminus\n",
           "This backbone carries the alpha-factor prepro leader, identified from this record's own "
           "translation. **Kex2 cleaves after Lys-Arg**, "]
    if spacer:
        lines.append("leaving the `"+_literal(spacer)+"` spacer for the host's **Ste13** to remove. Ste13 processing is "
                     "often incomplete, so the purified molecule can carry "+", ".join("`"+_literal(f)+"`" for f in forms)+
                     " on its N-terminus and is then not the sequence that was designed. Published examples: recombinant "
                     "beta-lactoglobulin, native N-terminus LIVTQ, was sequenced as EAEALIVTQ, AEALIVTQ and EALIVTQ; an "
                     "anti-CD33 scFv retained EAEA.\n")
        lines.append("\n**For an exact N-terminus:** "+processing.get("how_to_get_an_exact_n_terminus","")+"\n")
    else:
        lines.append("and this record places the insert flush against that site with no Glu-Ala spacer, which is how an "
                     "exact N-terminus is obtained.\n")
    lines.append("\nThe first residue after Lys-Arg (P1', here `"+_literal(str(processing.get("first_residue_after_kex2") or "?"))+
                 "`) is a variable: it changes both cleavage and titre, in a substrate-specific direction -- a specificity "
                 "study found some bulky P1' side chains cleave poorly, while changing P1' to Phe raised one antimicrobial "
                 "peptide's titre from 2.39 to 4.81 g/L. Test it rather than predicting a direction.\n")
    lines.append("\nNot established here: "+", ".join(processing.get("not_established") or [])+".\n")
    return "".join(lines)


def _references_named(handoff,body,snapshot=None,store=None,thread_id=None):
    """Peptides named as a control that this catalog holds measurements for.

    An entity lookup, not a reading of the sentence: the report names pexiganan, the
    catalog holds twenty MIC records and a measured HC50 for pexiganan, so the numbers
    go in. Nothing is inferred about what the author meant by naming it. The control
    lines are looked at first because that is where a benchmark is actually declared;
    the body is the fallback for a comparison made in prose. Two at most -- a third
    reference is a literature review, not an anchor for this batch.
    """
    try:
        from studio.reference_peptides import by_id,measured_reference_names,named_in,profile
        index=measured_reference_names()
    except Exception:
        # A missing or unverified catalog must never cost a report its save.
        return []
    controls=" ; ".join(str(control) for experiment in ((handoff or {}).get("experiments") or [])
                       for control in (experiment.get("controls") or []))
    named=named_in(controls,index) or named_in(body,index)
    # A reference the model looked up deliberately is already saved with its numbers.
    # The snapshot lists research items without their payloads, so each is read.
    saved=[]
    for item in (snapshot or {}).get("research_items",[]):
        if item.get("kind")!="reference" or store is None:continue
        try:
            payload=store.item(thread_id,item["id"]).get("payload")
        except Exception:
            continue
        if isinstance(payload,dict) and payload.get("internal_id") and payload["internal_id"] not in {
                earlier.get("internal_id") for earlier in saved}:
            saved.append(payload)
    profiles=[dict(payload) for payload in saved[:2]]
    known={payload.get("internal_id") for payload in profiles}
    named=[hit for hit in named if hit["internal_id"] not in known]
    for hit in named[:max(0,2-len(profiles))]:
        try:
            record=by_id(hit["internal_id"])
        except Exception:
            continue
        if record:profiles.append(profile(record,hit["named_as"]))
    return profiles


def _range(values,digits=2,chinese=False):
    values=[v for v in values if isinstance(v,(int,float))]
    if not values:return None
    low,high=min(values),max(values)
    if low==high:return _number(low,digits)
    # An en dash between two negative numbers reads as "-0.710--0.180".
    join="–" if low>=0 else (" 到 " if chinese else " to ")
    return _number(low,digits)+join+_number(high,digits)


MICROMOLAR_UNIT = re.compile(r"^\s*(?:u|µ|μ)\s*M\s*$|^\s*(?:u|µ|μ)mol\s*/\s*[lL]\s*$", re.IGNORECASE)
MASS_PER_VOLUME_UNIT = re.compile(r"^\s*(?:u|µ|μ)g\s*/\s*m[lL]\s*$|^\s*mg\s*/\s*[lL]\s*$|^\s*ppm\s*$", re.IGNORECASE)


# Not \b at the front: a vector named straight after a Chinese character has no word boundary
# there, because CJK is a word character too, and "手上有pET-28a" is how this is written.
_VECTOR_NAMED = re.compile(r"(?<![A-Za-z0-9])p[A-Z]{2,4}[- ]?\d{1,3}[a-z]?(?:\(\+\))?")




def _proline_convention_flags(payload):
    """Per candidate: does the published scale's zero-scored proline decide its Boman reading?

    The dossier saves this beside boman_index itself, under
    candidate_dossier/metric_sections/calculated_method_dependent/sequence_physicochemical_indices,
    because the comment there says it should travel with the value rather than be recomputed
    by each reader. The dose section was the reader that never picked it up.
    """
    flags={}
    for candidate in payload.get("candidates") or []:
        sections=(((candidate.get("dossier") or {}).get("candidate_dossier") or {})
                  .get("metric_sections") or {})
        indices=((sections.get("calculated_method_dependent") or {})
                 .get("sequence_physicochemical_indices") or {})
        value=indices.get("value") if isinstance(indices.get("value"),dict) else indices
        flags[candidate.get("candidate_id")]=bool((value or {}).get("boman_proline_convention_decides"))
    return flags


def _backbone_name(store,thread_id,provenance):
    """The name of the record an insert was assembled on, from its saved provenance."""
    identifier=provenance.get("backbone_attachment_id")
    if not identifier:
        return ""
    try:
        return str((store.attachment(thread_id,identifier) or {}).get("name") or "")
    except Exception:
        # A backbone the researcher has since removed. The warning still has the
        # designed file's name to fall back on, and saying nothing here would be worse.
        return ""


def _vectors_the_researcher_named(store,thread_id):
    """Vector names the researcher wrote themselves, in their own messages."""
    found=[]
    for message in store.snapshot(thread_id).get("messages") or []:
        if message.get("role")!="user":
            continue
        for name in _VECTOR_NAMED.findall(str(message.get("text") or "")):
            if name not in found:
                found.append(name)
    return found


def _expression_order_section(store,thread_id,chinese=False):
    """The insert a synthesis company quotes on, written into the document itself.

    This existed in the tool's return value and depended on the model repeating it into the
    report. It did not: a researcher whose opening message said the point was 拿去给合成公司做
    基因合成 got a 17,000-character handoff containing no DNA at all. Anything that must
    always happen keys off saved state, not off the model remembering to relay it -- which is
    the rule this codebase already follows everywhere else, and which the first version of
    this broke.
    """
    from studio.expression_design import _after_cleavage, _what_to_order
    designed=[]
    for attachment in store.snapshot(thread_id).get("attachments",[]) or []:
        payload=(store.attachment(thread_id,attachment["id"]) or {}).get("payload") or {}
        provenance=payload.get("expression_design_provenance")
        if provenance and provenance.get("insert_cds"):
            designed.append((attachment,provenance))
    if not designed:
        return ""
    content=("\n\n## 拿去做基因合成的序列\n\n" if chinese
             else "\n\n## The sequence to order from a synthesis company\n\n")
    for attachment,provenance in designed[-3:]:
        order=_what_to_order(provenance,chinese)
        after=_after_cleavage(provenance,chinese)
        name=str(provenance.get("parent_candidate_id") or attachment.get("name") or "")
        content+=("### "+name+"\n\n")
        # The backbone this was actually built on, against the vector the researcher named.
        # A researcher holding pET-28a and pET-32a chose "pET-28a + SUMO" and received a
        # construct on a reference backbone called 1S. The fusion chemistry was read off that
        # record and is right; the record is still not the plasmid on their bench, and they
        # were about to send it to a synthesis company.
        theirs=_vectors_the_researcher_named(store,thread_id)
        # Resolved from the attachment the design was actually built on. This read
        # `provenance.get("backbone_name")`, a key nothing writes -- expression_design.py
        # records backbone_attachment_id and backbone_sha256 -- so it always fell through
        # to the DESIGNED file's own name, AMP-xxxx-013.ecoli-lic.designed.gb. A vector
        # name can never be a substring of that, so the match below was structurally always
        # False: the warning fired on every designed construct whenever the researcher had
        # named any vector, and the "reference backbone" it told them to redo the work
        # against was the construct's own output file.
        backbone=_backbone_name(store,thread_id,provenance) or str(attachment.get("name") or "")
        if theirs and not any(v.lower() in backbone.lower() for v in theirs):
            content+=(("**注意骨架**：这份构建是在参考骨架 `"+backbone+"` 上组装的，不是你手上的 "
                       +"、".join(theirs)+"。融合区的化学是从这个记录自己的序列复译确认的，"
                       "所以插入片段本身是对的；但要放进你自己的载体，需要用你那份记录重做一次，"
                       "或者核对两者的融合区是否一致。\n\n")
                      if chinese else
                      ("**About the backbone:** this was assembled on the reference record `"+backbone
                       +"`, not the "+", ".join(theirs)+" on your bench. The fusion chemistry was "
                       "confirmed by re-translating that record's own sequence, so the insert is right; "
                       "putting it into your own vector means redoing this against your record, or "
                       "checking that the two fusion regions match.\n\n"))
        content+=(("**订这一段，不要订整个质粒。** 插入片段 "+str(order["insert_bp"])+" bp；"
                   "组装后的质粒 "+str(order["assembled_plasmid_bp"])+" bp，位置 "
                   +str(order["insert_coordinates_1based_in_the_assembled_record"]["start"])+"–"
                   +str(order["insert_coordinates_1based_in_the_assembled_record"]["end"])+"。\n\n"
                   if chinese else
                   "**Order this, not the whole plasmid.** The insert is "+str(order["insert_bp"])
                   +" bp; the assembled plasmid is "+str(order["assembled_plasmid_bp"])+" bp, at "
                   +str(order["insert_coordinates_1based_in_the_assembled_record"]["start"])+"-"
                   +str(order["insert_coordinates_1based_in_the_assembled_record"]["end"])+".\n\n"))
        content+="```\n"+order["insert_dna"]+"\n```\n\n"
        content+=("**跟供应商说**："+order["tell_the_vendor_zh"] if chinese else "**Tell the vendor:** "+order["tell_the_vendor"])+"\n\n"
        content+=("**为什么不订整条**："+order["why_not_the_whole_plasmid_zh"] if chinese else "**Why not the whole plasmid:** "+order["why_not_the_whole_plasmid"])+"\n\n"
        if after.get("mature_sequence"):
            content+=(("**注意：你拿到的肽不是设计的那条。**" if chinese
                       else "**The peptide you get is not the designed one.** ")
                      +after["note"]
                      +("\n\n实际成熟序列：`" if chinese else "\n\nMature sequence: `")
                      +after["mature_sequence"]+"`\n\n")
    content+=("这段序列由本研究生成并经回译自校验；它还没有被合成、转化或表达。\n" if chinese else
              "This sequence was generated and self-verified by re-translation here; it has not been "
              "synthesised, transformed or expressed.\n")
    return content


def _synthesis_order_section(candidate_ids,chinese=False,length=None,cysteines=0,said="",decided_route="",
                             sequences=None,predicted_mic_um=None):
    """The order form, filled in, beside the assay manual that the peptides are ordered for.

    A researcher asked what to enter for purity, salt form and capping and was given a value
    for two of the three; the salt-form answer was "the same salt form", which is not one of
    the options on the form. The two fields that actually decide whether the MIC means
    anything -- net peptide content and the certificate of analysis -- were not mentioned.
    """
    from amp.bench.synthesis_order import synthesis_order
    # sequences= was missing here while the tool that answers the same question on screen
    # passed it, so the SAVED document lost every row computed from the sequences.
    spec=synthesis_order(candidate_count=max(len(candidate_ids or []),1),length=length,cysteines=cysteines,
                         researcher_said=said,decided_route=decided_route,sequences=sequences,
                         predicted_mic_um=predicted_mic_um)
    content=("\n\n## 生产路线与订购表\n\n" if chinese
             else "\n\n## Production route and order form\n\n")
    content+=("**"+("走化学合成" if spec.route["route"]=="chemical_synthesis" else "走重组表达")+"** · "
              +spec.route["why_zh"]+"\n\n" if chinese else
              "**"+("Chemical synthesis" if spec.route["route"]=="chemical_synthesis" else "Recombinant expression")
              +"** · "+spec.route["why_en"]+"\n\n")
    # The order form is for ordering a peptide. On the expression route nothing is ordered
    # from a peptide vendor -- the orderable thing is the insert, and it has its own section
    # below -- so printing purity grades, net peptide content and a certificate of analysis
    # answers a question the researcher has already decided against. A handoff that said
    # 走重组表达 in its own heading carried twelve lines of synthesis ordering underneath it.
    if spec.route["route"] != "chemical_synthesis":
        content+=(("这条路线不向肽合成公司下单：要订的是插入片段，见下面的构建与订购。"
                   "如果后面改回化学合成，这张订购表会在这里生成。\n")
                  if chinese else
                  ("Nothing is ordered from a peptide vendor on this route: what is ordered is the "
                   "insert, in the construct section below. If the route changes back to synthesis, "
                   "the order form is generated here.\n"))
        return content
    content+=(spec.headline_zh if chinese else spec.headline_en)+"\n\n"
    # Above the table, because it changes how one of its rows should be read. A researcher who
    # opened by saying they have no preparative HPLC would otherwise meet a form asking for
    # >= 95 % purity with nothing said either way.
    if spec.purity_capability:
        cap=spec.purity_capability
        content+=(("**关于纯度这一栏。**"+cap["the_constraint_is_real"]+cap["the_consequence_is_not"]+"\n\n"
                   +cap["why_it_matters"]+"\n\n"+cap["what_your_equipment_does_limit"]+"\n\n")
                  if chinese else
                  ("**On the purity line.** "+cap["the_constraint_is_real"]+" "+cap["the_consequence_is_not"]
                   +"\n\n"+cap["why_it_matters"]+"\n\n"+cap["what_your_equipment_does_limit"]+"\n\n"))
    # Grouped into the order the work happens in. `###` rather than `####`: h3 is the
    # established sub-heading level in this report, it is styled and gets an id anchor, while
    # h4 passes the sanitiser with no CSS rule at all and would render as body text.
    from amp.bench.synthesis_order import ORDER_SEGMENTS
    for segment in ORDER_SEGMENTS:
        rows=[entry for entry in spec.fields if entry.segment==segment["key"]]
        # A segment with no rows prints nothing. The interface omits empty groups too, and the
        # two surfaces disagreeing about which sections exist is the defect this avoids.
        if not rows:
            continue
        content+="\n### "+(segment["title_zh"] if chinese else segment["title_en"])+"\n\n"
        content+=(segment["note_zh"] if chinese else segment["note_en"])+"\n\n"
        content+=("| 表单项 | 填什么 | 为什么 | 用默认值的后果 |\n| --- | --- | --- | --- |\n" if chinese
                  else "| Form field | What to enter | Why | Cost of the default |\n| --- | --- | --- | --- |\n")
        for entry in rows:
            why=(entry.why_zh if chinese else entry.why_en)
            extra=(entry.computed_from_zh if chinese else entry.computed_from_en)
            content+="| "+" | ".join(_cell(v) for v in (
                entry.field_zh if chinese else entry.field_en,
                entry.value_zh if chinese else entry.value_en,
                why+(" "+extra if extra else ""),
                entry.cost_zh if chinese else entry.cost_en))+" |\n"
    if spec.quantity_deferred:
        content+=("\n研究者选择将数量留空；订购量、母液体积和测定范围均未确定，需另行确认。\n" if chinese else
                  "\nQuantities, stock volumes and assay ranges remain unset by the researcher's choice "
                  "and require a separate decision.\n")
    else:
        content+=("\n订购量按板上最高浓度反推，假设净肽含量 0.6、纯度 0.95；拿到 CoA 上的实测净肽含量后，"
              "订购量、母液体积和板上最高孔三个数都要按实际值重算。\n"
              if chinese else
              "\nThe quantity is sized from the top assay concentration assuming a net peptide content of 0.6 "
              "and a purity of 0.95. Once the certificate arrives, three numbers follow from the measured "
              "value, not one: the quantity, the volume the vial is dissolved in, and the top well.\n")
    # The five values the order asks the vendor for, as a form with a column to write the answer
    # in. The order form has always said to demand them and never said what to check an answer
    # against, and this is the document a researcher prints or forwards.
    for candidate in spec.candidates or []:
        rows=candidate.get("acceptance") or []
        if not rows:
            continue
        content+=(("\n**验收清单 · "+candidate["sequence"]+"**\n\n"
                   "| 要什么 | 验收线 | 这条候选 | 厂家答复 |\n| --- | --- | --- | --- |\n") if chinese else
                  ("\n**Acceptance checklist · "+candidate["sequence"]+"**\n\n"
                   "| Ask for | Bar | This candidate | Vendor's answer |\n| --- | --- | --- | --- |\n"))
        for row in rows:
            content+="| "+" | ".join(_cell(v) for v in (
                row["ask_zh"] if chinese else row["ask_en"],
                row["bar_zh"] if chinese else row["bar_en"],
                (row.get("this_candidate_zh") if chinese else row.get("this_candidate_en")) or "",
                "[    ]"))+" |\n"
        content+=("\n每一行的依据和填错的代价，见界面上的化学合成设计卡片。\n" if chinese else
                  "\nThe basis for each bar, and what taking the vendor's default costs, is on the "
                  "chemical-synthesis design card in the interface.\n")
    return content


def _translation_risk_section(payload,candidate_ids,chinese=False,said=""):
    """The dose arithmetic and the in-vivo liabilities, for the candidates under discussion.

    Three of the field's development steps are not in this software -- real in-vitro activity,
    real stability, anything in vivo -- and the reviews put the bottleneck in exactly that
    stretch. These two are the parts that are arithmetic or a sequence count, so they are
    generated rather than left to be remembered: whether the exposure the MIC implies can be
    reached in a product at all, and which documented in-vivo failure modes the sequence
    already carries.

    The pexiganan anchor is what keeps the first one honest. Its cream carried roughly 500x its
    own MIC and still did not separate from vehicle: reaching the concentration is necessary and
    nowhere near sufficient.
    """
    from studio.descriptors import comparison_table
    from amp.bench.translation_risk import (SYSTEMIC_ANCHOR, administration_route_in_their_words,
                                            dose_feasibility, in_vivo_liabilities, lysis_below_the_target)
    # The route they named, in their own words. Without it every candidate is evaluated as a
    # topical one: loading percentages for a cream, a comparison against pexiganan, and never
    # the sentence saying a systemic route needs pharmacokinetics this software does not have.
    named_route=administration_route_in_their_words(said)
    withheld=[]
    table=comparison_table(payload,candidate_ids)
    rows=[row for row in table["rows"] if row.get("values")]
    if not rows:
        return ""
    masses={r.get("candidate_id"):(r.get("average_mass_da") or r.get("mass_da")) for r in payload.get("summary",[])}
    proline_decides=_proline_convention_flags(payload)
    # This candidate's own predicted HC50, read through the same accessor the screen uses, so it
    # carries the same model choice. The comparison table's HC50/MIC ratio cannot stand in for it:
    # that ratio divides by the *predicted* MIC, and once the researcher has measured the MIC the
    # two disagree -- on the pig-surface thread the measurement came back eight times worse than
    # the prediction, so the ratio read as a comfortable window over a MIC already disproved.
    from studio.screening import endpoint_readings
    own_hc50={c.get("candidate_id"):(endpoint_readings(c).get("hc50_um") or {}).get("value")
              for c in payload.get("candidates",[])}
    # This candidate's own measured MIC if the researcher has one, otherwise the prediction for
    # this candidate. Never the nearest neighbour's measured value: that is a different molecule,
    # and carrying its number into dose arithmetic is the transfer this software forbids
    # everywhere else. The first render did exactly that -- 0.63 uM off a neighbour became
    # "1.23 ug/mL" for a candidate whose own prediction was eight times higher.
    def own_mic(row):
        """This candidate's own measured MIC, in whichever unit the researcher reported it.

        A reading already in ug/mL needs no conversion, and a bound (">128 ug/mL") is the most
        decisive number on the page: it puts a floor under the loading. The first version kept
        only "=" in uM and so threw away exactly the measurements a researcher had just uploaded.
        """
        for reading in row.get("measured") or []:
            if not str(reading.get("endpoint") or "").upper().startswith("MIC"):
                continue
            value=reading.get("value")
            if not isinstance(value,(int,float)):
                continue
            unit=str(reading.get("unit") or "")
            bounded=str(reading.get("qualifier") or "=") in {">",">="}
            if MICROMOLAR_UNIT.match(unit):
                return {"um":value,"bounded":bounded}
            if MASS_PER_VOLUME_UNIT.match(unit):
                return {"ug_per_ml":value,"bounded":bounded}
        return None
    measured_mic={row.get("candidate_id"):found for row in payload.get("summary",[])
                  if (found:=own_mic(row))}
    content=("\n\n## 剂量可行性与体内负债 · 计算所得\n\n" if chinese
             else "\n\n## Dose feasibility and in-vivo liabilities · computed\n\n")
    content+=("这两栏是算术和序列计数，不是对结果的预测。左边回答“这个浓度在制剂里够不够得到”，"
              "右边列出这一类肽在体内公认的失败原因里，这条序列已经带着哪些。\n\n" if chinese else
              "Arithmetic and sequence counts, not a prediction of outcome. The first answers whether the "
              "concentration the MIC implies can be reached in a product at all; the second lists which of "
              "this class's documented in-vivo failure modes the sequence already carries.\n\n")
    content+=("| 候选 | MIC (µg/mL) | 这个 MIC 是 | 10× MIC 需要的载量 | 已带的体内负债 |\n| --- | ---: | --- | ---: | --- |\n" if chinese
              else "| Candidate | MIC (µg/mL) | That MIC is | Loading for 10x MIC | Liabilities already carried |\n| --- | ---: | --- | ---: | --- |\n")
    any_row=False; past_anchor=[]
    for row in rows:
        values=row["values"]
        own=measured_mic.get(row["candidate_id"]) or {}
        mic=own.get("um") if own else values.get("predicted_mic")
        mic_basis=("实测下界" if chinese else "measured bound") if own.get("bounded") else \
                  ("实测" if chinese else "measured") if own else ("预测" if chinese else "predicted")
        dose=dose_feasibility(mic,masses.get(row["candidate_id"]),multiple=10.0,
                              mic_ug_per_ml=own.get("ug_per_ml"),bounded=bool(own.get("bounded")),
                              route=named_route or "topical")
        found=in_vivo_liabilities({**values,"average_mass_da":masses.get(row["candidate_id"]),
                                   "predicted_hc50_um":own_hc50.get(row["candidate_id"]),
                                   # Read from the dossier, because `values` cannot carry it: it
                                   # holds the comparison table's metric columns and this is a
                                   # flag, not a metric. in_vivo_liabilities has always keyed its
                                   # protein_binding_undecided branch off it, so that branch could
                                   # never fire from here -- and it is the one that says the Boman
                                   # index sits below the 2.48 line only because the published
                                   # scale scores proline as zero while still counting it in the
                                   # length. True for 2 of the 2142 candidates saved on this
                                   # deployment, each reported as membrane-acting without the
                                   # caveat the repo had already written for exactly that case.
                                   # (The "12 of 1040" in the dossier's own comment counts the
                                   # shipped catalogue, a different population from these runs.)
                                   "boman_proline_convention_decides":proline_decides.get(row["candidate_id"]),
                                   "measured_mic_ug_per_ml":dose.get("mic_ug_per_ml") if own else None})["liabilities"]
        if not dose.get("computable") and not found:
            continue
        any_row=True
        window=lysis_below_the_target(dose.get("target_ug_per_ml"),own_hc50.get(row["candidate_id"]),
                                      masses.get(row["candidate_id"]))
        if window and window["inverted"] and own:
            past_anchor.append(row["candidate_id"]+("：" if chinese else ": ")
                               +(("这个剂量需要 "+_number(window["target_ug_per_ml"],1)+" µg/mL，而它自己的预测 HC50 是 "
                                  +_number(window["hc50_ug_per_ml"],1)+" µg/mL——溶血发生在需要的浓度之下。"
                                  "制剂改不动这件事，要改序列。"+("这里的 MIC 是实测、HC50 是预测，两边基准不同；"
                                  "下一步该测的是 HC50。" if mic_basis.startswith("实测") else "两个数都是预测值，先去测。"))
                                 if chinese else window["reading"]))
        if dose.get("past_the_anchor"):
            # The Chinese twin, like comparison_withheld_zh on the line below. This read the
            # English only, so the one reading in the dose section that says the candidate
            # needs more drug than the furthest-developed product in its class arrived as an
            # English paragraph inside a Chinese document.
            anchored=(dose.get("past_the_anchor_zh") if chinese else None) or dose["past_the_anchor"]
            past_anchor.append(row["candidate_id"]+("：" if chinese else ": ")+anchored)
        # The loading arithmetic is for a product applied to a surface. On a systemic route the
        # function withholds the comparison and says why, and nothing here printed that -- so a
        # request naming the bloodstream was answered with cream percentages and a comparison
        # against the one topical peptide that reached phase 3.
        note=(dose.get("comparison_withheld_zh") if chinese else None) or dose.get("comparison_withheld")
        if note and note not in withheld:
            withheld.append(note)
        units={"renal_clearance":"Da","serum_protease_cleavage":"","inflammatory_protease_cleavage":"",
               "protein_binding":"","narrow_selectivity_window":"×"}
        names={"renal_clearance":("肾清除快","fast renal clearance"),
               "serum_protease_cleavage":("血清蛋白酶切点","serum protease sites"),
               "inflammatory_protease_cleavage":("创面蛋白酶切点","wound protease sites"),
               "protein_binding":("蛋白结合","protein binding"),
               "narrow_selectivity_window":("选择性窗口窄","narrow selectivity window")}
        label=lambda f:(names.get(f["liability"],(f["liability"],f["liability"]))[0 if chinese else 1]
                        +"（"+str(f["value"])+(" "+units.get(f["liability"],"") if units.get(f["liability"]) else "")+"）"
                        if chinese else
                        names.get(f["liability"],(f["liability"],f["liability"]))[1]
                        +" ("+str(f["value"])+(" "+units.get(f["liability"],"") if units.get(f["liability"]) else "")+")")
        listed=("、" if chinese else ", ").join(label(f) for f in found)
        content+="| "+" | ".join((_cell(row["candidate_id"]),
                                  _number(dose.get("mic_ug_per_ml")) if dose.get("computable") else ("未提供" if chinese else "Not available"),
                                  mic_basis if dose.get("computable") else ("—" if chinese else "-"),
                                  ((("≥ " if dose.get("bounded") else "")+_number(dose.get("required_loading_percent"),4)+" %")
                                   if dose.get("computable") else ("未提供" if chinese else "Not available")),
                                  listed or ("这几项都没触发" if chinese else "none of these")))+" |\n"
    if not any_row:
        return ""
    for line in past_anchor:
        content+="\n"+("**这一条要先看** · " if chinese else "**Read this first** · ")+line+"\n"
    for line in withheld:
        content+="\n"+("**这条路线这里算不了** · " if chinese else "**Not computed for this route** · ")+line+"\n"
    # The anchor belongs to the route. Pexiganan is the topical one and was printed whatever the
    # researcher had asked for, so a request naming the bloodstream was pointed at a cream. On a
    # systemic route the anchor that matters is the one that did not get there: omiganan reached
    # the clinic topically and was not taken systemically, because of haemolysis -- the endpoint
    # the selectivity ratio above estimates.
    if named_route == "systemic":
        content+="\n"+(SYSTEMIC_ANCHOR["note_zh"] if chinese else SYSTEMIC_ANCHOR["note_en"])+"\n"
        return content
    content+=("\n参照：唯一走到三期的外用抗菌肽 pexiganan 乳膏是 0.8% 载量，对金黄色葡萄球菌实测 MIC 16 µg/mL——"
              "也就是产品里带了约 500 倍 MIC，仍然没能优于不含药的同种膏基。**浓度够得到是必要条件，远不是充分条件**："
              "基质里的蛋白结合、器壁吸附、蛋白酶降解和扩散都会从里面拿走一部分，那部分在暴露评审里单独算。\n"
              "负债一栏是这一类肽在体内公认的失败原因（肾清除、血清与创面蛋白酶、白蛋白结合、选择性窗口），"
              "按序列数出来的：**是动物实验之前要回答的问题，不是判决**。药代动力学、半衰期、耐受剂量和体内药效都不在这里。\n"
              if chinese else
              "\nAnchor: the only topical antimicrobial peptide to reach phase 3, pexiganan cream, was loaded at "
              "0.8 % against a measured MIC of 16 µg/mL for Staphylococcus aureus -- about 500x the MIC in the "
              "product -- and still did not separate from its own vehicle. **Reaching the concentration is necessary "
              "and nowhere near sufficient**: matrix protein binding, adsorption, proteolysis and diffusion all take "
              "from it, and the exposure review estimates those separately.\n"
              "The liabilities are this class's documented in-vivo failure modes -- renal clearance, serum and wound "
              "proteases, albumin binding, the selectivity window -- counted from the sequence: **questions to answer "
              "before animal work, not a verdict**. Pharmacokinetics, half-life, tolerated dose and in-vivo efficacy "
              "are not computed anywhere here.\n")
    return content


def _reference_peptide_section(references,payload,candidate_ids,chinese=False):
    """A published peptide's measured numbers beside this batch's computed ones.

    A live diabetic-foot run named pexiganan acetate as its positive control, cited the
    trial, and never put its numbers next to the three candidates it recommended. Both
    sit in this product's own catalog. Placed in one table, two things show that no
    amount of prose does: the batch is a charge class below the peptide that reached
    phase 3 for this indication (+4.5 to +6.6 against +9), and the models predict the
    candidates to be an order of magnitude kinder to red cells than the reference
    actually measures (168-267 uM predicted against 18 uM measured) -- which is the
    scale any predicted selectivity threshold is really being set on.

    Computed is compared with computed. Where one side is measured and the other
    predicted the row says so, because that comparison is between two different things.

    It sits with the candidate tables rather than in the argument: those tables and the
    predicted selectivity window it calibrates are generated from saved records too, and
    a reader comparing numbers is looking at them, not at the prose.
    """
    from studio.screening import screening_profile
    if not references:return ""
    wanted=set(candidate_ids)
    summary=[row for row in payload.get("summary",[]) if row.get("candidate_id") in wanted]
    profile=payload.get("screening")
    if not (isinstance(profile,dict) and profile.get("schema")=="studio_screening_v1"):
        profile=screening_profile(payload)
    predicted=[row for row in profile.get("rows",[]) if row.get("candidate_id") in wanted]
    # Cysteines are not in the summary rows; they are in each candidate's own profile.
    cys=[]
    for candidate in payload.get("candidates",[]):
        if candidate.get("candidate_id") not in wanted:continue
        count=((candidate.get("local_profiles") or {}).get("deterministic_profile") or {}).get("cys_count")
        if isinstance(count,int):cys.append(count)
    batch={"cys":_range(cys,0,chinese),
           "length":_range([r.get("length") for r in summary],0,chinese),
           # `charge` is the Henderson-Hasselbalch value at the stated pH, computed on Bjellqvist
           # pKa values and recorded with its method; `net_charge_at_ph_7_4` is a count of basic
           # residues plus the termini, and for one 45-mer the two read 9.31 and 10.03. Screening
           # and every per-candidate line already use the first, so a batch range built on the
           # second put two numbers for one property in one document. One source for charge.
           "charge":_range([r.get("charge",r.get("net_charge_at_ph_7_4")) for r in summary],2,chinese),
           "gravy":_range([r.get("gravy") for r in summary],3,chinese),
           "mic":_range([r.get("predicted_mic_um") for r in predicted],2,chinese),
           "hc50":_range([r.get("predicted_hc50_um") for r in predicted],2,chinese),
           "si":_range([r.get("selectivity_index") for r in predicted],2,chinese)}
    content=("\n\n## 参比肽 · 已发表实测\n\n" if chinese else "\n\n## Reference peptide · published measurements\n\n")
    for reference in references[:2]:
        computed=reference.get("computed") or {};measured=reference.get("measured") or {}
        name=reference.get("name") or reference.get("named_as") or ""
        named_as=reference.get("named_as") or name
        head=(("**"+_cell(name)+"**（本研究中称为 "+_cell(named_as)+"）· "+_literal(reference.get("sequence") or "")+"\n\n")
              if chinese and named_as and named_as!=name else ("**"+_cell(name)+"** · "+_literal(reference.get("sequence") or "")+"\n\n"))
        content+=head
        content+=("| 轴 | 参比肽 | 本批候选 | 这两个数是什么 |\n| --- | ---: | ---: | --- |\n" if chinese
                  else "| Axis | Reference | This batch | What the two numbers are |\n| --- | ---: | ---: | --- |\n")
        both_calculated="两侧都是按序列算的，可直接比" if chinese else "both calculated from sequence; directly comparable"
        cross=("左侧实测、右侧模型预测，不在同一尺度上" if chinese
               else "measured on the left, model-predicted on the right; not the same scale")
        organism=measured.get("lowest_mic_organism") or ""
        records=measured.get("mic_records");organisms=measured.get("organisms_tested")
        coverage=(" · "+str(records)+" 条记录 / "+str(organisms)+" 种菌" if chinese else
                  " · "+str(records)+" records / "+str(organisms)+" organisms") if records and organisms else ""
        # The row that caught a live contradiction: a run cited DLP4 and NZX as proof
        # that fermenting this class works, then set a cysteine-free brief -- which rules
        # out both of the peptides it had just cited. Each has six cysteines. The user's
        # objection was to the price of *synthesising* a disulfide peptide, and secretion
        # in Pichia is the route that folds those bonds, so the constraint had been
        # carried from one production route to another where it does not apply.
        cys_note=("两侧都是按序列数的" if chinese else "both counted from sequence")
        if isinstance(computed.get("cys_count"),int) and computed["cys_count"]>=4 and batch["cys"] in {"0","0.0"}:
            # Not every cysteine is a disulfide: nisin's five are lanthionine and
            # methyllanthionine thioether bridges, so calling them disulfides was wrong on the
            # first reference this row ever rendered for. What is true either way is that the
            # reference is cross-linked through those residues and the batch is not.
            cys_note=("参比肽靠这些半胱氨酸交联成形（二硫键或硫醚桥），本批全部无 Cys——这不是同一类分子" if chinese else
                      "the reference is cross-linked through those cysteines (disulfide or thioether "
                      "bridges) and this batch has none; they are not the same class of molecule")
        number=lambda value,digits=2:(_number(value,digits) if isinstance(value,(int,float)) else None)
        for label_zh,label_en,left,right,note in (
            ("长度 (aa)","Length (aa)",number(computed.get("length"),0),batch["length"],both_calculated),
            ("半胱氨酸数","Cysteines",number(computed.get("cys_count"),0),batch["cys"],cys_note),
            ("净电荷 (pH 7.4)","Net charge (pH 7.4)",number(computed.get("net_charge_ph7_4")),batch["charge"],both_calculated),
            ("GRAVY","GRAVY",number(computed.get("gravy"),3),batch["gravy"],both_calculated),
            ("最低 MIC (µM)","Lowest MIC (µM)",
             (_number(measured.get("lowest_mic_um"),3)+("（"+_cell(organism)+"）" if organism and chinese else
              (" ("+_cell(organism)+")" if organism else ""))+coverage) if measured.get("lowest_mic_um") is not None else None,
             batch["mic"],cross),
            ("HC50 (µM)","HC50 (µM)",number(measured.get("hc50_um")),batch["hc50"],cross),
            ("选择性 (HC50/MIC)","Selectivity (HC50/MIC)",number(measured.get("therapeutic_index")),batch["si"],cross)):
            if left is None and right is None:continue
            missing="未提供" if chinese else "Not available"
            content+="| "+" | ".join(((label_zh if chinese else label_en),
                                      _cell(left) if left is not None else missing,
                                      _cell(right) if right is not None else missing,note))+" |\n"
        per_organism=[row for row in (measured.get("per_organism_mic_um") or []) if row.get("value_um") is not None]
        if len(per_organism)>1:
            # The catalog's lowest MIC is the minimum across every organism tested, so for
            # DLP4 it is 0.02 uM against Bacillus subtilis while the pig-pathogen number a
            # reader needs is 0.92. The organism is named in the row, but the value they
            # actually want has to be findable.
            seen={};listed=[]
            for row in per_organism:
                organism=str(row.get("organism") or "").strip()
                if organism and organism not in seen:
                    seen[organism]=True
                    listed.append(_cell(organism)+" "+_number(row["value_um"],3)+" µM")
                if len(listed)>=4:break
            if len(listed)>1:
                content+=("\n该参比肽逐个菌种的实测 MIC（部分）："+"；".join(listed)+
                          "。上表的“最低 MIC”是所有受试菌里的最小值，不一定是你这个病原的值。\n" if chinese else
                          "\nMeasured MIC by organism (partial): "+"; ".join(listed)+
                          ". The table's lowest MIC is the minimum across every organism tested, "
                          "which is not necessarily the one for your pathogen.\n")
        if reference.get("modifications"):
            content+=("\n该参比肽的已报道分子形式包含："+"；".join(_cell(m) for m in reference["modifications"][:4])+
                      "。实测值可能对应修饰后的分子，而上面的计算值按裸序列算。\n" if chinese else
                      "\nReported molecular form includes: "+"; ".join(_cell(m) for m in reference["modifications"][:4])+
                      ". Measurements may belong to the modified molecule, while the calculated values above assume the plain sequence.\n")
        content+="\n"+(reference.get("limitation_zh") if chinese else reference.get("limitation_en"))+"\n"
        if reference.get("evidence_id"):
            content+=("\n目录记录："+_literal(reference["evidence_id"])+"\n" if chinese
                      else "\nCatalog record: "+_literal(reference["evidence_id"])+"\n")
    return content


def _endpoint_margin_section(payload,candidate_ids,chinese=False):
    """The ratio between the two endpoints, next to the endpoints themselves.

    The saved report listed predicted MIC and predicted HC50 in separate cells and
    left the comparison to the reader. A reader planning animal work needs to see
    that one is below the other, so the ratio and the model quality behind it go in
    the document rather than only in chat.
    """
    from studio.screening import screening_profile
    profile=payload.get("screening")
    if not (isinstance(profile,dict) and profile.get("schema")=="studio_screening_v1"):
        profile=screening_profile(payload)
    wanted=set(candidate_ids)
    rows=[row for row in profile.get("rows",[]) if row["candidate_id"] in wanted and row.get("selectivity_index") is not None]
    if not rows:
        return ""
    quality=(profile.get("model_quality") or {}).get("hc50") or {}
    r2=quality.get("held_out_r2")
    rho=quality.get("held_out_rank_correlation")
    # Ordering is a rank question, so the document follows the same rule the screen
    # does. Judging this on R^2 would have called a column unrankable that ranks
    # (HemoPI2: R^2 -0.03, rank correlation +0.42) and rankable ones that do not.
    unrankable=not quality.get("ranks_candidates",isinstance(r2,(int,float)) and r2>0)
    hc50_model=quality.get("model_name") or ("the HC50 baseline" if not chinese else "HC50 模型")
    mic_model=((profile.get("model_quality") or {}).get("mic") or {}).get("model_name")
    content=("\n\n## 预测选择性窗口\n\n" if chinese else "\n\n## Predicted selectivity margin\n\n")
    content+=("| 候选 | 预测 MIC (µM) | 预测 HC50 (µM) | HC50 / MIC |\n| --- | ---: | ---: | ---: |\n" if chinese
              else "| Candidate | Predicted MIC (µM) | Predicted HC50 (µM) | HC50 / MIC |\n| --- | ---: | ---: | ---: |\n")
    # Sorting by the ratio presents a ranking, and a reader takes the top row as the
    # best candidate. When the model behind that ratio cannot rank, the table must not
    # imply one: order by candidate ID instead and say the order carries no meaning.
    order=(lambda row: row["candidate_id"]) if unrankable else (lambda row: -row["selectivity_index"])
    for row in sorted(rows,key=order):
        content+="| "+" | ".join(_cell(v) for v in (row["candidate_id"],_number(row.get("predicted_mic_um"),2),
            _number(row.get("predicted_hc50_um"),2),_number(row.get("selectivity_index"),2)))+" |\n"
    if unrankable:
        content+=("\n按候选编号排列。这一列不能排序，所以此表不给出名次。\n" if chinese
                  else "\nListed by candidate ID. This column cannot rank, so the table does not imply an order.\n")
    distribution=profile.get("selectivity_distribution") or {}
    if distribution.get("best") is not None:
        content+=("\n本批最高比值: "+_number(distribution["best"],2)+"。比值 ≥ 1 的数量: "
                  +str(distribution.get("at_or_above_1",0))+" / "+str(profile.get("with_selectivity",0))+"。\n" if chinese
                  else "\nHighest ratio in this batch: "+_number(distribution["best"],2)+
                  ". Ratios at or above 1: "+str(distribution.get("at_or_above_1",0))+" of "+str(profile.get("with_selectivity",0))+".\n")
    content+=("\n比值低于 1 意味着模型预期它在达到抑菌浓度之前就会溶血。两个值都是探索性预测，不是实测值。" if chinese
              else "\nA ratio below 1 means these models expect red-cell lysis at a lower concentration than growth "
                   "inhibition. Both values are exploratory predictions, not measurements.")
    if mic_model:
        # Which MIC model produced the column matters: an organism-specific one answers
        # "against this species", the pooled one answers "the lowest anyone recorded".
        content+=("\nMIC 一列来自 "+str(mic_model)+"。" if chinese
                  else "\nThe MIC column comes from "+str(mic_model)+".")
    if not unrankable:
        # A column that ranks still does not give assay concentrations. Saying only
        # that it ranks would invite the ratio itself to be quoted as a safety margin.
        content+=("溶血一侧来自 "+str(hc50_model)+"，其留出秩相关为 "+_number(rho,3)+
            "：它对候选的排序好于随机，但预测的绝对浓度不是实验会测到的数值（同一批上中位误差约 2 倍）。"
            "可以用它排序和比较，不要把某个 µM 数字当成实测 HC50。" if chinese
            else " The hemolysis side comes from "+str(hc50_model)+", whose held-out rank correlation is "
            +_number(rho,3)+": it orders candidates better than chance, but its absolute concentrations are not "
            "what an assay would return (median error about 2-fold). Use it to order and compare candidates; "
            "do not quote a µM figure from it as a measured HC50.")
    if unrankable:
        # Saying it "reports whether a stated threshold was met" implied the threshold
        # check was still meaningful. It is not: a model that cannot order peptides it
        # has not seen makes a pass or fail a statement about the model.
        # "留出 R² Not available" in the middle of a Chinese sentence: the helper has no
        # language, so the sentence says it instead of interpolating a placeholder.
        statistic=("留出秩相关 "+_number(rho,3) if isinstance(rho,(int,float)) else
                   ("留出 R² "+_number(r2,4) if isinstance(r2,(int,float)) else "没有报告留出指标"))
        content+=(str(hc50_model)+" 的"+statistic+"，不足以给没见过的序列排序。"
            "因此这一列不能给候选按安全性排序，对它设阈值得到的通过或不通过说明的是模型，不是这批候选。"
            "也不要用它来给候选排名次或挑主候选。判断选择性请用上面的计算属性、任何实测值，或一次真实的溶血实验。" if chinese
            else " "+str(hc50_model)+"'s "+("held-out rank correlation is "+_number(rho,3)
            if isinstance(rho,(int,float)) else "held-out R² is "+_number(r2,4))+", not enough to order peptides "
            "it has not seen. This column therefore cannot rank candidates "
            "by safety, and a pass or fail against a threshold on it would describe the model rather than these "
            "candidates. Do not order candidates by it or pick a lead from it either. Use the computed properties "
            "above, any measured values, or an experimental hemolysis assay to decide selectivity.")
    return content+"\n"


def _require_screening_when_margins_are_absent(store,thread_id,linked,dispositions):
    """Refuse a selected shortlist drawn from a batch whose margins were never checked.

    This is not a stage gate. It fires only in the specific situation that produced
    a real handoff of ten candidates every one of which the same models expected to
    lyse red cells below its antibacterial concentration: candidates marked selected,
    out of a batch where nothing reaches a predicted HC50/MIC ratio of 2, with no
    screen_candidates call anywhere in this research. Running the screen -- whatever
    it returns -- satisfies it, so the requirement is that the margin was looked at,
    never that a particular candidate passes.
    """
    selected=[cid for cid,entry in (dispositions or {}).items() if entry.get("status")=="selected"]
    if not selected:
        return
    from studio.screening import screening_profile, constraint_alert
    alerts=[]
    for item in linked:
        if item["kind"]!="evaluation":
            continue
        payload=item["payload"]
        profile=payload.get("screening")
        if not (isinstance(profile,dict) and profile.get("schema")=="studio_screening_v1"):
            profile=screening_profile(payload)
        if any(cid in {row["candidate_id"] for row in profile.get("rows",[])} for cid in selected):
            alert=constraint_alert(profile)
            if alert:
                alerts.append((item["id"],alert))
    if not alerts:
        return
    with store.connect() as db:
        checked=db.execute("SELECT 1 FROM events WHERE thread_id=? AND kind='screening.checked' LIMIT 1",(thread_id,)).fetchone()
    if checked:
        return
    evaluation_id,alert=alerts[0]
    raise ValueError(
        "This report selects candidates from a batch with no usable separation between the predicted "
        "antibacterial and hemolytic concentrations (" + alert["message"].split(". ")[0] + "), and "
        "screen_candidates has not been called in this research. Call screen_candidates(evaluation_id='"
        + evaluation_id + "', gate=...) with the requirement the researcher actually stated, report its "
        "verdict to them in chat, and only then save a report that marks candidates as selected. If the "
        "researcher has no numeric requirement, screen on the constraints they did give (length, charge, "
        "potency) so the margin is on record either way.")


# The nine sections the tool's own schema prescribes, by the names it prescribes
# them under. It also says to use the researcher's language for the headings, and a
# live Chinese report came back with section 1 as "目标与约束" and sections 2 through
# 10 in English -- a wetlab reader in a Chinese thread reading "Candidate
# characterisation" over Chinese prose. A prescribed heading is a known string, so
# it does not need the model to remember.
_CANONICAL_HEADINGS = {
    "objective and constraints": "目标与约束",
    "design rationale": "设计依据",
    "generation and screening": "生成与筛选",
    "candidate characterisation": "候选表征",
    "candidate characterization": "候选表征",
    "selection and grounds": "选择与依据",
    "production route": "生产路线",
    "environment and formulation exposure": "环境与制剂暴露",
    "experiment plan": "实验方案",
    "what would change this": "什么会改变这个判断",
    "limitations and open items": "局限与未决事项",
}


# The same headings half-translated. A live Chinese report wrote "选择与 grounds":
# the model localised its own half of a prescribed heading and left the English word
# it had been given. A heading that is already mixed is that heading, so the English
# remnant is finished rather than shipped. Only distinctive words qualify -- "items"
# and "this" would match anything -- and only in a heading that already carries
# Chinese, which leaves a heading the model genuinely wrote in English alone.
_HEADING_REMNANTS = {
    "grounds": "选择与依据",
    "rationale": "设计依据",
    "characterisation": "候选表征",
    "characterization": "候选表征",
    "screening": "生成与筛选",
    "constraints": "目标与约束",
    "production": "生产路线",
    "exposure": "环境与制剂暴露",
    "limitations": "局限与未决事项",
}


def name_bare_citations(text, sources):
    """A citation whose visible label is its own source ID.

    One section of a live report read "受 blood-milk barrier ... 的共同限制
    [s_a773b3f6a4b3](source:s_a773b3f6a4b3)", and a live chat answer did the same --
    the reader is shown a hash where the paper's name belongs, in the very text they
    are meant to check the claim from. The title is right there in the retrieved
    source, so it is used; a label the model actually wrote is left alone.
    """
    def named(match):
        if match[1]!=match[2]:
            return match[0]
        source=sources.get(match[2]) or {}
        name=" ".join(str(source.get("title") or "").split())[:160]
        return "["+name.replace("[","(").replace("]",")")+"](source:"+match[2]+")" if name else match[0]
    def named_number(match):
        source=sources.get(match[2]) or {}
        name=" ".join(str(source.get("title") or "").split())[:160]
        return "["+name.replace("[","(").replace("]",")")+"](source:"+match[2]+")" if name else match[0]
    text=re.sub(r"\[(s_[a-f0-9]{12})\]\(source:(s_[a-f0-9]{12})\)",named,str(text or ""))
    # A numbered label is the same problem as a hash: a live answer cited four sources,
    # named the first two and left the others as "[3]" and "[4]". A reader who does not
    # know the field cannot tell which paper that is without clicking, and the numbering
    # is not stable across turns either.
    return re.sub(r"\[(\[?\d{1,3}\]?)\]\(source:(s_[a-f0-9]{12})\)",named_number,text)


_LIVE_TARGET = ("sequence/", "document/", "source:", "document:", "figure:")


def repair_sequence_links(text, thread_id, known=None):
    """A sequence-map link written in a form the renderer does not accept.

    The map opens at /#sequence/<thread>/<id>. A live turn wrote its two construct links as
    sequence:file_... instead, which is not that path, so flatten_dead_links below did what
    it is for and dropped the target -- leaving "- **013 构建预览**： 打开 013 的序列地图" as
    plain text with the file sitting right there. The researcher said 根本都打不开.

    The id is live and the destination is unambiguous, so the link is rewritten rather than
    flattened: a refusal here would cost a round-trip to be told to write the same id again.
    Only ids this research actually holds are rewritten; anything else still falls through to
    flatten_dead_links, because inventing a working link to a missing file is worse.
    """
    def fix(match):
        label, ident = match.group(1), match.group(2)
        if known is not None and ident not in known:
            return match.group(0)
        return "[" + label + "](/#sequence/" + str(thread_id) + "/" + ident + ")"
    # sequence:ID, /sequence/ID, #sequence/ID and /#sequence/ID -- every form seen that means
    # the map but is not the path, including the one that omits the thread.
    return re.sub(r"\[([^\]]*)\]\(/?#?/?sequence[:/]((?:research|file)_[a-f0-9]{20})\)", fix, str(text or ""))


def flatten_dead_links(text, known=None):
    """A link the reader can click that goes nowhere.

    A live answer offered "[首批设计任务确认](#)" beside the card it was describing.
    The link target is empty, so clicking it reloads the page, and a researcher who
    cannot tell a dead link from a real one is left looking for a document that was
    never saved. The label is the only part worth keeping, so the link becomes its
    own text. Real targets -- a source, document, figure, sequence route or URL --
    are left exactly as written.
    """
    def flattened(match):
        target = match[2].strip()
        if target.startswith("#"):
            target = target[1:]
        if target and not target.startswith(_LIVE_TARGET):
            return match[0] if "://" in target or target.startswith(("/", "mailto:")) else match[1]
        # A prefix is not an existence check, and reading it as one published
        # "[打开 1S 参考载体图](document:undefined)" to a researcher, who clicked it and got
        # nothing. The id is the part that has to be real: a marker naming something this
        # research does not hold keeps its label and loses its link, exactly as an empty
        # target already does.
        if known is not None and ":" in target and target.startswith(_LIVE_TARGET):
            identifier = target.split(":", 1)[1].strip()
            if identifier and identifier not in known:
                return match[1]
        return match[1] if not target else match[0]
    return re.sub(r"\[([^\]\n]{1,200})\]\(([^)\s]*)\)", flattened, str(text or ""))


def _heading(raw, chinese):
    """Strip a Markdown prefix the heading is not supposed to carry, then localise it.

    A section heading is a title, not Markdown. Models that have just written a
    document sometimes pass "## 1) Conclusion" here, and prefixing it again produced
    a heading whose visible text began with "## ".
    """
    text=re.sub(r"^\s*#{1,6}\s*","",str(raw)).strip()
    if not chinese:
        return text
    numbering=re.match(r"^\s*(\d{1,2}\s*[.、)）]\s*)(.+)$",text)
    prefix,rest=(numbering[1],numbering[2]) if numbering else ("",text)
    localised=_CANONICAL_HEADINGS.get(rest.strip().rstrip(":：.").casefold())
    if not localised and re.search(r"[\u4e00-\u9fff]",rest):
        for word,heading in _HEADING_REMNANTS.items():
            if re.search(r"(?<![A-Za-z])"+word+r"(?![A-Za-z])",rest,re.IGNORECASE):
                localised=heading
                break
    return prefix+localised if localised else text


def _material_and_approval_section(store,thread_id,chinese=False):
    """What the plan costs in peptide, and what has to be approved before it can run.

    A well-equipped lab asked for the most complete plan possible and got one that ran from
    design to animal work without naming either of the two things that would set its schedule.
    Neither was an oversight the model could be reminded out of: both are arithmetic or a
    precondition, so both are generated. Scope comes from the researcher's own words -- a
    section heading the model wrote is not evidence that animal work is planned.
    """
    from amp.bench.material_and_approval import (in_vivo_asked_for, material_for_the_plan,
                                                GRAM_SCALE_MG)
    snapshot=store.snapshot(thread_id)
    asked=""
    for message in snapshot.get("messages") or []:
        if message.get("role")!="user":
            continue
        asked=in_vivo_asked_for(message.get("text") or "")
        if asked:
            break
    if not asked:
        return ""
    plan=material_for_the_plan(isolates=1,replicates=3,in_vivo=True,chinese=chinese)
    worked=material_for_the_plan(isolates=20,replicates=3,in_vivo=True,dose_mg_per_kg=10.0,chinese=chinese)
    approval=plan["approval"]
    if not chinese:
        out="\n\n## Material and approval · what the plan needs before it can run\n\n"
        out+="Animal work is in scope here (\""+_cell(asked)+"\"). Two things set its schedule, and neither is equipment.\n\n"
        out+="**Approval comes first.** "+approval["precondition"]+" "+approval["why_it_sets_the_schedule"]+"\n\n"
        out+="**The same four numbers give the quantity.** "+approval["same_numbers"]+" "
        out+=plan["in_vivo_not_computed"]+"\n\n"
        out+="| Item | Consumption | Basis |\n| --- | ---: | --- |\n"
        out+="| MIC series, per isolate per replicate | "+_number(plan["in_vitro_mg"]/3.0,3)+" mg | "+_cell(plan["in_vitro_basis"])+" |\n"
        out+="| Worked example: 20 isolates x 3 replicates | "+_number(worked["in_vitro_mg"],1)+" mg | in-vitro panel only |\n"
        out+="| Worked example: 10 mg/kg, 25 g mice, 8 per group, 2 dosed groups, 3 doses | "+_number(worked["in_vivo_mg"],1)+" mg | "+_cell(worked["in_vivo_basis"])+" |\n"
        out+="| Purified peptide for that whole example | "+_number(worked["purified_mg"],1)+" mg | sum of the two above |\n"
        out+="| Synthesis scale it implies | "+_number(worked["synthesis_scale_mg"],0)+" mg | at "+_number(worked["isolated_yield_used"]*100,0)+" % isolated yield after preparative HPLC |\n"
        out+="\n"+worked["reading"]+"\n\n"
        out+="Above roughly "+str(int(GRAM_SCALE_MG))+" mg of purified peptide the production-route trade-off changes, so raising the dose or the number of groups is also a production decision. "
        out+=worked["what_this_does_not_say"]+" "+approval["not_a_legal_opinion"]+"\n"
        return out
    out="\n\n## 用量与审批 · 这个方案开跑之前需要什么\n\n"
    out+="这项研究里有动物实验（你写的是\u201c"+_cell(asked)+"\u201d）。设定它日程的是两件事，都不是设备。\n\n"
    out+="**审批在前。**"+approval["precondition"]+approval["why_it_sets_the_schedule"]+"\n\n"
    out+="**同样那四个数决定用量。**"+approval["same_numbers"]+plan["in_vivo_not_computed"]+"\n\n"
    out+="| 项目 | 消耗量 | 算法 |\n| --- | ---: | --- |\n"
    out+="| MIC 系列，每株每重复 | "+_number(plan["in_vitro_mg"]/3.0,3)+" mg | "+_cell(plan["in_vitro_basis"])+" |\n"
    out+="| 算例：20 株 × 3 重复 | "+_number(worked["in_vitro_mg"],1)+" mg | 只算体外药敏 |\n"
    out+="| 算例：10 mg/kg，25 g 小鼠，8 只/组，2 个给药组，3 次给药 | "+_number(worked["in_vivo_mg"],1)+" mg | "+_cell(worked["in_vivo_basis"])+" |\n"
    out+="| 整个算例需要的纯肽 | "+_number(worked["purified_mg"],1)+" mg | 以上两项之和 |\n"
    out+="| 对应的合成规模 | "+_number(worked["synthesis_scale_mg"],0)+" mg | 按制备 HPLC 后 "+_number(worked["isolated_yield_used"]*100,0)+"% 纯化收率折算 |\n"
    out+="\n"+worked["reading"]+"\n\n"
    out+="纯肽超过约 "+str(int(GRAM_SCALE_MG))+" mg 之后制备路线的取舍会变，所以提高剂量或增加组数同时也是一个制备决定。"
    out+=worked["what_this_does_not_say"]+approval["not_a_legal_opinion"]+"\n"
    return out


def assemble_report(store,thread_id,task_id,title,sections,evaluation_id=None,evaluation_ids=None,formulation_id=None,construct_id=None,artifact_id=None,version=None,candidate_dispositions=None,sequence_attachment_ids=None,handoff=None,validate_only=False):
    snapshot=store.snapshot(thread_id)
    sources={s["id"]:s for s in snapshot["sources"]}
    chinese=bool(re.search(r"[\u4e00-\u9fff]",title+" ".join(s.get("content","") for s in sections)[:500]))
    # A section the model wrote under a heading this report generates itself. One handoff carried
    # "## 测试条件 · 与常规药敏不同的地方" twice: the model's own paragraph, which compressed all
    # eight rows into prose and copied the closing sentence, and then the generated section with
    # the actual table. The generated one is the one that carries the table and cannot drift from
    # it, so the model's copy goes and the heading appears once.
    _GENERATED_HEADINGS = ("测试条件 · 与常规药敏不同的地方", "Testing conditions · where routine",
                           "生产路线与订购表", "Production route and order form",
                           "实验交接审阅", "Research handoff · review status")
    kept, dropped = [], []
    for entry in sections:
        heading = _heading(entry["heading"], chinese)
        if any(heading.startswith(name) for name in _GENERATED_HEADINGS):
            dropped.append(heading)
            continue
        kept.append(entry)
    sections = kept
    body="\n\n".join("## "+_heading(s["heading"],chinese)+"\n\n"+s["content"] for s in sections)
    if re.search(r"<svg\b|data:image/svg", body, re.I):
        raise ValueError("Raw SVG in report prose is escaped as text, not rendered as a figure. "
                         "Remove that markup. Use saved figure: links or sequence_attachment_ids. "
                         "For an adopted chemical_synthesis route with selected candidates, the "
                         "assembler adds a real Chemical synthesis handoff SVG automatically. "
                         "Describe only that saved visual; do not claim a custom diagram was rendered.")
    body=space_cjk_and_latin(name_bare_citations(flatten_dead_links(body),sources))
    from studio.report_flowcharts import report_flowcharts
    authored_flowcharts = report_flowcharts(body, chinese=chinese)
    references=_references_named(handoff,body,snapshot,store,thread_id)
    unknown=set(re.findall(r"source:(s_[a-f0-9]{12})",body))-set(sources)
    if unknown:
        raise ValueError("The report cites a source not retrieved in this research. Retrieve or remove it first.")
    # A `document:` link whose target is not an artifact is a dead link in a saved
    # report. A live draft shipped `[表达构建图](document:暂无，见下方序列图)` -- a
    # placeholder written where an identifier goes -- and nothing stopped it, because
    # only source and figure references were checked. The rule is the same one.
    documents={a["id"] for a in snapshot["artifacts"]}|({artifact_id} if artifact_id else set())
    for ident in re.findall(r"\]\(document:([^)\s]*)\)",body):
        if ident not in documents:
            raise ValueError("The report links document:" + ident + ", which is not a saved document in this research. "
                             "Use the artifact_id of a real saved document, or write the reference as plain text -- "
                             "a document: link never takes a description or a placeholder.")
    # Check all explicit figure references before a report can claim an image.
    for ident in re.findall(r"figure:(research_[a-f0-9]{20})",body):
        if store.item(thread_id,ident)["kind"]!="figure":
            raise ValueError("A referenced report image is not a saved figure.")
    sequence_files=[]; dropped_attachments=[]
    for file_id in dict.fromkeys(sequence_attachment_ids or []):
        from studio.sequence_view import sequence_view
        try:
            packet=sequence_view(store,thread_id,file_id)
        except ValueError as exc:
            # A file that is not a GenBank map cannot be drawn as one whether this
            # call is refused or not, so refusing only cost a whole re-send of the
            # finished report. Drop the id, save the report, and name the file and
            # what it actually is on the receipt.
            attachment=next((a for a in snapshot["attachments"] if a["id"]==file_id),None)
            actual_format=(attachment or {}).get("payload",{}).get("format","unknown")
            dropped_attachments.append(f"{file_id} from sequence_attachment_ids: it is a {actual_format} file, not a "
                                       f"GenBank map ({exc}). That field takes only imported or uploaded GenBank "
                                       "references, never a candidate sequence file.")
            continue
        sequence_files.append((file_id,packet))
    linked=[]; figures=[]
    evaluation_refs=list(dict.fromkeys(([evaluation_id] if evaluation_id else [])+(evaluation_ids or [])))
    for ident,kind in [(ident,"evaluation") for ident in evaluation_refs]+[(formulation_id,"formulation"),(construct_id,"construct")]:
        if ident:
            item=store.item(thread_id,ident)
            if item["kind"]!=kind:
                raise ValueError("The linked material has the wrong type: "+kind)
            if kind=="evaluation":
                from studio.research import normalize_evaluation_display
                item={**item,"payload":normalize_evaluation_display(item["payload"],snapshot.get("measurements"))}
            linked.append(item)
    rows=[r for i in linked if i["kind"]=="evaluation" for r in i["payload"].get("summary",[])]
    identities={}
    for row in rows:
        cid=row["candidate_id"]
        if cid in identities and identities[cid] != row.get("sequence_sha256"):
            raise ValueError("Different sequences share a candidate ID across evaluations; resolve IDs before assembling the comparison.")
        identities[cid]=row.get("sequence_sha256")
    decisions={d["id"]:d for d in snapshot["decisions"] if not d["revoked"]}
    dispositions={}
    for disposition in candidate_dispositions or []:
        cid=disposition.get("candidate_id")
        if cid not in identities:raise ValueError("Candidate dispositions must refer to candidates in the linked evaluations: "+str(cid))
        if cid in dispositions:raise ValueError("A candidate has duplicate disposition entries: "+cid)
        if disposition.get("status") not in {"selected","not_selected","deferred"} or not str(disposition.get("reason","")).strip():
            raise ValueError("Each candidate disposition needs a selected/not_selected/deferred status and a reason.")
        if disposition.get("decision_id") and disposition["decision_id"] not in decisions:
            raise ValueError("A candidate disposition links an absent or revoked researcher decision.")
        dispositions[cid]=disposition
    _require_screening_when_margins_are_absent(store,thread_id,linked,dispositions)
    from studio.handoff import handoff_review, handoff_markdown
    review=handoff_review(snapshot,linked,dispositions,handoff,chinese=chinese)
    if validate_only:return {"validated":True,**({"auto_repaired":["Dropped "+d for d in dropped_attachments]} if dropped_attachments else {})}
    for original, diagram_source, svg in authored_flowcharts:
        figure_title = "拟议流程" if chinese else "Proposed process"
        figure = store.save_item(thread_id, task_id, "figure", figure_title,
            "Authored process concept; not experimental validation",
            {"svg": svg, "alt": figure_title, "diagram_source": diagram_source,
             "evidence_type": "PROPOSED_PROCESS_CONCEPT"})
        figures.append(figure["id"])
        body = body.replace(original, "\n\n![" + figure_title + "](figure:" + figure["id"] + ")\n\n", 1)
    review_text=handoff_markdown(review,chinese) if (rows or handoff) else ""
    intro="*研究设计讨论稿 · 与研究者共同审阅，尚未经过实验验证。*" if chinese else "*Research design draft · proposed work, not experimental validation. Editable with the researcher.*"
    # The handoff review used to sit between the title and section 1, so a report
    # opened with a table of "recorded / still needed" and three fully specified
    # comparisons before it had said what was designed or why. It is a check on the
    # finished argument, so it follows the argument: title, any unresolved-claims
    # notice (already the first section), then 1-9, then the handoff, then the
    # generated records.
    content="# "+title+"\n\n"+intro+"\n\n"+body+review_text
    # Everything below is generated from saved records, not written for this report:
    # the candidate tables, the per-candidate evidence, the decision record, the
    # sources, the sequence maps, the provenance. Eight such blocks used to follow
    # the narrative with the same heading level, so a reader scrolling for the
    # experiment plan could not tell where the argument ended and the data began.
    # One divider says which is which, and the reader can stop at it.
    # Testing conditions sit with the argument, not in the appendix: they change
    # what someone does at the bench, and a researcher running routine
    # susceptibility testing on a cationic peptide gets a systematically wrong
    # number with nothing to signal it. Server-generated, so a draft cannot omit
    # them by not thinking of them.
    if rows:
        from amp.bench.assay_conditions import condition_set
        from amp.formulation.matrices import PROFILES
        matrix=None
        for item in linked:
            if item["kind"]=="formulation":
                keys=[m.get("key") for m in (item["payload"].get("matrices") or [])]
                matrix=next((PROFILES[k] for k in keys if k in PROFILES),None)
                break
        descriptors=[]
        for item in linked:
            if item["kind"]!="evaluation":continue
            from studio.descriptors import batch_profiles
            for profile in batch_profiles(item["payload"]):
                flat={}
                for axis in profile.get("axes") or []:
                    for metric in axis.get("metrics") or []:
                        flat.setdefault(metric["name"],metric.get("value"))
                descriptors.append(flat)
        built=condition_set(matrix,descriptors)
        content+=("\n\n## 测试条件 · 与常规药敏不同的地方\n\n" if chinese
                  else "\n\n## Testing conditions · where routine susceptibility testing differs\n\n")
        content+=(built.headline_zh if chinese else built.headline_en)+"\n\n"
        content+=(built.comparability_zh if chinese else built.comparability_en)+"\n\n"
        # A handoff in this same document specified "MHB 肉汤微量稀释" as the plan while the
        # table below it said MHB gives MICs 3 to more than 20-fold high. One deliverable,
        # two answers, and the one a researcher acts from was the wrong one -- in a thread
        # where they had said they had never run this and asked the software to decide.
        from amp.bench.assay_conditions import prescribed_against_the_table
        # Check the proposed experiments, not our own appended comparability
        # explanation or a literature methods quotation in the narrative.
        against=prescribed_against_the_table(json.dumps((handoff or {}).get("experiments", []), ensure_ascii=False), built.conditions)
        if against:
            content+=(("**这份文档里有相互矛盾的说法。**上面的实验安排把 "
                       +"、".join(c.routine_zh for c in against)
                       +" 写成了要做的方案，而下面这张表说的是不要那样做。以表为准："
                       +"；".join(c.peptide_zh for c in against)+"。\n\n")
                      if chinese else
                      ("**This document contradicts itself.** The experiment block above prescribes "
                       +", ".join(c.routine_en for c in against)
                       +", and the table below says not to. The table is the one to follow: "
                       +"; ".join(c.peptide_en for c in against)+".\n\n"))
        content+=("| 项目 | 适用于 | 常规做法 | 对 AMP 应该 | 不改的后果 |\n| --- | --- | --- | --- | --- |\n" if chinese
                  else "| Item | Applies to | Routine | For a peptide | Cost of leaving it |\n"
                       "| --- | --- | --- | --- | --- |\n")
        for condition in built.conditions:
            cost=(condition.cost_zh if chinese else condition.cost_en)
            extra=(condition.from_context_zh if chinese else condition.from_context_en)
            content+="| "+" | ".join(_cell(v) for v in (
                condition.topic_zh if chinese else condition.topic_en,
                condition.scope_zh if chinese else condition.scope_en,
                condition.routine_zh if chinese else condition.routine_en,
                condition.peptide_zh if chinese else condition.peptide_en,
                cost+(" "+extra if extra else "")))+" |\n"
        content+=("\n以上条件来自 AMP 药敏测试标准化文献，不是本研究的实验结果。\n" if chinese
                  else "\nThese conditions come from the AMP susceptibility-testing standardization literature, "
                       "not from results in this research.\n")
        # Sized on what is actually going to be ordered -- the selected candidates -- rather
        # than on the whole batch, since the researcher who needs this form has already chosen.
        ordering=[cid for cid,entry in dispositions.items() if entry.get("status")=="selected"] or list(identities)
        # The route is a property of the molecule, so it is read off the candidates going out.
        going_out=[row for row in rows if row.get("candidate_id") in set(ordering)]
        longest=max((row.get("length") or 0 for row in going_out), default=None)
        # The summary rows do not carry a cysteine count; the constraint check does when a
        # cysteine rule was requested. Absent both, it stays unknown rather than becoming zero.
        counted=[check.get("observed") for row in going_out for check in (row.get("constraint_checks") or [])
                 if check.get("constraint")=="cysteine exclusion" and isinstance(check.get("observed"),int)]
        most_cys=max(counted) if counted else None
        # The researcher's own words about their equipment, so a stated inability to purify
        # reaches the order form instead of dying where nothing could hear it.
        said=" ".join(str(m.get("text") or "") for m in (store.snapshot(thread_id).get("messages") or [])
                      if m.get("role")=="user")
        # A route this research already chose. The molecule-based recommendation is for when
        # nobody has decided; once a construct exists, recomputing from length and cysteines
        # printed "走化学合成（固相）……这条路线没有质粒" into a document that contained the plasmid.
        decided=(handoff or {}).get("production_route", "")
        snap_now=store.snapshot(thread_id)
        if not decided and (any(i.get("kind")=="construct" for i in snap_now.get("research_items") or []) or \
           any(str(a.get("name") or "").endswith(".designed.gb") for a in snap_now.get("attachments") or [])):
            decided="recombinant_expression"
        if decided == "both":
            content += ("\n\n两条生产路线均保留：下面的订购表对应化学合成，表达构建另列。\n" if chinese else
                        "\n\nBoth production routes are retained: the order form below covers chemical synthesis; the expression construct is listed separately.\n")
            decided = "chemical_synthesis"
        from studio.candidates import chosen_candidate_rows
        order_rows=chosen_candidate_rows(store,thread_id,snap_now)
        if decided in {"chemical_synthesis", "chemical synthesis", "化学合成"} and ordering:
            figure = store.save_item(thread_id,task_id,"figure","Chemical synthesis handoff",
                "Proposed procurement workflow for the selected panel; not experimental validation",
                {"svg":chemical_handoff_figure(ordering), "candidate_ids":ordering,
                 "alt":"Proposed chemical synthesis handoff: define the molecule, agree synthesis, verify identity and release for research.",
                 "evidence_type":"PROPOSED_WORKFLOW"})
            figures.append(figure["id"])
            content += "\n\n## Chemical synthesis handoff · proposed\n\n![Chemical synthesis handoff](figure:" + figure["id"] + ")\n\n"
        content+=_synthesis_order_section(ordering,chinese,length=longest or None,cysteines=most_cys,
                                          said=said,decided_route=decided,
                                          sequences=order_rows,
                                          predicted_mic_um={r["sequence"]:r["predicted_mic_um"]
                                                            for r in order_rows
                                                            if r.get("predicted_mic_um") is not None})
    # The expression route's own orderable deliverable, on the same terms: generated from what
    # was saved, never waiting for the answer to repeat it.
    content+=_expression_order_section(store,thread_id,chinese)
    # Keyed on the researcher's stated scope, not on candidates existing: the plan that missed
    # both of these had not generated a sequence yet.
    content+=_material_and_approval_section(store,thread_id,chinese)

    appendix_from=len(content)
    content+=("\n\n---\n\n## 附录 · 已保存记录\n\n下面各节由系统从已保存的结果直接生成，不是为这份报告撰写的叙述："
              "候选数据表、逐条证据、研究者决定记录、来源清单、序列图与分析溯源。读到这里，正文已经结束。\n"
              if chinese else
              "\n\n---\n\n## Appendix · saved records\n\nEverything below is generated from saved results rather than written for this "
              "report: candidate tables, per-candidate evidence, the decision record, sources, sequence maps and provenance. "
              "The argument ends here.\n")
    if rows:
        content+="\n\n## Candidate review choices\n\nChoices below are explicit report entries. Entries without a linked researcher decision remain proposals; missing entries are not inferred from conversation history.\n\n| Candidate | Review choice | Reason |\n| --- | --- | --- |\n"
        # A row per candidate turned a report about three candidates into thirteen
        # consecutive rows reading "no choice was supplied for this report", which is
        # the same fact thirteen times. Which candidates were left behind still has to
        # be on the record -- that is how a reader knows the batch was sixteen and not
        # three -- so they are named on one line under the table instead.
        for cid in identities:
            disposition=dispositions.get(cid)
            if not disposition:continue
            content+="| "+" | ".join(_cell(v) for v in (cid,_choice_label(disposition),disposition.get("reason")))+" |\n"
        unrecorded=[cid for cid in identities if cid not in dispositions]
        if unrecorded:
            content+=("\nThe other " + str(len(unrecorded)) + " candidate(s) in this batch carry no review choice in "
                      "this report: " + ", ".join(unrecorded) + ". They were neither selected nor ruled out here.\n")
    # Preserve actual availability and risks alongside the focused shortlist.
    # A polished narrative must not hide an empty prediction set.
    if dispositions:
        content+="\n\n## Focused candidate evidence · saved results\n\n| Candidate | Predictive model results | Risk signals / evidence gaps |\n| --- | --- | --- |\n"
        for item in linked:
            if item["kind"]!="evaluation":continue
            for candidate in item["payload"].get("candidates",[]):
                cid=candidate["candidate_id"]
                if cid not in dispositions:continue
                predictions=candidate.get("predictions",[])
                prediction_text=_prediction_text(predictions,chinese)
                dossier=candidate.get("dossier",{}).get("candidate_dossier",{})
                risks={"warnings":dossier.get("critical_warnings",[]),"gaps":dossier.get("wetlab_evidence_gaps",[]),"heuristics":dossier.get("metric_sections",{}).get("heuristic_risk_signals",[])}
                # Label, positions and reason are three separate strings from the dossier and
                # the glue between them is a fourth. All four were English under a Chinese
                # column heading, in the cell that says what is wrong with the candidate.
                positions_label=("（位点 " if chinese else " (positions ")
                risk_text=("；" if chinese else "; ").join(
                    risks["warnings"] + risks["gaps"]
                    + [phrase(str(h.get("label",h.get("code","Review signal"))),chinese)
                       + positions_label + ", ".join(map(str,h.get("positions",[])))
                       + ("）：" if chinese else "): ")
                       + phrase(str(h.get("reason",h.get("basis",""))),chinese)
                       for h in risks["heuristics"]])
                content+="| "+" | ".join(_cell(v) for v in (cid,prediction_text,risk_text))+" |\n"
        content+="\nThese are stored computational results and heuristics, not measurements or a validated ranking. The original generated sequences remain available in the attached candidate CSV; model-context redaction does not make the sequences missing.\n"
    candidate_chart_added=False
    for item in linked:
        data=item["payload"]
        if item["kind"]=="evaluation":
            if candidate_chart_added:
                continue
            candidate_chart_added=True
            combined_rows=list({r["candidate_id"]:r for r in rows if not dispositions or r["candidate_id"] in dispositions}.values())
            ph_values={r.get("charge_ph") for r in rows}
            if len(ph_values)>1:
                raise ValueError("For the combined figure, use evaluations at the same pH. Compare other conditions separately in the report text.")
            figure_title,figure_summary=research_card("candidate_figure",chinese)
            figure=store.save_item(thread_id,task_id,"figure",figure_title,figure_summary,
                {"svg":candidate_figure(combined_rows,dispositions),
                 "alt":("候选的长度与电荷，并标出处置；均为计算描述符" if chinese else
                        "Candidate length and charge with explicit review choices; computational descriptors only"),
                 "evaluation_ids":evaluation_refs,"candidate_dispositions":list(dispositions.values())})
            figures.append(figure["id"])
            content+="\n\n## Candidate properties · calculated\n\n!["+figure_title+"](figure:"+figure["id"]+")\n\n"
            content+="| Candidate | Length (aa) | Charge | pH | Average mass (Da) | Local nearest identity (%) |\n| --- | ---: | ---: | ---: | ---: | ---: |\n"
            for row in combined_rows:
                content+="| "+" | ".join(_cell(v) for v in (row["candidate_id"],row["length"],_number(row.get("charge")),_number(row.get("charge_ph"),1),_number(row.get("mass_da")),_number(row.get("nearest_identity_percent"),1)))+" |\n"
            content+=("\n以上均为计算描述符，不是测量值。质量和电荷使用每条候选记录的分子形式；未注明的末端按自由末端计算。序列模型不表示修饰后的活性。完整方法与限制保留在原评估中。\n" if chinese else
                      "\nAll values above are calculated descriptors, not measurements. Mass and charge use each candidate's recorded molecular form; unspecified termini default to free termini. Sequence-only models do not establish the activity of a modified molecule. Full methods and limitations are in the saved candidate dossiers.\n")
            shown_ids=[row["candidate_id"] for row in combined_rows]
            # Computed axes before predicted endpoints. A reader who opens on a
            # predicted MIC and a ratio of two predictions has been handed the
            # weakest evidence in the document first.
            content+=_multi_axis_section(data,shown_ids,chinese)
            content+=_endpoint_margin_section(data,shown_ids,chinese)
            content+=_reference_peptide_section(references,data,shown_ids,chinese)
            content+=_translation_risk_section(
                data,shown_ids,chinese,
                said=" ".join(str(m.get("text") or "") for m in (store.snapshot(thread_id).get("messages") or [])
                              if m.get("role")=="user"))
        if item["kind"]=="construct" and data.get("figure_id"):
            figures.append(data["figure_id"])
            exact=bool(data.get("sequence_record"))
            content+="\n\n## Construct review\n\n!["+("Supplied GenBank feature map" if exact else "Candidate-linked expression architecture")+"](figure:"+data["figure_id"]+")\n\n"
            content+=("Feature positions and directions come from the supplied DNA record; translation association does not establish mature peptide recovery or build readiness.\n" if exact else "Architecture only: no complete DNA record, base-pair coordinates, assigned feature directions or designed CDS. Choose the actual vector and verify assembly before a build.\n")
            content+=f"\n[Open interactive sequence review · version {item['version']}](/#sequence/{thread_id}/{item['id']}?version={item['version']})\n"
            link = data.get("sequence_link")
            if link and data.get("sequence_record"):
                record = data["sequence_record"]
                content += "\n### DNA record used in this review\n\n"
                content += ("**Researcher-declared role:** " if link.get("author")=="researcher" else "**File role from import provenance:** ") + ("Backbone/reference DNA; not the assembled AMP construct." if link["role"] == "backbone_reference" else "Proposed candidate construct for sequence review." if link["role"] == "candidate_construct" else "Unconfirmed; this DNA has not been identified as a candidate construct.") + "\n\n"
                content += "**Original file:** " + _literal(record["filename"]) + " · record " + _literal(record["record_id"]) + " · " + str(record["length_bp"]) + " bp\n\n"
                content += _secretion_processing_section(record, chinese, store, thread_id)
                content += "**File fingerprint:** " + link["file_sha256"] + "\n\n**DNA fingerprint:** " + link["sequence_sha256"] + "\n\n"
                if link.get("note"):
                    content += "**Researcher context:**\n\n" + "\n".join("> " + _literal(line) for line in link["note"].splitlines()) + "\n\n"
                for check in (link.get("review") or {}).get("candidate_checks", []):
                    content += "- **" + _literal(check["candidate_id"]) + "** — " + _literal(check["message"]) + "\n"
                for issue in (link.get("review") or {}).get("annotation_issues", []):
                    content += "- **Annotation review:** " + _literal(issue) + "\n"
                content += "\nSequence association does not validate vector compatibility, assembly junctions, release of the mature peptide or biological performance.\n"
            for candidate in data.get("candidate_identities",[]):
                content+="\n- **"+candidate["candidate_id"]+"** · "+str(candidate.get("mature_length_aa","unknown"))+" mature residues · original file: "+_cell(candidate.get("source_filename"))+" · peptide fingerprint: "+_cell(candidate.get("peptide_sha256"))+"\n"
            concept=data.get("expression_concept")
            if concept:
                content+="\n\n### Proposed expression and mature-peptide recovery\n\n"
                labels={"affinity_tag":concept.get("affinity_tag"),"fusion_partner":concept.get("fusion_partner"),"mature_peptide":"mature AMP candidate"}
                content+="**Proposed protein role order (N to C):** "+" → ".join(labels[role] for role in concept["proposed_role_order"])+". One separate precursor per candidate; this is not a DNA coordinate map.\n\n"
                content+="**Candidate scope:** "+", ".join(concept["candidate_ids"])+".\n\n**Release strategy to investigate:** "+concept["release_strategy"]+"\n\n"
                if concept.get("product_goal"):content+="**Intended mature product:** "+concept["product_goal"]+"\n\n"
                content+="**Researcher choice:** "+str(concept.get("decision_id") or concept.get("source_message_id"))+" — “"+concept["decision_quote"]+"”\n\n"
                if concept.get("proposal_message_id"):
                    content+="**Proposal answered:** "+concept["proposal_message_id"]+". The role names above are interpreted from this proposal together with the researcher's reply; they remain reviewable.\n\n"
                if item.get("decision_review",{}).get("status")=="needs_review":content+="> This expression choice was revised or withdrawn. Revisit it before relying on the concept.\n\n"
                content+=concept["validation_status"]+"\n"
                if data.get("expression_concept_figure_id") and data["expression_concept_figure_id"]!=data.get("figure_id"):
                    figures.append(data["expression_concept_figure_id"])
                    content+="\n\n![Proposed fusion and peptide-recovery concept](figure:"+data["expression_concept_figure_id"]+")\n"
    researcher_notes = [n for n in snapshot.get("researcher_notes", []) if n["status"] == "active"]
    if researcher_notes:
        # Quote the researcher's actual record, never an LLM-generated paraphrase.
        # Escape Markdown so text cannot masquerade as a report heading or image.
        def note_text(value):
            return re.sub(r"([\\`*_{}\[\]<>#+!|])", r"\\\1", str(value))
        note_labels = {"experience": "Reported lab experience", "constraint": "Researcher constraint", "preference": "Researcher preference", "question": "Open researcher question"}
        content += "\n\n## Researcher input behind this draft\n\nThe following records were written by the researcher. Experiences retain their reported context; they are not independently verified measurements. Preferences and questions are not evidence of biological performance.\n"
        for note in researcher_notes:
            content += "\n### " + note_text(note["title"]) + "\n\n" + note_labels[note["kind"]] + " · version " + str(note["version"]) + "\n\n"
            content += "\n".join("> " + note_text(line) for line in note["text"].splitlines()) + "\n"
            if note["basis"]:
                content += "\n**Researcher-supplied context:**\n\n" + "\n".join("> " + note_text(line) for line in note["basis"].splitlines()) + "\n"
            if note.get("related_item_id"):
                related = next((i for i in snapshot["research_items"] if i["id"] == note["related_item_id"]), None)
                if related:
                    content += ("\n相关研究：" if chinese else "\nRelated research: ") + note_text(related["title"]) + " · " + related["id"] + "\n"
            content += ("\n记录：" if chinese else "\nRecord: ") + note["id"] + (" · 保存于 " if chinese else " · saved ") + note["updated"] + "\n"
    decisions=list(decisions.values())
    content+="\n\n## Researcher decision record\n\n"
    if decisions:
        content+="Researcher records at the time this draft was saved. Explicit choices record design intent, not experimental validation. Legacy question answers retain their original wording and are identified separately; they do not by themselves establish adoption. Long answers are excerpted; the complete originals remain in research history.\n\n"
        def decision_text(value):
            return re.sub(r"([\\`*_{}\[\]<>#+!|])", r"\\\1", str(value))
        def decision_quote(value):
            return "\n".join("> " + decision_text(line) for line in str(value).splitlines())
        for d in decisions:
            decision_title=decision_text(d["title"].splitlines()[0])
            response=str(d["payload"].get("answer") or d["payload"].get("rationale") or "Adopted in the conversation")
            excerpt=response if len(response)<=3000 else response[:3000]+"… [excerpt]"
            content+="\n### "+decision_title+"\n\n"+decision_quote(excerpt)+"\n"
            payload=d["payload"]
            if payload.get("question_id") and payload.get("record_kind") != "scientific_choice":
                content+="\nHistorical question answer — not classified as an adopted scientific choice.\n"

            if payload.get("answer") and payload.get("rationale"):
                content+="\n**Researcher's reasoning:**\n\n"+decision_quote(payload["rationale"])+"\n"
            if payload.get("would_change_mind"):
                content+="\n**Revisit this choice if:**\n\n"+decision_quote(payload["would_change_mind"])+"\n"
            content+=("\n记录：" if chinese else "\nRecord: ")+d["id"]+(" · 保存于 " if chinese else " · saved ")+d["created"]+"\n"
            if payload.get("source_message_id"):
                content+=("\n研究者原始消息：" if chinese else "\nOriginal researcher message: ")+payload["source_message_id"]+"\n"
            if payload.get("supersedes_id"):
                content+=("\n替代更早的决定：" if chinese else "\nReplaces earlier decision: ")+payload["supersedes_id"]+("（历史中保留）。\n" if chinese else " (retained in history).\n")
    else:
        content+="No choices have been recorded through the decision controls. Explicit choices made in conversation should be stated above; unresolved choices remain open.\n"
    if snapshot.get("plan",{}):
        questions=snapshot["plan"].get("open_questions",[])
        if questions:
            content+="\n\n## Open questions\n\n"+"\n".join("- "+q for q in questions)
    used=set(re.findall(r"source:(s_[a-f0-9]{12})",body+review_text))
    for item in linked:
        if item["kind"]=="formulation":
            used.update(item["payload"].get("linked_source_ids") or [])
    # Only explicit citations in recorded choices count. An unused search hit
    # remains in the full research library rather than filling the PI report.
    for decision in decisions:
        used.update(re.findall(r"source:(s_[a-f0-9]{12})",json.dumps({"title":decision["title"],"payload":decision["payload"]},ensure_ascii=False)))
    reference_warnings=[]
    if used:
        # The research's own words are the target: an objective in Chinese, a research context
        # in English, whichever this thread has. A target nobody can classify makes the
        # cross-class check below pass silently, which is why both are read.
        target_organism=" ".join(str(part or "") for part in (
            (snapshot.get("plan") or {}).get("objective"),
            next((item["payload"].get("research_context") for item in linked
                  if item["kind"]=="evaluation" and isinstance(item.get("payload"),dict)), "")))
        content+="\n\n## Source notes\n\n"
        for sid in sorted(used):
            source=sources.get(sid)
            if not source:
                warning="A source linked by a review or decision is missing from this research: "+sid+". Retrieve it before relying on that reference."
                reference_warnings.append(warning)
                content+="- **Missing source · "+sid+"** — "+warning+"\n"
                continue
            no_link=not public_source_url(source.get("url"))
            if no_link:
                reference_warnings.append("No public link is saved for source "+sid+"; inspect its provenance in the research library.")
            # The title stays in the language it was published in; everything after it is
            # ours. A Chinese reader was being told "full text excerpts" about a paper whose
            # own title they could already read.
            missing_link=(("未保存公开链接；来源 ID："+sid+"。") if chinese else
                          (" No public link is saved; source ID: "+sid+".")) if no_link else ""
            content+=("- ["+source["title"]+"](source:"+sid+") · "
                      +coverage_phrase(source["coverage"],chinese)+("。" if chinese else ". ")
                      +source["limitation"]+missing_link+"\n")
            # What the source is actually about, said rather than judged. A counter-ion paper
            # on Staphylococcus was used to support advice for an Acinetobacter programme, and
            # a paper on S100 proteins in psoriasis was listed among the grounds for filling in
            # a synthesis order form. Neither needs a relevance verdict to notice; both need
            # the subject printed next to the citation.
            scope=source_scope(" ".join(str(source.get(key) or "") for key in ("title","excerpt")),
                               target_organism,chinese)
            if scope.get("different_class_from_target") or scope.get("names_no_organism"):
                content+="    - "+("适用范围 · " if chinese else "Scope · ")+scope["note"]+"\n"
    if sequence_files:
        content+="\n\n## Sequence maps\n\n" if len(sequence_files)>1 else "\n\n## Sequence map\n\n"
    for file_id,packet in sequence_files:
        record=packet["record"]
        content+=f"\n[Open interactive sequence map · {_literal(record['record_id'])}](/#sequence/{thread_id}/{file_id})\n\n"
        note = ("Reference backbone; candidate insertion is not established by this record." if packet.get("reference_source")
                else "Saved DNA record; review its coding features and assembly provenance.")
        content+=f"{record['length_bp']} bp · {_literal(record['topology'])}. {note} Computational sequence checks do not establish biological function.\n"
    linked_ids={item["id"] for item in linked}
    for item in snapshot["research_items"]:
        if item["kind"]!="construct" or item["id"] in linked_ids:continue
        try:
            record=(store.item(thread_id,item["id"]).get("payload") or {}).get("sequence_record") or {}
        except Exception:
            continue
        if not record.get("record_id"):continue
        # The appendix is what the system generates from saved records, and a reviewed DNA
        # record is one. A live report described pPICZalphaH6E, X-33, the alpha-factor leader
        # and Kex2 in prose while the checked record, its map and what that leader does to the
        # peptide's N-terminus sat unlinked in the same research -- so the document the
        # researcher asked to hand to a student carried none of the verified part.
        content+=("\n\n## 已保存的构建评审 · 本报告正文未引用\n\n" if chinese
                  else "\n\n## Saved construct review · not cited in this report's text\n\n")
        content+=(("**原始文件：**" if chinese else "**Original file:** ")+_literal(str(record.get("filename") or ""))+
                  (" · 记录 " if chinese else " · record ")+_literal(str(record["record_id"]))+" · "+
                  str(record.get("length_bp") or "?")+" bp\n\n")
        content+=f"[{'打开可交互序列评审' if chinese else 'Open interactive sequence review'} · version {item['version']}](/#sequence/{thread_id}/{item['id']}?version={item['version']})\n"
        content+=_secretion_processing_section(record,chinese,store,thread_id)
        break
    content+="\n\n## Analysis provenance\n\n"+"\n".join("- "+i["title"]+" · version "+str(i["version"])+" · "+i["id"] for i in linked)
    if chinese:
        translations={
            "## Candidate review choices":"## 候选范围与处置",
            "## Focused candidate evidence · saved results":"## 候选证据 · 已保存的结果",
            "## Candidate properties · calculated":"## 候选理化性质 · 计算值",
            "## Predicted selectivity margin":"## 预测选择性窗口",
            "| Candidate | Predicted MIC (µM) | Predicted HC50 (µM) | HC50 / MIC |":"| 候选 | 预测 MIC (µM) | 预测 HC50 (µM) | HC50 / MIC |",
            "A ratio below 1 means these models expect red-cell lysis at a lower concentration than growth inhibition. Both values are exploratory predictions, not measurements.":"比值低于 1 意味着模型预期它在达到抑菌浓度之前就会溶血。两个值都是探索性预测，不是实测值。",
            "The hemolysis side comes from":"溶血一侧来自",
            "it orders candidates better than chance, but its absolute concentrations are not what an assay would return (median error about 2-fold). Use it to order and compare candidates; do not quote a µM figure from it as a measured HC50.":"它对候选的排序好于随机，但预测的绝对浓度不是实验会测到的数值（同一批上中位误差约 2 倍）。可以用它排序和比较，不要把某个 µM 数字当成实测 HC50。",
            "not enough to order peptides it has not seen.":"不足以给没见过的序列排序。",
            "Highest ratio in this batch":"本批最高比值",
            "Ratios at or above 1":"比值 ≥ 1 的数量",
            "so this column cannot rank candidates by safety; it reports whether a stated threshold was met.":"因此这一列不能用来给候选做安全性排序；它只回答“是否达到你给的门槛”。",
            "held-out rank correlation is":"留出秩相关为",
            "held-out R² is":"留出 R² 为",
            "## Researcher decision record":"## 研究者决定记录",
            "## Source notes":"## 来源与阅读范围",
            "## Reference sequence maps":"## 参考序列互动图",
            "## Reference sequence map":"## 参考序列互动图",
            "## Open questions":"## 待解决的问题",
            # Four headings this report generates had no entry here, so they shipped in
            # English inside Chinese reports -- the same leak as the ten above them, which
            # is why they belong in the same table rather than in a second mechanism at the
            # generation site. "## Sequence maps" before "## Sequence map": the loop sorts
            # by key length so the longer one wins, but the pairing is stated here too.
            "## Chemical synthesis handoff · proposed":"## 化学合成交接 · 提案",
            "## Construct review":"## 构建评审",
            "## Researcher input behind this draft":"## 这份草稿背后的研究者输入",
            "## Sequence maps":"## 序列图谱",
            "## Sequence map":"## 序列图谱",
            # Level 3, inside the construct review. The guard added for this leak matched only
            # two-hash headings, so these two were invisible to it while its docstring claimed
            # every generated heading was covered; it now reads both levels.
            "### DNA record used in this review":"### 本次审阅所用的 DNA 记录",
            "### Proposed expression and mature-peptide recovery":"### 拟定的表达与成熟肽释放",
            "## Analysis provenance":"## 分析溯源",
            "| Candidate | Review choice | Reason |":"| 候选 | 本次处置 | 理由 |",
            "| Candidate | Predictive model results | Risk signals / evidence gaps |":"| 候选 | 预测结果 | 风险提示与证据缺项 |",
            "| Candidate | Length (aa) | Charge | pH | Average mass (Da) | Local nearest identity (%) |":"| 候选 | 长度 (aa) | 估计净电荷 | pH | 平均质量 (Da) | 本地最近邻一致性 (%) |",
            "Selected · proposed":"纳入比较（报告提案）",
            "Not selected · proposed":"本轮不推进（报告提案）",
            "No choice was supplied for this report.":"本报告未给出处置。",
            "Deferred · proposed":"待后续决定（报告提案）",
            "Choice not recorded":"未记录处置",
            "candidate(s) in this batch carry no review choice in this report:":"条候选在本报告里没有处置记录：",
            "They were neither selected nor ruled out here.":"本报告既没有把它们纳入，也没有排除它们。",
            "The other ":"另外 ",
            "Choices below are explicit report entries. Entries without a linked researcher decision remain proposals; missing entries are not inferred from conversation history.":"下表记录本报告的候选范围；未关联正式决定的条目保留为报告提案。纳入比较不代表生物学性能已经验证。",
            "These are stored computational results and heuristics, not measurements or a validated ranking. The original generated sequences remain available in the attached candidate CSV; model-context redaction does not make the sequences missing.":"以上为已保存的计算结果和启发式提示，不是实测值或经过验证的性能排序。原始序列保留在候选 CSV 中。",
            "All values above are calculated descriptors, not measurements. Neutral average mass assumes a standard linear peptide with free termini; verify modifications separately. Similarity does not establish equivalent activity. Model/proxy results and assumptions are in the saved candidate dossiers.":"以上均为计算描述符。质量按标准线性肽及自由末端计算，实际修饰需另行核对；序列相似不能证明活性相同。完整方法与模型限制保留在原评估中。",
            "No choices have been recorded through the decision controls. Explicit choices made in conversation should be stated above; unresolved choices remain open.":"尚无通过决定控件记录的正式条目；对话中的明确选择仍有效，以原始消息和本稿说明为依据。未解决的科学选择保持开放。",
            "Original DNA record; this does not establish insertion of the selected AMP or biological validation.":"原始 DNA 参考记录；此图不证明已插入所选 AMP，也不代表生物学验证。",
            "Open interactive reference map":"打开互动参考地图",
        }
        for original,translated in sorted(translations.items(),key=lambda pair:-len(pair[0])):content=content.replace(original,translated)
        # The rest of the English in this document was not written here: it comes from the
        # candidate dossier, the paper service and the predictors, which have no language to
        # hand and compose their sentences long before a report asks for them. The table
        # above only ever grew for strings someone noticed in a report they happened to read;
        # 40 of them were still here when the report was counted instead.
        from runtime.deliverable_language import localise
        content=localise(content)
    # Every generated block was written at the same level as the appendix that
    # introduces them, so a nine-section report showed an outline of nineteen peers
    # and the appendix looked like ten more chapters. They are its contents, so they
    # sit under it. Done after translation, which matches on "## " headings.
    seen_appendix_heading=False
    def _demote(match):
        nonlocal seen_appendix_heading
        if not seen_appendix_heading and len(match[1])==2:
            seen_appendix_heading=True
            return match[0]
        return "#"+match[0]
    content=content[:appendix_from]+re.sub(r"(?m)^(#{2,5}) ",_demote,content[appendix_from:])
    if chinese:
        # _cell and _number are called from dozens of places with no language to hand, so a
        # Chinese report carried "Not available" in its own tables: 近邻实测 MIC | Not available,
        # ε280 | Not available, the reference peptide's HC50. Only the table-cell form is
        # replaced -- prose never has a pipe on both sides of it.
        content=re.sub(r"(?<=\|\s)Not available(?=\s*(?:\||$))","未提供",content,flags=re.M)
    from studio.document_updates import save_research_document
    doc=save_research_document(store,thread_id,title,content,artifact_id=artifact_id,version=version,task_id=task_id)
    return {**{k:doc[k] for k in ("save_status","original_artifact_id","original_version","requires_review","next_action") if k in doc},"artifact_id":doc["id"],"version":doc["version"],"title":doc["title"],"figures":figures,"candidate_dispositions":list(dispositions.values()),"unrecorded_candidate_ids":[cid for cid in identities if cid not in dispositions],"researcher_input_versions":[{"id":n["id"],"version":n["version"]} for n in researcher_notes],"reference_source_ids":sorted(used),"reference_warnings":reference_warnings,"sequence_attachment_ids":[file_id for file_id,_ in sequence_files],**({"auto_repaired":["Dropped "+d for d in dropped_attachments]} if dropped_attachments else {}),"reference_peptides":[{"internal_id":r["internal_id"],"name":r["name"],"named_as":r["named_as"],"added_because":"named as a reference in this report; the catalog holds measured values for it"} for r in references],"status":"editable_research_draft","handoff_review":review,"document_link":"document:"+doc["id"],"export_url":f"/api/studio/threads/{thread_id}/documents/{doc['id']}/export?format=html"}


def report_html(store,thread_id,artifact_id,snapshot=None,workspace_url=None):
    from markdown_it import MarkdownIt
    import bleach
    if snapshot is None:
        snapshot=store.snapshot(thread_id)
    doc=next((d for d in snapshot["artifacts"] if d["id"]==artifact_id),None)
    if not doc:
        raise KeyError("Document not found")
    sources={s["id"]:s for s in snapshot["sources"]}
    allowed_images=set()
    def figure(match):
        try:
            item=store.item(thread_id,match[2])
            if item["kind"]!="figure":
                return "[Figure unavailable]"
            encoded=base64.b64encode(item["payload"]["svg"].encode()).decode()
            url="data:image/svg+xml;base64,"+encoded
            allowed_images.add(url)
            return f'![{match[1]}]({url})'
        except KeyError:
            return "[Figure unavailable]"
    from studio.links import pin_document_sequence_links
    from runtime.studio_document_review import review_markdown
    reading_content = pin_document_sequence_links(doc["content"], thread_id, doc.get("sequence_versions", {})) + review_markdown(doc)
    content=re.sub(r"!\[([^\]]*)\]\(figure:(research_[a-f0-9]{20})\)",figure,reading_content)
    def citation(match):
        source=sources.get(match[2],{})
        url=public_source_url(source.get("url",""))
        return f'[{match[1]}](<{url}>)' if url else match[1]+" [local source]"
    content=re.sub(r"\[([^\]]*)\]\(source:(s_[a-f0-9]{12})\)",citation,content)
    from studio.links import sequence_workspace_links
    content=sequence_workspace_links(content,thread_id,workspace_url)
    # CommonMark delimiter handling preserves nested emphasis in scientific names.
    # Raw HTML stays escaped; SVG data URLs are accepted only for saved figures
    # expanded above, without relaxing the parser's other protocol checks.
    markdown=MarkdownIt("commonmark",{"html":False}).enable(["table","strikethrough"])
    validate_link=markdown.validateLink
    markdown.validateLink=lambda url: url in allowed_images or validate_link(url)
    rendered=markdown.render(content)
    # Allow only data images we generated, never external image beacons or HTML.
    def attr(tag,name,value):
        if tag=="img":
            return name=="alt" or name=="src" and value in allowed_images
        return tag=="a" and name=="href" and (value.startswith(("https://","http://")) or bool(re.fullmatch(r'/#sequence/'+re.escape(thread_id)+r'/(?:research|file)_[a-f0-9]{20}(?:\?version=[1-9][0-9]*)?',value)))
    rendered=bleach.clean(rendered,tags={"h1","h2","h3","h4","p","strong","em","ul","ol","li","table","thead","tbody","tr","th","td","a","blockquote","code","pre","hr","img","br","del","s"},attributes=attr,protocols={"http","https","data"},strip=True)
    # Trusted fragments are generated from owned, checksum-checked records,
    # after sanitizing all model/user-authored Markdown. Never execute their HTML.
    from studio.sequence_embed import packet_for_target, map_fragment, STYLE, SCRIPT
    map_fragments={}
    base=(public_source_url(workspace_url) or '').rstrip('/') if workspace_url else ''
    for encoded_href in re.findall(r'<a href="([^"]+)"',rendered):
        href=html.unescape(encoded_href)
        local=href[len(base):] if base and href.startswith(base+'/#sequence/') else href
        match=re.fullmatch(r'/#sequence/'+re.escape(thread_id)+r'/((?:research|file)_[a-f0-9]{20})(?:\?version=([1-9][0-9]*))?',local)
        if not match or encoded_href in map_fragments:
            continue
        target,map_version=match[1],int(match[2]) if match[2] else None
        try:
            packet=packet_for_target(store,thread_id,target,map_version)
            if packet:
                map_fragments[encoded_href]=map_fragment(packet)
        except (ValueError,KeyError,OSError):
            map_fragments[encoded_href]='<p>Sequence map unavailable. Its original record must be restored before use.</p>'
    for href,fragment in map_fragments.items():
        # Place the block after its link paragraph, never inside a paragraph.
        pattern=r'(<p>\s*<a href="'+re.escape(href)+r'">.*?</a>\s*</p>)'
        rendered,count=re.subn(pattern,lambda m:m[1]+fragment,rendered,count=1,flags=re.S)
        if not count:
            rendered+=fragment
    map_assets=('<style>'+STYLE+'</style><script>'+SCRIPT+'</script>') if map_fragments else ''
    # The contents list mirrors the document's own structure: the sections of the
    # argument, each with whatever it contains. A flat list of every second-level
    # heading used to put "Analysis provenance" beside "Target and constraints" as
    # equals, which is the outline the appendix headings were demoted to fix.
    headings=[]
    def heading_anchor(match):
        level,inner=match[1],match[2]
        ident="report-section-"+str(len(headings)+1)
        headings.append((ident,html.unescape(re.sub(r"<[^>]+>","",inner)),level))
        return f'<h{level} id="{ident}">{inner}</h{level}>'
    rendered=re.sub(r"<h([23])>(.*?)</h\1>",heading_anchor,rendered,flags=re.S)
    # Counted over everything the list will show, not only top-level sections: a
    # report with one narrative section and eight generated blocks still needs a way
    # to jump between them.
    if len(headings)>=5:
        items,depth=[],0
        for ident,title,level in headings:
            want=0 if level=="2" else 1
            if want>depth:items.append("<ol>")
            while want<depth:items.append("</li></ol>");depth-=1
            if want==depth and items and items[-1]!="<ol>":items.append("</li>")
            depth=want
            items.append('<li><a href="#'+ident+'">'+html.escape(title)+"</a>")
        while depth>0:items.append("</li></ol>");depth-=1
        items.append("</li>")
        toc='<nav class="report-contents" aria-label="Document contents"><strong>In this report</strong><ol>'+"".join(items)+'</ol></nav>'
        first=rendered.find('<h2 id=')
        rendered=rendered[:first]+toc+rendered[first:]
    from runtime.project_paths import repo_root
    logo=repo_root()/"frontend/public/brand/ampilot-mark-96.png"
    logo_img='<img alt="AMPilot astronaut" src="data:image/png;base64,'+base64.b64encode(logo.read_bytes()).decode()+'">' if logo.exists() else ""
    return f'''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{html.escape(doc['title'])}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;background:#eeedf3;color:#292735;font:15px/1.8 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}}main{{max-width:1040px;margin:40px auto;background:white;padding:60px 72px;box-shadow:0 12px 60px #29273512}}header{{display:flex;align-items:center;gap:12px;border-bottom:1px solid #e4dfed;padding-bottom:26px;color:#7160ca;font-size:22px;font-weight:650}}header img{{width:44px;height:44px}}header small{{margin-left:auto;font-size:11px;color:#777185;font-weight:400}}h1{{font-size:36px;line-height:1.22;letter-spacing:-1px;margin:34px 0 18px}}h2{{font-size:22px;line-height:1.4;margin:40px 0 15px;padding-top:22px;border-top:1px solid #e8e4ef;break-after:avoid}}h3{{font-size:17px;break-after:avoid}}p{{margin:12px 0;overflow-wrap:anywhere}}li{{overflow-wrap:anywhere}}a{{color:#6551b6;text-decoration:none;overflow-wrap:anywhere}}table{{border-collapse:collapse;width:100%;font-size:12px;line-height:1.65;margin:22px 0}}th{{background:#f4f1fa;text-align:left;color:#534675}}td,th{{padding:10px 12px;border-bottom:1px solid #e8e4ef;vertical-align:top}}tr{{break-inside:avoid}}blockquote{{margin:22px 0;border-left:3px solid #8f7ace;padding:6px 20px;background:#faf8ff}}main>p>img{{width:100%;height:auto;margin:16px 0}}pre{{white-space:pre-wrap;background:#f5f3f8;padding:20px;overflow-wrap:anywhere}}footer{{margin-top:40px;padding-top:16px;border-top:1px solid #e4dfed;font-size:11px;color:#797286}}.export-note{{text-align:center;padding:20px;color:#777;font-size:12px}}@page{{size:A4;margin:17mm}}@media print{{body{{background:white;font-size:11px}}main{{margin:0;padding:0;box-shadow:none;max-width:none}}h1{{font-size:28px}}h2{{font-size:18px}}table{{font-size:9px}}main>p>img{{max-height:165mm;object-fit:contain;break-inside:avoid}}.export-note{{display:none}}a{{color:inherit}}}}@media(max-width:650px){{main{{padding:25px;margin:0}}h1{{font-size:29px}}table{{display:block;overflow:auto}}header small{{max-width:150px;text-align:right}}}}
.report-contents{{margin:28px 0;padding:20px 0;border-top:1px solid #e8e4ef;border-bottom:1px solid #e8e4ef;font-size:13px}}.report-contents strong{{font-size:12px;color:#655d74}}.report-contents ol{{columns:2;column-gap:35px;padding-left:20px;margin:12px 0 0}}.report-contents li{{break-inside:avoid;padding:3px 0}}.report-contents li>a{{display:inline-block}}.report-contents ol ol{{columns:1}}h2[id]{{scroll-margin-top:24px}}@media(max-width:650px){{.report-contents ol{{columns:1}}}}@media print{{.report-contents{{break-inside:avoid;font-size:10px}}}}
</style><div class="export-note">A self-contained research document · Use your browser’s Print → Save as PDF to share a PDF.</div><main><header>{logo_img}AMPilot<small>RESEARCH DESIGN · VERSION {doc['version']}</small></header>{'<blockquote>Research context or decisions changed after this document was saved. Review before use.</blockquote>' if doc['stale'] else ''}{rendered}{map_assets}<footer>Prepared with AMPilot · Researcher-led design · {html.escape(doc['updated'][:10])} · Computational results and proposed experiments require independent validation.</footer></main></html>'''
