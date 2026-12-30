"""Real recombinant-expression insert design, saved as a downloadable,
checksum-verified GenBank construct. Raw peptide strings never enter model
tool replies; only this server-side path reads them.
"""
from __future__ import annotations

import hashlib
from pathlib import Path

from runtime.project_paths import workspace_root
from runtime.studio_store import uid
from studio.files import parse_file
from studio.peptides import peptide_packet
from amp.constructs.expression_insert_design import design_lic_fusion_insert, HOST_CODON_TABLES


def design_expression_insert(store, thread_id, task_id, attachment_id, candidate_id, backbone_attachment_id, host="ecoli"):
    if not task_id or not store.active(task_id):
        raise ValueError("A running research task is required to save a designed construct.")
    if host not in HOST_CODON_TABLES:
        raise ValueError(f"Unsupported host '{host}'. Supported: {', '.join(HOST_CODON_TABLES)}. Do not claim another host was designed.")
    packet = peptide_packet(store, thread_id, attachment_id, [candidate_id])
    if not packet["rows"]:
        # Name the file that does hold the candidates. A live turn passed back the GenBank it
        # had just designed as attachment_id -- a reasonable mistake, since that file is the
        # thing it was working on -- and got only "not found in this file", which is true of
        # every file except one. It spent two more calls finding its way back to the candidate
        # table, and the researcher watched the construct step happen twice.
        holds = [a for a in (store.snapshot(thread_id).get("attachments") or [])
                 if (a.get("payload") or {}).get("format") == "csv"]
        raise ValueError(
            "Candidate ID " + str(candidate_id) + " is not in attachment " + str(attachment_id) + ". "
            "attachment_id must be the saved candidate table, not a designed GenBank record. "
            + ("This research holds " + ", ".join(str(a.get("name")) + " (" + str(a.get("id")) + ")"
                                                  for a in holds[:3]) + "."
               if holds else "No candidate table is saved in this research yet."))
    peptide = packet["rows"][0]["sequence"]

    backbone = store.attachment(thread_id, backbone_attachment_id)
    if backbone["payload"].get("format") != "genbank":
        raise ValueError("backbone_attachment_id must be an existing GenBank file. Import a supported reference (e.g. the '1S', '14C' or '12-URA-B' vector) first.")
    backbone_path = Path(backbone["path"])
    if not backbone_path.is_file():
        raise ValueError("The backbone GenBank file is unavailable. Re-import it before designing an insert.")
    backbone_blob = backbone_path.read_bytes()
    if hashlib.sha256(backbone_blob).hexdigest() != backbone["payload"].get("sha256"):
        raise ValueError("The backbone file no longer matches its saved checksum. Re-import it before designing an insert.")
    backbone_text = backbone_blob.decode("utf-8-sig")

    result = design_lic_fusion_insert(backbone_text, peptide, candidate_id, host)
    gb_bytes = result["genbank_text"].encode()

    provenance = {
        "method": "expression_insert_design_v2", "route": "recombinant_expression",
        "host_organism": result["host_organism"], "expression_system": result["expression_system"],
        "codon_strategy": result["codon_strategy"],
        "cleavage": result["cleavage"], "n_terminal_fusion_scar_after_cleavage": result["n_terminal_fusion_scar_after_cleavage"],
        "n_terminal_fusion_partners": result["n_terminal_fusion_partners"],
        "parent_attachment_id": attachment_id, "parent_candidate_id": candidate_id,
        "parent_sequence_sha256": packet["rows"][0]["sequence_sha256"],
        "backbone_attachment_id": backbone_attachment_id, "backbone_sha256": backbone["payload"]["sha256"],
        "insert_coordinates_0based": result["insert_coordinates_0based"],
        "insert_cds": result["insert_cds"], "insert_cds_bp": result["insert_cds_bp"],
        "parent_peptide": peptide,
        "assembled_length_bp": result["length_bp"],
        "restriction_sites_in_insert": result["restriction_sites_in_insert"],
        "verification": result["verification"],
        "status": "designed_construct_computationally_verified_unbuilt",
        "not_verified": result["not_verified"],
    }
    # Repeated calls with the same peptide/backbone/host reuse the saved file.
    for saved in store.snapshot(thread_id).get("attachments", []):
        existing = store.attachment(thread_id, saved["id"])
        if existing["payload"].get("expression_design_provenance") == provenance:
            return _receipt(store, thread_id, saved["id"], provenance)
    name = candidate_id + "." + host + "-lic.designed.gb"
    ident = uid("file")
    payload = {**parse_file(name, gb_bytes), "expression_design_provenance": provenance}
    directory = workspace_root() / "studio-files" / thread_id
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / (ident + ".gb")
    path.write_bytes(gb_bytes)
    try:
        store.add_attachment(thread_id, name, str(path), payload, ident, task_id=task_id)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return _receipt(store, thread_id, ident, provenance)


def _receipt(store, thread_id, attachment_id, provenance):
    return {
        "attachment_id": attachment_id,
        "interactive_view_url": f"/#sequence/{thread_id}/{attachment_id}",
        "download_url": f"/api/studio/threads/{thread_id}/files/{attachment_id}/download",
        "host_organism": provenance["host_organism"], "expression_system": provenance["expression_system"],
        "codon_strategy": provenance["codon_strategy"],
        "cleavage": provenance["cleavage"],
        "n_terminal_fusion_scar_after_cleavage": provenance["n_terminal_fusion_scar_after_cleavage"],
        "n_terminal_fusion_partners": provenance["n_terminal_fusion_partners"],
        "restriction_sites_in_insert": provenance["restriction_sites_in_insert"],
        "verification": provenance["verification"],
        "status": provenance["status"],
        "not_verified": provenance["not_verified"],
        "to_order_from_a_synthesis_company": _what_to_order(provenance),
        "next_action": "Give the researcher the order block above -- the insert sequence, its length, and what to tell the vendor -- whenever they have said the point of this is to have something synthesised. A link to an interactive map is not something a synthesis company can quote on, and that substitution has already been made once. Then open the link to view the assembled plasmid, and include this attachment id in assemble_research_report.sequence_attachment_ids for an embedded map. This is a computationally self-verified, in-frame designed sequence -- not a synthesized, transformed or experimentally confirmed construct.",
    }


def _after_cleavage(provenance, chinese=False):
    """The mature peptide after the protease, scar included."""
    scar = str(provenance.get("n_terminal_fusion_scar_after_cleavage") or "")
    peptide = provenance.get("parent_peptide") or ""
    protease = str(provenance.get("cleavage") or "").split(",")[0] or "protease"
    if not scar:
        return {"scar": "", "note": ("\u5207\u5272\u4e0d\u7559\u6b8b\u57fa\uff1a\u6210\u719f\u80bd\u5c31\u662f\u8bbe\u8ba1\u7684\u90a3\u6761\u5e8f\u5217\u3002" if chinese else
                                     "Cleavage leaves no extra residues: the mature peptide is the "
                                     "designed sequence.")}
    zh = (protease + " \u5207\u5b8c\u4f1a\u5728 N \u7aef\u7559\u4e0b " + str(len(scar)) +
          " \u4e2a\u989d\u5916\u6b8b\u57fa\uff08" + scar + "\uff09\uff0c"
          "\u6240\u4ee5\u4ece\u67f1\u5b50\u4e0a\u4e0b\u6765\u7684\u4e0d\u662f\u8bbe\u8ba1\u7684\u90a3\u6761\u5e8f\u5217\u3002"
          "\u5bf9\u4e00\u6761\u77ed\u7684\u9633\u79bb\u5b50\u80bd\uff0c\u8fd9\u662f\u957f\u5ea6\u548c\u51c0\u7535\u8377\u90fd\u53d8\u4e86\uff0c"
          "\u800c\u8fd9\u91cc\u6240\u6709\u9884\u6d4b\u503c\u90fd\u662f\u6309\u4e0d\u5e26\u5b83\u7684\u5e8f\u5217\u7b97\u7684\u3002"
          "\u5982\u679c\u6210\u719f\u80bd\u5fc5\u987b\u7cbe\u786e\uff0c\u66ff\u4ee3\u65b9\u6848\u662f\u7528\u65e0\u75a4\u5207\u5272"
          "\uff08SUMO \u878d\u5408\u914d SUMO \u86cb\u767d\u9176\uff09\uff0c\u4f46\u90a3\u8981\u6539\u6784\u5efa\u3002")
    return {
        "scar": scar,
        "mature_sequence": (scar + peptide) if peptide else None,
        "note": zh if chinese else
                (f"{provenance.get('cleavage') or 'The protease'} leaves {len(scar)} extra residue(s) "
                 f"-- {scar} -- on the N-terminus, so what comes off the column is not the designed "
                 "sequence. On a short cationic peptide that is a real change to length and charge, "
                 "and every predicted number here was computed for the sequence without it. If the "
                 "mature peptide has to be exact, a scarless protease (SUMO protease on a SUMO fusion) "
                 "is the alternative, and it changes the construct."),
    }


def _what_to_order(provenance, chinese=False):
    """The block a researcher can paste into a synthesis quote, and what it does not cover."""
    insert, sites = provenance["insert_cds"], provenance.get("restriction_sites_in_insert") or []
    enzymes = sorted({str(hit.get("enzyme")) for hit in sites if isinstance(hit, dict) and hit.get("enzyme")})
    return {
        "order": "the insert only",
        "insert_dna": insert,
        "insert_bp": provenance["insert_cds_bp"],
        "assembled_plasmid_bp": provenance["assembled_length_bp"],
        "insert_coordinates_1based_in_the_assembled_record": {
            "start": provenance["insert_coordinates_0based"]["start"] + 1,
            "end": provenance["insert_coordinates_0based"]["end"]},
        "codon_strategy": provenance["codon_strategy"],
        "host": provenance["host_organism"],
        "why_not_the_whole_plasmid": (
            f"The assembled record is {provenance['assembled_length_bp']} bp and the designed insert is "
            f"{provenance['insert_cds_bp']} bp. Synthesis is quoted per base, so ordering the backbone "
            "again costs orders of magnitude more than ordering the insert and cloning it into the vector "
            "already on the bench."),
        "tell_the_vendor_zh": (
            "\u5bc6\u7801\u5b50\u5df2\u6309" + str(provenance["host_organism"]) +
            "\u4f18\u5316\u8fc7\uff0c\u8981\u6c42\u4ed6\u4eec\u4e0d\u8981\u518d\u4f18\u5316\u4e00\u904d\uff0c"
            "\u5426\u5219\u4ea4\u4ed8\u7684\u5e8f\u5217\u5c31\u4e0d\u662f\u8fd9\u91cc\u9a8c\u8bc1\u8fc7\u7684\u90a3\u6761\u3002"
            + ("\u63d2\u5165\u7247\u6bb5\u91cc\u542b\u8fd9\u4e9b\u9650\u5236\u6027\u4f4d\u70b9\uff0c"
               "\u5982\u679c\u514b\u9686\u7b56\u7565\u8981\u7528\u5230\u5c31\u5f97\u6ce8\u610f\uff1a"
               + "\u3001".join(enzymes) + "\u3002" if enzymes else
               "\u63d2\u5165\u7247\u6bb5\u91cc\u6ca1\u6709\u68c0\u51fa\u9650\u5236\u6027\u4f4d\u70b9\u3002")),
        "why_not_the_whole_plasmid_zh": (
            "\u7ec4\u88c5\u540e\u7684\u8bb0\u5f55\u662f " + str(provenance["assembled_length_bp"]) +
            " bp\uff0c\u800c\u8bbe\u8ba1\u7684\u63d2\u5165\u7247\u6bb5\u53ea\u6709 " +
            str(provenance["insert_cds_bp"]) + " bp\u3002\u5408\u6210\u6309\u78b1\u57fa\u62a5\u4ef7\uff0c"
            "\u628a\u53f0\u9762\u4e0a\u5df2\u7ecf\u6709\u7684\u9aa8\u67b6\u518d\u8ba2\u4e00\u904d\uff0c"
            "\u6bd4\u53ea\u8ba2\u63d2\u5165\u7247\u6bb5\u3001\u518d\u514b\u9686\u8fdb\u53bb\u8d35\u51e0\u4e2a\u91cf\u7ea7\u3002"),
        "tell_the_vendor": (
            "Codon usage is already applied for " + provenance["host_organism"] + " -- ask them not to "
            "re-optimise it, or the sequence they deliver is not the one verified here."
            + (" The insert carries these restriction sites, which matter if the cloning strategy uses "
               "them: " + ", ".join(enzymes) + "." if enzymes else
               " No restriction sites were found in the insert.")),
        # What actually comes out of the column, which is not the designed sequence. TEV leaves
        # residues behind, and on a 25-residue cationic peptide two extra ones are a real change
        # to the molecule whose charge and length were the whole design constraint. It sat in
        # the receipt as `n_terminal_fusion_scar_after_cleavage: "SN"` and was never explained.
        "the_peptide_you_actually_get": _after_cleavage(provenance, chinese),
        "still_your_decision": [
            "which cloning strategy puts this insert into the vector you actually hold",
            "whether the vendor's delivered construct is sequence-verified before you use it"],
    }
