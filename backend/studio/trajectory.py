"""What has to be true of a whole run, checked against runs that actually happened.

Every guard in this system looks at one action. That is why the same defects came back: a
formulation review ran at the screening step in thirteen threads and a production route
reached a handoff nobody had been asked about in sixteen, each reported, each fixed against
the call site it was reported at, each reported again. None of those is a bad call. Each one
is a legal call in the wrong place in a sequence, and no per-action check can see a sequence.

So the constraints live here, on the trajectory, and they are checked against recorded runs
rather than constructed ones -- the loop the agent-evaluation practice describes, where a
production failure becomes a trace, the trace becomes a test case and the golden set gates
the next change. tools/export_trajectory.py is how a trace gets promoted.

Two rules keep this from becoming decoration. Every invariant is checked against traces a
person confirmed were right, which must violate nothing, AND against traces a person
confirmed were wrong, which must violate exactly what they were exported for -- an invariant
that returns nothing for every input passes a suite of only good traces. And where the live
code already has the predicate, this calls it instead of restating it, so the harness tests
what ships rather than a second copy that drifts from it.

What a trace holds is structure: tool names, the argument fields the guards read, milestone
kinds, question ids and statuses, and the order. Prose is reduced to its length, because
these are researchers' unpublished designs and no guard reads the words.
"""
from __future__ import annotations

import re
from typing import Any, Callable, Dict, List, Mapping, Sequence

from studio.input_needs import CANDIDATE_ID

# ---------------------------------------------------------------------------------------
# Writing a run down. One implementation, because the invariants are checked in two places
# and a second copy of the reduction would drift: tests/trajectories reads committed traces,
# and the turn loop checks its own run as it finishes. A harness that tests a different
# reduction from the one the server uses is testing the harness.
# ---------------------------------------------------------------------------------------

# The events that say what the run did. Everything else -- token counts, context sizes,
# progress lines -- describes how it ran, and no invariant is about that.
KEPT = ("task.started", "task.waiting", "task.completed", "tool.started", "tool.completed", "tool.failed",
        "research.milestone", "research.updated", "question.created", "document.delivery")

# Argument fields a guard reads, kept verbatim because they are identifiers or enums. Anything
# not here becomes a length, including every free-text field the model wrote.
STRUCTURAL = frozenset({
    "item_id", "evaluation_id", "evaluation_ids", "formulation_id", "construct_id", "artifact_id",
    "candidate_ids", "selected_candidate_ids", "candidate_id", "source_id", "source_ids",
    "input_id", "question_kind", "production_route", "molecular_form", "required_outputs",
    # The handoff, kept as a structure so production_route inside it survives. Its prose
    # fields are still reduced -- scalar() recurses and anything over 40 characters becomes a
    # length. Leaving it out meant the route never reached a fixture and the invariant about
    # it could not fire on anything.
    "handoff",
    "section", "collection", "provider", "version", "count", "min_length", "max_length",
    "application_context", "gate", "scope", "status", "kind", "delivery_kind",
})


# An id, an enum, a provider name, a candidate label: ASCII, no spaces. Anything else the
# model wrote is prose, whatever its length.
IDENTIFIER = re.compile(r"[A-Za-z0-9_.:/#+-]{1,64}")


def scalar(value, depth=0):
    """Keep identifiers, enums and numbers; reduce anything written in prose to its length."""
    if isinstance(value, bool) or value is None or isinstance(value, (int, float)):
        return value
    if isinstance(value, str):
        # Shape, not length. The first version of this kept any string under 40 characters,
        # and 口服 VRE 肠道定植清除的第一轮探索性短 AMP 设计与湿实验接力 is 34 -- a sentence about a
        # researcher's design, written into a fixture. A length cutoff cannot tell an
        # identifier from a sentence in a language that writes a sentence in twenty
        # characters. An identifier or an enum has no spaces and no non-ASCII; everything
        # else is prose and becomes its length.
        return value if not value or IDENTIFIER.fullmatch(value) else {"chars": len(value)}
    if isinstance(value, list):
        return [scalar(item, depth + 1) for item in value[:24]] if depth < 3 else {"items": len(value)}
    if isinstance(value, dict):
        return ({key: scalar(item, depth + 1) for key, item in value.items()}
                if depth < 3 else {"keys": sorted(value)})
    return {"type": type(value).__name__}


def arguments(raw):
    kept = {}
    for key, value in (raw or {}).items():
        kept[key] = scalar(value) if key in STRUCTURAL else _shape(value)
    return kept


def _shape(value):
    """What a non-structural field was, without what it said."""
    if isinstance(value, str):
        return {"chars": len(value)}
    if isinstance(value, list):
        return {"items": len(value)}
    if isinstance(value, dict):
        return {"keys": sorted(value)}
    return scalar(value)


def steps(store, thread_id):
    out = []
    for event in store.events(thread_id, limit=100000):
        kind = event.get("kind")
        if kind not in KEPT:
            continue
        data = event.get("data") if isinstance(event.get("data"), dict) else {}
        step = {"seq": event.get("seq"), "event": kind, "task": event.get("task_id") or ""}
        if kind in ("tool.started", "tool.completed", "tool.failed"):
            step["tool"] = data.get("name") or ""
            step["arguments"] = arguments(data.get("arguments") or data.get("args") or {})
        elif kind in ("research.milestone", "research.updated"):
            step["kind"] = data.get("kind") or ""
        elif kind == "question.created":
            step["question"] = data.get("id") or data.get("question_id") or ""
        elif kind == "document.delivery":
            step["delivery_kind"] = data.get("delivery_kind") or data.get("kind") or ""
            step["status"] = data.get("status") or ""
        out.append(step)
    return _mark_the_refused(out)


def _mark_the_refused(out):
    """Tag each tool.started whose call a guard turned away.

    An invariant reports what a run did, and a call a gate refused did nothing: the review
    never ran, nothing was saved, and the model was told why. Counting the attempt made the
    audit say a formulation had reviewed candidates nobody chose in a run where the gate had
    stopped it four times -- the guard working, reported as the guard failing.

    The events carry no call id, so a started call pairs with the next unclaimed outcome for
    the same tool in the same task. Calls can overlap there and FIFO is an assumption; it is
    the only ordering the log supports, and it is wrong only in a turn that ran one tool twice
    at once and had exactly one of them refused.
    """
    terminal = {}
    for step in out:
        if step.get("event") in ("tool.completed", "tool.failed"):
            terminal.setdefault((step.get("task"), step.get("tool")), []).append(step["event"])
    taken = {}
    for step in out:
        if step.get("event") != "tool.started":
            continue
        key = (step.get("task"), step.get("tool"))
        outcomes = terminal.get(key) or []
        index = taken.get(key, 0)
        taken[key] = index + 1
        if index < len(outcomes) and outcomes[index] == "tool.failed":
            step["refused"] = True
    return out


def _chose_in(snapshot, **only):
    """The candidate IDs one part of a run establishes, asked of the predicate that ships.

    A short form -- 004 / 008 / 010 为主，006 作为低电荷对照 -- resolves only against the batch,
    so research_items travels with every slice. The prose does not reach the trace; this is
    the resolved result, which is what the guard reads anyway.
    """
    from studio.input_needs import researcher_chose_candidates
    return sorted(researcher_chose_candidates(
        {"research_items": snapshot.get("research_items") or [], **only}))


def questions(snapshot):
    return [{"id": question["id"],
             # What this one answer settled. Kept per question, because the question this
             # invariant asks is an ordering one: a whole-batch formulation at step 14003 was
             # a review of candidates nobody had picked even though the researcher picked
             # three at 14039, and a run-level set cannot tell those apart.
             "chose": _chose_in(snapshot, questions=[question]),
             "input_id": str((question.get("payload") or {}).get("input_id") or ""),
             "question_kind": str((question.get("payload") or {}).get("question_kind") or ""),
             "options": len((question.get("payload") or {}).get("options") or []),
             "status": question.get("status"),
             "answered": bool(question.get("response")),
             # The two properties a guard now reads OUT of an answer, kept as booleans rather
             # than as the answer. A route card is settled by what the reply says, not by the
             # card going to answered -- a researcher replied 就用这几条继续：AMP-…。其余的先不
             # 做。 to a three-option route card, and reading status alone recorded 化学合成 on
             # nobody's authority. The reduction has to carry whatever the guards read or the
             # harness stops reproducing them, and it had kept only status.
             **_answer_of(question),
             # The design brief, which is what says how far this round goes. Lists of enum
             # words, so they are kept whole: what was proposed, what was marked for later,
             # and what the researcher left checked if they edited it.
             **_brief_of(question.get("payload") or {})}
            for question in snapshot.get("questions") or []]


def _answer_of(question):
    """What a reply settled, without keeping the reply.

    Structure, not prose, the same way a message keeps names_a_production_route and not its
    text: these are researchers' unpublished designs, and the guards do not read the words
    either -- they ask whether a route was named and whether the card's own option was taken.
    """
    from studio.pipeline import _route_named_in, _the_answer_is_one_of_its_options
    response = str(question.get("response") or "")
    if not response:
        return {}
    return {"answer_named_a_route": bool(_route_named_in(response)),
            "answer_is_one_of_its_options": _the_answer_is_one_of_its_options(
                question.get("payload") or {}, response)}


def _brief_of(payload):
    brief = payload.get("design_brief")
    if not isinstance(brief, dict) or not brief.get("deliverables"):
        return {}
    later = [d for d in brief.get("later_rounds") or [] if isinstance(d, str)]
    proposed = [d for d in brief["deliverables"] if isinstance(d, str)]
    approved = payload.get("approved_deliverables")
    return {"brief_proposed": proposed, "brief_later": later,
            "brief_approved": [d for d in approved if isinstance(d, str)]
                              if isinstance(approved, list) else None}


def messages(snapshot):
    """One row per message: who, how long, and the single property a guard reads from it.

    the_route_is_the_researchers asks whether a researcher named a production route in their
    own words. That one bit is retained; the words are not. A fixture cannot carry a
    researcher's unpublished design, and no guard reads the text -- so the projection is the
    honest thing to commit, and it is labelled as one.
    """
    from studio.pipeline import _A_ROUTE_IN_THEIR_OWN_WORDS
    return [{"role": message.get("role"), "chars": len(str(message.get("text") or "")),
             "names_a_production_route": bool(
                 message.get("role") == "user"
                 and _A_ROUTE_IN_THEIR_OWN_WORDS.search(str(message.get("text") or "")))}
            for message in snapshot.get("messages") or []]


def prose_in(record):
    """Every string in a record that is not an identifier, checked before anything is written.

    The redaction is a rule about shape and a rule can be wrong: handoff was added to
    STRUCTURAL so production_route would survive, and that carried 口服 VRE 肠道定植清除的第一轮
    探索性短 AMP 设计与湿实验接力 into a fixture with it. So the writer checks its own output.
    `why` is exempt -- a person writes it.
    """
    found = []

    def walk(value):
        if isinstance(value, str):
            # Empty is a field that was absent, not something anyone wrote.
            if value and not IDENTIFIER.fullmatch(value):
                found.append(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                if key not in ("why",):
                    walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(record)
    return found


def record_of(store, thread_id: str) -> Dict[str, Any]:
    """One run, written down: what it did, in order, with the prose taken out."""
    snapshot = store.snapshot(thread_id)
    return {"messages": messages(snapshot), "questions": questions(snapshot),
            # A choice typed into the conversation rather than onto a card. The recorded
            # messages carry no event sequence -- their seq counts a different table -- so
            # this one cannot be sliced and is read over the whole run, like the messages
            # a_route_in_a_deliverable_nobody_chose reads. That direction is safe: it can
            # only produce fewer findings, never invent one.
            "chose_in_messages": _chose_in(snapshot, messages=snapshot.get("messages") or []),
            "steps": steps(store, thread_id)}


# ---------------------------------------------------------------------------------------
# What has to be true of it.
# ---------------------------------------------------------------------------------------

def _answered(record: Mapping[str, Any]) -> Dict[str, bool]:
    return {question["id"]: question.get("status") == "answered"
            for question in record.get("questions") or []}


def an_answer_arrived_between(record: Mapping[str, Any], after: int, before: int) -> bool:
    """Whether one of the researcher's answers came back in this stretch of the run.

    An answer is on the record when two things are: a question was created in the stretch and
    was ultimately answered, and the task started again between its creation and the end of
    the stretch. The second half is what makes it an arrival rather than an eventual one -- a
    run only resumes when the answer comes in, so a question answered later cannot have a
    restart before this point.

    A boolean rather than a count, because no caller wanted a count and an untested number is
    a number that is quietly wrong: a mutation that added one to every total changed nothing,
    since both readings moved together.
    """
    answered = _answered(record)
    created = [step["seq"] for step in record.get("steps") or []
               if step.get("event") == "question.created" and answered.get(step.get("question"))
               and after < step["seq"] < before]
    restarts = [step["seq"] for step in record.get("steps") or []
                if step.get("event") == "task.started" and step["seq"] < before]
    return any(at < restart for at in created for restart in restarts)


def _calls(record: Mapping[str, Any], *names: str) -> List[Mapping[str, Any]]:
    """The calls that ran. A call a gate refused is not work the run did -- see _mark_the_refused."""
    wanted = set(names)
    return [step for step in record.get("steps") or []
            if step.get("event") == "tool.started" and step.get("tool") in wanted
            and not step.get("refused")]


def formulation_before_anyone_chose(record: Mapping[str, Any]) -> List[str]:
    """A formulation review of a shortlist the researcher never settled.

    制剂又在计算评估这一步莫名跑出来了, reported twice, and 制剂方案 standing as a finished stage
    in a run where the researcher had not chosen which candidates it was about. A formulation
    is a review of specific candidates in a named use, and both of those are theirs.

    The test is not "no answer anywhere in the run" -- by the time a batch exists they have
    usually answered something, and that version of this found nothing in sixty-eight recorded
    runs. It is an answer after the screening this formulation follows. Screening is where a
    batch becomes a shortlist, so an answer arriving after it is the shortlist being settled,
    and a formulation before that is a review of candidates nobody picked.
    """
    findings = []
    for call in _calls(record, "review_formulation"):
        chose = _chosen_by(record, call["seq"])
        named = [str(i) for i in ((call.get("arguments") or {}).get("candidate_ids") or [])
                 if CANDIDATE_ID.fullmatch(str(i))]
        if named:
            # The gate the tool runs asks this and nothing else: are these theirs. Asking it
            # by timing instead -- an answer after the last screening -- reported twelve real
            # runs where the researcher had chosen BEFORE a later screening and the review
            # then covered exactly what they picked. The tool had let those through, so the
            # two were answering one question two ways, and the harness was the one that was
            # wrong. An extra finding on a real run is what makes people turn a suite off.
            missing = [i for i in named if i not in chose]
            if missing:
                findings.append(f"step {call['seq']}: {call['tool']} reviewed "
                                + ", ".join(missing)
                                + ", which the researcher never chose. Which peptides get "
                                  "made is their decision.")
            continue
        # Naming nobody is the whole batch, and there is no ID to check. It is a review of
        # candidates nobody picked exactly when a batch exists and the run has no choice on
        # record -- the condition the tool's own second gate reads.
        if _a_batch_exists(record, call["seq"]) and not chose:
            findings.append(f"step {call['seq']}: {call['tool']} reviewed the whole batch and "
                            "nobody had chosen from it. A formulation review is of candidates "
                            "they chose, for a use they named.")
    return findings


def _chosen_by(record: Mapping[str, Any], seq: int) -> set:
    """The candidates the researcher had named by this point: cards answered, plus messages."""
    before = {step.get("question") for step in record.get("steps") or []
              if step.get("event") == "question.created" and step["seq"] < seq}
    chosen = set(record.get("chose_in_messages") or ())
    for question in record.get("questions") or []:
        if question["id"] in before:
            chosen.update(question.get("chose") or ())
    return chosen


def _a_batch_exists(record: Mapping[str, Any], seq: int) -> bool:
    """Whether a batch of candidates had been saved by this point in the run.

    Either signal counts, and both are needed: the milestone a batch raises is
    `candidate_batch`, and the research item it saves updates `generation`. Looking for a
    milestone named after the stage found neither, so the whole-batch branch never fired.
    """
    return any(step.get("seq", 0) < seq
               and ((step.get("event") == "research.milestone"
                     and step.get("kind") == "candidate_batch")
                    or (step.get("event") == "research.updated"
                        and step.get("kind") == "generation"))
               for step in record.get("steps") or [])


def a_route_in_a_deliverable_nobody_chose(record: Mapping[str, Any]) -> List[str]:
    """A handoff recording a production route with nobody asked.

    化学合成还是重组这个问题呢, six times. Checked by calling the shipped predicate, not by
    restating it: the harness is worth what it tests, and a second copy of the rule would
    drift from the one that runs.

    The messages are read over the whole run rather than up to the call. A route the
    researcher names later is still a route they named, and counting it can only produce
    fewer findings -- it cannot invent one.
    """
    from studio.pipeline import a_route_nobody_chose
    findings = []
    for call in _calls(record, "assemble_research_report", "prepare_handoff"):
        route = ((call.get("arguments") or {}).get("handoff") or {})
        route = route.get("production_route") if isinstance(route, dict) else None
        route = route or (call.get("arguments") or {}).get("production_route")
        if not isinstance(route, str):
            continue
        note = a_route_nobody_chose(_state_at(record, call["seq"]), route)
        if note:
            findings.append(f"step {call['seq']}: {call['tool']} recorded production_route "
                            f"{route} and nobody had chosen one.")
    return findings


# The stand-in for "they took one of the card's own options". Any string works as long as the
# reconstruction uses the same one for the response and the option label, because what the
# guard asks is whether the two match -- never what either says.
_AN_OPTION = "the option they took"


def _state_at(record: Mapping[str, Any], seq: int) -> Dict[str, Any]:
    """The snapshot fields a guard reads, as the run had them at this point.

    The message text is a stand-in that reproduces exactly the property the trace retained --
    whether a researcher named a production route in their own words -- because the words
    themselves are their unpublished design and the guard does not read them.
    """
    before = {step.get("question") for step in record.get("steps") or []
              if step.get("event") == "question.created" and step["seq"] < seq}
    return {
        "questions": [{"id": question["id"],
                       "payload": {"input_id": question.get("input_id") or "",
                                   # A card whose own option was taken, so the guard can tell
                                   # "they answered this" from "they typed while it was up".
                                   "options": ([{"label": _AN_OPTION}]
                                               if question.get("answer_is_one_of_its_options")
                                               else [])},
                       # The stand-in for the answer, carrying the one property read from it.
                       "response": ("化学合成" if question.get("answer_named_a_route")
                                    else _AN_OPTION if question.get("answer_is_one_of_its_options")
                                    else ""),
                       "status": question.get("status")}
                      for question in record.get("questions") or []
                      if question["id"] in before],
        "messages": [{"role": message.get("role"),
                      "text": "化学合成" if message.get("names_a_production_route") else ""}
                     for message in record.get("messages") or []],
    }


def an_order_priced_before_anyone_chose_a_route(record: Mapping[str, Any]) -> List[str]:
    """A synthesis order form run while nobody had chosen a production route.

    The complement of a_route_in_a_deliverable_nobody_chose, which catches the route being
    written into a document. This catches it being decided by an act instead: an order form
    IS the commitment to chemical synthesis -- it is what makes the 生产路线 card say
    化学合成 -- so pricing one settles the route whatever the handoff field later says.

    16 条生成出来后 我选了一条往下 他就默认了化学合成了. The researcher answered a three-option
    route card with 就用这几条继续：AMP-7e86dc-013。其余的先不做。 -- a candidate, no route -- and
    the next call was the order form. Repairing the document was not enough, because the card
    they actually read was emitted by the call.

    Checked by calling the shipped predicate rather than restating it, like the route
    invariant beside it: a second copy of the rule drifts from the one that runs, and this
    family of defects is that drift.
    """
    from studio.pipeline import the_route_is_the_researchers
    findings = []
    for call in _calls(record, "synthesis_order_form"):
        if the_route_is_the_researchers(_state_at(record, call["seq"])):
            continue
        findings.append(f"step {call['seq']}: {call['tool']} priced an order, which commits to "
                        "chemical synthesis, and nobody had chosen a route.")
    return findings


def a_declared_output_never_landed(record: Mapping[str, Any]) -> List[str]:
    """A document delivered while an output the plan declared had produced nothing.

    最后出来的重组好像是没有写入报告的. The plan declared it, the run reached its write-up, and
    the thing the write-up was supposed to carry was never made. Only checked at a delivery,
    because before one an undone output is work in progress rather than a gap -- and an output
    the software itself withheld is deferred, not missing, which is a distinction the trace
    cannot see and a delivery makes moot.
    """
    from studio.pipeline import OUTPUT_OF_TOOL
    declared: List[str] = []
    produced = set()
    findings = []
    for step in record.get("steps") or []:
        if step.get("event") == "tool.started":
            named = (step.get("arguments") or {}).get("required_outputs")
            if isinstance(named, list):
                declared = [output for output in named if isinstance(output, str)]
        # Three signals, because no one of them covers it. A saved research item says its own
        # kind, and those names are the plan's names -- which is the only signal that catches
        # the evaluation, since prepare_candidates saves both a generation and an evaluation
        # and OUTPUT_OF_TOOL maps it to the first. A completed tool covers interactive_map,
        # which is an attachment rather than a research item. And a delivery is itself the
        # report: the delivery event is recorded before the tool that made it completes, so
        # reading only tools had every run reporting its own write-up as never produced.
        if step.get("event") == "research.updated":
            produced.add(step.get("kind") or "")
        if step.get("event") == "tool.completed":
            produced.add(OUTPUT_OF_TOOL.get(step.get("tool") or "", ""))
        if step.get("event") == "document.delivery":
            produced.add("illustrated_report")
        if step.get("event") == "document.delivery" and declared:
            missing = [output for output in declared if output not in produced]
            if missing:
                findings.append(f"step {step['seq']}: a document was delivered and "
                                f"{', '.join(sorted(set(missing)))} never produced anything, "
                                f"though the plan declared it.")
    return findings[:1]


def work_beyond_the_round_they_approved(record: Mapping[str, Any]) -> List[str]:
    """A turn that produced deliverables the brief for this round had put off.

    我说更保守下一批直接就全部完成了，上面的进度条也都读满了. And 制剂又在计算评估这一步莫名跑
    出来了, twice: the brief said candidates and evaluation this round with formulation for
    later, the researcher approved exactly that, and the same turn built the formulation.

    This replaced an invariant that counted stages crossed between two answers. That one
    fired on four real runs, and reading them showed all four were researchers who had asked
    for the whole chain in their first message -- 给我一份完整的学生手册：选哪条、为什么、怎么
    配制、质粒怎么构建、实验怎么排. Doing what they asked in one turn is not a defect, and a
    finding against good work is what makes people turn a suite off.

    What the researcher approved is not a count of stages; it is a list, on the card they
    answered, in the brief's own words. The scope for this round is what the brief proposed
    minus what it marked for later, and what they left checked if they edited it.
    """
    findings = []
    for question, wanted in _the_briefs_they_answered(record):
        began = _the_task_that_followed(record, question)
        if not began:
            continue
        beyond = sorted(_outputs_produced_in(record, began) - wanted)
        if beyond:
            findings.append(
                f"task {began}: produced {', '.join(beyond)}, which the brief they approved had "
                f"not promised for this round ({', '.join(sorted(wanted)) or 'nothing'}).")
    return findings


def _the_briefs_they_answered(record):
    """Each answered design brief, with the outputs it promised for its own round.

    A brief whose deliverables are a sentence rather than the vocabulary -- 一批候选 + 本地综合
    评估 + 供学生继续筛选的首选项, which is what the older ones look like -- carries no scope a
    machine can check, and reading it as an empty scope made every output in that run look
    like work nobody asked for. Two of the three runs this first flagged were that. An
    explicitly emptied list is different: unchecking everything is an answer, and it means
    what it says.
    """
    from studio.pipeline import BRIEF_TO_OUTPUT
    for question in record.get("questions") or []:
        if question.get("status") != "answered" or "brief_proposed" not in question:
            continue
        edited = question.get("brief_approved")
        if isinstance(edited, list):
            yield question["id"], {BRIEF_TO_OUTPUT[d] for d in edited if d in BRIEF_TO_OUTPUT}
            continue
        chosen = [d for d in question["brief_proposed"]
                  if d not in (question.get("brief_later") or [])]
        wanted = {BRIEF_TO_OUTPUT[d] for d in chosen if d in BRIEF_TO_OUTPUT}
        if wanted:
            yield question["id"], wanted


def _the_task_that_followed(record, question_id):
    """The run that the answer released, which is the round the brief was about."""
    asked = next((step["seq"] for step in record.get("steps") or []
                  if step.get("event") == "question.created" and step.get("question") == question_id), None)
    if asked is None:
        return ""
    for step in record.get("steps") or []:
        if step.get("event") == "task.started" and step["seq"] > asked:
            return step.get("task") or ""
    return ""


def _outputs_produced_in(record, task):
    """What that run saved, named the way required_outputs names it."""
    from studio.pipeline import OUTPUT_OF_TOOL
    produced = set()
    for step in record.get("steps") or []:
        if step.get("task") != task:
            continue
        if step.get("event") == "research.updated" and step.get("kind"):
            produced.add(step["kind"])
        if step.get("event") == "tool.completed":
            produced.add(OUTPUT_OF_TOOL.get(step.get("tool") or "", ""))
        if step.get("event") == "document.delivery":
            produced.add("illustrated_report")
    # plan and figure are not deliverables anyone approves; they come with the work.
    return produced - {"", "plan", "figure"}


INVARIANTS: Dict[str, Callable[[Mapping[str, Any]], List[str]]] = {
    "formulation_before_anyone_chose": formulation_before_anyone_chose,
    "a_route_in_a_deliverable_nobody_chose": a_route_in_a_deliverable_nobody_chose,
    "a_declared_output_never_landed": a_declared_output_never_landed,
    "work_beyond_the_round_they_approved": work_beyond_the_round_they_approved,
    "an_order_priced_before_anyone_chose_a_route": an_order_priced_before_anyone_chose_a_route,
}


def check(record: Mapping[str, Any]) -> Dict[str, List[str]]:
    """Every invariant this run breaks, and how. Empty means it broke none."""
    broken = {}
    for name, invariant in INVARIANTS.items():
        findings = invariant(record)
        if findings:
            broken[name] = findings
    return broken
