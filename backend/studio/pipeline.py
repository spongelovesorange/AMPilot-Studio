"""The stages an AMP design goes through, tracked outside the model.

Every guard in this codebase so far is action-local: it looks at one tool call,
one answer, one declined choice. The research on agent workflow compliance is
consistent that this is the wrong altitude -- an action-local check cannot guide
an agent through a multi-step procedure, and a model handed a multi-step pipeline
heads for the terminal state and drops the intermediate work on the way. This
codebase has its own example: a formulation review tool that went uncalled
through the exact turn it was built for, with every existing gate satisfied,
because no gate was watching the procedure.

So the stages live here as data, their completion is computed from what the
research actually holds, and the reconciliation loop reads the result. The model
is not asked to remember the pipeline and is not trusted to report on it.

Two design choices worth keeping.

It reports, it does not block. A report that skips the formulation stage is
sometimes right -- a pure sequence-design question does not need one -- so the
gap is named to the model and shown to the researcher rather than refused. What
is not acceptable is the gap being invisible.

Completion is evidence, never intent. A stage is done when the research holds its
output: a saved item, a recorded screen, an emitted card. Nothing here reads the
model's prose for whether it thinks it did something.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence


@dataclass(frozen=True)
class Stage:
    key: str
    name_en: str
    name_zh: str
    # What a researcher gets out of it, in their words rather than the tool's.
    gives_en: str
    gives_zh: str
    # Stages whose absence makes a handoff document incomplete rather than merely
    # early. A design question answered without generating anything is fine; a
    # handoff that never characterised its candidates is not.
    needed_for_handoff: bool = True
    # Whether a turn can be asked to produce this as an act of its own. Design
    # constraints come with a generation batch and testing conditions are emitted
    # automatically, so neither is something to tell a turn to go and do.
    actionable: bool = True
    # Which phase of the field's own workflow this belongs to. Twelve stages on one line is a
    # wall; five phases is something a researcher can hold. The grouping follows the arc the
    # AMP design reviews describe -- discovery and characterisation, rational or de novo
    # design, computational prediction and optimisation, then experimental validation -- cut
    # where this software actually stops. Validation is not here, and the interface says so
    # rather than implying the work ends at the handoff.
    phase: str = "framing"
    # The tools whose output closes this stage. The agent-evaluation practice states the rule
    # plainly: a plan step says what tool to use, what input it needs and how to verify
    # success, and the verification runs on the artifact the tool produced rather than on the
    # agent reporting that it is finished. Naming the call was the piece missing from 下一步 --
    # it gave the stage and left the act to be guessed, and a researcher who had chosen
    # 重组表达 and two candidates was handed 制剂方案 instead of a plasmid map.
    produced_by: tuple = ()


STAGES: List[Stage] = [
    Stage("scenario", "Scope and target", "场景与目标",
          "what it is for, against what, in what form", "用在哪、对什么、什么形式", phase="framing"),
    Stage("precedent", "Precedent", "先例调研",
          "whether anyone has done this and what they reported", "别人做没做过、结果怎么样", phase="framing"),
    Stage("constraints", "Design constraints", "设计约束",
          "the length, charge and chemistry the batch was asked for", "这批是按什么长度、电荷、化学要求生成的",
          actionable=False, phase="design"),
    Stage("generation", "Sequences", "序列生成", "the candidate sequences", "候选序列", phase="design",
          produced_by=("prepare_candidates",)),
    Stage("characterization", "Computed characterisation", "计算表征",
          "every descriptor computed per candidate", "每条候选的全部计算指标", phase="evaluation",
          produced_by=("evaluate_candidates", "prepare_candidates")),
    Stage("screening", "Screening against a requirement", "计算筛选",
          "how many candidates actually meet a stated requirement", "有几条真的满足给定要求",
          needed_for_handoff=False, phase="evaluation", produced_by=("screen_candidates",)),
    Stage("shortlist", "Shortlist", "候选收窄",
          "which candidates are being taken forward, and on what grounds",
          "哪几条往下走、凭什么", phase="evaluation"),
    # Split, because one stage carried two things with different applicability and one struck the
    # other out. A request with no product form has no formulation to design -- but it always has
    # somewhere the peptide has to work, and for a bench screen that is the assay medium, which is
    # the single most consequential choice in the whole measurement. Twelve threads marked this
    # stage "not applicable" and with it lost the environment, which was never not applicable.
    # Not actionable, for the reason the field above gives: no turn can be told to go and do
    # this one. Nothing produces it -- it is recorded when the formulation review reads the
    # matrix, or when the testing-conditions card states it -- and unlike the shortlist it has
    # no question of its own either. Left actionable it became the next step the moment the
    # shortlist closed, and the step named a stage with no act: `closed_by` is omitted when a
    # stage has no produced_by, so the turn was handed "Use environment" and nothing to do
    # about it. What a turn does with that is ask another clarification, and the next turn
    # arrives in the same state and asks another. A live English run answered the food, the
    # product, the batch, the shortlist and the addition timing and then sat at 7 of 12 while
    # the route, the formulation and the handoff waited behind a stage that could not be
    # worked on -- two more questions and no stage closed. Non-actionable, it closes where it
    # is actually recorded and the frontier moves on to formulation, which owns a real call.
    Stage("environment", "Use environment", "使用环境",
          "where these have to work, and what that does to them", "这些肽要在哪里起作用、那里会对它们做什么",
          actionable=False, phase="translation"),
    Stage("formulation", "Formulation", "制剂方案",
          "the dosage form and what it has to survive", "做成什么剂型、它要扛住什么", phase="translation",
          produced_by=("review_formulation",)),
    Stage("production", "Production route", "生产路线",
          "synthesis or expression, and what that commits to", "化学合成还是表达，以及它意味着什么",
          needed_for_handoff=False, phase="translation",
          # preview_construct is NOT here, though it is the construct tool an agent reaches
          # for first: it ran 42 times in real research. A concept-only call saves a
          # construct item with sequence_record None, so has_sequence is False and
          # a_construct_exists rejects it -- it can only close this stage if it was handed a
          # checksummed GenBank, which is design_expression_insert's job anyway. Offering it
          # here put it in next_step's closed_by and in the turn's instruction ("call
          # design_expression_insert or preview_construct and save the result"), so the
          # normal call produced a card, left the stage owed, and the same instruction came
          # back the next turn. produced_by is advice about which tool to reach for; the gate
          # still judges the artifact, so a preview that does carry DNA closes it as before.
          produced_by=("design_expression_insert", "synthesis_order_form")),
    Stage("assay_conditions", "Testing conditions", "测试条件规范",
          "how to test these so the number means something", "怎么测这些肽，测出来的数才算数",
          actionable=False, phase="handoff"),
    Stage("handoff", "Handoff document", "交接文档",
          "the saved plan someone can act on", "可以据以行动的那份保存文档", phase="handoff",
          produced_by=("assemble_research_report",)),
]

STAGE_BY_KEY = {stage.key: stage for stage in STAGES}

# The five phases, in order, with the name a researcher reads. The last entry is not a phase
# of this software at all: experimental validation is where the work goes next, and naming it
# is how the interface says where it stops instead of implying the handoff is the end.
PHASES: List[Dict[str, str]] = [
    {"key": "framing", "name_zh": "\u7acb\u9898", "name_en": "Framing"},
    {"key": "design", "name_zh": "\u8bbe\u8ba1", "name_en": "Design"},
    {"key": "evaluation", "name_zh": "\u8ba1\u7b97\u8bc4\u4f30", "name_en": "Computational evaluation"},
    # "Translation" borrows a word the AMP literature spends on reaching the clinic, which is
    # nowhere near what this phase does: it picks a use environment, a formulation and a way
    # to make the peptide. The reviews name that pair directly -- formulation and delivery is
    # "considered as important as the discovery of new AMP sequences" -- so the phase is named
    # after what is in it. "Handoff" likewise never said handoff of what, or to whom.
    {"key": "translation", "name_zh": "\u5236\u5242\u4e0e\u751f\u4ea7", "name_en": "Formulation & production"},
    {"key": "handoff", "name_zh": "\u5b9e\u9a8c\u53f0\u4ea4\u63a5", "name_en": "Bench handoff"},
]

# The event kinds that can mark a stage complete. The store selects on these instead of
# taking a window of the most recent events of every kind: stage completion is a property
# of the whole research, and a window makes it a property of how much has happened lately.
STAGE_EVENT_KINDS = ("tool.completed", "research.milestone", "screening.checked")

# Below this a filter changes nothing a researcher would not do by reading the table, so the
# screening stage is scope rather than a gap. Kept here so the stage rule and the question
# that starts it cannot drift apart.
BATCH_WORTH_SCREENING = 5


def _tool_names(events: Sequence[Mapping[str, Any]]) -> set[str]:
    names = set()
    for event in events:
        if event.get("kind") != "tool.completed":
            continue
        data = event.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except Exception:
                continue
        if isinstance(data, dict) and data.get("name"):
            names.add(str(data["name"]))
    return names


def _event_kinds(events: Sequence[Mapping[str, Any]]) -> set[str]:
    return {str(event.get("kind") or "") for event in events}


def _milestone_kinds(events: Sequence[Mapping[str, Any]]) -> set[str]:
    kinds = set()
    for event in events:
        if event.get("kind") != "research.milestone":
            continue
        data = event.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except Exception:
                continue
        if isinstance(data, dict) and data.get("kind"):
            kinds.add(str(data["kind"]))
    return kinds


def _formulation_assessed_nothing(events: Sequence[Mapping[str, Any]]) -> bool:
    """Positively: every saved formulation review assessed zero candidates.

    Asked this way round on purpose. The stage is derived from research_items while the count
    lives on the milestone event, so a review that emits no milestone would be held open
    forever by the opposite test -- a stage that silently never completes is worse than one
    that completes early. This only withholds the stage when the record says, in as many
    words, that no candidate was reviewed.
    """
    saw = False
    for event in events:
        if event.get("kind") != "research.milestone":
            continue
        data = event.get("data")
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except Exception:
                continue
        if not isinstance(data, dict) or data.get("kind") != "formulation":
            continue
        if data.get("candidate_reviews") or data.get("assessments"):
            return False
        saw = "candidate_reviews" in data
    return bool(saw)


def _evaluated_rows(snapshot, load=None):
    """Every candidate row from every saved evaluation, with its constraint checks.

    A snapshot item carries metadata and not its payload, so a caller that has the store passes
    `load` to fetch it. Written once because both ledger questions need it and reading an item
    two ways is how this family of defects starts.
    """
    for item in snapshot.get("research_items") or []:
        if item.get("kind") != "evaluation":
            continue
        payload = item.get("payload")
        if not isinstance(payload, dict) and load is not None:
            try:
                payload = load(item["id"])
            except Exception:
                payload = None
        for row in (payload or {}).get("summary") or []:
            yield row


def requirements_a_candidate_misses(snapshot: Mapping[str, Any], candidate_id: str,
                                    load=None) -> List[Dict[str, Any]]:
    """The conditions this candidate was generated under that it does not satisfy.

    A requirements ledger, in the sense the systems-engineering practice means: every stated
    obligation carries the method that verifies it and the evidence that it was, so nothing is
    dropped between asking and delivering. The evaluation already writes that row per candidate
    -- constraint_checks, with the requested value and the observed one -- and nothing read it
    back. So the run asked for disulfide-rich peptides, received candidates that could not form
    a single pair, designed an expression construct for one of them and wrote a handoff, with
    the mismatch sitting in saved state the whole time.

    The protein-design literature is explicit about why this has to be checked after the fact
    rather than trusted: post-hoc filtering only works where the generator's reachable space
    overlaps what the filter wants, and a low overlap shows up as candidates that do not meet
    the condition they were asked for. The honest response to that is to say which requirement
    the generator could not serve -- not to loosen a different one.

    Nothing here reads the model's words. It reads the checks the evaluation computed.
    """
    missed: List[Dict[str, Any]] = []
    for row in _evaluated_rows(snapshot, load):
        if row.get("candidate_id") != candidate_id:
            continue
        for check in row.get("constraint_checks") or []:
            if check.get("status") == "mismatch":
                missed.append({**check, "candidate_id": candidate_id})
    return missed


def the_batch_missed_what_it_was_asked_for(snapshot: Mapping[str, Any],
                                           load=None) -> List[Dict[str, Any]]:
    """Conditions no candidate in the batch satisfies, which is a different fact.

    One candidate failing a condition is a candidate to drop. Every candidate failing it is the
    generator not serving the request, and the researcher is owed that sentence rather than a
    shortlist drawn from a batch that cannot meet their requirement.
    """
    by_constraint: Dict[str, Dict[str, Any]] = {}
    total: Dict[str, int] = {}
    for row in _evaluated_rows(snapshot, load):
        for check in row.get("constraint_checks") or []:
            name = str(check.get("constraint") or "")
            total[name] = total.get(name, 0) + 1
            if check.get("status") == "mismatch":
                by_constraint.setdefault(name, {**check, "candidates": 0})["candidates"] += 1
    return [row for name, row in by_constraint.items()
            if total.get(name) and row["candidates"] == total[name]]


def a_batch_exists_and_nobody_has_chosen(snapshot: Mapping[str, Any]) -> bool:
    """Candidates exist and none of them is on the record as chosen.

    Three things read this and they have to agree: review_formulation holds a whole-batch
    review until the shortlist exists, the milestone card says a review was made before
    one, and the delivery check treats a declared formulation as deferred rather than
    missing. When only the first two read it, a live turn was failed for not producing the
    formulation its own plan had promised and the tool was refusing to produce -- the
    researcher had asked for a threshold sweep, got all three gates, and lost the turn.

    Whether the researcher has chosen is asked elsewhere too, by researcher_chose_candidates,
    which is the predicate the choice gate on every tool already runs. This asked it a second
    way and the two disagreed: the candidate picker fills the composer with 就用这几条继续：
    AMP-…。其余的先不做。, a live researcher sent exactly that, researcher_chose_candidates
    returned the ID, and this returned "nobody has chosen" -- because it read only decisions
    and report dispositions, and a reply typed on a card is neither. The formulation was then
    held for a shortlist that existed, for the rest of the run. So it calls that predicate
    rather than keeping a narrower second copy; a shortlist is a shortlist wherever it landed.
    """
    if not any(item.get("kind") == "generation" for item in snapshot.get("research_items") or []):
        return False
    from studio.input_needs import researcher_chose_candidates
    return not (snapshot.get("candidate_dispositions") or researcher_chose_candidates(snapshot)
                or _recorded_dispositions(snapshot))


# What a decision keeps of the question it answered. A question about which direction to
# take the next batch carries every candidate ID in its context, so reading these as the
# researcher's choice turns any answer into a shortlist.
_THE_QUESTION_NOT_THE_ANSWER = frozenset({"question", "question_id", "proposal_context",
                                          "decision_context", "options", "recommendation",
                                          "why_it_matters", "design_brief", "source_message_id"})


def _recorded_dispositions(snapshot: Mapping[str, Any]) -> bool:
    """A shortlist counts when it is written down, not when it is said.

    Report dispositions are the durable record; a researcher decision naming
    candidates is the other. Prose in an answer is neither.
    """
    for artifact in snapshot.get("artifacts") or []:
        content = str(artifact.get("content") or "")
        if "纳入比较" in content or "Selected · proposed" in content:
            return True
    # The card labels its own options with the bare tail -- "006 + 010" -- so that is the form
    # the recorded answer takes. A live researcher picked exactly that, the choice was saved as
    # a scientific decision, and the shortlist stage stayed open because this looked only for
    # the full AMP-xxxxxx-NNN: the software refused to recognise the labels it had just written,
    # and went on telling them 下一步：候选收窄 after they had narrowed it.
    tails = {str(cid).rsplit("-", 1)[-1] for item in snapshot.get("research_items") or []
             for cid in (item.get("candidate_ids") or [])
             if str(cid).rsplit("-", 1)[-1].isdigit()}
    for decision in snapshot.get("decisions") or []:
        if decision.get("revoked"):
            continue
        payload = decision.get("payload") or {}
        # Only what they chose, never the question -- a question listing every candidate is not
        # a decision about any of them. That rule was written for the bare-tail match below and
        # not applied here, where the full-ID search read the whole payload: the decision keeps
        # the question it answered, and a question about which direction to take the next batch
        # carries every candidate ID in its context. A live run recorded 更保守的低溶血下一批 --
        # a direction, naming no candidate -- and this read it as a shortlist, which turned the
        # narrowing stage green and opened the gate that holds a whole-batch formulation review
        # until the researcher has actually chosen.
        # Everything except the question it answered. A denylist rather than a list of the
        # fields that carry the answer, because decisions are written by three paths with
        # three shapes -- a chosen option, a recorded proposal, a researcher's own note --
        # and an allowlist silently stops seeing a shape nobody updated it for.
        chose = " ".join(str(value) for key, value in payload.items()
                         if key not in _THE_QUESTION_NOT_THE_ANSWER) + " " + str(decision.get("title") or "")
        if re.search(r"AMP-[a-f0-9]{6}-\d{3}", chose):
            return True
        if any(re.search(r"(?<!\d)" + tail + r"(?!\d)", chose) for tail in tails):
            return True
    return False


# The two roles the software itself says are not the assembled construct. A reference
# imported from the catalogue is "Backbone/reference DNA; not the assembled AMP construct";
# a GenBank the RESEARCHER uploads gets `unconfirmed`, whose own message is "File role is
# unconfirmed; importing DNA does not identify it as an AMP construct". Either one used to
# close the production stage. The remaining role, candidate_construct, is what handoff.py
# has always required, and an item carrying no role at all is left alone: in real data
# every construct item with a sequence has one, so that shape is a fixture, not a vector.
_NOT_THE_CONSTRUCT = frozenset({"backbone_reference", "unconfirmed"})


def a_map_exists(snapshot):
    """Whether this research holds a rendered sequence map, whatever the DNA turned out to be.

    Not the same question as a_construct_exists, and sharing one predicate between them was
    wrong in the other direction: a backbone_reference or an unconfirmed upload is not the
    designed construct -- which is why the production stage must not close on it -- but
    reports.py does save a real feature map for it and App.vue renders it. Asking the construct
    predicate told a turn that "nothing in this research holds" an interactive map while the
    researcher was looking at one, and rewrote a completed plan item back to in_progress.
    """
    if any(item.get("kind") == "construct" and item.get("has_sequence") is not False
           for item in snapshot.get("research_items") or []):
        return True
    return any((attachment.get("payload") or {}).get("expression_design_provenance")
               for attachment in snapshot.get("attachments") or [])


def a_construct_exists(snapshot: Mapping[str, Any], not_by_task=None) -> bool:
    """Whether an expression construct has been produced, wherever and whenever it landed.

    Three places ask this and they had three answers, which cost a live turn. A researcher's
    run designed the insert and opened its plasmid map two turns earlier -- the .gb attachment
    AMP-0b92d9-013.ecoli-lic.designed.gb was on file, with its map view -- and then:

      * stage_status knew about the attachment, because that was fixed once, for this branch;
      * missing_declared_outputs counted a map only when the DELIVERING task made it, so a
        construct built two turns ago did not count and the turn was failed for not producing
        interactive_map, which it had already produced;
      * the menu's on-file check looked for a research item of kind "construct", which
        design_expression_insert never writes, so the approved round could never complete and
        review_formulation stayed withheld for the rest of the thread.

    So the run was failed for missing a construct it had built, while being told to produce a
    formulation it was not allowed to make. Both readings were written from the same true
    sentence -- a designed insert is the construct -- and each was applied to one branch.

    A construct is a saved research item of that kind, or a designed insert on an attachment:
    design_expression_insert writes the second, carrying expression_design_provenance that
    names the candidate it was built for, which is the signal the handoff guard has always
    used. Nothing here reads the model's words.

    `not_by_task` excludes what one turn has just made, for the caller that must not let a
    round be the evidence that it is over. An attachment carries no task, so the map view is
    what dates it; a designed insert with no view is counted, because the failure that is
    actually on the record is the permanent deadlock, not the one-turn overlap.
    """
    if any(item.get("kind") == "construct" and item.get("has_sequence") is not False
           # Only DNA identified as a candidate's. handoff.py has always required this and
           # this gate took any sequence at all, so the two disagreed about the same file.
           #
           # Excluding backbone_reference alone was not enough, and the role names say why:
           # an imported reference gets backbone_reference, but a GenBank the RESEARCHER
           # uploads gets `unconfirmed`, whose own message is "File role is unconfirmed;
           # importing DNA does not identify it as an AMP construct". Uploading pET-28a and
           # linking it closed the production stage on DNA the software had just said it
           # could not identify. The roles this excludes are therefore backbone_reference and
           # unconfirmed; candidate_construct and unlinked pass, and so does an item with no
           # role recorded at all, which is most of them.
           and item.get("sequence_role") not in _NOT_THE_CONSTRUCT
           and (not_by_task is None or item.get("task_id") != not_by_task)
           for item in snapshot.get("research_items") or []):
        return True
    designed = {attachment.get("id") for attachment in snapshot.get("attachments") or []
                if (attachment.get("payload") or {}).get("expression_design_provenance")}
    designed.discard(None)
    if not designed or not_by_task is None:
        return bool(designed)
    # Dated by the call that built it, which is design_expression_insert. The map view was
    # used for this and a map view is not a construct: a run designed its insert on one turn
    # and opened its plasmid map on the next, so every view carried the later turn's id, the
    # construct read as made by the turn asking, the approved round never completed and the
    # report tools stayed withheld to the end. That run finished with no document.
    return any(call.get("task_id") != not_by_task for call in _construct_calls(snapshot))


def _construct_calls(snapshot):
    """Completed design_expression_insert calls, with the task that made each one.

    An attachment carries no task of its own, so the event log is what says when the insert
    was built. Falls back to counting the construct as present when the log is not in the
    snapshot: the failure actually on the record is a permanent deadlock, not a one-turn
    overlap.
    """
    events = snapshot.get("events") or snapshot.get("activity") or []
    calls = [event for event in events
             if event.get("kind") == "tool.completed"
             and (event.get("data") or {}).get("name") == "design_expression_insert"]
    return calls or [{"task_id": None}]


def stage_status(snapshot: Mapping[str, Any],
                 events: Sequence[Mapping[str, Any]] = ()) -> List[Dict[str, Any]]:
    """Which stages this research has actually produced, and what shows it.

    `evidence` is what made a stage count, so a researcher asking "why does it
    say this is done" gets an answer rather than a checkmark.
    """
    items = snapshot.get("research_items") or []
    kinds = {str(item.get("kind") or "") for item in items}
    plan = snapshot.get("plan") or {}
    tools = _tool_names(events)
    milestones = _milestone_kinds(events)
    event_kinds = _event_kinds(events)
    sources = snapshot.get("sources") or []
    artifacts = snapshot.get("artifacts") or []

    done: Dict[str, str] = {}
    # A stage that is open for a reason worth saying. A blank cell beside 生产路线 is what left
    # a researcher reading 10/12 with nothing to click after they had chosen the route.
    owed: Dict[str, str] = {}
    if plan.get("objective"):
        done["scenario"] = ("研究计划已记录目标", "the plan records an objective")
    if sources:
        done["precedent"] = (f"已保存 {len(sources)} 条来源", f"{len(sources)} sources saved")
    if "generation" in kinds:
        done["constraints"] = ("生成批次记录了它的约束", "the batch recorded its constraints")
        done["generation"] = ("已保存生成批次", "a generation batch is saved")
    if "evaluation" in kinds:
        done["characterization"] = ("已保存候选评估", "a candidate evaluation is saved")
    if "screening.checked" in event_kinds:
        done["screening"] = ("已对一条明确要求做过筛查", "screened against a stated requirement")
    # Screening is a filter -- how many clear a bar. The shortlist is a decision,
    # and the literature treats it as its own step ("peptides that exhibit good
    # activity are selected for further testing"). Without it the exposure ranking
    # is "lowest of these three" over a set nobody chose on the record.
    # The researcher's own pick counts, and it used not to. One wrote 先走012这条 直接走E coli,
    # and because no disposition had been written the stage stayed open: the progress bar kept a
    # hole in it, the construct tools went on refusing for want of a choice that had been made,
    # and no plasmid map was ever built. A shortlist is a decision, and the person who made it
    # is the one whose record should close the step.
    from studio.input_needs import researcher_chose_candidates
    if researcher_chose_candidates(snapshot):
        done["shortlist"] = ("你已选定要继续的候选", "you chose which candidates continue")
    elif snapshot.get("candidate_dispositions") or _recorded_dispositions(snapshot):
        done["shortlist"] = ("已记录候选处置", "candidate dispositions are recorded")
    if "formulation" in kinds:
        # The use environment is recorded either way: the review reads the matrix, the exudate
        # protease load and what a dressing polymer does to a cationic peptide without needing
        # a candidate. The formulation plan is not. A live review ran in the same turn as
        # generation, before anything was chosen, and saved candidate_reviews: 0 -- its own card
        # printed "0 条候选兼容性" -- and the stage still went green, so the navigator told the
        # researcher 制剂方案 was done while no formulation existed for any candidate. They said
        # 制剂方案也不知道放在哪儿了 就放在生成的那一步了.
        done["environment"] = ("制剂评审里记录了使用环境", "the formulation review records the use environment")
        # A formulation is designed for the peptide that was chosen, which is why the design
        # brief lists it as waiting on one. A review of the whole batch before anyone has
        # chosen is useful -- it informs the choice, costs nothing, and is deliberately not
        # gated -- but it is pre-selection information, not the plan. One live run reviewed all
        # 16 candidates by attachment and turned this stage green while the shortlist behind it
        # was still open, which is the out-of-order navigator a researcher reported twice.
        if not _formulation_assessed_nothing(events) and "shortlist" in done:
            done["formulation"] = ("已保存制剂评审", "a formulation review is saved")
    elif "assay_conditions" in _milestone_kinds(events):
        # The testing-conditions card carries the matrix and what it does to a cationic peptide,
        # which is this stage's whole content for research that never asks for a dosage form.
        done["environment"] = ("测试条件已按使用环境给出", "testing conditions were given for the environment")
    # A construct or a route comparison is one way to reach this stage; deciding to
    # buy the peptide is the other, and it is the usual one. Every topical, coating and
    # eye-drop project here chose chemical synthesis, saved that choice as the handoff's
    # production_route, and still showed this stage unfinished for ever, because neither a
    # plasmid nor a route comparison was ever going to appear. The handoff field is a
    # saved record of the decision, which is what the stage asks for.
    # production_route is the model's proposal, not the researcher's decision. handoff.py
    # says so in its own check -- 已提出制备路线；采用与否以研究者决定为准, owner researcher --
    # and this stage contradicted it, printing 交接里已记录生产路线：化学合成 for a run whose
    # researcher had said nothing about production at all. They read it, and four minutes
    # later wrote 我现在不要化学合成我要重组. 记录 claims a decision that was never made, and
    # the researcher has to argue with their own handoff to take it back.
    #
    # Two more things that field cannot be read as on its own. The union of every delivery
    # listed a superseded proposal beside the current one, so a route the researcher had
    # already rejected stayed on the stage for the rest of the thread; only the newest
    # handoff speaks.
    #
    # And a proposal the saved work has already contradicted is not this research's route.
    # A run proposed chemical_synthesis, the researcher said 我现在不要化学合成我要重组, and
    # three in-frame His6-SUMO-TEV inserts were designed and saved -- while the stage went on
    # naming synthesis. Designed expression DNA is saved state, not a reading of the
    # conversation: the attachment carries expression_design_provenance naming the candidate
    # it was built for. Where that exists, a synthesis proposal is behind, and the stage says
    # nothing rather than something the work disagrees with. A revised handoff delivers again,
    # and the newest delivery is the one read, so a corrected route comes straight back.
    designed_expression = any((a.get("payload") or {}).get("expression_design_provenance")
                              for a in snapshot.get("attachments") or [])
    proposal = next((route for route in
                     (str((d.get("handoff_proposal") or {}).get("production_route") or "")
                      for d in reversed(snapshot.get("deliveries") or []))
                     if route not in ("", "undecided")
                     and not (designed_expression and route not in _EXPRESSION_ROUTES)), "")
    # The researcher answering the route card is the stage. It used to wait for the handoff to
    # be rewritten, so a run whose researcher had just clicked 化学合成 still read 生产路线 as
    # outstanding -- the answer was on the record and the progress bar did not know it.
    # A stage completes on the artifact it produces, not on a decision and not on a tool having
    # been called. Both of the other readings were tried and both are the same mistake, which
    # the agent-evaluation practice calls synthetic completion -- marking a step verified when
    # nothing was built.
    #
    #   inspect_production_options turned 生产路线 green: comparing routes is not choosing one.
    #   Then the researcher's own choice did -- and a run where they answered 重组表达（E. coli）
    #   and picked 006+007 read 10/12 with no construct, no plasmid map and no document. They
    #   reported it as 最后还是没有质粒图，最后步骤全部都很乱.
    #
    # Choosing the route OPENS this step. What closes it is what the route commits to: an
    # expression construct, or an order specification.
    chosen = _the_route_they_chose(snapshot)
    # The artifact, wherever and whenever it landed -- asked through the one predicate, because
    # three places ask it and they came apart. See a_construct_exists.
    designed = a_construct_exists(snapshot)
    # Only when the route they chose is that route. A designed insert beside a handoff that
    # still proposes synthesis is not this stage finishing -- it is the document being stale,
    # which a_handoff_naming_a_route_the_work_left_behind reports and which the proposal
    # branch below deliberately stays silent about.
    built_the_route = designed and chosen in ("重组表达", "无细胞表达",
                                              "recombinant expression", "cell-free expression")
    if chosen == "both routes":
        if designed and "synthesis_order_form" in tools:
            done["production"] = ("两条路线均已有设计交接资料", "both the synthesis specification and expression construct were produced")
        else:
            owed["production"] = ("你要求两条路线；订购规格和表达构建都需要完成", "you requested both routes; the synthesis specification and expression construct are both required")
    elif ("construct" in kinds and designed) or built_the_route:
        done["production"] = ("已按表达路线做出构建", "a construct was designed, which is the expression route")
    elif "synthesis_order_form" in tools:
        # Producing the order specification is choosing chemical synthesis and saying what
        # to order. A researcher who has that has a production route, whether or not anyone
        # compared it against expression.
        done["production"] = ("已给出化学合成的订购规格", "the synthesis order specification was given")
    elif proposal and not chosen:
        # A proposal is not a delivery. This branch used to close the stage, and the reason
        # given was a researcher who buys the peptide and so will never have a plasmid or an
        # order form -- which is why the old names map here carried "purchased". There is no
        # such value: production_route is one of chemical_synthesis, recombinant_expression,
        # cell_free_expression, both and undecided, and every one of them commits to
        # something this software can produce. So the exemption covered nothing and the
        # branch closed the stage on a sentence in a document.
        #
        # It fired. A real thread proposed 重组表达, designed no insert and wrote no order
        # form, and read Production route, done -- the same shape as the complaint already
        # recorded above this function, 最后还是没有质粒图. Thirty lines up this file states
        # the rule it was breaking: a stage completes on the artifact it produces, not on a
        # decision and not on a tool having been called.
        #
        # The stage stays open and says both halves: the route the handoff proposes, whose
        # call it is, and what is still missing. It must still say proposed, never recorded
        # -- claiming a decision the researcher had not made is the incident this branch
        # was written for, and that part was right.
        names = {"chemical_synthesis": "化学合成", "recombinant_expression": "重组表达",
                 "cell_free_expression": "无细胞表达", "both": "两条路线", "undecided": "未定"}
        named = names.get(proposal, proposal.replace("_", " "))
        head_zh = "交接里提出的生产路线：" + named + "，采用与否由你决定"
        head_en = "the handoff proposes a production route: " + proposal.replace("_", " ") + ", yours to adopt"
        if designed:
            # The insert is built and the proposal agrees with it -- a route the work
            # contradicts never reaches here, because `proposal` is filtered against the
            # designed attachments above. The artifact closes the stage; the proposal only
            # supplies the route's name.
            done["production"] = (head_zh, head_en)
        else:
            owes = "合成订购规格" if proposal == "chemical_synthesis" else "表达构建与质粒图"
            owes_en = ("an order specification" if proposal == "chemical_synthesis"
                       else "an expression construct")
            owed["production"] = (head_zh + "；它要做出来的东西（" + owes + "）还没有",
                                  head_en + "; " + owes_en + ", what it commits to, is not there yet")
    if chosen and "production" not in done and "production" not in owed:
        made = "表达构建与质粒图" if chosen in ("重组表达", "无细胞表达") else "合成订购规格"
        owed["production"] = ("你选了" + chosen + "；还差它要做出来的东西（" + made + "）",
                              "you chose " + chosen + "; what it commits to is not built yet")
    if "assay_conditions" in milestones:
        done["assay_conditions"] = ("已随评估给出测试条件", "testing conditions came with the evaluation")
    if artifacts:
        done["handoff"] = (f"已保存 {len(artifacts)} 份文档", f"{len(artifacts)} document(s) saved")

    # A third state. "Done" and "not done" made every stage this request does not need look
    # like a stage this request has failed, and the progress line divided by all eleven: a
    # researcher who asked for a feasibility opinion and nothing else read 1/11 when their
    # question was fully answered, and a screening dot stayed grey in 23 of 25 threads --
    # a dot that is grey 92 % of the time carries no information and plenty of anxiety.
    not_needed = _not_applicable(snapshot, plan, kinds, done)
    return [{
        "key": stage.key,
        "name_en": stage.name_en, "name_zh": stage.name_zh,
        "gives_en": stage.gives_en, "gives_zh": stage.gives_zh,
        "done": stage.key in done,
        "applicable": stage.key not in not_needed,
        "not_applicable_because": (not_needed.get(stage.key) or ("", ""))[0],
        "not_applicable_because_zh": (not_needed.get(stage.key) or ("", ""))[0],
        "not_applicable_because_en": (not_needed.get(stage.key) or ("", ""))[1],
        # Why an open stage is open, when the answer is more useful than a blank.
        "open_because_zh": (owed.get(stage.key) or ("", ""))[0] if stage.key not in done else "",
        "open_because_en": (owed.get(stage.key) or ("", ""))[1] if stage.key not in done else "",
        # Which call closes it, so a step names the act and not only the stage.
        "produced_by": list(stage.produced_by),
        # Both languages, like every other researcher-facing string on a Stage. An English
        # interface was printing an English stage name beside a Chinese reason it counted.
        "evidence_zh": (done.get(stage.key) or ("", ""))[0],
        "evidence_en": (done.get(stage.key) or ("", ""))[1],
        "evidence": (done.get(stage.key) or ("", ""))[0],
        "needed_for_handoff": stage.needed_for_handoff,
        "phase": stage.phase,
    } for stage in STAGES]


# The labels the route card offers, mapped to what the stage says. 先不定 is deliberately
# absent: leaving both open is a decision about the question, not a route, and reporting the
# stage as done would say a route exists when none does. The card is not asked again either
# way -- an answered question is answered.
_ROUTE_LABELS = (("化学合成", "化学合成"), ("重组表达", "重组表达"), ("无细胞", "无细胞表达"),
                 ("chemical synthes", "chemical synthesis"), ("recombinant", "recombinant expression"),
                 ("cell-free", "cell-free expression"), ("cell free", "cell-free expression"))


def _the_answer_is_one_of_its_options(payload: Mapping[str, Any], response: str) -> bool:
    """Whether a reply is one of the labels the card itself offered.

    Structured, not wording: options are written by the orchestrator and do not move, and
    the repeat-question guard learned the same lesson when comparing question titles caught
    nothing. It is what separates "they answered this card" from "they typed something while
    this card was up", and those are different facts about the researcher.

    Through the one matcher, because this read the reply as having to BE the label: picking
    an option and adding a word in the card's own comment box made it "not an answer to this
    card at all". The store got the same fact right; two later readers did not.
    """
    from studio.input_needs import the_option_they_picked

    return the_option_they_picked(payload, response) is not None


def _the_route_they_chose(snapshot: Mapping[str, Any]) -> str:
    """The route the researcher named, on the orchestrator's card or in their own words.

    It read only the card the run owns, and the model asks this question too. A live run put
    up 这条你要先按哪条生产路线推进？, the researcher answered 重组表达优先, and 生产路线 stayed
    open -- their decision was on the record and the stage did not know it, which is the hole
    in the progress bar they reported.
    """
    messages = list(snapshot.get("messages") or [])
    # A later typed choice can replace a previously answered route card.
    route_card = next((q for q in reversed(snapshot.get("questions") or [])
        if q.get("status") == "answered"
        and str((q.get("payload") or {}).get("input_id") or "").startswith("stage:production:")), None)
    source = (route_card or {}).get("payload", {}).get("source_message_id")
    position = next((i for i, message in enumerate(messages) if source and message.get("id") == source), None)
    if position is not None:
        for message in reversed(messages[position + 1:]):
            if message.get("role") != "user":
                continue
            text = str(message.get("text") or "")
            named = _route_named_in(text)
            if named or _multiple_route_intent(text) == "comparison":
                return named
    for question in reversed(snapshot.get("questions") or []):
        payload = question.get("payload") or {}
        identifier = str(payload.get("input_id") or "")
        if not identifier.startswith("stage:production:") or question.get("status") != "answered":
            continue
        response = str(question.get("response") or "")
        named = _route_named_in(response)
        if named:
            return named
        if _multiple_route_intent(response) == "comparison":
            return ""
        # An answer that is one of the card's own options and still names no route is the
        # option that leaves both open: they answered, and the answer is "not yet".
        if _the_answer_is_one_of_its_options(payload, response):
            return ""
        # Anything else is not an answer to this card at all. A live run asked 这几条的生产
        # 路线走化学合成还是重组表达？ and the researcher replied 就用这几条继续：AMP-7e86dc-013。
        # 其余的先不做。 -- a candidate and no route. Returning here read that as "no route,
        # and stop looking", so a route they went on to name in their own words could not be
        # found. Keep looking; it counts wherever they named it.
    # Their own message, which is where an answer to the model's own card lands too. Read
    # newest first: 我现在不要化学合成我要重组 is a researcher changing their mind, and the
    # later word is the one that holds.
    for message in reversed(snapshot.get("messages") or []):
        if message.get("role") != "user":
            continue
        named = _route_named_in(str(message.get("text") or ""))
        if named:
            return named
        if _multiple_route_intent(str(message.get("text") or "")) == "comparison":
            return ""
    return ""


# Just before a route, these turn it into the one they are refusing. 我现在不要化学合成我要重组
# names both routes in one sentence, and reading the first one found recorded the route the
# researcher had rejected.
# Two windows, because the two languages place a refusal differently. 不/别/非 attach to
# the verb, so they are read in the few characters immediately before the route -- widening
# that would catch any 不 in the sentence, and 不 is everywhere. English negation sits words
# away from the route it refuses ("our lab cannot do recombinant expression"), so it is read
# across the clause instead.
_NOT_THIS_ONE = ("不", "别", "非")
_REFUSED_IN_CLAUSE = ("no ", "not ", "n't ", "cannot ", "never ", "without ",
                      "unable ", "lack ", "lacks ", "avoid ", "rule out ", "ruled out ")


# A route named inside a CONDITION is not a route chosen. Reproduced on a live run: the
# researcher asked for "the production route with a plasmid map if recombinant" -- naming
# what they wanted IF it turned out that way -- and the overview immediately read back
# "you chose recombinant expression", with `tools.py` then refusing the other route's
# tools outright. They had decided nothing, and the card that exists to ask them had not
# been shown yet.
#
# Only a condition that OPENS the clause counts. "use recombinant expression if the yield
# is too low" still adopts a route; the condition qualifies what follows, not the choice.
_CONDITIONAL = ("if ", "whether ", "in case ", "如果", "若", "是否", "要是", "假如", "万一")
_CLAUSE_END = (".", "?", "!", ";", ":", ",", "，", "。", "；", "：", "、", "？", "！", "\n")


def _route_is_conditional(said: str, start: int) -> bool:
    # Bounded by the clause it sits in: a condition in an earlier clause has already
    # closed, and 'if you can, use recombinant expression' is a choice, not a condition.
    clause = said[max(0, start - 48):start]
    cut = max((clause.rfind(mark) for mark in _CLAUSE_END), default=-1)
    return any(word in clause[cut + 1:] for word in _CONDITIONAL)


def _clause_before(said: str, start: int) -> str:
    """The text from the start of this clause up to the route, at most 64 characters.

    Bounded the same way a condition is: a refusal in an earlier clause has closed, so
    "we have no plasmid yet, so use recombinant expression" still chooses expression.
    """
    window = said[max(0, start - 64):start]
    cut = max((window.rfind(mark) for mark in _CLAUSE_END), default=-1)
    return window[cut + 1:]


def _route_is_excluded(said: str, start: int, end: int) -> bool:
    # The tight window is for 不/别/非 only; see _NOT_THIS_ONE.
    if any(word in said[max(0, start - 4):start] for word in _NOT_THIS_ONE):
        return True
    # English refusal, read across the clause. The window used to be the same four
    # characters as the Chinese one, which no English negation ever reaches: every
    # ordinary refusal -- "our lab cannot do recombinant expression", "we do not want
    # recombinant expression; we will order from a vendor" -- was recorded as that route
    # having been CHOSEN, and the synthesis-order guard then refused the researcher's own
    # request with "the researcher chose expression".
    if any(word in _clause_before(said, start) for word in _REFUSED_IN_CLAUSE):
        return True
    if _route_is_conditional(said, start):
        return True
    # Scope exclusions often follow the route: 'recombinant expression is
    # outside this project' must not turn a synthesis request into both routes.
    return bool(re.match(
        r"(?:\w*\s*)?(?:(?:expression|production|synthesis)\s*)?"
        r"(?:(?:is|remains|will be)\s+)?(?:outside|out of scope|excluded|not included|not needed)\b",
        said[end:end + 85]))


def _route_named_in(text: str) -> str:
    """Read a route, an explicit pair of designs, or a comparison with no adoption.

    Explicit first/backup directions preserve their order. Refusal excludes the
    rejected route; an explicit request to develop both must retain both outputs.
    """
    said = str(text or "").casefold()
    found = []
    for marker, name in _ROUTE_LABELS:
        start = 0
        while True:
            at = said.find(marker.casefold(), start)
            if at < 0:
                break
            if not _route_is_excluded(said, at, at + len(marker)):
                found.append((at, name))
            start = at + 1
    intent = _multiple_route_intent(said)
    if intent:
        return "both routes" if intent == "both" else ""
    return min(found)[1] if found else ""


def _multiple_route_intent(text: str) -> str:
    """Distinguish an explicit pair of deliverables from a route comparison.

    Mention order only establishes priority when no explicit 'both' request or
    comparison is present. Keep first/backup directions on the existing reader.
    """
    said = str(text or "").casefold()
    def positive(pattern):
        return any(not _route_is_excluded(said, match.start(), match.end())
                   for match in re.finditer(pattern, said))
    chemical = positive(r"chemical synthes|chemical(?=.{0,60}(?:production|route|design))|solid.phase|化学(?:合成)?")
    expression = positive(r"recombinant|cell.free|重组|无细胞")
    named_pair = chemical and expression
    pair_label = bool(re.search(r"\bboth (?:production )?(?:routes|handoffs)\b|两(?:条|种).{0,6}(?:路线|交接)", said))
    if not (named_pair or pair_label):
        return ""
    if re.search(r"(?:chemical synthes\w*|recombinant(?: expression| production)?)\s+(?:first|later|as (?:a )?backup)|\b(?:priorit\w*|prefer\w*)\b.{0,25}(?:chemical|recombinant)|(?:化学合成|重组表达).{0,4}(?:优先|备选)|先.{0,8}(?:化学合成|重组|表达)", said):
        return ""
    if re.search(r"\b(?:do not|don't|don’t|never)\b.{0,20}\bboth\b|不要.{0,8}(?:都|两)", said):
        return "comparison"
    if re.search(r"without (?:yet )?choosing|not (?:chosen|decided)|(?:keep|leave).{0,15}both.{0,12}open|(?:暂不|先不|还没).{0,5}(?:选|定)|都不确定", said):
        return "comparison"
    joint_request = (named_pair and bool(re.search(r"\band\b|和|与", said))
                     and bool(re.search(r"\b(?:develop|build|prepare|produce|work through|move on to)\b|设计|开发", said)))
    both = joint_request or bool(re.search(r"\bboth\b|都(?:走|做|要|开发)|两(?:条|种).{0,6}(?:路线|交接)", said))
    if both and not re.search(r"\b(?:not|no|without)\s+both\b|不要都|不都", said):
        # 'Develop both ... options' requests both designs. A plain comparison
        # still does not adopt either route or authorize producing its files.
        if re.search(r"\b(?:compare|contrast|explain)\b|比较|对比", said) and not joint_request and not re.search(r"\b(?:develop|design|build|prepare|produce|work through)\b|都(?:走|做|要)|设计|开发", said):
            return "comparison"
        return "both"
    if re.search(r"\b(?:compare|comparison|contrast|versus|vs)\b|比较|对比", said):
        return "comparison"
    return ""


def _not_applicable(snapshot, plan, kinds, done) -> Dict[str, tuple[str, str]]:
    """Stages this request does not call for, with the reason, in the researcher's terms.

    Never applied to a stage that is already done: evidence outranks scope, so a stage that
    happened is reported as having happened whatever the plan said it needed.
    """
    wanted = set(plan.get("required_outputs") or [])
    reasons: Dict[str, tuple[str, str]] = {}

    def mark(key, because, english):
        if key not in done:
            reasons[key] = (because, english)

    # Out of scope needs positive evidence. Keying this on the absence of "generation" from
    # required_outputs erased the whole design arm from every research that had not generated
    # yet -- which is every new one, since that field is routinely empty even in runs that go
    # on to generate. A researcher who opened with "我们组要做抗MRSA的抗菌肽" was told, after
    # three turns and no candidates at all, that sequence generation did not apply to their
    # request and that there was nothing left to do. The plan is the model's own state, and
    # reading a gap in it as the researcher's intent launders exactly the failure this is
    # supposed to catch.
    #
    # So the only thing that puts the design arm out of scope is the researcher approving a
    # brief that does not promise candidates. Absent that, the stages stay open. An open step
    # nobody wanted is noise; a closed one they did want hides their actual request.
    if not _brief_promises_candidates(snapshot, approved_brief_exists := _approved_brief(snapshot)):
        if approved_brief_exists:
            for key in ("constraints", "generation", "characterization", "screening",
                        "shortlist", "environment", "formulation", "production"):
                mark(key, "这一轮的方案里没有生成候选，所以这几步不适用",
                     "This round's agreed scope does not include generating candidates, so these stages do not apply.")
    # Screening checks candidates against a requirement the researcher stated. With no bar and
    # a batch small enough to read at a glance, filtering changes nothing they would not do by
    # looking at the table -- so it is out of scope rather than outstanding. A larger batch
    # keeps the stage open, because there the bar is the difference between a criterion and an
    # impression, and the next step is to ask for it.
    if not _stated_requirements(snapshot, plan) and _batch_size(snapshot) < BATCH_WORTH_SCREENING:
        mark("screening", "候选不多，而且你还没有给过可以筛的硬性指标，所以逐条看比筛更直接",
             "There is no large batch or stated numeric threshold to filter against; individual review is more useful at this point.")
    # Formulation and a saved handoff follow the same rule: a brief the researcher approved
    # can put them out of scope, an empty field cannot.
    brief = _approved_brief(snapshot)
    if brief is not None:
        # Out of scope only while there is nothing to formulate. Once a candidate has been chosen
        # and a production route settled, "what form does this take" is the question that follows,
        # and striking it out is how a researcher reached a plasmid preview and was told the
        # formulation step did not apply to their project. They had said it did.
        # Requiring a settled production route as well meant the stage was struck out for the
        # whole stretch between choosing a candidate and choosing how to make it -- which is
        # exactly where the agent then proposed jumping to the handoff document. A live run
        # shortlisted three, picked one, designed an expression construct, and only did the
        # formulation because the researcher stopped and asked 我们制剂方案是不是没做. What form
        # something takes does not wait on how it is produced: a peptide that has been chosen
        # has to end up as something, and in that run the answer was a lyophilised powder.
        something_to_formulate = "shortlist" in done
        if "formulation" not in brief and "formulation" not in wanted and not something_to_formulate:
            implied = _researcher_implied(snapshot, _IMPLIES_EXPOSURE)
            if implied:
                # Their words outrank the list. Left open, with the word that keeps it open,
                # so they can say "not this round" themselves instead of finding it gone.
                reasons.pop("formulation", None)
            else:
                # A reason, not a restatement. "There is no formulation assessment" was offered as
                # the reason there is no formulation assessment, which tells a researcher nothing
                # about whether they should have asked for one.
                mark("formulation", "这一轮还没有选定候选，也没有要具体剂型（凝胶、敷料、涂层这类），"
                                    "所以暂时没有制剂方案要做。使用环境单独记在上一步；"
                                    "候选一定下来这一步就会打开",
                     "No candidate or specific dosage form has been chosen for this round. The use environment is recorded separately; formulation opens once a candidate is selected.")
        # Same rule, same reason. A handoff is out of scope while there is nothing worth handing
        # over; it is not out of scope because nobody used the word "report". One run generated,
        # evaluated, screened, shortlisted, chose a route and designed a construct, and ended with
        # this stage struck through and zero documents saved.
        worth_keeping = {"generation", "characterization"} <= set(done) and bool(
            {"shortlist", "production", "formulation"} & set(done))
        if (not {"illustrated_report", "experiment_plan"} & set(brief)
                and "illustrated_report" not in wanted and not worth_keeping):
            # What is actually missing, which is not what this said. It read 没有候选、评估或
            # 已定的路线 to a run that had sixteen candidates and a saved evaluation on screen,
            # naming two things as absent that the researcher could see were there. A line on
            # the progress bar that is plainly false about the work costs the whole bar its
            # credibility, and this one was read on hover of the segment it belongs to.
            # worth_keeping is generation and characterisation AND one of shortlist,
            # formulation or production -- so what is missing is the choice, never the batch.
            mark("handoff", "这一轮没有要文档；候选、制剂和生产路线也都还没定下来，"
                            "所以还没有可以交给实验台的东西。定下其中任何一项，这一步就会打开",
                 "No document was requested for this round, and the shortlist, formulation and production route remain undecided. A handoff opens when one of these is settled.")
    return reasons


# A screen needs a number. Every gate `screen_candidates` accepts is numeric -- a maximum
# predicted MIC, a minimum selectivity index, a minimum HC50 -- so a requirement without one
# is not something this step can check. "低血溶" is a real requirement and an experiment, not
# a bar; reporting the stage as an unfinished gap because of it says the researcher failed to
# do something they were never asked for.
_NUMERIC_BAR = re.compile(
    r"\d+(?:\.\d+)?\s*(?:µM|uM|μM|µg/?m[lL]|ug/?m[lL]|%|倍|nM|mM)"
    r"|[≥≤<>]\s*\d|\d+(?:\.\d+)?\s*(?:以上|以下|倍以上|倍以下)")


# What the researcher's own words say they will need, whatever the brief listed. The brief is
# written by the model and shown on a card whose headline question is usually about something
# else: a researcher picked "A. 先做重组表达候选" from three routes, and a deliverables list
# they were not choosing between rode along with it and put formulation out of scope -- in a
# request that said 后面要进小鼠. Their message is the one prose this reads, because scope is
# theirs and the brief is not.
_IMPLIES_EXPOSURE = re.compile(
    r"进小鼠|动物实验|体内|in vivo|小鼠|大鼠|兔|临床|病人|患者"
    r"|制剂|配方|剂型|给药|外用|喷涂|涂层|滴眼|灌注|敷料|凝胶|乳膏|软膏", re.IGNORECASE)


def _researcher_implied(snapshot, pattern) -> str:
    """The first thing the researcher themselves wrote that matches, for quoting back."""
    for message in snapshot.get("messages") or []:
        if message.get("role") != "user":
            continue
        found = pattern.search(str(message.get("text") or ""))
        if found:
            return found.group(0)
    return ""


def _approved_brief(snapshot):
    """Deliverables from the most recent design brief the researcher actually answered.

    None when they have never approved one, which is different from approving an empty one.
    """
    from studio.request_scope import answered_design_brief
    for question in reversed(snapshot.get("questions") or []):
        if not answered_design_brief(question):
            continue
        brief = (question.get("payload") or {}).get("design_brief")
        if isinstance(brief, dict) and brief.get("deliverables") is not None:
            return list(brief["deliverables"])
    return None


def _brief_promises_candidates(snapshot, brief) -> bool:
    """Whether candidates are in scope. Unknown counts as yes."""
    if brief is None:
        return True
    return "candidates" in brief or "evaluation" in brief


def _batch_size(snapshot) -> int:
    """How many candidates the most recent evaluation holds.

    From `candidate_ids`, which the snapshot carries, and not from the payload, which it does
    not: a snapshot item is metadata only, so reading a payload here returns nothing and every
    batch silently looks empty.
    """
    for item in reversed(snapshot.get("research_items") or []):
        if item.get("kind") == "evaluation":
            return len(item.get("candidate_ids") or [])
    return 0


def _stated_requirements(snapshot, plan) -> bool:
    """Whether the researcher has put a bar on the record that a screen could check."""
    texts = [str(item) for item in (plan.get("constraints") or [])]
    from studio.request_scope import answered_design_brief
    for question in snapshot.get("questions") or []:
        brief = (question.get("payload") or {}).get("design_brief") or {}
        if answered_design_brief(question) and brief.get("post_generation_checks"):
            texts.append(str(brief["post_generation_checks"]))
    texts += [str(note.get("text") or "") for note in snapshot.get("researcher_notes") or []
              if str(note.get("status") or "") == "active"]
    return any(_NUMERIC_BAR.search(text) for text in texts)


def progress_line(status: Sequence[Mapping[str, Any]], chinese: bool) -> str:
    """One line a researcher can read without knowing the pipeline exists.

    Only stages a handoff needs are listed as missing. A short linear peptide made
    by chemical synthesis never produces a construct, so its production-route
    stage stays grey forever -- correctly, because nothing was built -- and
    listing it as "still missing" reads as an omission when the right answer was
    that no expression work is needed.
    """
    # The third state exists so a stage this request does not need stops reading as one it
    # has failed, and this line -- the one sentence published into chat -- counted them
    # anyway. A literature-only request that was fully answered read 已完成 3/12 个阶段,
    # with screening among the seven it listed as still missing, on a thread where the same
    # module had already marked screening not applicable.
    scoped = [row for row in status if row.get("applicable", True)]
    done = [row for row in scoped if row["done"]]
    missing = [row for row in scoped if not row["done"] and row.get("needed_for_handoff", True)]
    total = len(scoped)
    if not missing:
        if chinese:
            return f"已完成 {len(done)}/{total} 个阶段；交接需要的都齐了。"
        return f"{len(done)} of {total} stages have a result; everything a handoff needs is there."
    names = "、".join(row["name_zh"] for row in missing[:3]) if chinese \
        else ", ".join(row["name_en"] for row in missing[:3])
    more = len(missing) - 3
    if chinese:
        # "A、B、C 等 2 项" reads in Chinese as "these 2 items", which contradicts the three just
        # listed. The English says "and N more" and the Chinese has to as well.
        return f"已完成 {len(done)}/{total} 个阶段，还差：{names}" + (f"，另有 {more} 项" if more > 0 else "")
    return f"{len(done)} of {total} stages have a result. Still missing: {names}" + \
           (f" and {more} more" if more > 0 else "")


# Routes that produce the peptide from DNA. Designed expression DNA on the thread is
# evidence the research took one of these, whatever an earlier handoff proposed.
_EXPRESSION_ROUTES = frozenset({"recombinant_expression", "cell_free_expression", "both"})

DECIDED_ROUTES = frozenset({"chemical_synthesis", "recombinant_expression", "cell_free_expression", "both"})

# Narrow on purpose, and only ever read in the researcher's own messages. 表达 alone is not
# here: 表达量, 表达系统 and 表达水平 are ordinary words in this field, and matching them would
# let a route the model chose pass as one the researcher named -- which is the failure this
# guards. Missing a phrase costs one card the researcher can answer in a click; matching one
# too many costs them a decided route they never chose, reported six times.
_A_ROUTE_IN_THEIR_OWN_WORDS = re.compile(
    r"化学合成|固相合成|重组表达|走重组|用重组|做重组|要重组|无细胞表达|"
    r"不外包合成|外包合成|委托合成|订肽|"
    # Naming the host is naming the route. A researcher wrote 能在大肠杆菌里表达 in their
    # opening message and the run recorded recombinant_expression, which is the route they
    # asked for -- repairing that to undecided would have been this guard misreading a
    # request as a decision. 表达 alone stays out; it is these phrases that say where.
    r"(?:大肠杆菌|E\.?\s?coli|酵母|毕赤|Pichia|昆虫细胞|哺乳动物细胞|CHO)[^。；;\n]{0,8}表达|"
    r"表达[^。；;\n]{0,6}(?:大肠杆菌|E\.?\s?coli|酵母|毕赤|Pichia)|"
    r"chemical\s+synthes|solid[-\s]?phase|recombinant|cell[-\s]?free\s+express|"
    r"express(?:ed|ion)?\s+in\s+(?:E\.?\s?coli|yeast|Pichia|insect|mammalian|CHO)", re.IGNORECASE)


def the_route_is_the_researchers(snapshot: Mapping[str, Any]) -> bool:
    """Whether the production route on file came from the researcher rather than the model.

    A route is theirs when they named one -- on the card the run owns, or in their own
    message, which is theirs to name and does not need a card. It is the same question as
    "which route did they name", so it is answered by the same function: two readings of one
    fact cannot be allowed to disagree, and they did.

    This asked only whether the card had been ANSWERED, and answered is not chosen. A live
    run put up 这几条的生产路线走化学合成还是重组表达？ with three options, and the researcher
    replied 就用这几条继续：AMP-7e86dc-013。其余的先不做。 -- naming a candidate, no option, no
    route. The card went to answered, this returned True, and the turn ran the synthesis order
    form and posted 生产路线 · 化学合成. The researcher reported being defaulted into a route
    they never picked, which is exactly what happened. Meanwhile _the_route_they_chose read
    the same state and returned "": the software held both "the route is theirs" and "there
    is no route" at once.

    Nothing here reads what the model wrote. That is the whole point: a run recorded
    production_route chemical_synthesis and the researcher read 交接里已记录生产路线：化学合成
    having never been asked, then wrote 我现在不要化学合成我要重组.

    Their own words are still read with the wider vocabulary, which knows 在大肠杆菌里表达 and
    solid-phase for what they are while _ROUTE_LABELS -- built to put a name to a route, not
    to recognise one -- does not. Naming a route this way and being unable to spell it is a
    route they named.
    """
    if _the_route_they_chose(snapshot):
        return True
    for message in reversed(snapshot.get("messages") or []):
        if message.get("role") != "user":
            continue
        text = str(message.get("text") or "")
        if _multiple_route_intent(text) == "comparison":
            return False
        # Through the same filter their spelled-out route goes through, or the two readings
        # disagree again in a new place: the narrow reader returned "" for "a plasmid map if
        # recombinant" while this one returned True, so the software held "no route" and "the
        # route is theirs" at once -- the exact state this function was written to end.
        said = text.casefold()
        if any(not _route_is_excluded(said, found.start(), found.end())
               for found in _A_ROUTE_IN_THEIR_OWN_WORDS.finditer(said)):
            return True
    return False


def a_route_nobody_chose(snapshot: Mapping[str, Any], route: str) -> Optional[str]:
    """The repair for a handoff that decides the route on the researcher's behalf.

    The complement of a_handoff_naming_a_route_the_work_left_behind, which catches a document
    that has fallen behind the work. This catches the document getting ahead of the researcher.

    A repair rather than a refusal. The document is worth keeping -- it carries the candidates,
    the evidence and the experiments -- and failing the save would take all of it over one
    enum field. So the field goes to undecided, which is what the state actually supports, and
    the route question is already an open need this run owes, so the card goes up in the same
    turn.
    """
    if str(route or "") not in DECIDED_ROUTES or the_route_is_the_researchers(snapshot):
        return None
    return ("handoff.production_route was recorded as undecided, not " + str(route) + ": nobody has "
            "chosen a route. The researcher has not answered the production-route question and has "
            "not named a route in their own message, so this would be the document telling a bench "
            "which route to take on your authority -- a researcher read 交接里已记录生产路线：化学合成 "
            "and replied that they wanted the other one. The route question is an open need on this "
            "run and its card goes up with this turn; write the production-route section as what each "
            "route would mean for these candidates, not as a decision, and record the route once they "
            "have answered.")


def a_handoff_naming_a_route_the_work_left_behind(snapshot: Mapping[str, Any]) -> Optional[str]:
    """A saved handoff still recommending a production route the research has moved off.

    A run reached its handoff, which recorded chemical_synthesis and wrote a 生产路线
    section reading 这一步建议走化学合成，不先上质粒 … 本次问题也没有要求表达构建. The
    researcher then wrote 我现在不要化学合成我要重组, chose E. coli and a 1S backbone, and
    three in-frame His6-SUMO-TEV inserts were designed and saved. The turn finished there
    and the document was never revised. It is the thing that goes to a bench, and it said
    synthesis, and said the request had not asked for an expression construct -- with the
    constructs sitting on the same thread. The researcher reported it as the recombinant
    work not reaching the report, which is exactly what it is.

    Nothing here reads the conversation. Designed expression DNA is saved state: the
    attachment carries expression_design_provenance naming the candidate it was built for.
    A handoff proposing synthesis while that exists is two saved artifacts disagreeing, and
    the document is the one that is behind.

    A note for the reconciliation loop, never a refusal -- the constructs are already on
    file and failing the turn would take them with it. Both ways out improve the document,
    so the note does not assume which one is true: the route may need updating, or the
    expression design may have been a comparison that was set aside, which the document
    currently does not say either.

    Deliberately only this direction. Choosing synthesis after an expression design leaves
    no equally structural trace, and a guard is worth what its evidence is worth.
    """
    designed = [a for a in snapshot.get("attachments") or []
                if (a.get("payload") or {}).get("expression_design_provenance")]
    if not designed:
        return None
    behind = next((route for route in
                   (str((d.get("handoff_proposal") or {}).get("production_route") or "")
                    for d in reversed(snapshot.get("deliveries") or []))
                   if route not in ("", "undecided")), "")
    if not behind or behind in _EXPRESSION_ROUTES:
        return None
    return ("The saved handoff document records production_route " + behind + ", and this "
            "research has " + str(len(designed)) + " designed expression construct(s) on file "
            "for its own candidates. The document is the deliverable that goes to a bench, so "
            "it cannot recommend a route the work has left behind. Read it and revise the "
            "production-route section to the expression route actually taken, naming the "
            "backbone and what the construct commits to. If instead the expression design was "
            "a comparison that was considered and set aside, say that in the document -- it "
            "currently does not, and a reader cannot tell. Then save it, so the handoff and "
            "the constructs agree.")


def gaps_behind_a_handoff(snapshot: Mapping[str, Any],
                          events: Sequence[Mapping[str, Any]] = ()) -> Optional[str]:
    """Stages a saved handoff document rests on but that never produced anything.

    Checked when a document is delivered, because that is the terminal state a
    model skips toward. Returns a note for the reconciliation loop, or None. It
    never refuses the document: a pure sequence-design answer legitimately has no
    formulation stage, and the model can say so. The gap being invisible is the
    failure; the gap existing is sometimes correct.
    """
    status = stage_status(snapshot, events)
    by_key = {row["key"]: row for row in status}
    if not by_key["handoff"]["done"]:
        return None
    # The pipeline is about candidates. A literature answer, a note or a
    # standalone document is a different kind of research and has no design
    # stages to be missing -- reporting "no characterisation" for a thread that
    # never had a peptide would be noise, and it would fire on every one of them.
    if not by_key["characterization"]["done"]:
        return None
    # applicable too, not just needed_for_handoff. _not_applicable marks a stage out of scope
    # only on positive evidence -- an approved brief that does not promise candidates -- and
    # records the reason in the researcher's own words. Without this clause a thread that
    # characterised an imported peptide and then agreed to a write-up was told its handoff
    # rested on missing Design constraints, Sequences and Shortlist, so the turn spent a round
    # trip re-justifying five stages this module had already decided the request did not need.
    missing = [row for row in status
               if row["needed_for_handoff"] and not row["done"] and row["key"] != "handoff"
               and row.get("applicable", True)]
    if not missing:
        return None
    names = ", ".join(f"{row['name_en']} ({row['gives_en']})" for row in missing)
    if by_key["environment"]["done"] and not by_key["shortlist"]["done"]:
        names += (". The formulation review also ran before any shortlist was recorded, so its "
                  "\"least exposed of these\" is a ranking over a set nobody chose on the record")
    return ("A handoff document was saved while these stages of the design have no saved result: "
            + names + ". Each is either genuinely not needed for this request, in which case say so "
            "in one clause and move on, or it was skipped, in which case produce it before presenting "
            "the document as complete. Do not describe the handoff as covering work that has no saved "
            "output behind it.")


# What a stage needs before it can be done at all. Everything from generation
# onward needs candidates to exist; the opening stages need nothing.
#
# This started as a map keyed on the furthest stage reached, and it covered only
# characterization onward -- so the gate missed the very failure it was built
# for, a turn that researched and stopped at 2/11 with nothing generated.
_REQUIRES = {
    "generation": (),
    "characterization": ("generation",),
    "screening": ("characterization",),
    "shortlist": ("characterization",),
    # The environment is known from the request itself, so it does not wait on candidates.
    "environment": (),
    # Both of these wait for the shortlist, and this table did not say so -- the rule lived
    # only inside the tools, as a raise in review_formulation and another in
    # synthesis_order_form. So this table and those guards disagreed about the same stage, and
    # a live run spent ten turns in the gap: the delivery check read this, found formulation
    # reachable and told the turn to produce it, while the tool refused it for want of a
    # shortlist. The turn could satisfy neither and repeated 接下来是「制剂方案」 instead. With
    # the row here the same check names 候选收窄 and the turn puts that to the researcher,
    # which is the move that was actually available.
    "formulation": ("characterization", "shortlist"),
    "production": ("characterization", "shortlist"),
    "assay_conditions": ("characterization",),
    "handoff": ("characterization",),
}


def _reachable(status: Mapping[str, Mapping[str, Any]]) -> Optional[Stage]:
    """The first stage this research could do next, in order."""
    for stage in STAGES:
        # An optional stage is a choice, not an omission, and a byproduct stage is
        # not something a turn can be told to go and do. Nor is one this request does not
        # call for: the same gap that let the handoff note demand five out-of-scope stages
        # would also hand a turn "generation" as its next step on a thread whose approved
        # brief promises only a write-up.
        if not stage.actionable or not stage.needed_for_handoff:
            continue
        if not status.get(stage.key, {}).get("applicable", True):
            continue
        if status.get(stage.key, {}).get("done"):
            continue
        if all(status.get(need, {}).get("done") for need in _REQUIRES.get(stage.key, ())):
            return stage
    return None


def ended_without_a_next_step(snapshot: Mapping[str, Any],
                              answer: str,
                              tools_used: Sequence[str] = (),
                              events: Sequence[Mapping[str, Any]] = ()) -> Optional[str]:
    """A turn that researched, concluded, and left the researcher with nowhere to go.

    Two live shapes of the same failure. One turn searched thirteen times, read
    seven sources, reached a judgement and ended on "what would change my mind" --
    no question, no saved output, nothing to click; the researcher asked what they
    were supposed to say next. Another conceded that a screening metric rewards a
    peptide that neither kills nor lyses, and then left the screen, the shortlist
    and the document exactly as they were.

    The existing guards miss both. `took_a_direction_without_doing_anything` wants
    a declined choice, and there was none. `offered_instead_of_finishing` wants a
    closing offer, and these did not even offer. Work was done, so nothing looked
    empty -- but the design did not move and the next move was neither made nor
    named.

    Fires only when the turn actually went and researched, and only when a stage
    is reachable from here: answering from what is already saved is a complete
    turn, and a literature question or a finished design is never nagged.

    Two shapes are deliberately not caught. Conceding a flaw and leaving the
    artefacts unchanged needs a judgement about what an answer promised, which is
    prose-reading this file does not do. And the opening turn of a brand new
    question is not caught either: before anything has been generated or the plan
    has declared it will be, there is no structural difference between "answered
    and stalled" and "answered the question that was asked", and guessing costs
    more than it saves.
    """
    if not str(answer or "").strip():
        return None
    # A turn that saved something advanced the design; a turn that asked
    # something handed the next move to the researcher on purpose.
    produced = {"prepare_candidates", "evaluate_candidates", "screen_candidates", "review_formulation",
                "preview_construct", "inspect_production_options", "design_expression_insert",
                "assemble_research_report", "create_document", "update_document", "save_document",
                "ask_researcher", "propose_decision"}
    if set(tools_used or ()) & produced:
        return None
    # Only a turn that went and researched. Answering a question from what is
    # already saved is a complete turn, and nagging it to advance the design
    # would be reading intent out of the fact that no tool ran. The live failure
    # had thirteen searches and seven reads behind it.
    searched = {"search_evidence", "search_papers_online", "read_source", "read_paper_full_text",
                "read_research_item", "read_amp_record", "read_attachment", "search_sequence_references"}
    if not set(tools_used or ()) & searched:
        return None
    status = {row["key"]: row for row in stage_status(snapshot, events)}
    # Only once this research is a design. Asking what the literature says about
    # AMPs is a complete question, and pushing it toward generating peptides
    # would be this gate inventing an intent nobody stated. The two structural
    # signals: candidates already exist, or the plan declared it would make some.
    plan = snapshot.get("plan") or {}
    declared = {str(output) for output in (plan.get("required_outputs") or [])}
    designing = status.get("characterization", {}).get("done") or bool(declared & {"generation", "evaluation"})
    if not designing:
        return None
    nxt = _reachable(status)
    if nxt is None:
        return None
    return (f"This turn ended without moving the design or naming what comes next. The stage available from "
            f"here is {nxt.name_en} ({nxt.gives_en}), and it has no saved result. Either produce it, or put the "
            "choice that blocks it to the researcher on a card. An answer that stops at what would change your "
            "mind leaves them with nothing to do.")


# --- The orchestrator's own decision: what is on the menu this turn --------------------
#
# Five per-tool gates did not hold, and PolicyGuide says why they cannot: checking each
# action independently cannot capture what emerges from a sequence. The mature frameworks
# do not check the action at all -- they scope the menu, and the orchestrator rather than
# the model decides what is on it. A tool that is not offered cannot be called, argued
# with, or routed around.
#
# The closest reference is the OpenAI Agents SDK rather than LangGraph, because this is one
# agent doing staged work rather than several handing off: its tools take is_enabled, and
# "disabled tools are completely hidden from the LLM at runtime, making this useful for
# request-scoped capability visibility". That is exactly this function -- turn-scoped
# capability visibility, computed from what the researcher approved. LangGraph reaches the
# same place from the other side, binding a different tool set per node, and is the right
# reference for the larger shape: it is a runtime for durable, stateful, interruptible
# agents, and LangChain 1.0 is built on top of it.
#
# The SDK also offers the other half, needs_approval, which lets the call happen and pauses
# the run for a human. Hiding is the better fit here: approval recorded on a design brief is
# durable scope that every later turn reads, where a one-off yes would have to be asked for
# again and again.
#
# This is the first piece of that here: the tools that produce a declared deliverable are
# offered only when the researcher approved that deliverable. The evidence is six reports
# of one shape -- a researcher approved candidates, evaluation and formulation, and one
# short answer came back with a formulation review and a finished handoff document.
#
# Deliberately not stage ORDER. Revisiting an earlier stage is ordinary research and
# gating it would break more than it fixes; what was reported, six times, was work running
# past the scope on record. Scope is what this reads.
OUTPUT_OF_TOOL = {
    "prepare_candidates": "generation",
    "evaluate_candidates": "evaluation",
    "review_formulation": "formulation",
    "assemble_research_report": "illustrated_report",
    "create_document": "illustrated_report",
    "save_document": "illustrated_report",
    "preview_construct": "interactive_map",
    "design_expression_insert": "interactive_map",
}

# Nothing here advances the pipeline, so nothing here is ever withheld. ask_researcher is
# first on purpose: it is the escalation path, and a turn that cannot ask is a turn that
# runs on. Refusing it once already cost a researcher a whole unrequested handoff.
NEVER_WITHHELD = frozenset({"ask_researcher", "update_research_plan", "propose_decision"})


# The brief's own words for a deliverable, mapped onto the output the plan declares.
# experiment_plan has no output of its own: it is delivered inside the report.
BRIEF_TO_OUTPUT = {"candidates": "generation", "evaluation": "evaluation",
                   "formulation": "formulation", "interactive_map": "interactive_map",
                   "illustrated_report": "illustrated_report",
                   "experiment_plan": "illustrated_report"}


def outputs_the_researcher_approved(snapshot, *, include_later_choices=True):
    """Deliverables from the most recent design brief the researcher actually answered.

    A free function on the snapshot, because three things now read it -- the plan's
    required_outputs, the tool menu, and the note explaining the menu -- and it never
    needed anything but the snapshot. It lived as a method, which meant the orchestrator
    had to build a StudioTools to ask a question about saved state.
    """
    from studio.request_scope import answered_design_brief
    for question in reversed(snapshot.get("questions") or []):
        if not answered_design_brief(question):
            continue
        payload = question.get("payload") or {}
        brief = payload.get("design_brief")
        if isinstance(brief, dict) and brief.get("deliverables"):
            # What they approved if they edited the list, what was proposed if they took it
            # whole. An empty edited list is a real answer -- they unchecked everything --
            # and is not the same as never having been asked.
            approved = payload.get("approved_deliverables")
            if approved == []:
                return set()
            chosen = approved if isinstance(approved, list) else brief["deliverables"]
            outputs = {BRIEF_TO_OUTPUT[d] for d in chosen if d in BRIEF_TO_OUTPUT}
            if include_later_choices:
                outputs |= _since_the_brief(snapshot)
            from studio.request_scope import generation_declined
            if include_later_choices and generation_declined(snapshot):
                outputs -= {"generation", "evaluation"}
            from studio.request_scope import reference_map_only
            if include_later_choices and reference_map_only(snapshot):
                outputs.discard("interactive_map")
            return outputs
    return set()


def _since_the_brief(snapshot):
    """What the researcher has authorised since the brief, which a brief cannot have listed.

    A brief scopes the round it releases. This treated it as scoping the thread: one approved
    候选 + 评估, and design_expression_insert, preview_construct, review_formulation and
    assemble_research_report were withheld for every turn after it. The researcher then chose
    重组表达（E. coli）, chose their candidates -- and the run could not build the construct if
    it wanted to. It asked instead, which is what they saw as 最后步骤全部都很乱 and 质粒图也没
    跑出来, and the scoping was mine, added to stop a formulation appearing at the screening
    step.

    Choosing an expression route IS the authorisation for the construct: it is what the route
    means, and there is nothing else it could mean. Nothing here reads the model's words.
    """
    routes = {"重组表达", "无细胞表达", "recombinant expression", "cell-free expression"}
    if _the_route_they_chose(snapshot) == "both routes":
        return {"interactive_map", "production_order"}
    return {"interactive_map"} if _the_route_they_chose(snapshot) in routes else set()


# What on file shows an approved deliverable was actually produced. The saved artifact, never
# a tool call and never a plan checkbox: a stage is done on its artifact.
_OUTPUT_IS_ON_FILE = {
    "production_order": lambda s, t: any(row.get("kind") == "production_route"
        and (t is None or row.get("task_id") != t) for row in s.get("milestones") or []),
    "generation": lambda s, t: _holds(s, "generation", t),
    "evaluation": lambda s, t: _holds(s, "evaluation", t),
    "formulation": lambda s, t: _holds(s, "formulation", t),
    "interactive_map": lambda s, t: a_construct_exists(s, t),
    "illustrated_report": lambda s, t: any(t is None or a.get("agent_task_id") != t
                                           for a in s.get("artifacts") or []),
}


def _holds(snapshot, kind, not_by_task=None):
    return any(item.get("kind") == kind and (not_by_task is None or item.get("task_id") != not_by_task)
               for item in snapshot.get("research_items") or [])


def the_approved_round_is_delivered(snapshot, approved, not_by_task=None) -> bool:
    """Whether the brief's own deliverables are on file from a round already finished.

    `not_by_task` is the turn asking, and it is excluded on purpose. The menu is recomputed on
    every continuation inside a turn, so counting what this turn has just saved would let the
    round the brief released widen itself: generate and evaluate on the first continuation,
    and the second would find the brief delivered and offer the formulation -- which is
    制剂又在计算评估这一步莫名跑出来了, the exact report the scoping was built for, arrived at
    from the other side. A round cannot be the evidence that it is over.
    """
    if not approved:
        return False
    return all(output in _OUTPUT_IS_ON_FILE and _OUTPUT_IS_ON_FILE[output](snapshot, not_by_task)
               for output in approved)


def outputs_on_the_menu(snapshot, task_id=None):
    """Which outputs this turn's tool menu may include.

    Not the same question as outputs_the_researcher_approved, and reading them as one is the
    defect. That one is what the run has PROMISED and is held to; required_outputs is forced
    to contain it and the turn fails without it. This is what the run is ALLOWED to do. The
    two diverge the moment the approved round is finished: the promise is discharged, but the
    permission was never withdrawn, and treating the discharged promise as the standing
    permission is what froze a run.

    The run: a brief approved 候选 + 评估 in the first round. Sixty tool calls later the
    researcher had answered four cards, chosen AMP-7e86dc-013 and picked a dosage form, and
    review_formulation was still withheld on the authority of that first brief -- ten turns in
    a row, every one of them recorded. The same turns carried answer.next_step_named
    formulation, and one carried delivery.direction_without_work saying the formulation had no
    saved result and must be produced. So the orchestrator required the stage and withheld the
    only tool that makes it, and the model, which cannot see a withheld tool, searched the
    literature and repeated 接下来是「制剂方案」 instead. The researcher reported the flow as
    非常混乱不清晰.

    A brief scopes the round it releases. Once every deliverable it named is on file that
    round is delivered, and the next stage is not out of scope -- it is the next stage. The
    guard the scoping was added for still holds where it was needed: inside the round nothing
    widens, and a whole-batch formulation at the screening step is refused by its own gate,
    which waits for a shortlist rather than for a brief.
    """
    approved = outputs_the_researcher_approved(snapshot)
    from studio.request_scope import reference_map_only
    if reference_map_only(snapshot):
        from studio.request_scope import generation_declined
        menu = (approved or set(OUTPUT_OF_TOOL.values())) - {"interactive_map"}
        return menu - {"generation", "evaluation"} if generation_declined(snapshot) else menu
    # A current no-generation instruction does not erase the completed historical brief.
    original = outputs_the_researcher_approved(snapshot, include_later_choices=False)
    if the_approved_round_is_delivered(snapshot, original, not_by_task=task_id):
        menu = set(OUTPUT_OF_TOOL.values()) | approved
        from studio.request_scope import generation_declined
        return menu - {"generation", "evaluation"} if generation_declined(snapshot) else menu
    if not approved:
        from studio.request_scope import answered_design_brief
        answered = any(answered_design_brief(q) for q in snapshot.get("questions") or [])
        return set() if answered else None
    return approved


def tools_for_this_turn(all_tool_names, approved_outputs):
    """Which tools this turn may see, and what to say about the ones it may not.

    `approved_outputs` is the deliverables the researcher answered a design brief for,
    mapped onto required_outputs. None means no brief exists; an empty set means
    the researcher explicitly approved no outputs.
    """
    if approved_outputs is None:
        return set(all_tool_names), []
    withheld = sorted(name for name in all_tool_names
                      if name not in NEVER_WITHHELD
                      and OUTPUT_OF_TOOL.get(name)
                      and OUTPUT_OF_TOOL[name] not in approved_outputs)
    return set(all_tool_names) - set(withheld), withheld


def why_those_tools_are_not_here(withheld, approved_outputs, chinese):
    """The note that goes with a shortened menu.

    A tool vanishing without explanation is how a model starts inventing workarounds. It
    says what is missing, why, and the one way back: put the larger scope to the researcher
    on a card carrying a design brief that lists it, so the scope they approve is the scope
    on record.
    """
    if not withheld:
        return ""
    if approved_outputs == set():
        return ("The researcher explicitly unchecked every deliverable. This is a deliberate "
                "scope change, not a missing confirmation. No design outputs are authorized "
                "for this turn. Acknowledge that nothing will run and leave the conversation "
                "open for their next direction. Do not repeat the brief or ask them to "
                "approve the same batch again. Their message is not empty: the unchecked "
                "scope is their answer. Answered cards are read-only, so do not tell them "
                "to re-select an old card; a later change can be written in chat. "
                "Do not route around the withheld tools.")
    outputs = sorted({OUTPUT_OF_TOOL[name] for name in withheld})
    if chinese:
        return ("这一轮的工具菜单按研究者批准过的交付范围裁过：他们批准的是 "
                + "、".join(sorted(approved_outputs)) + "，所以 " + "、".join(withheld)
                + " 不在这一轮的菜单里，因为它们产出的是 " + "、".join(outputs)
                + "。这不是拒绝，是范围还没到：如果研究者要这些，用 ask_researcher 把扩大后的"
                  "范围放回给他们，design_brief 的 deliverables 里列上，他们点过之后这些工具就在了。"
                  "不要用别的工具去绕过它。")
    return ("This turn's menu is scoped to what the researcher approved: "
            + ", ".join(sorted(approved_outputs)) + ". So " + ", ".join(withheld)
            + " are not on it, because they produce " + ", ".join(outputs)
            + ". This is scope, not refusal: if the researcher wants them, put the larger scope "
              "back to them with ask_researcher and a design_brief whose deliverables list it. "
              "Once they have approved it the tools are here. Do not route around them.")
