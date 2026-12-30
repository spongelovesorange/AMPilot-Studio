"""Cross-candidate comparisons, checked against the orderings the evaluation saved.

A live run on 2026-10-16 (thread_2a8676050ee949f2843d) put this sentence in the chat,
and the researcher picked their lead candidate from it:

    AMP-5ca4ef-012 在 AMP 概率（0.782）和两亲性指标上领先，预测 MIC 较低（≈7.6 µM）但
    净电荷≈+3.5；AMP-5ca4ef-002 净电荷很高（≈+5.5），预测溶血风险低（HC50≈264 µM）；
    AMP-5ca4ef-003 无半胱氨酸、表达友好但预测活性偏低。

Three of those claims are cross-candidate rankings, and the saved evaluation settles
every one of them:

  * "两亲性指标上领先" -- the only amphipathicity number in the batch is
    hydrophobic_moment_alpha_proxy, and 012 is 0.6303: third of sixteen, behind 013
    (0.8774) and 016 (0.6347). The same "领先" also covers the AMP probability, where
    012 really is first (0.782 of the fourteen candidates Macrel scored). One
    comparative over two orderings, one of them true and one of them false.
  * "预测溶血风险低" -- two saved orderings answer that, and they disagree about this
    candidate. hc50_random_forest_baseline puts 002 at the second highest HC50 of sixteen;
    Macrel's hemolytic_probability puts it at the fifth highest of the fourteen it scored,
    the worse half. The sentence quoted the kinder one and said nothing about the other.
  * "表达友好" -- nothing in model_readiness.task_coverage covers expression, and the
    interpretation_guidance saved in that very payload says heuristics do not establish
    better expression.

So this module turns the saved evaluation into the orderings it already implies, and
checks a draft's comparatives against them. It decides no science: an ordering is a
position in one saved batch under one named reading, never a property of the peptide,
and a rank that passes here is still an unvalidated prediction. What it removes is a
comparative that the saved numbers contradict, or that two saved readings disagree
about, reaching a researcher as a reason to choose.

It repairs rather than refuses. Where the claim can be swapped for the candidate's
actual position without breaking the sentence, the finding carries that replacement;
where it cannot, the finding still names the position, and the answer is published with
the objection under it rather than withheld.

What it does not do is read a comparison against something outside the batch. "lower than
LL-37" is checked as a position in this batch, because that is the only ordering saved, and
the finding says so in those words -- so a mid-batch candidate compared with a weak
reference is reported with its batch position rather than left alone. That is the error this
prefers to make: the correction it then offers is a saved number either way.
"""
from __future__ import annotations

import re
import statistics


# More of the quality is a higher saved value, or a lower one. Stated per reading,
# because the same quality is ordered in opposite directions by two of them: more
# hemolysis risk is a LOWER HC50 and a HIGHER Macrel hemolytic probability, and a
# check that guessed would have passed exactly the claim that failed here.
HIGHER, LOWER = "a higher value", "a lower value"

RANK_LIMITATION = ("A position in this one saved batch under this one reading. It is not a "
                   "measured property of the peptide and does not rank biological performance.")

# The qualities a draft compares candidates on, each with the words it uses for them and
# the saved readings that order them. Deliberately short: a quality belongs here only
# when a saved evaluation actually carries a number that orders it, so that "no ordering
# was found" is a fact about the evidence rather than a gap in this table.
QUALITIES = (
    {"key": "amphipathicity",
     "words": ("两亲", "疏水矩", "amphipath*", "hydrophobic moment*"),
     "label_zh": "α 疏水矩", "label_en": "alpha hydrophobic moment",
     "one_endpoint": True,
     "readings": ({"from": "summary", "field": "hydrophobic_moment_alpha_proxy", "rises_with": HIGHER},)},
    {"key": "amp_signal",
     "words": ("amp 概率", "amp概率", "抗菌肽概率", "amp probability", "amp 信号", "amp信号", "amp signal"),
     "label_zh": "AMP 概率", "label_en": "AMP probability",
     "one_endpoint": True,
     "readings": ({"from": "prediction", "model": r"macrel_amp_classifier_external",
                   "key": "amp_probability", "rises_with": HIGHER},)},
    {"key": "hemolysis_risk",
     "words": ("溶血", "hemoly*", "haemoly*", "hc50"),
     "label_zh": "溶血风险", "label_en": "hemolysis risk",
     "one_endpoint": True,
     "readings": ({"from": "prediction", "model": r"hc50_random_forest_baseline",
                   "key": "hc50_uM", "rises_with": LOWER},
                  {"from": "prediction", "model": r"hemopi2_hc50_external",
                   "key": "hc50_uM", "rises_with": LOWER},
                  {"from": "prediction", "model": r"macrel_amp_classifier_external",
                   "key": "hemolytic_probability", "rises_with": HIGHER})},
    {"key": "predicted_mic",
     # "mic50" as well as "mic": the endpoint this project's own conditions table insists
     # on for a cationic peptide is MIC50, and a strict boundary after "mic" does not reach
     # it -- the metric would go unrecognised in exactly the sentences written correctly.
     "words": ("mic", "mic50", "mic90", "最低抑菌浓度"),
     "label_zh": "预测 MIC", "label_en": "predicted MIC",
     # One reading per organism model, and they are not opinions about one endpoint:
     # a candidate may genuinely be the lowest MIC against S. aureus and not against
     # Gram-negatives, so a disagreement between them is biology, not a model conflict.
     "one_endpoint": False,
     # A sentence about activity that also writes the letters MIC means one claim, not two
     # opposite ones: "预测活性最强（MIC 7.6）" asserts the lowest MIC, and checking it as a
     # claim about the highest MIC as well would contradict the sentence with itself.
     "superseded_by": ("predicted_activity",),
     "readings": ({"from": "prediction", "model": r"mic_[a-z_]*random_forest_baseline",
                   "key": None, "rises_with": HIGHER},)},
    {"key": "predicted_activity",
     "words": ("活性", "activit*", "potenc*", "效力"),
     "label_zh": "预测活性（由 MIC 排序）", "label_en": "predicted activity (ordered by MIC)",
     "one_endpoint": False,
     # 溶血活性 and haemolytic activity are the haemolysis endpoint, not this one. The bare
     # word is what a live draft used -- "预测活性偏低" -- so it stays, and the compound
     # defers to the endpoint it actually names.
     "superseded_by": ("hemolysis_risk",),
     "readings": ({"from": "prediction", "model": r"mic_[a-z_]*random_forest_baseline",
                   "key": None, "rises_with": LOWER},)},
    {"key": "net_charge",
     "words": ("净电荷", "net charge*", "阳离子性", "cationicity"),
     "label_zh": "净电荷", "label_en": "net charge",
     "one_endpoint": True,
     "readings": ({"from": "summary", "field": "net_charge_at_ph_7_4", "rises_with": HIGHER},)},
)


# What a comparative asserts about the quality, and how strict the saved ordering has to
# be about it. "top" means the claim puts the candidate at the head of the batch; "half"
# means it only claims the better side, so the test is the batch median -- stated here
# because "comparatively low" has to mean something checkable to be checkable at all.
# A candidate exactly at the median passes: the boundary belongs to the draft.
#
# Absolute intensifiers are deliberately absent. "净电荷很高" says the number is large,
# not that it beats the others, and reading it as a ranking would invent the claim.
COMPARATIVES = (
    ("风险最低", "less", "top"), ("风险最小", "less", "top"),
    ("风险较低", "less", "half"), ("风险更低", "less", "half"), ("风险偏低", "less", "half"),
    ("风险低", "less", "half"), ("风险小", "less", "half"),
    ("最安全", "less", "top"), ("更安全", "less", "half"), ("较安全", "less", "half"),
    ("最高", "more", "top"), ("最强", "more", "top"), ("最大", "more", "top"),
    ("领先", "more", "top"), ("居首", "more", "top"), ("最多", "more", "top"),
    ("最低", "less", "top"), ("最小", "less", "top"), ("最弱", "less", "top"),
    ("最少", "less", "top"),
    ("更高", "more", "half"), ("较高", "more", "half"), ("偏高", "more", "half"),
    ("更强", "more", "half"), ("较强", "more", "half"),
    ("更低", "less", "half"), ("较低", "less", "half"), ("偏低", "less", "half"),
    ("更弱", "less", "half"), ("较弱", "less", "half"),
    ("lowest risk", "less", "top"), ("safest", "less", "top"),
    ("lower risk", "less", "half"), ("safer", "less", "half"),
    ("highest", "more", "top"), ("strongest", "more", "top"), ("greatest", "more", "top"),
    ("leading", "more", "top"), ("leads", "more", "top"), ("the most", "more", "top"),
    ("lowest", "less", "top"), ("weakest", "less", "top"), ("smallest", "less", "top"),
    ("the least", "less", "top"),
    ("higher", "more", "half"), ("stronger", "more", "half"),
    ("lower", "less", "half"), ("weaker", "less", "half"),
)


# A quality a draft attaches to a candidate that no saved model ranks at all. The trigger
# is a closed list of affirmative phrases, not the bare topic word: "表达路线待验证" is a
# correct statement about the same topic and must not be touched. `coverage` is the word
# that would have to appear in model_readiness.task_coverage for a model to exist, and
# `guidance` is the word the evaluation's own interpretation_guidance uses when it says
# this cannot be established -- both must hold, so the finding quotes saved text.
UNRANKED_QUALITIES = (
    {"key": "recombinant_expression", "coverage": "expression", "guidance": "expression",
     "label_zh": "表达难易", "label_en": "ease of expression",
     "words": ("表达友好", "易表达", "容易表达", "好表达", "表达性好", "表达更容易",
               "expression-friendly", "expression friendly", "easy to express",
               "easier to express", "expresses well")},
    {"key": "formulation_ease", "coverage": "formulation", "guidance": "formulation",
     "label_zh": "制剂难易", "label_en": "ease of formulation",
     "words": ("制剂友好", "易制剂", "更易制剂", "容易制剂", "formulation-friendly",
               "easier to formulate", "easy to formulate")},
)


def _number(value):
    return (float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
            and value == value and abs(value) != float("inf") else None)


def _reading_values(payload, spec):
    """Every candidate's value for one reading, keyed by the reading's own name.

    A prediction spec can match several models -- one MIC regressor per organism -- and
    each becomes its OWN ordering under its own model name. Pooling them would rank one
    candidate's S. aureus MIC against another's Gram-negative MIC and call the result an
    ordering, which is the mistake this repository calls one number per quantity.
    """
    found = {}
    if spec["from"] == "summary":
        for row in payload.get("summary") or []:
            cid = str(row.get("candidate_id") or "")
            value = _number(row.get(spec["field"]))
            if cid and value is not None:
                found.setdefault(spec["field"], {})[cid] = value
        return found
    for candidate in payload.get("candidates") or []:
        cid = str(candidate.get("candidate_id") or "")
        if not cid:
            continue
        for prediction in candidate.get("predictions") or []:
            name = str(prediction.get("model_name") or "")
            if not re.fullmatch(spec["model"], name):
                continue
            raw = prediction.get("value")
            if spec.get("key"):
                raw = raw.get(spec["key"]) if isinstance(raw, dict) else None
            value = _number(raw)
            if value is None:
                continue
            label = name + ("." + spec["key"] if spec.get("key") else "")
            found.setdefault(label, {})[cid] = value
    return found


def orderings_from_payload(payload):
    """The orderings one saved evaluation payload already implies.

    Ranked with more of the quality first, so a position is read the same way whichever
    direction the underlying number runs. Two candidates are enough for a ranking; one
    is not an ordering and is left out rather than reported as a batch of one.
    """
    if not isinstance(payload, dict):
        return []
    blocks = []
    for quality in QUALITIES:
        readings = []
        for spec in quality["readings"]:
            for label, values in sorted(_reading_values(payload, spec).items()):
                if len(values) < 2:
                    continue
                sign = 1.0 if spec["rises_with"] == HIGHER else -1.0
                ranked = sorted(values.items(), key=lambda item: (-sign * item[1], item[0]))
                readings.append({
                    "reading": label,
                    "more_of_the_quality_is": spec["rises_with"],
                    "candidates_ranked": len(ranked),
                    "median_value": round(statistics.median(values.values()), 6),
                    "ranked_most_first": [{"candidate_id": cid, "value": value, "position": index}
                                          for index, (cid, value) in enumerate(ranked, 1)],
                    "limitation": RANK_LIMITATION})
        if readings:
            blocks.append({"quality": quality["key"],
                           "label_zh": quality["label_zh"], "label_en": quality["label_en"],
                           "named_in_a_draft_by": list(quality["words"]),
                           "independent_readings_of_one_endpoint": quality["one_endpoint"],
                           "readings": readings})
    return blocks


def unranked_qualities_from_payload(payload):
    """Qualities this saved evaluation neither models nor ranks, in its own words.

    Both halves are read off the payload: no key in model_readiness.task_coverage names
    the task, and the interpretation_guidance saved in the same payload says the
    heuristics do not establish it. Add a model that covers expression and this stops
    firing, which is the correct behaviour.
    """
    if not isinstance(payload, dict):
        return []
    coverage = " ".join(str(k) for k in ((payload.get("model_readiness") or {})
                                         .get("task_coverage") or {})).lower()
    guidance = " ".join(str(v) for v in (payload.get("interpretation_guidance") or {}).values())
    found = []
    for quality in UNRANKED_QUALITIES:
        if quality["coverage"] in coverage:
            continue
        said = next((" ".join(str(v).split()) for v in (payload.get("interpretation_guidance") or {}).values()
                     if quality["guidance"] in str(v).lower()), "")
        if not said or quality["guidance"] not in guidance.lower():
            continue
        found.append({"quality": quality["key"],
                      "label_zh": quality["label_zh"], "label_en": quality["label_en"],
                      "named_in_a_draft_by": list(quality["words"]),
                      "no_model_covers_it": "No task in model_readiness.task_coverage names "
                                            + quality["coverage"] + ".",
                      "the_evaluation_says": said})
    return found


def saved_orderings(store, thread_id, snapshot):
    """Orderings and unranked qualities from every evaluation saved in this thread.

    Per evaluation, not merged: two batches are two orderings, and a candidate's position
    belongs to the batch it was generated with. A claim is checked against the orderings
    that actually contain that candidate.
    """
    orderings, unranked = [], []
    for item in snapshot.get("research_items") or []:
        if item.get("kind") != "evaluation":
            continue
        try:
            payload = store.item(thread_id, item["id"])["payload"]
        except Exception:
            continue
        blocks = orderings_from_payload(payload)
        if blocks:
            orderings.append({"evaluation_id": item["id"], "qualities": blocks})
        for quality in unranked_qualities_from_payload(payload):
            if not any(q["quality"] == quality["quality"] for q in unranked):
                unranked.append({"evaluation_id": item["id"], **quality})
    return orderings, unranked


CANDIDATE_ID = re.compile(r"\bAMP-[0-9a-f]{6}-\d{3}\b")
_BRACKETS = {"(": ")", "（": "）", "[": "]", "【": "】"}
# A full stop between digits is a decimal point. The first version of this split
# "AMP-5ca4ef-012 在 AMP 概率（0.782）和两亲性指标上领先" at the dot in 0.782, so the
# span handed to the check was "在 AMP 概率（0" and the false comparative was never read.
_CLAUSE_BREAK = re.compile(r"[。！？!?\n]|．|(?<!\d)\.(?!\d)")
# An adversative separates two claims as firmly as a comma: "表达友好但预测活性偏低" is
# two assertions, and pairing the comparative in the second with the quality in the first
# would check the wrong ordering.
_PHRASE_BREAK = re.compile(r"[，,；;、:：]|但是|但|(?<![a-z])but(?![a-z])|(?<![a-z])however(?![a-z])",
                           re.I)


def _candidate_spans(draft, known_ids):
    """Each candidate ID in the draft, with the text that speaks about it.

    From the ID to the next ID or the end of its sentence, whichever comes first. The
    live sentence put three candidates in one sentence separated by semicolons, so
    "whose claim is this" cannot be answered per sentence; it can be answered by whose
    name the text is standing under.
    """
    marks = [(m.start(), m.end(), m.group()) for m in CANDIDATE_ID.finditer(draft)
             if not known_ids or m.group() in known_ids]
    spans = []
    for index, (start, end, cid) in enumerate(marks):
        stop = marks[index + 1][0] if index + 1 < len(marks) else len(draft)
        ends = _CLAUSE_BREAK.search(draft, end, stop)
        spans.append((cid, end, draft[end:ends.start() if ends else stop]))
    return spans


def _phrases(text):
    """Sub-clauses of one candidate's span, splitting only outside brackets.

    "AMP 概率（0.782）和两亲性指标上领先" is one claim; a split that counted a comma
    inside a parenthesis would cut a value away from the metric it belongs to.
    """
    breaks, stack = [], []
    for index, char in enumerate(text):
        if char in _BRACKETS:
            stack.append(_BRACKETS[char])
        elif stack and char == stack[-1]:
            stack.pop()
        elif not stack:
            found = _PHRASE_BREAK.match(text, index)
            if found and (not breaks or index >= breaks[-1][1]):
                breaks.append((index, found.end()))
    out, start = [], 0
    for at, after in breaks:
        out.append((start, text[start:at]))
        start = after
    out.append((start, text[start:]))
    return [(offset, piece) for offset, piece in out if piece.strip()]


def _found_at(haystack, needle):
    """Where a draft names something, matching ASCII names on word boundaries.

    "mic" is inside "microdilution" and "broth microdilution MIC50" is a real sentence in
    this project's own reports, so a substring match would read a method name as a metric.
    A trailing "*" marks a stem instead, where the boundary is the problem rather than the
    fix: "amphipath" with a closing boundary matches nothing a draft writes -- not
    amphipathic, not amphipathicity -- and "hemolys" matches neither hemolysis nor
    hemolytic, so the whole English half of this table was dead until the stems were marked.
    Chinese has no such boundary and is matched as written.
    """
    if needle.isascii():
        stem = needle.endswith("*")
        pattern = (r"(?<![a-z0-9])" + re.escape(needle.rstrip("*"))
                   + ("" if stem else r"(?![a-z0-9])"))
        match = re.search(pattern, haystack, re.I)
        return match.start() if match else -1
    return haystack.lower().find(needle.lower())


def _qualities_named(phrase):
    """Which ranked qualities a sub-clause names, each with where it starts."""
    named = []
    for quality in QUALITIES:
        at = min((pos for pos in (_found_at(phrase, word) for word in quality["words"]) if pos >= 0),
                 default=-1)
        if at >= 0:
            named.append((at, quality))
    return sorted(named, key=lambda item: item[0])


def _comparative_in(phrase):
    """The comparative a sub-clause uses, longest phrase first.

    Longest first because "风险最低" and "最低" both match the same text and only the
    first reads the sentence correctly; the shorter one would check the risk ordering
    in the wrong direction.
    """
    best = None
    for word, polarity, strictness in COMPARATIVES:
        at = _found_at(phrase, word)
        if at < 0:
            continue
        if best is None or len(word) > len(best[0]):
            best = (word, polarity, strictness, at)
    return best


def _position_of(reading, candidate_id):
    return next((row for row in reading["ranked_most_first"]
                 if row["candidate_id"] == candidate_id), None)


def _claim_holds(reading, row, polarity, strictness):
    """Whether one saved reading supports the claim, and nothing more.

    `polarity` is what the draft asserts about the quality and `strictness` is how much:
    "top" is the head of this batch, "half" is the better side of its median. Ties at the
    extreme value pass, and a candidate sitting exactly on the median passes, because a
    boundary this check invented must not decide a researcher's reading.
    """
    rows = reading["ranked_most_first"]
    sign = 1.0 if reading["more_of_the_quality_is"] == HIGHER else -1.0
    amount = sign * row["value"]
    if strictness == "top":
        extreme = max(sign * other["value"] for other in rows) if polarity == "more" \
            else min(sign * other["value"] for other in rows)
        return amount == extreme
    median = sign * reading["median_value"]
    return amount >= median if polarity == "more" else amount <= median


def _position_text(reading, row, chinese):
    """The candidate's place among the saved values, read from whichever end is nearer.

    Stated about the VALUE and never about the quality, because the two run opposite ways
    for half these readings. The first version ranked by "more of the quality first" and
    printed AMP-5ca4ef-002's HC50 of 264.25 uM as "16 条中第 15" -- its rank as the 15th
    most haemolytic, under a number a reader takes for an HC50, where it is the 2nd
    highest of the batch. The rank and the number disagreed in the same breath.
    """
    total = reading["candidates_ranked"]
    high = row["position"] if reading["more_of_the_quality_is"] == HIGHER else total - row["position"] + 1
    from_top = high <= (total + 1) // 2
    place = high if from_top else total - high + 1
    if chinese:
        end = "高" if from_top else "低"
        return ("%d 条中最%s" % (total, end)) if place == 1 else ("%d 条中第 %d %s" % (total, place, end))
    end = "highest" if from_top else "lowest"
    if place == 1:
        return "the %s of %d" % (end, total)
    suffix = "th" if place % 100 in (11, 12, 13) else {1: "st", 2: "nd", 3: "rd"}.get(place % 10, "th")
    return "%d%s %s of %d" % (place, suffix, end, total)


def _value_text(value):
    return ("%.4f" % value).rstrip("0").rstrip(".") if abs(value) < 1000 else "%.1f" % value


def _extreme_text(reading, polarity, chinese):
    """The value the batch actually holds at the end the claim put the candidate at."""
    sign = 1.0 if reading["more_of_the_quality_is"] == HIGHER else -1.0
    rows = reading["ranked_most_first"]
    best = (max if polarity == "more" else min)(rows, key=lambda row: sign * row["value"])
    return (("本批该读数的端值是 %s（%s）" % (_value_text(best["value"]), best["candidate_id"]))
            if chinese else
            ("the batch's value at that end is %s (%s)" % (_value_text(best["value"]), best["candidate_id"])))


def _label(quality, reading, chinese, with_reading):
    name = quality["label_zh"] if chinese else quality["label_en"]
    return (name + "（" + reading["reading"] + "）") if (with_reading and chinese) else            (name + " (" + reading["reading"] + ")") if with_reading else name


def _reading_line(quality, reading, row, holds, polarity, chinese, with_reading):
    label = _label(quality, reading, chinese, with_reading)
    place = _position_text(reading, row, chinese)
    if chinese:
        return ("%s %s，%s；%s" % (label, _value_text(row["value"]), place,
                                  "与这句一致" if holds else "与这句不一致，" + _extreme_text(reading, polarity, chinese)))
    return ("%s is %s, %s; %s" % (label, _value_text(row["value"]), place,
                                  "consistent with the claim" if holds else
                                  "not consistent with the claim -- " + _extreme_text(reading, polarity, chinese)))


def _restatement(checked, chinese):
    """The claim rewritten as the positions the evaluation saved, in the draft's language."""
    parts = []
    for quality, reading, row, _ in checked:
        with_reading = sum(1 for other, _, _, _ in checked if other["key"] == quality["key"]) > 1
        parts.append("%s %s（%s）" % (_label(quality, reading, chinese, with_reading),
                                     _value_text(row["value"]), _position_text(reading, row, chinese))
                     if chinese else
                     "%s %s (%s)" % (_label(quality, reading, chinese, with_reading),
                                     _value_text(row["value"]), _position_text(reading, row, chinese)))
    return ("、".join(parts)) if chinese else (", ".join(parts))


_LEAD_IN_ZH = ("在", "的")


def _replaceable_span(phrase, first_quality_at, comparative):
    """The span to replace, and the glue the replacement has to start with.

    A comparative can govern two qualities at once -- "在 AMP 概率和两亲性指标上领先" --
    so replacing the comparative word alone leaves the sentence asserting the correction
    about both. The whole "在 ... 领先" goes instead, which only works when the draft
    actually wrote that lead-in; where it did not, this returns nothing and the finding
    travels without a replacement rather than splicing broken prose under a researcher.

    The lead-in is what makes this Chinese in practice: English puts the comparative BEFORE
    the quality -- "the highest hydrophobic moment" -- and never ends that head in 在 or 的,
    so an English draft gets the finding with its position in `correction` and the rewrite
    comes from the reviewer, which is what REVIEW_RULES asks it for. Chinese can put them in
    that order too ("有最高的两亲性"), which is why the span must also run forwards: a first
    version without that check spliced the correction in front of the wording it was
    correcting and left the comparative standing.
    """
    end = comparative[3] + len(comparative[0])
    head = phrase[:first_quality_at].rstrip()
    if not head.endswith(_LEAD_IN_ZH):
        return None
    start = len(head) - 1
    return (start, end, "的 ") if start < end else None


def comparison_findings(context):
    """Comparatives in the draft that the saved orderings do not support.

    Three outcomes, and only these: every saved reading agrees with the claim and nothing
    is reported; every reading contradicts it; or the readings are independent opinions
    about one endpoint and they disagree about this candidate, which means the draft chose
    one of them without saying so. A quality with no saved reading is not reported here --
    that is what unranked_quality_findings answers, from saved text.
    """
    draft = str(context.get("draft") or "")
    orderings = context.get("candidate_orderings") or []
    if not draft or not orderings:
        return []
    chinese = bool(re.search(r"[\u4e00-\u9fff]", draft))
    known = {row["candidate_id"] for batch in orderings for quality in batch["qualities"]
             for reading in quality["readings"] for row in reading["ranked_most_first"]}
    findings = []
    for candidate_id, span_at, span in _candidate_spans(draft, known):
        batches = [batch for batch in orderings
                   if any(_position_of(reading, candidate_id)
                          for quality in batch["qualities"] for reading in quality["readings"])]
        if not batches:
            continue
        by_key = {quality["quality"]: quality for quality in batches[-1]["qualities"]}
        for phrase_at, phrase in _phrases(span):
            comparative = _comparative_in(phrase)
            named = _qualities_named(phrase)
            if not comparative or not named:
                continue
            word, polarity, strictness, _ = comparative
            checked, failed, split, anchors = [], [], [], []
            for at, quality in named:
                block = by_key.get(quality["key"])
                superseded = quality.get("superseded_by") or ()
                if not block or any(other["key"] in superseded for _, other in named):
                    continue
                verdicts = [(reading, row, _claim_holds(reading, row, polarity, strictness))
                            for reading in block["readings"]
                            for row in [_position_of(reading, candidate_id)] if row]
                if not verdicts:
                    continue
                anchors.append(at)
                checked.extend((quality, reading, row, holds) for reading, row, holds in verdicts)
                if not any(holds for _, _, holds in verdicts):
                    failed.append(quality["key"])
                elif block["independent_readings_of_one_endpoint"] and not all(h for _, _, h in verdicts):
                    split.append(quality["key"])
            if not checked or (not failed and not split):
                continue
            finding = _finding(candidate_id, comparative, phrase, min(anchors),
                               checked, failed, split, polarity, chinese, draft)
            if finding:
                findings.append(finding)
    return findings[:6]


def _finding(candidate_id, comparative, phrase, first_quality_at,
             checked, failed, split, polarity, chinese, draft):
    quote = phrase.strip()
    if not quote or draft.count(quote) != 1:
        return None
    word = comparative[0]
    # The objection a researcher reads is truncated to 300 characters, so what is wrong
    # goes in `correction` and the rest of the evidence in `basis`, contradicting readings
    # first. The first version said "every relevant reading runs against 领先" while one of
    # the two it had just checked agreed with it -- the message naming something the
    # condition had not tested.
    at_fault = [row for row in checked if row[0]["key"] in failed or row[0]["key"] in split]
    rest = [row for row in checked if row not in at_fault]
    repeated = {quality["key"] for quality, _, _, _ in checked
                if sum(1 for other, _, _, _ in checked if other["key"] == quality["key"]) > 1}
    lines = [_reading_line(quality, reading, row, holds, polarity, chinese, quality["key"] in repeated)
             for quality, reading, row, holds in at_fault + rest]
    # For a contradicted quality at_fault holds exactly the readings that contradict it;
    # for a split one it holds both sides, which is the whole point of saying so.
    wrong = _restatement(at_fault, chinese)
    if chinese:
        correction = (("把「%s」改成说清用的是哪个读数：%s。同一端点的已保存读数把这条候选放在相反的半区，"
                       "两个都写，或说明用的是哪一个。" % (word, wrong)) if split else
                      ("把「%s」改写成已落盘的位置：%s。" % (word, wrong)))
        basis = "已保存 evaluation 里 %s 的位置：%s。%s" % (candidate_id, "；".join(lines), RANK_LIMITATION)
    else:
        correction = (('Rewrite "%s" so it names the reading it means: %s. Saved readings of the same '
                       'endpoint put this candidate on opposite sides of the batch; give both, or say '
                       'which one.' % (word, wrong)) if split else
                      ('Rewrite "%s" as the saved position: %s.' % (word, wrong)))
        basis = "Saved evaluation positions for %s: %s. %s" % (candidate_id, "; ".join(lines), RANK_LIMITATION)
    positions = ("；" if chinese else "; ").join(
        _reading_line(quality, reading, row, holds, polarity, chinese, quality["key"] in repeated)
        for quality, reading, row, holds in at_fault)
    finding = {"kind": "numeric_contradiction", "quote": quote,
               "correction": correction, "basis": basis, "replacement": "",
               "check": "saved_candidate_ordering_check", "candidate_id": candidate_id,
               "positions": positions,
               "qualities_contradicted": failed, "qualities_whose_readings_disagree": split}
    # A split verdict is a judgement about which model to believe, which this check does
    # not make and must not splice; it reports both positions and leaves the sentence.
    span = None if split else _replaceable_span(phrase, first_quality_at, comparative)
    if span:
        start, end, glue = span
        lead = phrase.find(quote)
        if lead <= start and end <= lead + len(quote):
            finding["replacement"] = (quote[:start - lead] + glue + _restatement(checked, chinese)
                                      + quote[end - lead:])
    return finding


def unranked_quality_findings(context):
    """A quality claimed for a candidate that the saved evaluation neither models nor ranks.

    Quoting the evaluation's own interpretation_guidance, not a judgement of this module's:
    the live draft said AMP-5ca4ef-003 was 表达友好, and the payload it was written from
    says in so many words that heuristics do not establish better expression.
    """
    draft = str(context.get("draft") or "")
    unranked = context.get("qualities_without_saved_evidence") or []
    if not draft or not unranked:
        return []
    chinese = bool(re.search(r"[\u4e00-\u9fff]", draft))
    findings = []
    for candidate_id, _, span in _candidate_spans(draft, set()):
        for quality in unranked:
            hits = [(pos, word) for pos, word in
                    ((_found_at(span, word), word) for word in quality["named_in_a_draft_by"]) if pos >= 0]
            if not hits:
                continue
            at, word = min(hits)
            quote = span[at:at + len(word)]
            if draft.count(quote) != 1:
                continue
            label = quality["label_zh"] if chinese else quality["label_en"]
            findings.append({
                "kind": "biological_overclaim", "quote": quote, "replacement": "",
                "check": "quality_without_saved_evidence", "candidate_id": candidate_id,
                "quality": quality["quality"],
                "correction": ("删掉这个说法，或改成这批评估实际保存的描述符数值：%s这一项没有模型输出，"
                               "也没有排序可以支持它。" % label) if chinese else
                              ("Drop this or state the descriptor the evaluation actually saved: "
                               "there is no model output and no ordering for %s." % label),
                "positions": (("%s这一项这批评估没有模型输出，也没有排序" % label) if chinese else
                              ("this evaluation has no model output and no ordering for %s" % label)),
                "basis": ("%s %s" % (quality["no_model_covers_it"], quality["the_evaluation_says"]))})
    return findings[:4]


def carries_a_candidate_comparison(text):
    """Whether a draft ranks a named candidate on a quality at all, orderings aside.

    The chat review gate exempts a short answer as a routine receipt, and the answer
    this project's lead candidate was chosen from was exempt by fifty-two characters:
    448 of them, three candidate IDs, three rankings, and no review event anywhere in
    the task. Length is not what makes an answer consequential. Naming a candidate and
    putting it ahead of the others is.
    """
    for _, _, span in _candidate_spans(str(text or ""), set()):
        for _, phrase in _phrases(span):
            if _comparative_in(phrase) and _qualities_named(phrase):
                return True
    return False


def saved_ordering_findings(context):
    """Both checks, in one list, for the pre-save review to merge with the reviewer's own."""
    return comparison_findings(context) + unranked_quality_findings(context)


# A candidate ID the server's own notice introduces, where the model named none. The
# question card's dossier-read guard scopes itself to the candidate IDs in the question,
# and a notice that named the batch's extreme holder made it demand dossier reads for
# three candidates nobody had proposed -- a refusal caused by the server's own text, and
# one the model cannot act on. The reviewer's packet keeps them; the card does not.
_ID_IN_BRACKETS = re.compile(r"\s*[（(](AMP-[0-9a-f]{6}-\d{3})[）)]")


def ordering_notice(findings, chinese, already_names=""):
    """The saved positions as one notice, for a question card to print above its options.

    The chat answer is not the only prose a researcher decides from. In the live thread the
    option they clicked was labelled 以模型上AMP概率和两亲性/结构特征最高的候选为主, and the
    card's option descriptions carried 模型预测溶血风险低 and 重组表达友好 as well -- the same
    three claims, on the surface they actually acted on. The card keeps the options as
    written, as it does for an inverted measured window: what goes on the card is the
    position the evaluation saved, where the card already carries the basis of the choice.
    """
    if not findings:
        return ""
    keep = lambda match: match.group(0) if match.group(1) in already_names else ""
    rows = [("- 「%s」：%s" % (f["quote"], _ID_IN_BRACKETS.sub(keep, f.get("positions") or f["correction"])))
            if chinese else
            ('- "%s": %s' % (f["quote"], _ID_IN_BRACKETS.sub(keep, f.get("positions") or f["correction"])))
            for f in findings[:4]]
    head = ("**下面这几处比较在已保存的评估排序里对不上。**" if chinese else
            "**These comparisons do not match the orderings saved with this evaluation.**")
    tail = ("位置是本批在该读数下的排名，不是这条肽的性质。" if chinese else
            "A position is a rank within this batch under that reading, not a property of the peptide.")
    return head + "\n" + "\n".join(rows) + "\n" + tail
