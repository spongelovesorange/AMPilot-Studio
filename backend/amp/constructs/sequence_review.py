"""Traceable construct drawings: explicit architecture, or an actual GenBank record.

No coding sequence is invented. Public library fingerprints alone cannot supply
feature coordinates. Raw DNA and peptide strings are consumed locally only.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import textwrap
from html import escape


# The Saccharomyces MFalpha1 prepro leader every pPICZalpha-family vector carries. The
# signal is matched by its own start, because the pro region's last residues vary between
# vectors: pPICZalphaH6E ends ...VSLEKR where the textbook sequence ends ...VSLDKR.
ALPHA_FACTOR_SIGNAL = "MRFPSIFTAVLFAASSALA"
# Kex2 cleaves C-terminal to Lys-Arg; the Glu-Ala repeats after it are Ste13's substrate.
KEX2_STE13_JUNCTION = re.compile(r"KR((?:EA)+)")
# Forms actually sequenced off secreted product when Ste13 did not finish: recombinant
# beta-lactoglobulin came off as EAEA-, AEA- and EA- extended, and an anti-CD33 scFv
# retained EAEA. They are reported as observed forms, not derived from a mechanism.
OBSERVED_PARTIAL_FORMS = ("EAEA", "AEA", "EA")


def secretion_leader_processing(translated):
    """What this record's own leader does to the N-terminus of whatever follows it.

    Read off the translation, not assumed: the alpha-factor prepro leader is recognised by
    its signal peptide, and the Kex2/Ste13 junction by the Glu-Ala repeats after the Lys-Arg.

    This is the difference between the peptide that was designed and the molecule that comes
    out of the fermenter, and it is invisible in a plasmid map. The catalog's own record for
    recombinant NZ2114 is 42 residues -- the designed 40-mer with KR still on the front.
    """
    text = str(translated or "")
    if not text.startswith(ALPHA_FACTOR_SIGNAL):
        return None
    junction = KEX2_STE13_JUNCTION.search(text)
    if junction:
        spacer = junction.group(1)
        after = text[junction.end():]
    else:
        # Cloned flush with the Kex2 site, which is the way to get an exact N-terminus.
        # The leader's own length locates it: 19-residue signal plus a 66-residue pro
        # region, so the Lys-Arg sits near residue 85 rather than just anywhere.
        spacer = ""
        site = max((text.rfind("KR", 70, 100), -1))
        after = text[site + 2:] if site >= 0 else ""
    result = {
        "leader": "Saccharomyces alpha-factor prepro secretion leader, identified by its signal peptide in this record's own translation",
        "kex2_cleaves_after": "KR (Lys-Arg), in the late Golgi",
        "ste13_spacer_present": spacer or None,
        "first_residue_after_kex2": (spacer or after)[:1] or None,
        "cloned_flush_with_the_kex2_site": not spacer and bool(after),
        "mature_start_if_fully_processed": after[:12] or None,
        "possible_n_terminal_extensions": [form for form in OBSERVED_PARTIAL_FORMS if spacer.endswith(form) or form.endswith(spacer)] if spacer else [],
        "why_it_matters": ("Kex2 leaves the Glu-Ala spacer on the secreted product and Ste13 has to remove it. "
                           "Ste13 processing is often incomplete, so the purified molecule can carry extra "
                           "N-terminal residues and is then not the sequence that was designed."),
        "how_to_get_an_exact_n_terminus": ("Clone flush with the Kex2 site so the insert's own first residue follows "
                                           "Lys-Arg directly (XhoI in the pPICZalpha family), or remove the Ste13 "
                                           "spacer from the leader."),
        "p1_prime_residue_is_a_variable": ("The residue immediately after Lys-Arg measurably changes cleavage and titre, "
                                           "in a direction that is substrate-specific: a specificity study found some bulky "
                                           "P1' side chains cleave poorly, while changing P1' to Phe raised one antimicrobial "
                                           "peptide's titre from 2.39 to 4.81 g/L. Test it; this does not predict which way."),
        "basis": "derived from this record's own recomputed CDS translation",
        "not_established": ["cleavage efficiency", "the actual mature N-terminus of your product",
                            "expression yield", "whether Ste13 finishes on your construct"],
    }
    return result


def read_genbank_record(text, candidate_sequences, attachment_id, filename):
    from Bio import SeqIO
    from Bio.SeqFeature import ExactPosition
    try:
        records = list(SeqIO.parse(io.StringIO(text), "genbank"))
    except Exception as exc:
        raise ValueError("The construct file could not be parsed as GenBank.") from exc
    if len(records) != 1:
        raise ValueError("Use one GenBank sequence record per construct preview.")
    record = records[0]
    try:
        dna = str(record.seq).upper()
    except Exception as exc:
        raise ValueError("The GenBank record has no complete DNA sequence.") from exc
    if not dna or set(dna) - set("ACGTRYSWKMBDHVN"):
        raise ValueError("The GenBank record must contain a nucleotide sequence.")
    digest = hashlib.sha256(dna.encode()).hexdigest()
    features = []
    unresolved_features = []
    associations = {cid: [] for cid in candidate_sequences}
    for index, feature in enumerate(record.features):
        if feature.location is None:
            unresolved_features.append({"feature_index":index + 1,"type":feature.type,"status":"unresolved_coordinate","note":"The feature location could not be parsed; it is omitted from the coordinate drawing."})
            continue
        segments = []
        for part in feature.location.parts:
            try:
                start, end = int(part.start), int(part.end)
            except (TypeError, ValueError) as exc:
                raise ValueError("A GenBank feature has unresolved positions. Correct its annotation or omit that feature before creating a coordinate map.") from exc
            if not part.ref and (start < 0 or end > len(dna) or start > end):
                raise ValueError("A GenBank feature lies outside the supplied sequence coordinates.")
            segments.append({"start_bp": start, "end_bp": end, "strand": part.strand,
                "coordinate_status": "between_base" if start == end else "exact" if isinstance(part.start, ExactPosition) and isinstance(part.end, ExactPosition) else "fuzzy",
                "external_reference": part.ref})
        label_source = next((key for key in ("label", "gene", "product", "locus_tag", "note") if feature.qualifiers.get(key)), None)
        label = str(feature.qualifiers[label_source][0]) if label_source else feature.type
        row = {"id": f"feature-{index + 1}", "label": label, "label_source": label_source or "feature_type", "type": feature.type,
            "slot": feature.type, "segments": segments, "strand": feature.location.strand,
            "spliced_length_bp": sum(s["end_bp"]-s["start_bp"] for s in segments),
            "location": str(feature.location), "location_operator": getattr(feature.location, "operator", None),
            "source": filename, "candidate_matches": []}
        if feature.type == "CDS":
            row["translation_status"] = "not_checked"
            try:
                if getattr(feature.location, "operator", None) not in (None, "join"):
                    row["cds_integrity_notes"] = ["The location operator does not establish a contiguous CDS; no joined translation or candidate match is asserted."]
                    raise ValueError("Non-join compound CDS")
                if any(s["coordinate_status"] == "between_base" for s in segments):
                    row["cds_integrity_notes"] = ["A between-base site is not a coding interval."]
                    raise ValueError("Between-base CDS")
                if any(s["external_reference"] for s in segments):
                    row["remote_feature_status"] = "remote_feature_unresolved"
                    raise ValueError("Remote feature sequence is unavailable")
                offset = int(feature.qualifiers.get("codon_start", [1])[0]) - 1
                table = int(feature.qualifiers.get("transl_table", [1])[0])
                if offset not in (0, 1, 2):
                    raise ValueError("Invalid codon start")
                coding = feature.extract(record.seq)[offset:]
                raw_translation = str(coding[:len(coding) // 3 * 3].translate(table=table))
                integrity_notes = []
                if offset: integrity_notes.append("Non-zero CDS frame offset; mature boundary completeness needs review")
                if feature.location.strand not in (-1, 1): integrity_notes.append("Feature direction or compound strand is unresolved")
                if any(s["coordinate_status"] != "exact" for s in segments): integrity_notes.append("Fuzzy CDS boundary")
                if len(coding) % 3: integrity_notes.append("Partial terminal codon")
                if "pseudo" in feature.qualifiers or "pseudogene" in feature.qualifiers: integrity_notes.append("Pseudogene annotation")
                if feature.qualifiers.get("transl_except"): integrity_notes.append("Translation exception needs review")
                if "*" in raw_translation.rstrip("*"): integrity_notes.append("Internal stop codon")
                try:
                    validated_translation = str(coding.translate(table=table, cds=True))
                    # cds=True verifies start/terminal stop/reading frame and
                    # interprets alternative bacterial initiation as methionine.
                    coding_validated = not integrity_notes
                except Exception:
                    validated_translation = ""
                    coding_validated = False
                    integrity_notes.append("Complete-CDS start, stop or reading-frame check did not pass")
                supplied_translation = (str(feature.qualifiers["translation"][0]).replace(" ", "").rstrip("*")
                                        if feature.qualifiers.get("translation") else None)
                raw_peptide = raw_translation.split("*", 1)[0]
                if (coding_validated and supplied_translation == raw_peptide
                        and validated_translation != raw_peptide
                        and validated_translation[1:] == raw_peptide[1:]):
                    # An insert can be a segment of a fusion, not an independently
                    # initiated CDS. CTG encodes Leu there, whereas cds=True turns
                    # an alternative initiation codon into Met. Preserve the
                    # annotation-supported translation, without claiming that
                    # this feature establishes the full protein's start boundary.
                    coding_validated = False
                    integrity_notes.append("Annotated translation uses an internal coding residue at the first codon; full CDS initiation context requires review")
                translated = validated_translation if coding_validated else raw_peptide
                positions = list(feature.location)[offset:]
                row["translation_status"] = "complete_cds_translation_checked" if coding_validated else "translation_fragment_only"
                row["cds_integrity_notes"] = integrity_notes
                row["encoded_function"] = "Sequence-level translation check only; expression and mature peptide recovery are not demonstrated."
                row["translation_table"] = table
                row["partial_terminal_codon"] = bool(len(coding) % 3)
                row["translation_qualifier_agrees"] = supplied_translation == translated if supplied_translation is not None else None
                for cid, peptide in candidate_sequences.items():
                    start = translated.find(peptide)
                    while start >= 0:
                        locations = positions[start * 3:(start + len(peptide)) * 3]
                        spans = []
                        for pos in locations:
                            if spans and pos == spans[-1]["last_bp"] + (1 if feature.location.strand == 1 else -1):
                                spans[-1]["last_bp"] = pos
                            else:
                                spans.append({"first_bp": pos, "last_bp": pos})
                        match = {"candidate_id": cid, "feature_id": row["id"], "amino_acid_start_1based": start + 1,
                            "amino_acid_end_1based": start + len(peptide), "mature_length_aa": len(peptide),
                            "coding_segments": [{"start_bp": min(s.values()), "end_bp": max(s.values()) + 1} for s in spans],
                            "match_status": ("complete_translation_match" if translated == peptide else "contained_in_translated_feature") if coding_validated else "translation_fragment_match",
                            "upstream_residues": start, "downstream_residues": len(translated) - start - len(peptide),
                            "mature_processing": "Not established by a DNA translation match; cleavage and terminal chemistry need separate review."}
                        associations[cid].append(match)
                        row["candidate_matches"].append(match)
                        start = translated.find(peptide, start + 1)
                processing = secretion_leader_processing(translated)
                if processing:
                    row["secretion_leader_processing"] = processing
            except Exception:
                row["translation_status"] = "unavailable_from_this_feature"
        features.append(row)
    return {"record_id": record.id, "name": record.name, "description": record.description,
        "length_bp": len(dna), "topology": record.annotations.get("topology", "unspecified"),
        "sequence_sha256": "sha256:" + digest, "sequence_status": "loaded_from_original_attachment",
        "ambiguous_bases": bool(set(dna) - set("ACGT")), "attachment_id": attachment_id, "filename": filename,
        "coordinate_system": "0-based, end-exclusive; feature strand comes from the GenBank record",
        "features": features, "unresolved_features": unresolved_features, "candidate_associations": associations,
        "provenance": "Biopython parsed the original local GenBank file; CDS translations were recomputed from its DNA.",
        "limitations": ["Annotation and coordinate parsing does not establish assembly correctness or biological function.", "Candidate matches identify encoded amino-acid regions, not demonstrated release of the mature peptide."]}


def construct_artifacts(backbone, parts, identities, sequence_record=None, expression_concept=None, sequence_role=None):
    required = {"promoter", "rbs", "insert", "terminator"}
    named_slots = {p["slot"] for p in parts if p.get("documentation_status") not in {"unselected", "placeholder"}}
    missing = sorted(required - named_slots)
    candidates = [{**identity, "mature_coding_span_bp": 3 * identity["mature_length_aa"] if identity.get("mature_length_aa") else None,
        "coding_span_basis": "3 bases per mature residue; not a designed CDS, start/stop/fusion are not specified"} for identity in identities]
    modules = [{"id": p["part_id"], "label": p["name"], "slot": p["slot"], "source": p.get("source"),
        "source_url": p.get("source_url"), "status": "unselected" if p.get("documentation_status") in {"unselected", "placeholder"} else "library_metadata_selected",
        "reported_length_bp": p.get("length_bp"), "sequence_hash": p.get("sequence_hash"), "direction": "unknown"} for p in parts]
    if candidates and not any(m["slot"] == "insert" for m in modules):
        modules.append({"id": "CANDIDATE-INSERT", "label": "Candidate-dependent mature peptide", "slot": "insert", "status": "candidate_identity_linked", "direction": "unknown"})
    issues = []
    if backbone.get("backbone_id") == "UNSELECTED":
        issues.append({"severity": "review", "message": "No backbone is selected. Ask for the researcher's existing vector or a public accession before detailed construct design."})
    if not sequence_record:
        issues.append({"severity": "review", "message": "No complete construct DNA record is loaded. Base-pair coordinates, part directions, assembly sequence and sequence hash are unavailable."})
    if any(c.get("identity_status") != "matched_original_candidate_file" for c in candidates):
        issues.append({"severity": "review", "message": "Some candidate identities are unresolved; labels alone do not identify a mature peptide."})
    coordinates = [{"feature_id": f["id"], "type": f["type"], "segments": f["segments"]} for f in (sequence_record or {}).get("features", [])]
    validation = {"status": "sequence_record_review" if sequence_record else "architecture_only", "build_ready": False,
        "construct_hash": (sequence_record or {}).get("sequence_sha256"), "total_length_bp": (sequence_record or {}).get("length_bp"),
        "coordinates": coordinates, "coordinate_system": (sequence_record or {}).get("coordinate_system", "unavailable"),
        "missing_selected_slots": missing, "candidate_identities": candidates,
        "deterministic_checks": [{"check": "library role coverage", "status": "metadata_present" if not missing else "selection_incomplete"},
            {"check": "sequence coordinates", "status": "parsed_from_supplied_record" if sequence_record else "not_available"},
            {"check": "candidate translation association", "status": "see_candidate_associations" if sequence_record else "not_available"},
            {"check": "assembly junctions and biological readiness", "status": "not_validated"}],
        "issues": issues, "not_claimed": ["assembly correctness", "biological activity", "expression yield", "host compatibility", "mature peptide recovery", "toxicity", "formulation compatibility"]}
    features = [f for f in (sequence_record or {}).get("features", []) if f["type"] != "source"]
    map_data = {"name": (sequence_record or {}).get("name") or "Candidate-linked expression architecture",
        "status": "supplied_sequence_coordinates" if sequence_record else "architecture_only",
        "length_bp": (sequence_record or {}).get("length_bp"), "topology": (sequence_record or {}).get("topology", "unspecified"),
        "coordinate_system": validation["coordinate_system"], "arcs": features, "modules": modules,
        "candidate_identities": candidates, "candidate_insert_ids": [c["candidate_id"] for c in candidates],
        "expression_concept": expression_concept,
        "candidate_associations": (sequence_record or {}).get("candidate_associations", {}),
        "sequence_record_id": (sequence_record or {}).get("record_id"), "version": "draft-2",
        "sequence_role": sequence_role,
        "policy": "Exact feature positions only when parsed from an actual DNA record. Architecture roles have no invented coordinates or orientations."}
    map_data["svg"] = draw_construct(backbone, map_data)
    return validation, map_data


def _text(x, y, text, size=13, color="#555866", weight=400, anchor="start"):
    return f'<text x="{x}" y="{y}" font-family="Arial,sans-serif" font-size="{size}" fill="{color}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(text))}</text>'


def _annotation_lanes(features):
    """Assign complete features to non-overlapping tracks using exact intervals."""
    occupied, assigned = [], []
    for feature in features:
        segments = [(s["start_bp"], s["end_bp"]) for s in feature.get("segments", [])
                    if s.get("coordinate_status") == "exact" and not s.get("external_reference")]
        lane = next((i for i, intervals in enumerate(occupied)
                     if not any(start < old_end and old_start < end for start, end in segments for old_start, old_end in intervals)), len(occupied))
        if lane == len(occupied):
            occupied.append([])
        occupied[lane].extend(segments)
        assigned.append(lane)
    return assigned, len(occupied)


def draw_construct(backbone, data):
    exact = data["status"] == "supplied_sequence_coordinates"
    if not exact and data.get("expression_concept"):
        return draw_expression_concept(backbone,data)
    circular = exact and data.get("topology") == "circular"
    features = data["arcs"][:32] if exact else data["modules"]
    lanes, lane_count = _annotation_lanes(features) if circular else ([], 0)
    # Keep crowded maps legible without squeezing or moving DNA coordinates.
    # The fallback unwraps the circular record at its original origin.
    crowded_circle = circular and lane_count > 5
    circular = circular and not crowded_circle
    identities = data["candidate_identities"]
    base = max(560, 140 + len(features) * 68) + (36 if crowded_circle else 0)
    height = base + 60 + len(identities) * 45
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" role="img" aria-label="Candidate-linked construct review">', f'<rect width="960" height="{height}" rx="18" fill="#faf9fd"/>',
        _text(32, 42, ("Backbone reference · annotated DNA" if data.get("sequence_role") == "backbone_reference" else "Supplied DNA · annotated feature map") if exact else "Expression idea · candidate-linked architecture", 23, "#242332", 700),
        _text(32, 68, f'{data["sequence_record_id"]} · {data["length_bp"]} bp · {data["topology"]}' if exact else "No complete DNA record · sequence and junctions unverified · not to scale", 12)]
    palette = ["#7160ca", "#318b8c", "#b47936", "#5978b8", "#ba6885", "#6f9674"]
    if circular:
        for lane in range(max(1, lane_count)):
            out.append(f'<circle cx="235" cy="280" r="{135 + 15 * lane}" fill="none" stroke="#e7e2f1" stroke-width="{20 if lane_count <= 1 else 11}"/>')
    elif not exact:
        out += ['<circle cx="235" cy="280" r="135" fill="none" stroke="#d9d3e4" stroke-width="2" stroke-dasharray="6 7"/>',
            _text(235, 251, "DNA layout not determined", 16, "#242332", 600, "middle"),
            _text(235, 280, "No base-pair coordinates", 12, anchor="middle"), _text(235, 303, "No assigned feature directions", 12, anchor="middle")]
    for index, feature in enumerate(features):
        color = palette[index % len(palette)]
        y = 127 + index * 68
        if exact:
            locations = []
            for segment in feature["segments"]:
                if segment.get("external_reference"):
                    locations.append("Remote location unresolved")
                    continue
                if segment.get("coordinate_status") == "between_base":
                    position = segment["start_bp"]
                    following = 1 if position == data["length_bp"] and data.get("topology") == "circular" else position + 1
                    locations.append(f"Between bases {position}^{following}; no interval drawn")
                    continue
                if segment.get("coordinate_status") != "exact":
                    locations.append("Uncertain boundary; not drawn")
                    continue
                start, end, strand = segment["start_bp"], segment["end_bp"], segment["strand"]
                direction = "+" if strand == 1 else "−" if strand == -1 else "?"
                locations.append(f'{start + 1}–{end} ({direction})' + (" ~" if segment["coordinate_status"] != "exact" else ""))
                if circular:
                    radius = 135 + 15 * lanes[index]
                    point = lambda angle: (235 + radius * math.cos(math.radians(angle)), 280 + radius * math.sin(math.radians(angle)))
                    a, b = -90 + 360 * start / data["length_bp"], -90 + 360 * end / data["length_bp"]
                    for lo, hi in [(a, min(b, a + 179.9)), (a + 179.9, b)] if b - a >= 359.9 else [(a, b)]:
                        if hi <= lo: continue
                        p, q = point(lo), point(hi)
                        out.append(f'<path d="M{p[0]:.2f},{p[1]:.2f} A{radius},{radius} 0 {int(hi-lo>180)},1 {q[0]:.2f},{q[1]:.2f}" fill="none" stroke="{color}" stroke-width="{16 if lane_count == 1 else 9}"/>')
                    if strand in (-1, 1):
                        angle = b if strand == 1 else a
                        x, yy = point(angle)
                        out.append(f'<path d="M-11,-6 L0,0 L-11,6 Z" fill="{color}" stroke="#faf9fd" stroke-width="1.5" transform="translate({x:.2f},{yy:.2f}) rotate({angle + (90 if strand == 1 else -90):.2f})"/>')
                else:
                    x = 45 + 345 * start / data["length_bp"]
                    width = max(1, 345 * (end-start) / data["length_bp"])
                    out.append(f'<rect x="{x:.2f}" y="{y-8}" width="{width:.2f}" height="12" fill="{color}"/>')
                    if strand in (-1, 1):
                        tip = x + width if strand == 1 else x
                        out.append(f'<path d="M-8,-5 L0,0 L-8,5 Z" fill="{color}" stroke="#faf9fd" stroke-width="1" transform="translate({tip:.2f},{y-2}) rotate({0 if strand == 1 else 180})"/>')
            detail = "; ".join(locations)
        else:
            detail = feature["status"].replace("_", " ")
        out += [f'<circle cx="465" cy="{y-4}" r="5" fill="{color}"/>', _text(481, y, f'{index+1}. {feature.get("slot", feature.get("type", "Feature"))}', 12, "#242332", 600)]
        for line_index, line in enumerate(textwrap.wrap(feature["label"], width=59)[:2]):
            out.append(_text(481, y + 17 + line_index * 14, line, 11))
        out.append(_text(481, y + 46, detail[:76], 10))
    if circular:
        out += [_text(235, 269, f'{data["length_bp"]} bp', 22, "#242332", 700, "middle"), _text(235, 295, "Feature spans follow coordinates", 11, anchor="middle")]
        if lane_count > 1:
            out.append(_text(235, 508, "Overlapping annotations use separate rings", 11, anchor="middle"))
    elif exact:
        out.append(_text(45, 99, "Circular record · unwrapped at base 1" if crowded_circle else "Coordinate tracks · topology: " + data.get("topology", "unspecified"), 11))
        if crowded_circle:
            out.append(_text(32, base - 34, "Dense overlapping annotations use separate coordinate tracks; the DNA remains circular.", 11))
    if exact and len(data["arcs"]) > len(features):
        out.append(_text(32, base - 15, f'First {len(features)} of {len(data["arcs"])} features shown; complete annotations are in the saved review.', 11))
    if identities:
        out.append(_text(32, base + 8, "Mature peptide identity", 15, "#242332", 600))
    for i, identity in enumerate(identities):
        y = base + 33 + i * 45
        length = identity.get("mature_length_aa")
        summary = f'{identity["candidate_id"]} · {length} residues · {length * 3} bp mature coding span (CDS not designed)' if length else f'{identity["candidate_id"]} · identity unresolved'
        out.append(_text(32, y, summary, 12, "#3f384e", 600))
        matches = data.get("candidate_associations", {}).get(identity["candidate_id"], [])
        note = f'{len(matches)} translated feature match(es); mature release/chemistry still need review' if exact else "Linked to original candidate file; codons, fusion and processing remain undecided" if length else "An ID alone does not establish sequence identity"
        out.append(_text(32, y + 17, note, 10))
    out.append(_text(32, height - 12, "Research concept · no claim of build readiness, expression yield, mature peptide recovery or biological activity", 11))
    out.append("</svg>")
    return "".join(out)


def draw_expression_concept(backbone, data):
    """Role and processing diagram, never a substitute for DNA coordinates."""
    concept=data['expression_concept']
    identities=[c for c in data['candidate_identities'] if c['candidate_id'] in concept['candidate_ids']]
    order=concept['proposed_role_order']
    height=874+len(identities)*29
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 {height}" role="img" aria-label="Proposed expression cassette, fusion precursor and mature peptide recovery">',
        f'<rect width="960" height="{height}" rx="18" fill="#faf9fd"/>',
        '<defs><marker id="expression-arrow" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 Z" fill="#9891a8"/></marker></defs>',
        _text(38,47,'Expression & peptide recovery · proposed concept',25,'#242332',700),
        _text(38,76,'Researcher-selected roles · exact DNA, expression and cleavage remain unverified',12),
        _text(38,115,'01',12,'#7160ca',700),_text(72,115,'Proposed expression cassette',17,'#242332',600)]
    cassette=[('Promoter','to select'),('Translation initiation','to select'),('Fusion coding region','role design below'),('Termination','to select')]
    for i,(title,subtitle) in enumerate(cassette):
        x=38+i*225
        out.append(f'<rect x="{x}" y="136" width="205" height="62" rx="8" fill="#f1eef7" stroke="#ded7eb"/>')
        out += [_text(x+14,162,title,12,'#423a55',600),_text(x+14,182,subtitle,11)]
        if i<3:out.append(f'<path d="M{x+207},167 H{x+223}" stroke="#9891a8" fill="none" marker-end="url(#expression-arrow)"/>')
    vector=backbone.get('name') if backbone.get('backbone_id')!='UNSELECTED' else 'Backbone not selected'
    for i,line in enumerate(textwrap.wrap('Vector reference: '+str(vector or 'Backbone not selected')+'. Cassette boxes show roles, not sequence positions or lengths.',width=131)[:2]):
        out.append(_text(38,222+i*16,line,11))
    out += [_text(38,275,'02',12,'#7160ca',700),_text(72,275,'Proposed fusion precursor · protein order N → C',17,'#242332',600),
        _text(72,299,'One separate precursor per AMP candidate; candidates are not concatenated.',12)]
    colors={'affinity_tag':('#eae4fb','#62519d'),'fusion_partner':('#e1efee','#367c7a'),'mature_peptide':('#f8ecd8','#9b722e')}
    widths={'affinity_tag':170,'fusion_partner':265,'mature_peptide':365}
    total=sum(widths[role] for role in order)+18*(len(order)-1)
    x=(960-total)/2
    product_center=None
    for role in order:
        width=widths[role];fill,color=colors[role]
        label=concept.get(role) if role!='mature_peptide' else 'Mature AMP candidate'
        out.append(f'<rect x="{x}" y="324" width="{width}" height="96" rx="11" fill="{fill}" stroke="{color}" stroke-opacity=".35"/>')
        out.append(_text(x+width/2,350,role.replace('_',' ').title(),11,color,500,'middle'))
        for i,line in enumerate(textwrap.wrap(str(label),width=max(12,int(width/10)))[:2]):
            out.append(_text(x+width/2,375+i*20,line,18,color,650,'middle'))
        if role=='mature_peptide':
            product_center=x+width/2
            out.append(_text(x+width/2,407,f'{len(identities)} independently linked candidate'+('s' if len(identities)!=1 else ''),10,color,400,'middle'))
        if role!=order[-1]:out.append(f'<path d="M{x+width+2},372 H{x+width+16}" stroke="#9891a8" fill="none" marker-end="url(#expression-arrow)"/>')
        x+=width+18
    out += ['<path d="M480,431 V458" stroke="#9891a8" fill="none" marker-end="url(#expression-arrow)"/>',
        _text(38,481,'03',12,'#7160ca',700),_text(72,481,'Release & recovery to investigate',17,'#242332',600),
        '<rect x="72" y="501" width="816" height="91" rx="10" fill="#ffffff" stroke="#ded7eb"/>']
    release_lines=textwrap.wrap(concept['release_strategy'],width=104)
    for i,line in enumerate(release_lines[:3]):out.append(_text(91,525+i*20,line,13,'#423a55',500))
    if len(release_lines)>3:out.append(_text(91,581,'Full strategy is retained in the saved review.',10))
    out += ['<path d="M480,594 V615 M480,615 H254 V637 M480,615 H708 V637" fill="none" stroke="#9891a8" marker-end="url(#expression-arrow)"/>',
        '<rect x="72" y="645" width="365" height="81" rx="10" fill="#edf1f4" stroke="#dce1e6"/>',
        '<rect x="523" y="645" width="365" height="81" rx="10" fill="#f8ecd8" stroke="#e4d1ad"/>',
        _text(91,672,'Tag / fusion-containing fraction',15,'#51616e',600),_text(91,696,'Separation and carryover need review',11,'#51616e'),
        _text(542,672,'Intended mature AMP',15,'#9b722e',600),_text(542,696,'Release and identity are goals to verify',11,'#9b722e')]
    product_goal=concept.get('product_goal') or 'Verify mature boundaries, terminal chemistry, identity and peptide recovery.'
    for i,line in enumerate(textwrap.wrap(product_goal,width=130)[:2]):out.append(_text(38,754+i*17,line,11))
    for i,identity in enumerate(identities):
        y=808+i*29
        out += [_text(38,y,identity['candidate_id'],12,'#423a55',600),
            _text(287,y,str(identity.get('mature_length_aa') or '?')+' mature residues',12),
            _text(495,y,'Original candidate file linked · no designed CDS',11)]
    bottom=height-48
    out += [f'<path d="M38,{bottom-15} H922" stroke="#e1dce9"/>',
        _text(38,bottom,'Choice trace: '+str(concept.get('decision_id') or concept.get('source_message_id') or 'Unlinked'),10),
        _text(38,bottom+20,'Proposed role order only · no DNA coordinates, codon sequence, demonstrated cleavage or build-readiness claim',10),'</svg>']
    return ''.join(out)
