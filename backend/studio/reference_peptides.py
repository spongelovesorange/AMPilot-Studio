"""A published peptide put beside the candidates, carrying its measured numbers.

In a live diabetic-foot ulcer run the agent named pexiganan acetate as the positive
control, cited the trial it came from, and wrote a fifteen-thousand-character report
without ever putting its numbers next to the three candidates it recommended. Both are
in this product's own catalog. Pexiganan is measured: net charge 8.97, GRAVY -0.159,
HC50 18 uM, 20 MIC records across nine organisms. The three candidates were +4.51 to
+6.59 with *predicted* HC50 of 168-266 uM.

Two things follow from putting those in one table, and a researcher who does not do
biology can see neither without it: the batch sits a charge class below the peptide
that actually reached phase 3 for this indication, and the model's predicted hemolysis
is an order of magnitude kinder than the reference's measured hemolysis -- which is the
scale any predicted selectivity threshold is really being set on.

The measured side stays labelled as measured and the computed side as computed. The
numbers are pooled from public databases, so they carry the assay caveats of their
sources; they are still measurements, which a prediction is not.
"""
from __future__ import annotations

import re

LIMITATION_EN = ("Measured values are dataset-reported and pooled across laboratories: assay medium, "
                 "inoculum, red-cell source and reading rules differ between the underlying studies. "
                 "A measured value and a predicted value are not on the same scale -- read the reference "
                 "as the anchor the predictions should be judged against, not as another row of output.")
LIMITATION_ZH = ("实测值来自公开数据库汇总，各研究的培养基、接种量、红细胞来源和判读规则并不一致。"
                 "实测值和预测值不在同一尺度上——参比肽是用来校准预测的锚点，不是又一行输出。")

# A token this short is an accession fragment or a residue label, not a peptide name
# anyone would write as a control ("2", "9", "PP", "D12" all appear as catalog aliases).
# A three-character alias is real often enough to keep -- NZX is one -- but only matched
# case-sensitively, because a bare uppercase NZX in prose is a peptide and "nzx" is not.
MINIMUM_NAME = 3
CASE_SENSITIVE_BELOW = 5
GENERIC_LABELS = frozenset({
    "peptide", "peptides", "bacteriocin", "bacteriocins", "antimicrobial peptide",
    "antibacterial peptide", "antifungal peptide", "d-amino acid", "preclinical",
})


def _specific_name(name):
    return str(name or "").strip(" ()[]-").casefold() not in GENERIC_LABELS


def _service():
    from amp.datahub.search_service import get_amp_database_service
    return get_amp_database_service()


def _aliases(name):
    """Preserve mutation identity; a variant must not alias its unmodified parent."""
    groups = re.split(r"[,;](?![^\[]*\])| and ", str(name or ""))
    aliases = []
    for group in groups:
        group = group.strip(" -")
        annotated = re.fullmatch(r"(.*?)(\s*(?:\[[^\]]*\]\s*)+)", group)
        if annotated:
            suffix = annotated[2].strip()
            aliases.extend(part.strip() + " " + suffix for part in annotated[1].split("/") if part.strip())
        else:
            aliases.extend(part.strip(" -") for part in group.split("/") if part.strip(" -"))
    return [alias for alias in aliases if _specific_name(alias)]


def measured_reference_names():
    """Catalog names worth benchmarking against: named, wet-lab, with a measured MIC.

    Requiring a measured HC50 as well was too strict and cost the first real case: DLP4
    (eleven MIC records against Staphylococcus hyicus) and NZX both have measured
    activity and no HC50 in this catalog, so the run that cited them as its precedent
    got no comparison at all. A measured MIC alone still anchors the activity scale,
    which was the decisive number there -- sub-micromolar measured against 8-16 uM
    predicted. Rows with no HC50 simply leave that row of the table out.
    """
    catalog = _service()
    if not hasattr(catalog, "connect"):
        return {}
    index = {}
    with catalog.connect() as db:
        rows = db.execute("SELECT accession,name,hc50 FROM peptides "
                          "WHERE name IS NOT NULL AND name!='' AND wet=1 AND nmic>0 "
                          "ORDER BY hc50 IS NULL, nmic DESC")
        for row in rows:
            for alias in _aliases(row["name"]):
                if len(alias) >= MINIMUM_NAME and not alias.isdigit():
                    index.setdefault(alias, row["accession"])
    return index


def named_in(text, index=None):
    """Which indexed peptide names this text actually names, in order of appearance.

    An entity lookup against the catalog, not a reading of the sentence: a control line
    saying "pexiganan acetate" names a peptide the catalog holds measurements for, and
    that is a fact about the catalog. Matching is on a word boundary so "melittin" does
    not fire inside another word, and a name containing regex characters is escaped.
    """
    index = measured_reference_names() if index is None else index
    body = " ".join((" ".join(text) if isinstance(text, (list, tuple)) else str(text or "")).split())
    if not body:
        return []
    lowered = body.casefold()
    found = {}
    for alias, accession in index.items():
        if not _specific_name(alias):
            continue
        # The cheap test first: thousands of aliases against one document otherwise
        # means thousands of regex scans.
        exact = len(alias) < CASE_SENSITIVE_BELOW
        if (alias if exact else alias.casefold()) not in (body if exact else lowered):
            continue
        pattern = r"(?<![0-9A-Za-z])" + re.escape(alias) + r"(?![0-9A-Za-z-])"
        match = next((candidate for candidate in re.finditer(pattern, body, 0 if exact else re.IGNORECASE)
                      if not ("[" not in alias and re.match(r"\s*\[", body[candidate.end():]))
                      and not re.match(r"\s*\(\s*\d+\s*[-–]\s*\d+\s*\)", body[candidate.end():])), None)
        if match and accession not in found:
            # The text as the author wrote it, not the index key: the receipt and the
            # table then quote what is actually in the document.
            found[accession] = (match.start(), match.group(0))
    return [{"internal_id": accession, "named_as": written}
            for accession, (_, written) in sorted(found.items(), key=lambda item: item[1][0])]


def by_id(internal_id):
    return _service().get_record(internal_id, include_sequence=True)


def resolve(query):
    """A name, an alias or a sequence to one catalog record, or the choices if unclear."""
    text = " ".join(str(query or "").split())
    if not text:
        raise ValueError("Name the published peptide to compare against, or give its sequence.")
    catalog = _service()
    if re.fullmatch(r"[ACDEFGHIKLMNPQRSTVWYacdefghiklmnpqrstvwy]{5,}", text):
        found = catalog.sequence_search(text, mode="exact", limit=3)
        if found["matches"]:
            return catalog.get_record(found["matches"][0]["internal_id"], include_sequence=True), []
        near = catalog.sequence_search(text, identity_threshold=.8, limit=3)["matches"]
        raise ValueError("No catalog record has that exact sequence." + (
            " Closest by identity: " + ", ".join(f"{m['name']} ({m['identity_percent']}%, {m['internal_id']})"
                                                 for m in near) + "." if near else
            " A peptide the catalog does not hold can still be described in the report body, but no "
            "measured numbers exist here to put beside the candidates."))
    exact = [{"internal_id": accession, "named_as": alias} for alias, accession in measured_reference_names().items()
             if alias.casefold() == text.casefold()]
    if exact:
        return catalog.get_record(exact[0]["internal_id"], include_sequence=True), []
    hits = catalog.search(q=text, page_size=6)["records"]
    if not hits:
        raise ValueError("The catalog holds no peptide under that name. Check the spelling, give its sequence, "
                         "or describe it in the report body as an unevaluated published reference.")
    if len(hits) > 1:
        return None, [{"internal_id": h["internal_id"], "name": h["name"], "length": h["length"],
                       "has_mic_data": h["availability"]["has_mic_data"],
                       "has_toxicity_data": h["availability"]["has_toxicity_data"]} for h in hits]
    return catalog.get_record(hits[0]["internal_id"], include_sequence=True), []


def profile(record, named_as=""):
    """The reference on the candidates' own axes, measured and computed kept apart."""
    from amp.analysis.candidate_evidence_dossier import average_mass, monoisotopic_mass
    from amp.analysis.deterministic_profile import build_sequence_review_profiles
    sequence = record.get("canonical_sequence") or ""
    profiles = build_sequence_review_profiles(sequence) if sequence else {}
    exact = profiles.get("deterministic_profile") or {}
    rule = profiles.get("rule_computed_profile") or {}
    value = lambda key: (rule.get(key) or {}).get("value")
    mic = [row for row in record.get("bioactivity") or [] if row.get("endpoint") == "MIC" and row.get("value")]
    mic.sort(key=lambda row: row["value"])
    catalogued = record.get("catalog") or {}
    return {
        "schema": "studio_reference_peptide_v1",
        "internal_id": record.get("internal_id"),
        "name": record.get("name"),
        "named_as": named_as or record.get("name"),
        "aliases": record.get("aliases") or [],
        "sequence": sequence,
        "modifications": record.get("modifications") or [],
        "complete_molecular_form": (record.get("sequence_properties") or {}).get("complete_molecular_form"),
        "computed": {"length": exact.get("sequence_length"), "net_charge_ph7_4": value("estimated_net_charge_at_ph"),
                     "gravy": value("gravy"), "aliphatic_index": value("aliphatic_index"),
                     "boman_index": value("boman_index"),
                     # From the elemental formula, the way the candidates path reports it.
                     # rule_computed_profile carries the legacy model feature, which is one
                     # water heavier than the peptide: melittin read 2865.48 against 2847.45.
                     "molecular_weight": round(average_mass(sequence), 2) if sequence else None,
                     "monoisotopic_mass": round(monoisotopic_mass(sequence), 3) if sequence else None,
                     "cys_count": exact.get("cys_count"), "lys_arg_count": exact.get("lys_arg_count"),
                     "basis": "calculated_from_sequence"},
        "measured": {"lowest_mic_um": catalogued.get("min_mic"), "lowest_mic_organism": catalogued.get("min_org"),
                     "mic_records": catalogued.get("nmic"), "organisms_tested": catalogued.get("norg"),
                     "hc50_um": catalogued.get("hc50"), "therapeutic_index": catalogued.get("ti"),
                     "wet_lab_measured": bool(catalogued.get("wet")),
                     "per_organism_mic_um": [{"organism": row.get("target_organism"), "strain": row.get("strain") or "",
                                              "value_um": row.get("value"), "censor": row.get("censor") or ""}
                                             for row in mic[:8]],
                     "basis": "dataset_reported_measurement"},
        "sources": [row for row in (record.get("source_attribution") or [])[:6]],
        "evidence_id": record.get("evidence_id"),
        "limitation_en": LIMITATION_EN, "limitation_zh": LIMITATION_ZH,
    }


def reference_items(snapshot):
    return [item for item in snapshot.get("research_items", []) if item.get("kind") == "reference"]
