"""Researcher-owned sequence links with deterministic provenance and review checks."""
from __future__ import annotations

import copy

from runtime.studio_store import Conflict, encode, now, uid
from studio.sequence_view import sequence_view


def sequence_checks(record, target_ids, role):
    features = {f["id"]: f for f in record["features"]}
    candidates = []
    for cid in target_ids:
        matches = record["candidate_associations"].get(cid, [])
        complete = [m for m in matches if m["match_status"] in {"complete_translation_match", "contained_in_translated_feature"}
                    and features[m["feature_id"]].get("translation_qualifier_agrees") is not False]
        if not matches:
            state, message = "needs_review", "No match found in the annotated CDS translations. This does not prove absence from unannotated DNA."
        elif not complete:
            state = "needs_review"
            message = ("The parent sequence matches a translated coding fragment. That fragment does not establish the complete protein's initiation boundary; review the fusion context."
                       if all(m["match_status"] == "translation_fragment_match"
                              and features[m["feature_id"]].get("translation_qualifier_agrees") is not False for m in matches)
                       else "Only a partial or conflicting annotated translation supports this association.")
        elif len(matches) > 1:
            state, message = "needs_review", "More than one encoded region matches. Identify the intended copy and processing boundary."
        else:
            state, message = "sequence_match", "The candidate occurs in a checked CDS translation. Mature release and terminal chemistry are not established."
        candidates.append({"candidate_id": cid, "status": state, "message": message, "match_count": len(matches),
                           "feature_ids": list(dict.fromkeys(m["feature_id"] for m in matches))})
    issues = []
    if record.get("ambiguous_bases"):
        issues.append("The DNA contains ambiguous bases; sequence identity is not fully resolved.")
    omitted = len(record.get("unresolved_features", [])) + sum(s["coordinate_status"] not in {"exact", "between_base"} or bool(s["external_reference"]) for f in features.values() for s in f["segments"])
    if omitted:
        issues.append(f"{omitted} uncertain or external annotation segments are omitted from coordinate drawings.")
    if record.get("topology") not in {"circular", "linear"}:
        issues.append("The original record does not specify topology.")
    conflicts = [f["label"] for f in features.values() if f.get("translation_qualifier_agrees") is False]
    if conflicts:
        issues.append("Supplied translation annotations disagree with the DNA for: " + "; ".join(conflicts[:5]))
    unsupported = [f["label"] for f in features.values() if f["type"] == "CDS" and f.get("location_operator") not in (None, "join")]
    if unsupported:
        issues.append("These CDS locations do not establish a joined coding sequence: " + "; ".join(unsupported[:5]))
    status = "needs_review" if issues else "reference_only" if role == "backbone_reference" else "needs_review" if role != "candidate_construct" or not candidates or any(c["status"] == "needs_review" for c in candidates) else "sequence_matches"
    return {"status": status, "candidate_checks": candidates, "annotation_issues": issues,
            "coordinate_basis": "Exact local GenBank feature segments only; 0-based end-exclusive internally.",
            "scope": "Backbone/reference DNA, not the assembled AMP construct." if role == "backbone_reference" else
                     "Researcher-supplied candidate construct for review; sequence associations are computed from annotated CDS features." if role == "candidate_construct" else
                     "File role is unconfirmed; importing DNA does not identify it as an AMP construct.",
            "remaining_checks": ["Vector and host compatibility", "Assembly junctions and intended coding boundaries", "Mature peptide release and terminal chemistry", "Experimental identity, recovery and biological performance"],
            "build_ready": False}


def link_construct_sequence(store, thread_id, item_id, *, attachment_id, role, target_candidate_ids, note, version, base_revision, client_id):
    from amp.constructs.sequence_review import construct_artifacts, draw_expression_concept
    if role not in {"candidate_construct", "backbone_reference", "unlinked"}:
        raise ValueError("Choose the sequence's role in this research.")
    if not 8 <= len(client_id) <= 100 or len(note) > 1500:
        raise ValueError("The save identifier or sequence note is too long.")
    if len(target_candidate_ids) > 8 or len(set(target_candidate_ids)) != len(target_candidate_ids):
        raise ValueError("Choose up to eight distinct candidate identities for this DNA record.")
    if role == "unlinked" and attachment_id or role != "unlinked" and not attachment_id:
        raise ValueError("A sequence link requires an original attachment; unlinking does not accept a file.")
    if role != "candidate_construct" and target_candidate_ids:
        raise ValueError("Only a candidate construct may claim intended candidate identities.")
    request = encode({"item_id": item_id, "attachment_id": attachment_id, "role": role, "target_candidate_ids": target_candidate_ids,
                      "note": note, "version": version, "base_revision": base_revision})
    replay = store.research_edit_replay(thread_id, client_id, request)
    if replay:
        return replay
    construct = store.item(thread_id, item_id)
    if construct["kind"] != "construct":
        raise ValueError("Open a saved construct review to link a sequence.")
    if construct["version"] != version or store.snapshot(thread_id)["thread"]["revision"] != base_revision:
        raise Conflict("The construct or research context changed. Your draft is preserved; reload the current review before saving.")
    payload = copy.deepcopy(construct["payload"])
    if payload.get("route") not in {"recombinant_expression", "both"}:
        raise ValueError("This review has no expression construct. Discuss the production route before linking DNA.")
    identities = payload.get("candidate_identities", [])
    available = {c["candidate_id"] for c in identities}
    if role == "candidate_construct" and (not target_candidate_ids or set(target_candidate_ids) - available):
        raise ValueError("Choose candidate IDs already identified by this saved construct.")
    if role == "unlinked" and not payload.get("sequence_record"):
        raise ValueError("This construct has no saved sequence link to remove.")
    record, expected_files = None, {}
    if role != "unlinked":
        # The browser packet checks original file integrity and this exact
        # construct's pinned candidates. Only metadata is persisted below.
        packet = sequence_view(store, thread_id, attachment_id, item_id, version)
        record = packet["record"]
        record.update({"attachment_sha256": packet["file_sha256"], "uploaded_file_checksum_verified": True})
        expected_files[attachment_id] = packet["file_sha256"]
        for identity in identities:
            attachment = store.attachment(thread_id, identity["attachment_id"])
            expected_files[attachment["id"]] = attachment["payload"]["sha256"]
    review = sequence_checks(record, target_candidate_ids, role) if record else None
    source = {"role": role, "attachment_id": attachment_id, "target_candidate_ids": target_candidate_ids,
              "note": note.strip(), "author": "researcher", "created": now(), "previous_version": version,
              "file_sha256": record.get("attachment_sha256") if record else None,
              "sequence_sha256": record.get("sequence_sha256") if record else None,
              "review_status": review["status"] if review else "unlinked", "review": review}
    validation, mapping = construct_artifacts(payload.get("backbone") or {}, payload.get("parts") or [], identities,
                                               record, payload.get("expression_concept"), sequence_role=role)
    figure_id = uid("research")
    figure = {"id": figure_id, "title": "Linked backbone reference map" if role == "backbone_reference" else "Linked candidate sequence map" if record else "Candidate-linked expression concept",
              "summary": "Original sequence coordinates; biological performance unverified" if record else "DNA link removed; no coordinates assigned",
              "payload": {"svg": mapping.pop("svg"), "alt": "Researcher-linked DNA annotation map" if record else "Candidate-linked expression architecture; no DNA positions assigned.",
                          "evidence_type": "SUPPLIED_REFERENCE_SEQUENCE" if role == "backbone_reference" else "SUPPLIED_SEQUENCE_ANNOTATION" if record else "METADATA_CONCEPT",
                          "sequence_link": source}}
    figures = [figure]
    concept_id = None
    if payload.get("expression_concept"):
        if record:
            # Keep an existing separate expression figure if available. The
            # original DNA map and the protein concept must not be conflated.
            concept_id = payload.get("expression_concept_figure_id")
            if not concept_id:
                concept_id = uid("research")
                figures.append({"id": concept_id, "title": "Proposed expression and peptide recovery", "summary": "Protein role concept; sequence assembly unverified",
                                "payload": {"svg": draw_expression_concept(payload.get("backbone") or {}, mapping), "alt": "Proposed expression and peptide-recovery roles", "evidence_type": "RESEARCHER_SELECTED_CONCEPT"}})
        else:
            concept_id = figure_id
    payload.update({"sequence_record": record, "sequence_link": source, "structural_validation": validation,
                    "circular_plasmid_map": mapping, "figure_id": figure_id, "expression_concept_figure_id": concept_id,
                    "plasmid_concept_figure_id": None, "build_ready": False,
                    "decision_status": "Researcher linked a sequence for review; no DNA build or biological performance approved" if record else "Sequence link removed; research concept retained"})
    return store.save_construct_sequence(thread_id, item_id, version, base_revision, client_id, request, payload, figures, expected_files)
