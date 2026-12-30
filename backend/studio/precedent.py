"""What happened to the closest thing anyone has already taken into a clinic.

There is no credible way to compute an in-vivo outcome for a peptide, so the honest prior is
the record: which trials of this class and indication ran, how far they got, and when they
stopped, why. The curated library holds 575 trials with phase, status and outcome, of which
117 are dead and 102 terminated with the reason written down, plus 291 drug-level rows with
their development phase.

This is a base rate over a curated set, not a probability for anyone's candidate. It exists
because the diabetic-foot case turned on exactly this: the peptide worked in vitro at 16
ug/mL, the cream carried hundreds of times that, and it still failed twice -- and the run
that found the trial record was the run that stopped repeating it.
"""
from __future__ import annotations

import collections
import re

# Words that describe the class or the dosage form rather than the programme. A trial title
# says "iseganan" and "oral mucositis"; it does not say "antimicrobial peptide" or "topical",
# so a caller who writes the natural phrase gets nothing back. The library ANDs every term,
# which turns one extra word into zero rows -- and zero rows read as "nobody has tried this".
GENERIC_TERMS = frozenset({
    "a", "an", "and", "the", "for", "of", "in", "on", "with", "or", "to", "as", "at", "by",
    "amp", "amps", "peptide", "peptides", "polypeptide", "antimicrobial", "antibacterial",
    "antibiotic", "antifungal", "antiviral", "cationic", "anionic", "lytic", "defensin",
    "topical", "local", "localised", "localized", "systemic", "oral", "intravenous", "iv",
    "gel", "cream", "ointment", "solution", "rinse", "mouthwash", "spray", "patch", "dressing",
    "formulation", "formulations", "drug", "candidate", "treatment", "therapy", "therapeutic",
    "trial", "trials", "study", "studies", "clinical", "human", "patient", "patients",
    "new", "novel", "similar", "history", "historical", "precedent",
})

OUTCOME_MEANING = {"pos": "reported a positive result", "neg": "reported a negative result",
                   "term": "terminated before an outcome", "none": "no outcome recorded",
                   "unknown": "outcome not stated"}
STATUS_MEANING = {"done": "finished", "dead": "stopped or withdrawn", "live": "still running",
                  "none": "status not stated"}


def _narrowing_queries(query):
    """The query as written, then progressively fewer words, most specific first.

    The library requires every term to appear, so this is the difference between an answer
    and silence: "oral mucositis antimicrobial peptide topical local" matches nothing while
    "oral mucositis" matches six trials, one of them the phase 3 that failed twice.
    """
    terms = re.findall(r"[^\W_]+", str(query).casefold(), re.UNICODE)
    specific = [term for term in terms if term not in GENERIC_TERMS]
    tried = [" ".join(terms)]
    if specific and specific != terms:
        tried.append(" ".join(specific))
    for width in (3, 2):
        tried.extend(" ".join(specific[start:start + width])
                     for start in range(len(specific) - width + 1))
    # A bare generic term ("mucositis" is specific, "topical" is not) would match a fifth of
    # the library and answer a question nobody asked, so single terms come from `specific`.
    tried.extend(term for term in specific if len(term) > 3)
    seen, ordered = set(), []
    for candidate in tried:
        if candidate and candidate not in seen:
            seen.add(candidate)
            ordered.append(candidate)
    return ordered


def clinical_precedent(query, *, limit=8):
    """Trials and drugs in the curated library that match this indication or class."""
    from amp.datahub.curated_library import get_library
    library = get_library()
    if library is None:
        return {"available": False,
                "why": "The curated clinical library is not installed on this server."}
    attempted, matched_on, trials, rows = [], None, {}, []
    for candidate in _narrowing_queries(query):
        attempted.append(candidate)
        trials = library.browse("trial", q=candidate, page_size=max(limit, 24))
        rows = trials.get("records") or []
        if rows:
            matched_on = candidate
            break
    drugs = library.browse("drug", q=matched_on or query, page_size=max(limit, 12))
    phases = collections.Counter(str(row.get("phase_short") or "unstated") for row in rows)
    statuses = collections.Counter(str(row.get("status_kind") or "none") for row in rows)
    outcomes = collections.Counter(str(row.get("outcome_kind") or "none") for row in rows)
    stopped = [{"phase": row.get("phase_short"), "reason": str(row.get("outcome") or "").strip(),
                "title": str(row.get("title") or "")[:160]}
               for row in rows if str(row.get("status_kind")) == "dead" and str(row.get("outcome") or "").strip()]
    furthest = max((_phase_rank(row.get("phase_short")) for row in rows), default=0)
    found = {
        "available": True, "query": str(query), "trials_matched": trials.get("total", len(rows)),
        "matched_on": matched_on, "queries_tried": attempted,
        "narrowed_from_the_query_asked": (
            "No trial title carries every word of \"" + str(query) + "\" -- the library requires all of "
            "them -- so this is the record for \"" + matched_on + "\". Check that those trials really are "
            "the same indication before reading the counts as a base rate."
            if matched_on and matched_on != " ".join(re.findall(r"[^\W_]+", str(query).casefold(), re.UNICODE))
            else None),
        "phases": dict(phases.most_common()), "statuses": dict(statuses.most_common()),
        "outcomes": dict(outcomes.most_common()),
        "outcome_meaning": {key: OUTCOME_MEANING[key] for key in outcomes if key in OUTCOME_MEANING},
        "status_meaning": {key: STATUS_MEANING[key] for key in statuses if key in STATUS_MEANING},
        "furthest_phase_reached": furthest or None,
        "stopped_with_a_reason": stopped[:limit],
        "trials": [{"phase": row.get("phase_short"), "status": row.get("status"),
                    "outcome": row.get("outcome"), "started": row.get("started"),
                    "title": str(row.get("title") or "")[:200], "accession": row.get("acc")}
                   for row in rows[:limit]],
        "drugs": [{"label": row.get("label"), "class": row.get("klass"), "subclass": row.get("sub"),
                   "phase": row.get("phase_short"), "status": row.get("status")}
                  for row in (drugs.get("records") or [])[:limit]],
        "reading": ("A base rate over a curated set, not a probability for your candidate. Read the "
                    "terminations: a trial that stopped for funding or a business decision says nothing "
                    "about the science, and one that stopped for safety or for missing its endpoint says "
                    "a great deal. Matching is by text, so check that these trials are really the same "
                    "indication before leaning on the counts."),
        "not_established": ["that your candidate would behave like any of these",
                            "why a trial with no recorded outcome ended", "efficacy", "pharmacokinetics"],
    }
    # The class base rate, always, not only when the indication search comes up thin. One
    # research thread got "1 trial, phase 2, no recorded outcome" for Acinetobacter baumannii
    # while this same library held three launched polymyxins -- the current last-line therapy
    # for that organism, and a cationic membrane-active peptide whose resistance spread on a
    # plasmid. The indication text is the wrong key for that question and the class is the
    # right one, so both are reported.
    on_the_class = class_precedent(library, query, chinese=bool(re.search(r"[\u4e00-\u9fff]", str(query))))
    if on_the_class:
        found["peptide_class_precedent"] = on_the_class
        if on_the_class.get("same_organism_class", {}).get("drugs"):
            found["required_next_action"] = (
                "Say that a peptide drug for this organism class is already launched, and name it, before "
                "discussing whether a new peptide is worth making. Whether a peptide can work here is "
                "settled; what is open is whether a new one beats the one in use, so that drug's known "
                "costs are the bar. Do not present the class as unproven because the indication search "
                "was thin.")
    if not rows:
        # An empty result is the one answer here that can do real damage: read as "nobody has
        # tried this" it argues for spending money, and it was wrong on the first indication it
        # was asked about. Say what was searched and what silence does and does not mean.
        found["no_match_means"] = (
            "Nothing in this curated set of trials matched any of the " + str(len(attempted))
            + " word combinations tried. That is a miss against one curated library searched by "
            "text, not evidence that the indication is untried -- search the literature before "
            "concluding there is no precedent.")
        found["not_established"].insert(0, "that no one has taken this indication into a clinic")
    return found


def _phase_rank(phase):
    text = str(phase or "")
    for rank, marker in ((4, "4"), (3, "3"), (2, "2"), (1, "1")):
        if marker in text:
            return rank
    return 0


# The curated catalogue's own class label for peptides.
PEPTIDE_CLASS = "肽类"


def class_precedent(library, target_text, chinese=False):
    """What the peptide class has already reached in the clinic, for this organism class.

    An indication search alone missed the answer to the question being asked. A researcher
    proposing a peptide to replace carbapenems for Acinetobacter baumannii was told the
    indication had one phase 2 trial with no recorded outcome, while the same library held
    three launched polymyxins -- colistimethate and two polymyxin B products -- whose records
    simply do not carry "Acinetobacter" in their indications. Those drugs settle the question
    twice over: a cationic membrane-active peptide can be a Gram-negative antibacterial,
    because one is the current last-line therapy for this organism, and resistance to it
    emerged anyway and spread on a plasmid. Both halves were in the library and neither
    reached the answer.

    Counts only, over the whole kept catalogue rather than one page of it.
    """
    from amp.literature.source_scope import target_classes
    wanted = set(target_classes(target_text or ""))
    try:
        total = library.browse("drug", filters={"klass": PEPTIDE_CLASS}, page_size=1)["total"]
    except Exception:
        return None
    if not total:
        return None
    fates = {}
    for status in ("launched", "active", "discontinued", "unknown"):
        try:
            fates[status] = library.browse("drug", filters={"klass": PEPTIDE_CLASS, "status": status},
                                           page_size=1)["total"]
        except Exception:
            continue
    launched = (library.browse("drug", filters={"klass": PEPTIDE_CLASS, "status": "launched"},
                               page_size=60).get("records") or [])
    for row in launched:
        treats = (row.get("facets") or {}).get("treats") or []
        # target_classes, not organism_class: an indication is free text, and the genus is
        # rarely its first word. "Methicillin-Resistant Staphylococcus Aureus Infection"
        # classifies as "other" when read as a single name.
        row["_classes"] = sorted({c for t in treats for c in target_classes(t)})
    # A subclass with one member named for the target class carries its siblings: the third
    # polymyxin product lists only "Bacterial infection" and is the same drug.
    families = {str(r.get("sub") or "") for r in launched if wanted & set(r["_classes"])}
    families.discard("")
    matching = [r for r in launched
                if (wanted & set(r["_classes"])) or (str(r.get("sub") or "") in families)]
    result = {"schema": "peptide_class_precedent_v1", "class": PEPTIDE_CLASS,
              "drugs_in_class": total, "fates": fates,
              "launched": [{"label": r.get("label"), "subclass": r.get("sub"),
                            "treats": (r.get("facets") or {}).get("treats") or []} for r in launched],
              "basis": "Counts over the curated catalogue the curator kept; a base rate for the "
                       "class, never a probability for one candidate."}
    known = fates.get("launched", 0) + fates.get("discontinued", 0)
    if known:
        result["reading"] = (
            ("这个库里有 " + str(total) + " 个肽类药物：" + str(fates.get("launched", 0)) + " 个已上市，"
             + str(fates.get("discontinued", 0)) + " 个已终止，" + str(fates.get("active", 0)) + " 个在研，"
             + str(fates.get("unknown", 0)) + " 个没有进展报告。在有明确结局的那些里，终止的比上市的多。")
            if chinese else
            (str(total) + " peptide drugs in this catalogue: " + str(fates.get("launched", 0))
             + " launched, " + str(fates.get("discontinued", 0)) + " discontinued, "
             + str(fates.get("active", 0)) + " active, " + str(fates.get("unknown", 0))
             + " with no progress reported. Among those with a settled fate, more stopped than launched."))
    if wanted and matching:
        names = "、".join(str(r.get("label") or "").split(",")[0] for r in matching) if chinese else \
                ", ".join(str(r.get("label") or "").split(",")[0] for r in matching)
        result["same_organism_class"] = {
            "drugs": [r.get("label") for r in matching],
            "subclasses": sorted(families),
            "reading": (
                ("对这一类病原体，这个库里已经有上市的肽类药：" + names + "（" + "、".join(sorted(families))
                 + "）。所以“肽能不能打这类菌”不是未决问题——已经有药在临床上用了。"
                 "未决的是新的肽能不能比它们更好：它们的已知代价（肾毒性、以及耐药性照样出现并通过质粒扩散）"
                 "就是这次要越过的那条线。")
                if chinese else
                ("This catalogue already holds launched peptide drugs for this organism class: " + names
                 + " (" + ", ".join(sorted(families)) + "). So whether a peptide can be an antibacterial "
                 "here is not the open question -- one is in clinical use. The open question is whether a "
                 "new peptide beats them, and their known costs, including nephrotoxicity and resistance "
                 "that emerged anyway and spread on a plasmid, are the bar to clear."))}
    elif wanted:
        result["same_organism_class"] = {"drugs": [], "reading": (
            "这个库里没有针对这一类病原体的上市肽类药物。" if chinese else
            "No launched peptide drug in this catalogue targets this organism class.")}
    return result
