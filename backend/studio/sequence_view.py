"""Browser-only sequence views derived from original files, never model text."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

from amp.constructs.sequence_review import read_genbank_record


COLORS = {"CDS": "#8d79c7", "gene": "#a294c7", "rep_origin": "#72a4a2",
          "promoter": "#d6ab62", "terminator": "#cb8f9f", "regulatory": "#d6ab62"}
FEATURE_PALETTE = ("#8d79c7", "#72a4a2", "#d6ab62", "#cb8f9f", "#769fc5", "#a6ad77", "#aa87ab")


def _packet(blob, filename, attachment_id, candidate_sequences=None):
    from Bio import SeqIO
    text = blob.decode("utf-8-sig")
    record = read_genbank_record(text, candidate_sequences or {}, attachment_id, filename)
    original = SeqIO.read(io.StringIO(text), "genbank")
    dna = str(original.seq).upper()
    if len(dna) > 200_000:
        raise ValueError("Interactive viewing supports up to 200,000 bases. The original file is preserved.")
    annotations, omitted = [], []
    for feature in record["features"]:
        index = int(feature["id"].split("-")[-1]) - 1
        raw = original.features[index]
        feature["notes"] = {key: raw.qualifiers[key] for key in ("gene", "product", "note", "inference", "experiment") if key in raw.qualifiers}
        if feature["type"] == "source":
            continue
        # Retain the source's full wording and type in the details. A shorter
        # verbatim prefix keeps long notes legible on the map, without inventing
        # a gene name or inferring a biological role from the note.
        label = feature["label"]
        map_label = label if len(label) <= 40 else label.split(";", 1)[0][:40].rstrip() + "…"
        feature["color"] = COLORS.get(feature["type"], FEATURE_PALETTE[index % len(FEATURE_PALETTE)])
        for i, segment in enumerate(feature["segments"]):
            if segment["external_reference"] or segment["coordinate_status"] != "exact":
                omitted.append({"feature_id": feature["id"], "label": feature["label"], "segment": i + 1,
                    "reason": "External reference" if segment["external_reference"] else "Between-base site (no interval)" if segment["coordinate_status"] == "between_base" else "Uncertain boundary"})
                continue
            annotations.append({"feature_id": feature["id"], "segment_index": i,
                "name": map_label + (f" · part {i + 1}/{len(feature['segments'])}" if len(feature["segments"]) > 1 else ""),
                "start": segment["start_bp"], "end": segment["end_bp"],
                "direction": segment["strand"] if segment["strand"] in (-1, 1) else 0,
                "color": feature["color"]})
    if len(annotations) > 1000:
        raise ValueError("This record has more than 1,000 feature segments; the interactive map cannot show it completely.")
    return {"record": record, "sequence": dna, "annotations": annotations, "omitted_segments": omitted,
        "sequence_sha256": record["sequence_sha256"], "file_sha256": hashlib.sha256(blob).hexdigest(),
        "drawing_basis": "Only exact local feature coordinates from this file are drawn. Uncertain or external segments remain in the annotation list.",
        "example_only": False, "build_ready": False}


def construct_candidate_sequences(store, thread_id, payload):
    """Read the identities pinned by this construct, not a newer same-name batch."""
    from studio.candidates import sequence_rows
    from studio.files import parse_file
    sequences, files = {}, {}
    for identity in payload.get("candidate_identities", []):
        cid, attachment_id = identity.get("candidate_id"), identity.get("attachment_id")
        if not cid or not attachment_id or not identity.get("peptide_sha256"):
            raise ValueError("This construct lacks a verified candidate identity. Review its original evaluation before linking DNA.")
        if attachment_id not in files:
            attachment = store.attachment(thread_id, attachment_id)
            original = Path(attachment["path"])
            if not original.is_file():
                raise ValueError("The original candidate file is unavailable: " + attachment["name"])
            blob = original.read_bytes()
            expected = attachment["payload"].get("sha256")
            if not expected or hashlib.sha256(blob).hexdigest() != expected:
                raise ValueError("The original candidate file no longer matches its saved checksum. Re-import and review it first.")
            files[attachment_id] = dict(sequence_rows(parse_file(attachment["name"], blob)))
        seq = files[attachment_id].get(cid)
        if not seq or "sha256:" + hashlib.sha256(seq.encode()).hexdigest() != identity["peptide_sha256"]:
            raise ValueError("Candidate identity does not match this saved construct: " + cid)
        if cid in sequences and sequences[cid] != seq:
            raise ValueError("A candidate ID identifies different sequences in this construct: " + cid)
        sequences[cid] = seq
    return sequences


def sequence_view(store, thread_id, file_id, construct_id=None, construct_version=None):
    attachment = store.attachment(thread_id, file_id)
    if attachment["payload"].get("format") != "genbank":
        raise ValueError("Choose an annotated GenBank file for the sequence viewer.")
    path = Path(attachment["path"])
    if not path.is_file():
        raise ValueError("The original sequence file is unavailable. Upload it again.")
    blob = path.read_bytes()
    expected = attachment["payload"].get("sha256")
    if not expected or hashlib.sha256(blob).hexdigest() != expected:
        raise ValueError("The original file no longer matches its saved checksum. Upload the file again before viewing.")
    sequences = {}
    design = attachment["payload"].get("expression_design_provenance") or {}
    verified_design = None
    if construct_id:
        construct = store.item(thread_id, construct_id, version=construct_version)
        if construct["kind"] != "construct":
            raise ValueError("Candidate associations require a construct review.")
        sequences = construct_candidate_sequences(store, thread_id, construct["payload"])
    elif design.get("method") == "expression_insert_design_v2":
        # Designed files already pin a parent identity. Re-read its original file
        # instead of treating every file-only map as an unassociated upload.
        from studio.peptides import peptide_packet
        cid = design.get("parent_candidate_id")
        parent = peptide_packet(store, thread_id, design.get("parent_attachment_id"), [cid])
        row = next((row for row in parent["rows"] if row["candidate_id"] == cid), None)
        if not row or row["sequence_sha256"] != design.get("parent_sequence_sha256"):
            raise ValueError("Designed construct parent no longer matches its saved identity.")
        sequences[cid] = row["sequence"]
        verified_design = {"candidate_id": cid,
                           "parent_sequence_sha256": row["sequence_sha256"],
                           "n_terminal_fusion_scar_after_cleavage": design.get("n_terminal_fusion_scar_after_cleavage") or "",
                           "status": "designed_construct_computationally_verified_unbuilt"}
    packet = _packet(blob, attachment["name"], file_id, sequences)
    packet.update({"attachment_id": file_id, "original_file_verified": True, "reference_source": attachment["payload"].get("reference_source"),
        "download_url": f"/api/studio/threads/{thread_id}/files/{file_id}/download"})
    if verified_design:
        packet["designed_construct"] = verified_design
    return packet


def reference_sequence_view():
    directory = Path(__file__).resolve().parents[1] / "resources" / "sequence_examples"
    meta = json.loads((directory / "puc19.M77789.2.json").read_text())
    blob = (directory / "puc19.M77789.2.gb").read_bytes()
    if hashlib.sha256(blob).hexdigest() != meta["sha256"]:
        raise ValueError("The bundled reference no longer matches its source checksum.")
    packet = _packet(blob, "puc19.M77789.2.gb", "reference_puc19")
    if packet["record"]["record_id"] != meta["accession"]:
        raise ValueError("Reference accession mismatch.")
    packet.update({"example_only": True, "reference": meta, "original_file_verified": True,
        "example_notice": "Public pUC19 reference example. This is not the AMP project construct and has not been selected for production."})
    return packet
