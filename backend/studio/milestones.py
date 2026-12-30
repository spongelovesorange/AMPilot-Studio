"""Deliver a turn's real results to the conversation while the turn is still running.

A design turn can run for twenty minutes. Until it finishes, the researcher sees a
single status line: the candidates exist after four minutes, the evaluation after
six, and none of it is visible until a report is written at the end. When the final
step then fails, the whole wait is wasted even though the work was saved.

A milestone is the structured, user-facing form of a result the moment its tool
returns -- the batch, the endpoint screen, the formulation review, the saved
document. The conversation renders these as cards, so the researcher can read
actual numbers, notice a problem and redirect before the report is written.

Milestones carry no prose the model wrote. They are built from saved results, so a
card can never claim something the stored record does not support.
"""
from __future__ import annotations


def _round(value, digits=2):
    return round(value, digits) if isinstance(value, (int, float)) and not isinstance(value, bool) else None


# Statuses prepare_candidates returns when there is no batch: the constraints were
# impossible, the decoder refused every sample, the generator cannot apply constraints at
# all, it is not configured, or nothing it drew survived. A card is for a batch that exists.
NO_BATCH = {"unsatisfiable", "no_admissible_candidates", "constraints_unsupported",
            "unavailable", "no_candidates"}


def candidate_batch(result, *, requested=None):
    """A generated or uploaded batch, with the file the sequences actually live in.

    prepare_candidates reports its size as `count`; `returned_count` lives inside
    the manifest. Reading only the latter made a real batch of seven render as
    "0 candidates generated" beside an answer discussing all seven.

    A run that produced no batch gets no card. "0 candidates · 16 requested" with an empty
    attachment reads as a broken tool, and for an impossible constraint set that reading is
    actively wrong: nothing was drawn, nothing was filtered, and the only thing that can
    change it is the request. The turn's own answer carries that, and the guard in
    studio.agent stops a run that keeps trying.
    """
    if str(result.get("status") or "") in NO_BATCH:
        return None
    manifest = result.get("manifest") or {}
    rows = result.get("summary") or result.get("candidates") or []
    count = next((value for value in (result.get("count"), manifest.get("returned_count"),
                                      result.get("returned_count"), len(rows) or None)
                  if isinstance(value, int)), 0)
    return {
        "kind": "candidate_batch",
        "title_key": "milestone.candidates",
        "attachment_id": result.get("attachment_id"),
        "count": count,
        "requested": requested,
        # "4 candidates · 16 requested" with no reason reads as a broken tool. The
        # generator's delivered length is not steerable, so a narrow window is met
        # by drawing and filtering, and the researcher deserves that sentence.
        "shortfall": manifest.get("shortfall"),
        "batch_id": manifest.get("batch_id") or result.get("batch_id"),
        "download_url": result.get("download_url"),
        # Candidates that missed the constraint this batch was generated under. The check
        # ran and wrote its verdict into the evaluation, and the verdict stayed there: a
        # batch asked for 偏正电 came back with one net-negative candidate and six below the
        # convention, all marked, and the answer recommending candidates said none of it.
        # Detected is not the same as told.
        "off_constraint": _off_constraint(result),
        # Rendered rather than left to the answer: the batch is biased toward a property its
        # destination takes away, and the researcher is about to choose what to do with it.
        "conditioning_against_the_destination": result.get("conditioning_against_the_destination"),
    }


def _off_constraint(result):
    """Per-constraint counts of candidates that did not meet what the batch was asked for."""
    summary = result.get("summary") or []
    if not summary and isinstance(result.get("evaluation"), dict):
        summary = result["evaluation"].get("summary") or []
    found = {}
    for row in summary:
        for check in row.get("constraint_checks") or []:
            status = str(check.get("status") or "")
            if status in {"mismatch", "marginal"}:
                entry = found.setdefault(str(check.get("constraint")), {"mismatch": [], "marginal": []})
                entry[status].append(row.get("candidate_id"))
    return {name: {k: v for k, v in counts.items() if v} for name, counts in found.items()} or None


def assay_conditions_card(descriptors, matrix=None):
    """How to test this batch so the number means something.

    Emitted with the evaluation rather than offered as a tool. A formulation
    review built for exactly one question went uncalled through that question, and
    a condition set the model has to remember to ask for is one that will
    sometimes be missing -- while a researcher who runs routine susceptibility
    testing on a cationic peptide gets a wrong number with no sign anything went
    wrong.
    """
    from amp.bench.assay_conditions import condition_set
    built = condition_set(matrix, descriptors)
    return {
        "kind": "assay_conditions",
        "title_key": "milestone.assay_conditions",
        **built.as_dict(),
    }


def evaluation(result, screening):
    """Endpoint screen for a fresh batch: the numbers a researcher would check first."""
    distribution = screening.get("selectivity_distribution") or {}
    quality = screening.get("model_quality") or {}
    rows = [
        {
            "candidate_id": row["candidate_id"],
            "length": row.get("length"),
            "net_charge": _round(row.get("net_charge")),
            "predicted_mic_um": _round(row.get("predicted_mic_um")),
            "predicted_hc50_um": _round(row.get("predicted_hc50_um")),
            "selectivity_index": _round(row.get("selectivity_index"), 2),
        }
        for row in (screening.get("rows") or [])
    ]
    return {
        "kind": "evaluation",
        "title_key": "milestone.evaluation",
        "item_id": result.get("id") or result.get("evaluation_id"),
        "attachment_id": result.get("attachment_id"),
        "evaluated": screening.get("evaluated"),
        "rows": rows[:60],
        "selectivity_distribution": distribution,
        "endpoint_model_quality": {
            key: {"model_name": value.get("model_name"), "held_out_r2": value.get("held_out_r2"),
                  "ranks_candidates": value.get("ranks_candidates")}
            for key, value in quality.items()
        },
    }


def screening_result(result):
    """The answer to 'does anything actually meet what I asked for'."""
    return {
        "kind": "screening",
        "title_key": "milestone.screening",
        "item_id": result.get("evaluation_id"),
        "gate": result.get("gate"),
        "gate_source": result.get("gate_source"),
        "verdict": result.get("verdict"),
        "passed": result.get("passed"),
        "evaluated": result.get("evaluated"),
        "passing_candidate_ids": result.get("passing_candidate_ids") or [],
        "failed_by_criterion": result.get("failed_by_criterion") or {},
        # Why a requirement could not be judged, and what could be judged instead.
        "criteria_without_a_usable_model": result.get("criteria_without_a_usable_model") or {},
        # What clearing the line shows, for criteria that rest on a model. Reported on the card
        # because the researcher is the one who stated the requirement, and the distinction --
        # ranked above your line, versus meets your requirement -- was elided in the answer.
        "what_a_pass_establishes": result.get("what_a_pass_establishes") or [],
        "checkable_instead": result.get("checkable_instead") or [],
        "closest_candidates": [
            {key: entry.get(key) for key in
             ("candidate_id", "selectivity_index", "predicted_mic_um", "predicted_hc50_um", "missed_criteria")}
            for entry in (result.get("closest_candidates") or [])[:5]
        ],
        "best_selectivity_index": (result.get("selectivity_distribution") or {}).get("best"),
    }


def formulation(result, before_any_shortlist=False):
    """The review, and -- when it ran before anyone chose -- the fact that it did.

    A whole-batch review before a shortlist is useful: it informs the choice, and it is
    deliberately not gated. But it arrives inside the generation turn, under a question
    asking which three to carry forward, looking like the formulation plan for candidates
    nobody has picked. A researcher reported it twice: 制剂方案也不知道放在哪儿了 就放在
    生成的那一步了, and then 制剂又在计算评估这一步莫名跑出来了. The stage already knows
    the difference -- the use environment counts, the formulation plan does not -- and the
    card was the one place that did not say so.

    Read from the store at emit time, not from the review: whether a shortlist is on the
    record is a fact about the thread, and the reviewer has no opinion about it.
    """
    counting = result.get("evidence_counting") or {}
    return {
        "kind": "formulation",
        "title_key": "milestone.formulation",
        "item_id": result.get("id"),
        "title": result.get("title"),
        "publication_views": counting.get("publication_views"),
        "before_any_shortlist": bool(before_any_shortlist),
        "candidate_reviews": len(result.get("assessments") or []),
        "assessments": [
            {"candidate_id": entry.get("candidate_id"),
             "recommendation_level": entry.get("recommendation_level"),
             "uncertainty": entry.get("uncertainty")}
            for entry in (result.get("assessments") or [])[:12]
        ],
    }


def document(result):
    """The saved handoff, plus what it is still missing.

    The document already lists its own open checks in a table, where they read as
    a static disclaimer and nothing happens next. Carrying them on the card lets
    the researcher pick one up in the conversation instead.
    """
    review = result.get("handoff_review") or {}
    gaps = [{key: row[key] for key in ("code", "finding", "finding_en", "finding_zh", "owner") if key in row}
            for row in review.get("checks", []) if row.get("status") == "open"]
    return {
        "kind": "document",
        "title_key": "milestone.document",
        "artifact_id": result.get("artifact_id") or result.get("id"),
        "title": result.get("title"),
        "version": result.get("version"),
        "handoff_status": review.get("status"),
        "candidate_scope_applicable": review.get("candidate_scope_applicable"),
        "open_checks": gaps,
    }


def construct(result):
    return {
        "kind": "construct",
        "title_key": "milestone.construct",
        "item_id": result.get("id"),
        "title": result.get("title"),
        "has_sequence": bool(result.get("sequence_record") or result.get("has_sequence")),
        "route": (result.get("route") or result.get("context", {}).get("route")) if isinstance(result, dict) else None,
    }


def production_route(result):
    """The route this molecule takes, rendered rather than left to the answer's wording.

    The agent compared the two routes, computed the right one and had its reasoning in hand,
    then told the researcher "这批的路线已经定为 chemical_synthesis" -- the raw enum, stated as
    settled, with no reason. Someone who does not know there were two routes reads that as a
    setting they were never shown. The reasoning is already in the tool result, so it is drawn
    from state instead of depending on the answer repeating it.
    """
    route = (result or {}).get("route") or {}
    if not route.get("route"):
        return None
    card = {
        "kind": "production_route",
        "title_key": "milestone.production_route",
        "route": route["route"],
        "label_zh": "化学合成" if route["route"] == "chemical_synthesis" else "重组表达",
        "label_en": "Chemical synthesis" if route["route"] == "chemical_synthesis" else "Recombinant expression",
        "produces_a_plasmid": bool(route.get("produces_a_plasmid")),
        "needs_a_convergent_route": bool(route.get("needs_a_convergent_route")),
        "why_zh": route.get("why_zh", ""),
        "why_en": route.get("why_en", ""),
    }
    # The chemical route had no drawing of its own. Someone who picks recombinant expression
    # gets a plasmid map with the fusion partner and the cleavage site in the places they
    # occupy; someone who picks synthesis got the same eleven paragraphs whatever they
    # designed, and had to find "Asp-Gly at position 17" inside a sentence. The order form
    # already computes where each liability sits, so the card carries it and the interface
    # draws it. Only for the chemical route: a recombinant run is not placing this order.
    if card["route"] == "chemical_synthesis":
        candidates = (result or {}).get("candidates") or []
        fields = (result or {}).get("fields") or []
        if candidates or fields:
            card["synthesis_design"] = {
                "candidates": candidates,
                "fields": fields,
                # The segment titles the panel groups by. Carried rather than reinvented in
                # the component, so the card and the saved report word them identically.
                "segments": (result or {}).get("segments") or [],
                "headline_zh": (result or {}).get("headline_zh", ""),
                "headline_en": (result or {}).get("headline_en", ""),
            }
    return card


def clinical_precedent(result):
    """What already happened to this indication, drawn rather than summarised.

    The tool answered a query about topical pexiganan for diabetic foot with two Phase 3
    trials, both superiority designs, both recorded as a negative outcome, against the drug
    pexiganan acetate. The answer said "相关试验里有阴性结果" and put it behind a sentence
    about a systematic review finding low-certainty evidence. "Related trials" was this exact
    drug; "a negative result" was two failed Phase 3 programmes in the indication the
    researcher had just proposed. Specificity is the whole value of this record, and prose is
    where it went.
    """
    if not (result or {}).get("available") or not result.get("trials_matched"):
        return None
    outcomes = result.get("outcomes") or {}
    decisive = [row for row in result.get("trials") or []
                if str(row.get("outcome") or "").strip()
                and _phase_rank(row.get("phase")) >= 2]
    return {
        "kind": "clinical_precedent",
        "title_key": "milestone.clinical_precedent",
        "matched_on": result.get("matched_on") or result.get("query"),
        "trials_matched": result.get("trials_matched"),
        "furthest_phase": result.get("furthest_phase_reached"),
        "outcomes": outcomes,
        "outcome_meaning": result.get("outcome_meaning") or {},
        "negative": outcomes.get("neg", 0),
        "terminated": outcomes.get("term", 0),
        "drugs": [d.get("label") for d in (result.get("drugs") or [])[:6] if d.get("label")],
        # The rows a reader has to see rather than be told about.
        "trials": [{"phase": row.get("phase"), "outcome": row.get("outcome"),
                    "title": str(row.get("title") or "")[:140]} for row in decisive[:5]],
        "reading": result.get("reading"),
    }


def _phase_rank(phase):
    text = str(phase or "")
    for rank, marker in ((4, "4"), (3, "3"), (2, "2"), (1, "1")):
        if marker in text:
            return rank
    return 0


BUILDERS = {
    "clinical_precedent": lambda result, **kw: clinical_precedent(result),
    "synthesis_order_form": lambda result, **kw: production_route(result),
    "prepare_candidates": lambda result, **kw: candidate_batch(result, requested=kw.get("requested")),
    "review_formulation": lambda result, **kw: formulation(
        result, before_any_shortlist=kw.get("before_any_shortlist", False)),
    "assemble_research_report": lambda result, **kw: document(result),
    "preview_construct": lambda result, **kw: construct(result),
}


def emit(store, thread_id, task_id, card):
    """Publish one milestone. A failure here never interrupts the research turn."""
    if not (store and thread_id and task_id and card):
        return False
    try:
        return store.emit(thread_id, task_id, "research.milestone", card)
    except Exception:
        return False
