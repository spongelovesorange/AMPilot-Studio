"""Assemble every already-computed descriptor into one comparable, labelled profile.

The evaluation computes roughly sixty descriptors per candidate -- exact composition,
three hydropathy scales with their helical and sheet moments, aliphatic and Boman-like
indices, secondary-structure propensity, protease-site maps, extinction coefficients,
aggregation and solubility descriptors, database neighbours -- and then showed six of
them. A shortlist therefore came down to predicted MIC, which is the weakest number in
the set: MIC is assay-dependent (medium, inoculum, plate material, reading rule), so
values are not comparable across labs and a model trained on pooled literature MICs
inherits that scatter.

Nothing here computes new biology. It reads what the dossier already holds, groups it
the way a researcher decides with, and labels each number by what kind of number it is,
so an exact mass is never weighed against a predicted endpoint as if they were alike.
"""
from __future__ import annotations

import math

# How a number was obtained, which governs how much weight it can carry.
MEASURED = "measured"              # the researcher's own reviewed wetlab reading
# A published reading on a DIFFERENT, related molecule. Real measurement, wrong
# subject: it must never be collapsed into MEASURED, or "a neighbour was measured"
# starts being reported as "this candidate was measured".
NEIGHBOUR_MEASURED = "measured_on_a_related_peptide"
EXACT = "exact"                    # counted from the sequence; no method choice
CALCULATED = "calculated"          # standard formula, stated method and assumptions
HEURISTIC = "heuristic"            # rule of thumb, useful for contrast only
PREDICTED = "predicted"            # model output, carries the model's validation state

# A real reading outranks every computed number, and a prediction ranks last.
BASIS_ORDER = {MEASURED: 0, NEIGHBOUR_MEASURED: 1, EXACT: 2, CALCULATED: 3, HEURISTIC: 4, PREDICTED: 5}


def _finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _unwrap(section, key):
    entry = (section or {}).get(key)
    if isinstance(entry, dict) and "value" in entry:
        return entry["value"]
    return entry


def _round(value, digits=3):
    return round(float(value), digits) if _finite(value) else None


from amp.tools.sequence_utils import PI_SEARCH_CEILING


def metric(name, value, *, basis, unit="", note="", subject=""):
    """One number with the label that says what kind of number it is.

    `subject` names what the value was measured on when that is not this candidate.
    Three neighbours each contribute a `neighbour_measured_mic`, so without it the
    reader sees the same label three times over three different numbers and the
    only thing telling them apart is a tooltip.
    """
    return {"name": name, "value": value, "unit": unit, "basis": basis, "note": note, "subject": subject}


def _sections(candidate):
    return (candidate.get("dossier", {}).get("candidate_dossier", {}).get("metric_sections", {}) or {})


def identity_axis(candidate, summary, sections):
    exact, method = sections.get("calculated_exact", {}), sections.get("calculated_method_dependent", {})
    formula = _unwrap(method, "standard_linear_formula") or {}
    rows = [
        metric("length", summary.get("length") or _unwrap(exact, "sequence_length"), basis=EXACT, unit="aa"),
        metric("unique_residue_types", _unwrap(exact, "unique_residue_types"), basis=EXACT),
        metric("average_mass", _round(formula.get("neutral_average_mass"), 2), basis=CALCULATED, unit="Da",
               note="Standard linear peptide, free N/C termini."),
        metric("monoisotopic_mass", _round(formula.get("neutral_monoisotopic_mass"), 4), basis=CALCULATED, unit="Da"),
        metric("formula", formula.get("formula"), basis=CALCULATED),
        metric("sequence_complexity", _round(_unwrap(exact, "sequence_complexity")), basis=EXACT,
               note="Lower values mean a more repetitive sequence."),
    ]
    return [row for row in rows if row["value"] not in (None, "")]


def _pi_of(summary, method):
    """The pI as the summary already resolved it, never the bisection ceiling.

    Biopython searches between 4.05 and 12, so a peptide still positive at the top returns
    12.0 -- the ceiling, not a pI -- and 18.9% of the shipped catalogue lands there.
    research.py guards it with isoelectric_point_reading and publishes None plus a note,
    while this profile read the dossier's raw estimated_pI: the same candidate showed
    "pI --" in its summary and "isoelectric_point 12.0" here and in the comparison table
    the report is written from. One quantity, two numbers.

    The summary is preferred because it also reads the recorded terminal chemistry, which
    estimated_pI ignores. Both branches filter the ceiling, and the preferred one has to:
    research.py guards what it writes TODAY, but evaluations saved before that guard existed
    carry the artefact in the summary itself. On this deployment 142 of the 2142 saved
    candidate summaries hold pi == 12.0 with no pi_note beside it, so filtering only the
    fallback -- which no saved evaluation even reaches, since all 2142 carry the key -- fixed
    this for candidates evaluated from now on and left every stored one publishing 12.0.
    """
    if "pi" in summary:
        value = summary.get("pi")
        return None if value is not None and value >= PI_SEARCH_CEILING else value
    raw = _unwrap(method, "estimated_pI")
    return None if raw is None or raw >= PI_SEARCH_CEILING else raw


def charge_axis(candidate, summary, sections):
    exact, method = sections.get("calculated_exact", {}), sections.get("calculated_method_dependent", {})
    groups = _unwrap(exact, "group_fractions") or {}
    rows = [
        metric("net_charge", _round(summary.get("charge"), 2), basis=CALCULATED,
               note=f"At pH {summary.get('charge_ph', 7.4)}; Bjellqvist pKa including free termini."),
        metric("charge_density", _round(_unwrap(method, "charge_density_at_ph_7_4")), basis=CALCULATED,
               unit="per residue"),
        metric("charge_per_kda", _round(_unwrap(method, "charge_per_kda"), 2), basis=CALCULATED),
        # The summary's pi, not the dossier's raw estimated_pI. Biopython bisects between
        # 4.05 and 12, so a peptide still positive at the top returns 12.0 -- the ceiling,
        # not a pI -- and 18.9% of the shipped catalogue lands there. research.py already
        # guards it with isoelectric_point_reading and publishes None plus a note, so the
        # same candidate read "pI —" in its summary and "isoelectric_point 12.0" here and
        # in the comparison table the report is written from. One quantity, two numbers.
        # Reading the summary also keeps the terminal chemistry: estimated_pI ignores a
        # recorded amide, terminal_isoelectric_point does not.
        metric("isoelectric_point", _round(_pi_of(summary, method), 2), basis=CALCULATED,
               note=str(summary.get("pi_note") or "")),
        metric("basic_fraction_KRH", _round(groups.get("basic_KRH")), basis=EXACT),
        metric("acidic_fraction_DE", _round(groups.get("acidic_DE")), basis=EXACT),
    ]
    return [row for row in rows if row["value"] is not None]


def amphipathicity_axis(candidate, summary, sections):
    """Charge alone does not describe a membrane-active peptide; the moment does."""
    exact, method = sections.get("calculated_exact", {}), sections.get("calculated_method_dependent", {})
    scales = _unwrap(method, "hydropathy_scale_summary") or {}
    kd = scales.get("kyte_doolittle", {}) or {}
    eisenberg = scales.get("eisenberg_consensus", {}) or {}
    stretch = _unwrap(exact, "longest_hydrophobic_stretch") or {}
    rows = [
        metric("gravy_kyte_doolittle", _round(kd.get("mean")), basis=CALCULATED),
        metric("eisenberg_mean", _round(eisenberg.get("mean")), basis=CALCULATED),
        # Read from the dossier's own moment keys, not from the Kyte-Doolittle scale entry.
        # These used to be `kd.get("alpha_moment_100deg")` and `kd.get("beta_moment_180deg")`
        # -- the right numbers for the wrong reason, because `_hydrophobic_moment` ignores the
        # scale it is handed. The beta note already said "Eisenberg" while the value was being
        # pulled out of the kyte_doolittle dict, and anyone who later made that function honour
        # its scale argument would have silently started publishing a Kyte-Doolittle moment
        # under a name the registry declares as Eisenberg's.
        metric("hydrophobic_moment_alpha", _round(_unwrap(method, "hydrophobic_moment_alpha_proxy")),
               basis=CALCULATED,
               note="Eisenberg moment at the 100-degree helical periodicity, max over an 11-residue window; amphipathicity, not a structure."),
        metric("hydrophobic_moment_beta", _round(_unwrap(method, "hydrophobic_moment_beta")),
               basis=CALCULATED,
               note="Eisenberg moment at the 180-degree beta-strand periodicity, max over an 11-residue window."),
        metric("hydrophobic_fraction", _round(summary.get("hydrophobic_fraction")), basis=EXACT,
               note="Residue fraction AVILMFWYC."),
        metric("longest_hydrophobic_stretch", stretch.get("length"), basis=EXACT, unit="aa",
               note=("Motif " + str(stretch.get("motif"))) if stretch.get("motif") else ""),
    ]
    return [row for row in rows if row["value"] is not None]


def structure_axis(candidate, summary, sections):
    values = (sections.get("structure_propensity", {}) or {}).get("values", {}) or {}
    rows = [
        metric("helix_associated_fraction", _round(values.get("helix_associated_fraction")), basis=HEURISTIC),
        metric("beta_associated_fraction", _round(values.get("beta_associated_fraction")), basis=HEURISTIC),
        metric("turn_breaker_fraction", _round(values.get("turn_breaker_fraction")), basis=HEURISTIC),
        metric("possible_disulfide_pairs", values.get("possible_disulfide_pair_count"), basis=EXACT),
    ]
    return [row for row in rows if row["value"] is not None]


def handling_axis(candidate, summary, sections):
    """What decides whether the peptide can actually be made, dissolved and measured."""
    method = sections.get("calculated_method_dependent", {})
    indices = _unwrap(method, "sequence_physicochemical_indices") or {}
    extinction = _unwrap(method, "theoretical_extinction_coefficient") or {}
    reduced = extinction.get("reduced")
    rows = [
        metric("aliphatic_index", _round(indices.get("aliphatic_index"), 1), basis=CALCULATED,
               note="Higher values are associated with thermostable proteins."),
        metric("instability_proxy", _round(indices.get("instability_watch_proxy")), basis=HEURISTIC),
        metric("solubility_descriptor", _round(_unwrap(method, "solubility_descriptor")), basis=HEURISTIC),
        metric("aggregation_descriptor", _round(_unwrap(method, "aggregation_descriptor")), basis=HEURISTIC),
        # Was basis=CALCULATED on a composition blend with invented coefficients, under a name
        # that invoked a published index it did not implement. It is now that index, so the
        # label is finally true, and the note carries the line the source actually draws.
        metric("boman_index", _round(indices.get("boman_index")), basis=CALCULATED, unit="kcal/mol",
               note="Boman (2003) protein-interaction index. Above 2.48 the source treats the "
                    "peptide as protein-binding rather than membrane-acting, which for an "
                    "antimicrobial candidate points at serum-protein binding."),
        metric("extinction_coefficient_280", reduced, basis=CALCULATED, unit="M-1 cm-1",
               # An epsilon of zero is one of the most practically useful numbers here
               # and was never displayed: it means the usual A280 quantification is
               # unavailable, which changes how the peptide is weighed out on arrival.
               note=("No Trp/Tyr/Cys: A280 cannot quantify this peptide. Use gravimetric or amino-acid analysis."
                     if reduced == 0 else "A280 quantification is available.")),
    ]
    return [row for row in rows if row["value"] is not None]


def liability_axis(candidate, summary, sections):
    """Sites that decide whether the peptide survives serum or storage."""
    cleavage = sections.get("rule_based_cleavage_map", {}) or {}
    sites = cleavage.get("sites") or []
    basic_sites = [site for site in sites if site.get("rule") == "basic_residue_site"]
    counts = cleavage.get("site_counts") or {}
    elastase = counts.get("small_aliphatic_site")
    chymo = counts.get("bulky_hydrophobic_site")
    signals = sections.get("heuristic_risk_signals") or []
    rows = [
        metric("trypsin_like_sites", len(basic_sites), basis=HEURISTIC,
               note="Basic residues; K/R-rich peptides are cleaved in serum. Positions: "
                    + ", ".join(str(site.get("position")) for site in basic_sites[:12])
               if basic_sites else "No basic-residue sites found."),
        # Which protease family matters is a property of the matrix. Airway secretions
        # are dominated by elastase, not trypsin, so these belong beside each other
        # rather than one standing in for "protease liability".
        metric("elastase_like_sites", elastase, basis=HEURISTIC,
               note="Small aliphatic residues (A/V/I/G/S) at P1: neutrophil elastase and proteinase 3. "
                    "These dominate wherever neutrophils infiltrate -- inflamed airway secretions, wound "
                    "exudate -- but the protease panel that actually matters is a property of the matrix "
                    "the peptide has to work in, not of the peptide."),
        metric("chymotrypsin_like_sites", chymo, basis=HEURISTIC,
               note="Bulky hydrophobic residues (F/Y/W/L/M) at P1: chymotrypsin-like proteases including cathepsin G."),
        metric("dibasic_motif", "dibasic_cleavage_motif" in (cleavage.get("flags") or []), basis=HEURISTIC),
        metric("chemical_liabilities", ", ".join(sorted({
            str(signal.get("label") or signal.get("code") or "").strip()
            for signal in signals if signal.get("label") or signal.get("code")})) or None, basis=HEURISTIC),
    ]
    return [row for row in rows if row["value"] not in (None, "")]


def _hc50_note(readings, response=None):
    """Name the model this HC50 came from, its validation state, and any disagreement.

    The validation state goes first. It used to sit in small print under a card that had
    already headlined "HC50 320.4 uM" and "HC50/MIC 11.36" as the selectivity side of the
    decision, and a reader new to this takes the big number and skips the footnote. The
    number and the reason not to trust it have to arrive together.
    """
    entry = readings.get("hc50_um") or {}
    r2 = entry.get("held_out_r2")
    quality = ""
    if isinstance(r2, (int, float)):
        quality = (f"Held-out R2 {r2:g}: this model explains none of the variance in the concentration "
                   "scale, so this figure cannot rank safety. " if r2 <= 0 else
                   f"Held-out R2 {r2:g} on the concentration scale. ")
    note = quality + f"From {entry.get('model_name') or 'an unnamed model'}. Concentration-scale accuracy is poor across every hemolysis model here; the ordering is the usable part."
    if response is not None and abs(response) < FLAT_HEMOLYSIS_RESPONSE:
        note += (f" The percent-lysis model moved {response:+.2f} points when the concentration was doubled "
                 "from 50 to 100 uM -- effectively no concentration response, so not even the ordering is "
                 "carrying information here.")
    others = [other for other in entry.get("other_models") or [] if isinstance(other.get("value"), (int, float))]
    if others:
        note += " Also predicted: " + ", ".join(f"{o['model_name']} {o['value']:g} uM" for o in others) + "."
    return note


# A doubled concentration that moves predicted lysis by less than this is not a response.
FLAT_HEMOLYSIS_RESPONSE = 1.0


def _hemolysis_response(candidate):
    """How far predicted lysis rises when the concentration is doubled, 50 uM to 100 uM."""
    low, high = _hemolysis_at(candidate, 50), _hemolysis_at(candidate, 100)
    if not isinstance(low, (int, float)) or not isinstance(high, (int, float)):
        return None
    return round(high - low, 3)


def _hemolysis_at(candidate, concentration):
    """The percent-lysis prediction at one reference concentration, if it was made."""
    for prediction in candidate.get("predictions") or []:
        if prediction.get("model_name") != "hemolysis_percent_random_forest_baseline":
            continue
        value = (prediction.get("value") or {}).get(f"at_{concentration:g}_uM")
        return value if _finite(value) else None
    return None


def endpoint_axis(candidate, summary, sections):
    """Model endpoints and the ratios between them, each with its own caveat.

    A predicted MIC on its own is the least transferable number in the profile:
    MIC depends on medium, inoculum, plate material and reading rule, so pooled
    training labels carry that scatter into the prediction. Ratios between two
    endpoints of the same model family cancel part of that shared offset, which is
    why they belong here beside the raw values rather than instead of them.
    """
    from studio.screening import endpoint_readings, selectivity_index
    readings = endpoint_readings(candidate)
    mic = (readings.get("mic_um") or {}).get("value")
    hc50 = (readings.get("hc50_um") or {}).get("value")
    ic50 = (readings.get("ic50_um") or {}).get("value")
    response = _hemolysis_response(candidate)
    rows = [
        metric("predicted_mic", mic, basis=PREDICTED, unit="uM",
               note="Assay-dependent endpoint: medium, inoculum and reading rule change it between labs."),
        metric("predicted_hc50", hc50, basis=PREDICTED, unit="uM",
               note=_hc50_note(readings, response)),
        # Percent lysis at a concentration is what the source studies actually read;
        # HC50 is a threshold derived from it. Both are kept: they come from different
        # models and agreeing or disagreeing is itself informative. Read either as an
        # ordering -- neither one's absolute value survives a change of red-cell source.
        metric("predicted_hemolysis_percent_at_50um", _hemolysis_at(candidate, 50), basis=PREDICTED, unit="% lysis",
               note="Predicted percent red-cell lysis at 50 uM. Ordering is usable, the absolute value is not; "
                    "it is not an HC50 and must not be turned into one or into a selectivity ratio."),
        metric("predicted_hemolysis_percent_at_100um", _hemolysis_at(candidate, 100), basis=PREDICTED, unit="% lysis",
               note="The same model at 100 uM; the rise between the two points is the shape of the response."),
        # The note above described this rise for a long time without anyone computing it. On a
        # real batch it was 6.33 % to 6.41 % -- eight hundredths of a point for a doubled
        # concentration -- while the HC50 derived from the same family headlined the card.
        metric("hemolysis_response_to_doubling", response, basis=PREDICTED, unit="points of % lysis",
               note="Change in predicted lysis from 50 to 100 uM. A real lytic peptide rises steeply here; "
                    "a flat value means the model is not responding to concentration at all, and neither "
                    "its HC50 nor its ordering should be read as a safety margin."),
        metric("predicted_ic50", ic50, basis=PREDICTED, unit="uM"),
        metric("selectivity_hc50_over_mic", selectivity_index(readings), basis=PREDICTED,
               note="Below 1 the same models expect red-cell lysis at or under the antibacterial concentration."
                    + ("" if response is None or abs(response) >= FLAT_HEMOLYSIS_RESPONSE else
                       " Its numerator comes from a hemolysis model that did not respond to doubling the "
                       "concentration, so this ratio is not a safety margin in either direction.")),
        metric("selectivity_ic50_over_mic", _round(ic50 / mic, 3) if _finite(ic50) and _finite(mic) and mic > 0 else None,
               basis=PREDICTED, note="Mammalian cytotoxicity margin; a second, independent selectivity view."),
    ]
    return [row for row in rows if row["value"] is not None]


def measured_axis(candidate, summary, sections):
    """The researcher's own readings, which supersede every predicted endpoint.

    Imported observations already travel with the prediction they can be checked
    against and the fold difference between them; none of that was ever displayed
    beside the candidate, so a batch with real data still looked like a batch of
    model guesses.
    """
    rows = []
    for reading in summary.get("measured") or []:
        endpoint = str(reading.get("endpoint") or "measurement").strip()
        qualifier = str(reading.get("qualifier") or "").strip()
        value = reading.get("value")
        shown = (qualifier + " " if qualifier and qualifier != "=" else "") + str(value)
        notes = []
        if reading.get("condition"):
            notes.append(str(reading["condition"]))
        if _finite(reading.get("fold_difference_from_prediction")):
            notes.append(f"{reading['fold_difference_from_prediction']}x from the predicted "
                         f"{reading.get('predicted_value')}")
        elif _finite(reading.get("fold_difference_is_at_least")):
            # A bound cannot give a ratio, but it gives a floor, and the floor is the part a
            # researcher can act on: it says how far the true value is from the prediction AT
            # LEAST, which is what decides whether the gap is worth re-running the plate for.
            notes.append(f"at least {reading['fold_difference_is_at_least']}x from the predicted "
                         f"{reading.get('predicted_value')} (the reading is a bound)")
        rows.append(metric(endpoint, shown, basis=MEASURED, unit=str(reading.get("unit") or ""),
                           note=" · ".join(notes)))
    return rows


def neighbour_evidence_axis(candidate, summary, sections):
    """What was actually measured on the catalogued peptides nearest to this one.

    The dossier used to name a neighbour and its identity percentage and stop there,
    while the measured MIC, HC50 and therapeutic index for that same record sat
    unused in the catalogue. Those are measurements on a related molecule, which is
    weaker than measuring this candidate and stronger than any endpoint model here --
    and it is the one axis that answers "these are only model guesses".

    It is never evidence that this candidate shares the neighbour's activity. The
    identity that produced the match travels with every row so the reader can judge.
    """
    rows = []
    mic_values, mic_identities = [], []
    for neighbour in (candidate.get("neighbors") or [])[:3]:
        measured = neighbour.get("measured")
        if not measured:
            continue
        if _finite(measured.get("lowest_reported_mic_um")) and measured["lowest_reported_mic_um"] > 0:
            mic_values.append(float(measured["lowest_reported_mic_um"]))
            if _finite(neighbour.get("identity_percent")):
                mic_identities.append(float(neighbour["identity_percent"]))
        who = str(neighbour.get("name") or neighbour.get("internal_id") or "neighbour")
        identity = _round(neighbour.get("identity_percent"), 1)
        context = f"{who} at {identity}% identity" if _finite(identity) else who
        if not measured.get("wet_lab_measured"):
            context += " (computational dataset entry, not a wet-lab measurement)"
        if _finite(measured.get("lowest_reported_mic_um")):
            organism = measured.get("lowest_mic_organism") or "unspecified organism"
            rows.append(metric("neighbour_measured_mic", measured["lowest_reported_mic_um"], basis=NEIGHBOUR_MEASURED, unit="uM",
                               subject=context,
                               note=f"{context}. Lowest reported across {measured.get('organisms_tested') or '?'} "
                                    f"organism(s); that minimum is against {organism}. Similarity is a lead, not "
                                    f"evidence that this candidate shares it."))
        if _finite(measured.get("reported_hc50_um")):
            rows.append(metric("neighbour_measured_hc50", measured["reported_hc50_um"], basis=NEIGHBOUR_MEASURED, unit="uM",
                               subject=context,
                               note=f"{context}. A measured hemolysis value on a related peptide, which the local "
                                    f"HC50 model cannot provide for this one."))
        if _finite(measured.get("reported_therapeutic_index")):
            rows.append(metric("neighbour_measured_therapeutic_index", measured["reported_therapeutic_index"],
                               basis=NEIGHBOUR_MEASURED, subject=context,
                               note=f"{context}. As reported by the source database; check its definition before "
                                    f"comparing it with your own."))
    # Each neighbour row above carries its own caveat, and read one at a time they still invite
    # the reader to anchor on the most encouraging one. The set is what carries the information:
    # one candidate's three neighbours reported 0.2, 1.17 and 107.8 uM, all at the same 42.9%
    # identity -- a 539-fold spread that says identity at this level predicts nothing about MIC,
    # and a newcomer reading down the list anchors on 0.2.
    spread = max(mic_values) / min(mic_values) if len(mic_values) >= 2 else 1.0
    mean_identity = (sum(mic_identities) / len(mic_identities)) if mic_identities else None
    # Disagreement was the only case this reported, and it is the less useful one. Three
    # neighbours of one candidate agreed inside 1.05-fold at 53-60% identity, all measuring
    # about 165 uM -- convergent evidence that this structural family is weak -- and this rule
    # said nothing, so the answer quoted one of the three instead of the agreement. Agreement
    # at real identity is the strongest thing a neighbour set can say.
    agrees_at_identity = (len(mic_values) >= 3 and spread < 2
                          and mean_identity is not None and mean_identity >= 50)
    if spread >= 2 or agrees_at_identity:
        identity_note = (f"all at about {mean_identity:.0f}% identity"
                         if mean_identity is not None and len(mic_identities) == len(mic_values)
                         else "at the identities shown")
        rows.append(metric("neighbour_measured_mic_spread", _round(spread, 1),
                           basis=NEIGHBOUR_MEASURED, unit="x between highest and lowest",
                           subject=f"{len(mic_values)} neighbours {identity_note}",
                           note=(f"Their measured MICs run from {min(mic_values):g} to {max(mic_values):g} uM, "
                                 f"{identity_note}. " +
                                 ("At that spread the identity these share carries no usable signal about this "
                                  "candidate's MIC: read the set as a range that failed to narrow, not as a list "
                                  "to pick the best number from." if spread >= 10 else
                                  (f"{len(mic_values)} independent neighbours agreeing inside {spread:.2f}-fold "
                                   "at this identity is the strongest thing a neighbour set says: it is a "
                                   "property of this structural family rather than one record. Still measured "
                                   "on other molecules, and still a reason to expect this range rather than a "
                                   "number outside it." if agrees_at_identity else
                                   "They agree closely enough to be worth reading as a rough bracket, though "
                                   "still on other molecules.")))))
    return rows


def novelty_axis(candidate, summary, sections):
    neighbors = candidate.get("neighbors") or []
    nearest = neighbors[0] if neighbors else {}
    rows = [
        metric("nearest_identity", _round(summary.get("nearest_identity_percent"), 1), basis=CALCULATED, unit="%",
               note="Local AMP database; similarity is a lead, not evidence of shared activity."),
        metric("neighbor_count", summary.get("neighbor_count"), basis=EXACT),
        metric("nearest_name", nearest.get("name"), basis=EXACT),
    ]
    return [row for row in rows if row["value"] not in (None, "")]


AXES = (
    ("measured", "Measured observations", measured_axis),
    ("neighbour_evidence", "Measured on nearest known peptides", neighbour_evidence_axis),
    ("identity", "Identity and size", identity_axis),
    ("charge", "Charge", charge_axis),
    ("amphipathicity", "Hydrophobicity and amphipathicity", amphipathicity_axis),
    ("structure", "Structure propensity", structure_axis),
    ("handling", "Manufacturability and handling", handling_axis),
    ("liabilities", "Stability liabilities", liability_axis),
    ("endpoints", "Model endpoints and ratios", endpoint_axis),
    ("novelty", "Database novelty", novelty_axis),
)


def candidate_profile(candidate, summary=None):
    """Every axis for one candidate, each metric labelled with how it was obtained."""
    sections = _sections(candidate)
    summary = summary or {}
    axes = []
    for key, title, builder in AXES:
        try:
            rows = builder(candidate, summary, sections)
        except Exception:
            rows = []
        if rows:
            axes.append({"axis": key, "title": title, "metrics": rows})
    return {"candidate_id": candidate.get("candidate_id"), "axes": axes,
            "has_measured_data": any(axis["axis"] == "measured" for axis in axes),
            "basis_legend": {
                MEASURED: "The researcher's own reviewed wetlab reading; it supersedes any predicted value for the same endpoint.",
                NEIGHBOUR_MEASURED: ("A published measurement on a different, related peptide from the reference "
                                     "catalogue, shown with the identity that matched it. Stronger than any endpoint "
                                     "model here because it was measured; it is not a measurement of this candidate "
                                     "and never establishes that this candidate shares it."),
                EXACT: "Counted from the sequence; no method choice involved.",
                CALCULATED: "Standard formula with a stated method and assumptions.",
                HEURISTIC: "Rule of thumb for contrast between candidates only.",
                PREDICTED: "Local model output; carries that model's validation state.",
            }}


def batch_profiles(payload, candidate_ids=None):
    summaries = {row.get("candidate_id"): row for row in payload.get("summary") or []}
    wanted = set(candidate_ids or [])
    return [candidate_profile(candidate, summaries.get(candidate.get("candidate_id")))
            for candidate in payload.get("candidates") or []
            if not wanted or candidate.get("candidate_id") in wanted]


def comparison_table(payload, candidate_ids=None, axes=None):
    """A flat, comparable view: one row per candidate, one column per metric."""
    profiles = batch_profiles(payload, candidate_ids)
    chosen = set(axes or [key for key, _title, _builder in AXES])
    columns, seen = [], set()
    for profile in profiles:
        for axis in profile["axes"]:
            if axis["axis"] not in chosen:
                continue
            for row in axis["metrics"]:
                key = (axis["axis"], row["name"])
                if key not in seen and not isinstance(row["value"], str):
                    seen.add(key)
                    columns.append({"axis": axis["axis"], "name": row["name"], "unit": row["unit"], "basis": row["basis"]})
    columns.sort(key=lambda column: (BASIS_ORDER.get(column["basis"], 9), column["axis"], column["name"]))
    rows = []
    for profile in profiles:
        values = {(axis["axis"], row["name"]): row["value"]
                  for axis in profile["axes"] for row in axis["metrics"]}
        rows.append({"candidate_id": profile["candidate_id"],
                     "values": {column["name"]: values.get((column["axis"], column["name"])) for column in columns}})
    return {"columns": columns, "rows": rows,
            "reading_note": (
                "Columns are ordered from exact counts to model predictions. A predicted MIC is not "
                "comparable across laboratories -- medium, inoculum, plate material and reading rule all "
                "change it -- so treat it as one axis among these, never as the ranking.")}
