"""Consequential user input, distinct from evidence gaps and model assumptions.

This is a conversation ledger, not a scientific stage graph. Only questions
identified by the agent as relevant to this request can hold its delivery open.
"""
from __future__ import annotations

import json
import re


def input_state(need, snapshot):
    questions = [q for q in snapshot.get('questions', [])
                 if q.get('payload', {}).get('input_id') == need['id'] or
                 (not q.get('payload', {}).get('input_id') and ' '.join(q['title'].casefold().split()) == ' '.join(need['question'].casefold().split()))]
    latest = questions[-1] if questions else None
    if latest and latest['status'] in {'pending', 'answered'}:
        return latest['status']
    return need.get('status', 'open')


# An assumption that says it is carrying the researcher's own standing input is a
# citation, and a citation to something that does not exist is worse than no citation:
# a live run wrote "carrying over the researcher's active notes: bloodstream route,
# all-L peptide, E. coli expression, an 8x hemolysis margin" into the plan of a thread
# whose only message was one sentence naming an organism. There were no notes, in that
# thread or anywhere. It then quoted those conditions back as the researcher's own.
# Storing alternatives as options is what turns "type something" into "here are three
# good starting points". Two earlier rules tried to require them from the question's
# wording -- a list of alternatives in prose, or the word "or" -- and both were escaped
# by asking the same thing openly: "which setting is this peptide for?" names no
# alternatives, so it was allowed to reach the researcher as a bare text box, while the
# identical question asked through ask_researcher carried three scenarios. Wording is
# not the test. A question either offers a choice, in which case it has to store the
# choices, or asks for a fact only the researcher holds, in which case it has to say so.
LISTS_ALTERNATIVES = re.compile(r"[、/／，]|,\s")
OFFERS_A_CHOICE = re.compile(r"还是|或者|或|\bor\b", re.IGNORECASE)


def enumerates_alternatives(question: str) -> bool:
    """Whether the question spells its own alternatives out in prose.

    No longer the test for requiring options -- it only sharpens the wording of the
    refusal, because a question that lists its alternatives and stores none of them is
    asking the reader to retype an answer that is sitting right there.
    """
    text = str(question or "")
    return len(LISTS_ALTERNATIVES.findall(text)) >= 2 and bool(OFFERS_A_CHOICE.search(text))


CITES_RESEARCHER_INPUT = re.compile(
    r"(研究者|用户|你).{0,8}(注记|输入|笔记|记录|要求)|researcher(?:'s)?\s+(?:own\s+)?"
    r"(?:active\s+)?(?:notes?|input|record)", re.IGNORECASE)


def check_assumption_sources(assumptions, snapshot):
    """Refuse an assumption that cites researcher input when none is on file.

    The researcher's standing conditions live in two places -- the notes they write
    inside a research, and the project's own notes -- and either is a real source. Only
    when neither holds anything is a claim to be carrying their input untraceable.
    """
    if not assumptions:
        return
    if [n for n in snapshot.get('researcher_notes', []) if n.get('status') == 'active']:
        return
    if str((snapshot.get('project') or {}).get('notes') or '').strip():
        return
    for assumption in assumptions:
        if isinstance(assumption, str) and CITES_RESEARCHER_INPUT.search(assumption):
            raise ValueError(
                'This assumption says it is carrying the researcher\'s own input, but neither this '
                'research nor the project holds any note from them. Name the record a carried '
                'condition actually came from -- their project notes, a note in this research, or a '
                'message in this conversation -- or say plainly that it is your own proposal for '
                'them to confirm. Do not attribute a condition to them that no record supports. '
                'The offending assumption was: ' + assumption[:160])


# The agent calls update_research_plan; these rules validate the input_needs it carried. Messages
# that opened with "This question ..." read as though a question tool had been called, and one live
# turn answered an "empty text box" complaint by rewriting its plan four times without touching
# the entry at fault. Every refusal from here now names the plan field and the id it is about.
_WHERE = "update_research_plan carried an input_needs entry that cannot be presented"

# What a presentable card may hold. One definition, because the two it had before were a
# limit of 360 characters in the ask_researcher schema and a server-authored option
# description of 407 that nothing ever measured against it. The validator below enforces
# these, `the_needs_the_stages_imply` trims the run's own cards to them, and
# tests/agent/test_a_card_this_run_authors_can_be_shown.py builds every card the server
# writes and holds it to the same numbers -- including the schema in studio.tools, so the
# two copies of the limit cannot drift apart again.
CARD_LIMITS = {"question": 220, "why_it_matters": 400, "recommendation": 600,
               "label": 70, "description": 360, "options": 3}

_SENTENCE_END = tuple(".?!。！？；;")


def fits_on_a_card(text, limit):
    """Trim a server-authored card field to what the card can actually show.

    This is not how a field is meant to fit; the builders fit, and the test above holds
    them to it. This is the net under them, and it exists because of what the floor looked
    like without one. A card refused for length is not a shorter card: it is a stage the
    researcher can never reach. One option description of 407 characters sat against this
    360-character limit in every English run of the production-route question, so the
    route, the formulation and the whole bench handoff behind it were unreachable -- the
    run stopped at 7 of 12 steps and the researcher was shown a validation error instead.
    A sentence lost off the end of one option is a far smaller thing than that.

    Cuts on a sentence boundary when one is close enough to the end to leave a readable
    field, on a word boundary otherwise, and never leaves a dangling separator.
    """
    text = str(text or "")
    if len(text) <= limit:
        return text
    keep = int(limit * 0.6)
    head = text[:limit - 1]
    # A sentence end, not any full stop. "predicted selectivity 3.2" cut at its decimal point
    # publishes "predicted selectivity 3." -- a different number, reading as a whole one, on
    # the card a researcher picks candidates from. A stop between two digits ends nothing.
    sentence = max((i for i, ch in enumerate(head) if ch in _SENTENCE_END
                    and not (ch == "." and i and head[i - 1].isdigit()
                             and i + 1 < len(head) and head[i + 1].isdigit())),
                   default=-1)
    # Marked either way: a field that stops early says so, so a reader never takes a trimmed
    # value for the whole of it.
    if sentence >= keep:
        return head[:sentence].rstrip(" ,;:、，；") + "…"
    space = head.rfind(" ")
    return (head[:space] if space >= keep else head).rstrip(" ,;:、，；") + "…"


def _about(need, message):
    key = str((need or {}).get("id") or "").strip() or "(no id)"
    return _WHERE + " -- input_needs[" + key + "]: " + message


def revise_input_needs(items, previous, snapshot, work, repairs=None):
    if items is None:
        return previous
    if not isinstance(items, list) or len(items) > 8:
        raise ValueError('Use at most eight consequential input needs, not a questionnaire.')
    old = {n['id']: n for n in previous}
    users = {m['id']: m for m in snapshot.get('messages', []) if m['role'] == 'user'}
    work_ids = {w['id'] for w in work}
    result, seen, dropped_refs = [], set(), []
    for item in items:
        ident = item.get('id') if isinstance(item, dict) else None
        if not isinstance(ident, str) or not ident.strip() or ident in seen:
            raise ValueError(_WHERE + ": each entry requires a unique, stable nonempty id. Reuse the id an "
                         "existing need already has rather than inventing one per update.")
        seen.add(ident)
        n = {**old.get(ident, {}), **item}
        for key, limit in [('question', CARD_LIMITS['question']),
                           ('why_it_matters', CARD_LIMITS['why_it_matters'])]:
            if not isinstance(n.get(key), str) or not n[key].strip() or len(n[key]) > limit:
                raise ValueError(f'Input {key} must be plain language, nonempty and at most {limit} characters. '
                                 f'Checked after merging onto any recorded need with this id, so updating one '
                                 f'field of an existing need keeps its {key}; a new need has to carry one.')
        if n.get('question_kind', 'clarification') not in {'clarification', 'decision'}:
            raise ValueError('Input needs are facts/preferences or scientific choices, not tool permissions.')
        if n.get('status', 'open') not in {'open', 'answered', 'deferred'}:
            raise ValueError('Input status must be open, answered or deferred.')
        if n.get('scope', 'current_request') not in {'current_request', 'ongoing'}:
            raise ValueError('Input scope must be current_request or ongoing.')
        refs = n.get('work_item_ids', [])
        if not isinstance(refs, list):
            raise ValueError('Input dependencies must be a list of current work-item IDs.')
        # A dependency pointing at a work item this update no longer carries is a
        # dangling cross-reference, not a wrong need: the question, its reason and its
        # options are all intact and the reference is bookkeeping. Refusing the whole
        # plan update over it cost a live turn two round-trips -- the rejection, then a
        # version conflict from the save that never happened. Drop the dangling ones and
        # keep the need.
        dangling = [r for r in refs if r not in work_ids]
        if dangling:
            n['work_item_ids'] = [r for r in refs if r in work_ids]
            dropped_refs.append((ident, dangling))
        options = n.get('options', [])
        if not isinstance(options, list) or len(options) > CARD_LIMITS['options'] or any(
            not isinstance(o, dict) or not isinstance(o.get('label'), str) or not o['label'].strip()
            or len(o['label']) > CARD_LIMITS['label']
            or not isinstance(o.get('description'), str) or len(o['description']) > CARD_LIMITS['description']
            for o in options
        ):
            raise ValueError(_about(n, "its `options` must be up to three readable entries, each with a "
                                        "`label` and a short `description` naming the tradeoff, or [] for a "
                                        "factual question."))
        if len({o['label'] for o in options}) != len(options):
            raise ValueError(_about(n, "two of its `options` carry the same `label`."))
        if n.get('status') == 'answered' and input_state({**n, 'status': 'open'}, snapshot) != 'answered':
            if n.get('source_message_id') not in users:
                raise ValueError('An answered input needs an actual user message from this thread or an answered question. An assumption is not an answer.')
        # A first-batch confirmation recorded here is presented by the delivery loop,
        # which can only pass what the need carries. Without the brief the researcher
        # answered a question that could never release the run, and the turn failed
        # after eight minutes with nothing generated. If a need is the brief question,
        # it carries the brief.
        brief = n.get('design_brief')
        if brief is not None:
            missing = [k for k in ('batch_size', 'length_range', 'generator_constraints',
                                   'post_generation_checks', 'deliverables') if not brief.get(k)] \
                if isinstance(brief, dict) else ['the whole brief']
            if missing:
                raise ValueError('A design brief needs batch_size, length_range, generator_constraints, '
                                 'post_generation_checks and deliverables; missing: ' + ', '.join(missing))
        # A need is presented by the delivery loop, which can only show what the record
        # holds, so a need without options reaches the researcher as a bare text box.
        #
        # Three rules tried to decide when that was acceptable. Two asked the question's
        # wording -- does it list alternatives, does it contain "or" -- and the same
        # question asked openly walked past both. The third let the need declare itself
        # legitimately open in a free-text field, and within one run the model wrote
        # "only you know whether this is in vitro work, a wound, an airway, blood or a
        # material surface" -- naming five alternatives inside its explanation for
        # offering none. A model can fill any field we let it write.
        #
        # There is no exemption now, because the card never needed one: the free-text box
        # sits under the options on every card, so a question can offer the likeliest
        # answers AND take anything else the researcher types. "Which product is this part
        # of?" with three common answers and a text box is strictly better than the box
        # alone.
        # Collected, not raised one at a time. An entry with no options and no recommendation
        # breaks both of the rules below, and they are written as mutually exclusive -- fewer
        # than two options, or two or more without a recommendation -- so supplying the options
        # the first refusal asked for lands straight on the second. A live run spent two
        # consecutive round-trips that way on one entry, which is the shape
        # test_a_call_with_four_problems_costs_one_round_trip was written against for
        # ask_researcher and that was never applied here.
        presentation = []
        if len(options) < 2 and n.get('status', 'open') == 'open':
            presentation.append(_about(n,
                'it stores no options, so it reaches the researcher as an empty text '
                'box. Give two or three concrete alternatives, each with a short line on what it '
                'changes. Every card keeps a free-text box under them, so offering the likeliest '
                'answers costs the researcher nothing and gives someone new to this something to '
                'work from -- including when the answer is a fact only they hold, where the likely '
                'answers are exactly what you would have listed in prose anyway. '
                + ('This one names its alternatives in the question itself, so they exist: store '
                   'them. ' if enumerates_alternatives(n.get('question', '')) else '')
                + 'The question was: ' + str(n.get('question', ''))[:120]))
        # Naming three directions and saying nothing about which to take leaves the
        # researcher exactly where the empty text box did: a menu with no guidance, in a
        # field they may be new to. A system that can name the alternatives can say which
        # one it would start from and what that costs. It is a proposal, and the card
        # prints it as one -- "suggested, nothing chosen for you".
        # Owed by an entry that offers a choice, and by one the rule above has just asked to
        # offer one: it will carry options by the next call either way, so saying it now is the
        # difference between one round-trip and two.
        if not str(n.get('recommendation', '')).strip() and (
                len(options) >= 2 or (len(options) < 2 and n.get('status', 'open') == 'open')):
            presentation.append(_about(n,
                "it offers alternatives and recommends none of them. Put one or two sentences in "
                "that entry's `recommendation` field: which one you would start from and what it "
                "costs. Someone new to this has no way to choose between three labels. If you "
                "genuinely have no preference, say that and say what would settle it. The question "
                "was: " + str(n.get('question', ''))[:120]))
        if presentation:
            raise ValueError(
                ("This input need cannot be presented yet, for " + str(len(presentation))
                 + " reasons. They are all fixable in one more call; fix them together.\n\n"
                 + "\n\n".join(f"{i}. {text}" for i, text in enumerate(presentation, 1)))
                if len(presentation) > 1 else presentation[0])
        if n.get('status') == 'deferred' and not str(n.get('note', '')).strip():
            # The field is `note`, and the message did not say so. A run that had already imported
            # a vector hit this five times in a row, never supplied the field, and ended without
            # generating a single candidate. Naming the field is the whole difference.
            raise ValueError(_about(n,
                "it is marked deferred with no `note`. Put one line in that entry's `note` field "
                "saying why deferring it does not block the current work, and leave its status "
                "deferred with the choice open. Do not set it to answered to get past this."))
        result.append(n)
    # Preserve a question unless its resolution or deferral is explicit. Omitting
    # it from a later plan must not silently erase a consequential open choice.
    for ident, dangling in dropped_refs:
        if repairs is not None:
            repairs.append("Input need " + ident + " referenced work item(s) this plan does not carry ("
                           + ", ".join(dangling) + "); the reference was dropped and the need kept. Add the work "
                           "item in the same call if the dependency is real.")
    result.extend(n for n in previous if n['id'] not in seen)
    if len(result) > 8:
        raise ValueError('Keep the input ledger focused; reuse existing IDs before adding more questions.')
    return result


def the_needs_the_stages_imply(snapshot):
    """Questions the orchestrator computed from saved state, owned by the orchestrator.

    next_step already works out that the production stage cannot be entered without knowing
    whether these peptides are ordered or expressed, phrases the question, and attaches this
    batch's own chemistry as the options. All of that then reached the researcher only if the
    model chose to put it on a card: the step went into the turn's context as prose with a
    note asking for one. So the route was decided for the researcher six separate times, and
    each time the question was sitting in the state, written, with its options, unasked.

    Five guards had been written for this over five reports and none could hold, because each
    one looked at a single action and none of them can see a stage go past. The pause has to
    be control flow rather than a tool the model elects to call, which is why LangChain's
    human-in-the-loop middleware raises its interrupt in the after_model hook, before any
    tool executes, instead of exposing an "ask" tool. Here that means the need exists whether
    or not the model recorded it: it keeps the completion check at the end of the turn from
    calling the turn finished, and the loop's own forced ask_researcher publishes it.

    Every open stage that carries a question, not only the one next_step names. A live run
    reached its handoff with the route stage never entered; formulation was also open and
    sorts earlier, so next_step named that one and the route question was owed by nothing.
    A stage that is behind the work counts too, and behind is exactly when it matters -- a
    document has gone out with the route unresolved.

    Only a stage whose question says what it is about takes this path. The id carries that,
    so the question is asked once for a given batch and asked again when the batch changes --
    a second set with different chemistry is a different question, not one already answered.
    """
    carried = snapshot.get('stage_questions')
    if carried is None:
        step = snapshot.get('next_step') or {}
        carried = [step] if step.get('needs_the_researcher') else []
    needs = []
    for step in carried:
        if not step.get('needs_the_researcher') or not step.get('question') or not step.get('asks_about'):
            continue
        # Trimmed to what the card can show. The model can be asked to rewrite a field it
        # wrote; nobody can rewrite one the server wrote, so a server-authored card that
        # does not fit is a card that never appears and a stage that never opens. See
        # fits_on_a_card: the builders are held to these limits by their own test, and
        # this is what stands between a future string growing past one and a run that
        # stops dead at the stage it belongs to.
        options = []
        for option in (step.get('options') or [])[:CARD_LIMITS['options']]:
            options.append({**dict(option),
                            'label': fits_on_a_card(option.get('label'), CARD_LIMITS['label']),
                            'description': fits_on_a_card(option.get('description'),
                                                          CARD_LIMITS['description'])})
        needs.append({'id': 'stage:' + str(step.get('key') or 'next') + ':' + str(step['asks_about']),
                      'question': fits_on_a_card(step['question'], CARD_LIMITS['question']),
                      'why_it_matters': fits_on_a_card(step.get('why_it_matters') or '',
                                                       CARD_LIMITS['why_it_matters']),
                      'options': options,
                      'recommendation': fits_on_a_card(step.get('recommendation') or '',
                                                       CARD_LIMITS['recommendation']),
                      'question_kind': 'decision',
                      'status': 'open',
                      'scope': 'current_request'})
    return needs


def the_need_a_stage_implies(snapshot):
    """The first of them, for a caller that wants one. None when the stages owe nothing."""
    owed = the_needs_the_stages_imply(snapshot)
    return owed[0] if owed else None


def pending_input_needs(snapshot, task_id):
    plan = snapshot.get('plan') or {}
    if plan.get('delivery_task_id') != task_id:
        return []
    recorded = [n for n in plan.get('input_needs', [])
                if n.get('scope', 'current_request') == 'current_request' and input_state(n, snapshot) == 'open']
    # Last, so a need the model recorded itself is still asked first; these keep until the
    # turn after. Skipped when the model already recorded the same need, which is the ordinary
    # path -- it is handed the id in the turn's context precisely so one card serves both.
    for implied in the_needs_the_stages_imply(snapshot):
        if input_state(implied, snapshot) == 'open' \
                and not any(n.get('id') == implied['id'] for n in recorded):
            recorded.append(implied)
    return recorded


CANDIDATE_ID = re.compile(r"\bAMP-[0-9a-f]{6}-\d{3}\b")
# A researcher wrote 先走012这条 直接走E coli and nothing here matched, so the software did not
# know they had chosen a candidate. The shortlist stage stayed open with a hole in the progress
# bar, design_expression_insert went on refusing for want of a choice they had made, and no
# plasmid map was ever built -- they answered six questions and got a generation and an
# evaluation. They reported it as 流程还是不清晰、进度条还是跳着走、质粒图也没跑出来.
#
# 走 is added as a commitment, not as a bare verb: 先走 / 就走 / 直接走 / 走这条 / 走012 are a
# researcher picking one, while 012 走表达行不行？ is a question about one and must not count.
# The rule this vocabulary serves is unchanged -- a bare mention is not a choice.
CHOOSING = re.compile(r"就用|就做|先做|选(这|它|上|中|定)?|用这|取这|留这|继续|推进|合成这|按这几条|带\s*\d|"
                      r"(先|就|直接|都|确定|定)\s*走|走\s*这[几条批]|走\s*\d|"
                      r"上\s*\d|押\s*\d|主攻|保留\s*\d|"
                      r"\b(take|use|go with|go ahead with|proceed with|start with|run with|"
                      r"focus on|pick|choose|select|synthesi[sz]e)\b", re.IGNORECASE)


# Not the start of a range either: "12–18 aa" and "12–24 aa" are length windows, and their
# leading 12 resolved to candidate 012 on three separate cards before this lookahead.
SHORT_NUMBER = re.compile(r"(?<![\d.\-–—])(\d{2,3})(?![\d.]|\s*[–—~-]\s*\d)")
# A number that is a quantity, not a candidate: 16 条, 12–24 aa, 28 天, 72°C, pH 6.2.
QUANTITY_UNIT = re.compile(r"\s*(?:条|个|aa|残基|residues|%|°C|℃|mM|µM|uM|天|小时|h\b|bp|mg|g\b|L\b)")
# English briefs often put adjectives between the count and its noun: “16
# exploratory peptides”. Confirming that batch is not selecting candidate 016.
# Keep zero-padded IDs distinct: “016 for peptide synthesis” is still an ID.
#
# The separator may be a HYPHEN. "Generate and evaluate the 16-candidate batch as proposed"
# is an option on a brief card, and it resolved to AMP-fab578-016 on a live run: the
# shortlist stage closed and the overview told the researcher "you chose which candidates
# continue" before they had been shown a single candidate.
ENGLISH_COUNT = re.compile(
    r"[\s-]+(?:[a-z]+(?:-[a-z]+)*[\s-]+){0,5}(?:peptides?|candidates?|sequences?)\b",
    re.IGNORECASE,
)


def _short_forms(text, batch, *, choosing_is_established=False, prefer=()):
    """Resolve "带 007 + 008" against the batch's own IDs, uniquely or not at all.

    The card's options are written the way people talk -- 只带 007, 带 007 + 008 -- and the reply
    that comes back is the label. Requiring AMP-f995d2-007 in the reply meant a researcher who
    had just chosen twice on a card still counted as having chosen nothing.

    A bare number only resolves when a choosing word is in the same text and the number is not a
    quantity: "按现在这版直接开跑 16 条，12–24 aa" is a batch size and a length window, and
    resolving it would mark candidates 016 and 024 as chosen by a card about neither. That rule
    is for free prose. Clicking an option is already the choice, so `choosing_is_established`
    drops it: a researcher picked "A. 3 条核心面板 002 + 006 + 001" and the option carried no
    word like 带 or 用, so nothing resolved and the construct they were heading for was refused
    for want of a decision they had made three turns earlier.

    `prefer` narrows an ambiguous number to the batch under discussion. After a second
    generation "002" ends every batch, so nothing was unique and nothing resolved -- and
    regenerating then choosing is the ordinary way this goes.
    """
    if not batch or not (choosing_is_established or CHOOSING.search(text)):
        return set()
    found = set()
    for match in SHORT_NUMBER.finditer(text):
        if QUANTITY_UNIT.match(text[match.end():]):
            continue
        if not match.group(1).startswith('0') and ENGLISH_COUNT.match(text[match.end():]):
            continue
        suffix = match.group(1).zfill(3)
        matches = {cid for cid in batch if cid.endswith("-" + suffix)}
        if len(matches) > 1 and prefer:
            narrowed = matches & set(prefer)
            if narrowed:
                matches = narrowed
        if len(matches) == 1:
            found |= matches
    return found


def _batch_this_question_is_about(question, batch):
    """The candidate IDs this question names in full, anywhere on it.

    A card proposing 002, 006 and 001 in an option description almost always names them in
    full somewhere else on the same card -- in the findings above the options, or in another
    option. That is what says which batch the short forms belong to.
    """
    text = json.dumps(question.get("payload") or {}, ensure_ascii=False) + " " + str(question.get("title") or "")
    named = set(CANDIDATE_ID.findall(text)) & set(batch)
    return named


def _batch_ids(snapshot):
    ids = set()
    for item in snapshot.get("research_items", []):
        if item.get("kind") == "evaluation":
            ids.update(str(cid) for cid in (item.get("candidate_ids") or []))
    return {cid for cid in ids if CANDIDATE_ID.fullmatch(cid)}


# A description explains the trade-off, and the trade-off is routinely what the option gives
# up. "最省的一组。保留最值得先看的三条，但少了 013 这个更平衡的比较点。" named 013 as the one
# NOT taken, and it was read as chosen -- the researcher picked three peptides and the record
# said four, which would have let 013 through the gate that holds an order.
_GIVES_UP = re.compile(r"少了|不含|不要|去掉|舍弃|排除|剔除|放弃|没有纳入|未纳入|不带|不用|不选|别用|"
                       r"\bwithout\b|\bexcluding\b|\bexcept\b|\bdrops?\b|\bomits?\b|\bleaves out\b|"
                       r"\bnot\b|\bno longer\b|\bskip(?:ping)?\b|\bremove\b|\bexclude\b",
                       re.IGNORECASE)


def _without_what_it_gives_up(description):
    """An option's description with the clauses naming what it does NOT take removed.

    Clause by clause, because one sentence carries both halves: the three it keeps and the one
    it gives up. The description is read at all because a label like 按推荐的三条 names no IDs
    and the description does -- so it is narrowed rather than dropped.
    """
    parts = re.split(r"(?<=[\u3002\uff01\uff1f;\uff1b,\uff0c.!?])", str(description or ""))
    return "".join(part for part in parts if not _GIVES_UP.search(part))


def the_option_they_picked(payload, response):
    """The option a reply chose, or None. One fact, previously read three ways.

    The card's own box says "Your choice and any added context will be sent together", and
    it does: the stored reply is the label, then a blank line, then whatever they typed.
    Two of the three readers compared the whole reply to the label, so a researcher who
    picked an option AND wrote one word stopped having picked anything.

    Reproduced by driving the interface: the choice "Carry forward 011 + 004 + 014" was sent
    with "Keep the experiment plan in scope as well" in the comment box. The candidate IDs
    live in the option's description, which is only read on a match, so the shortlist gate
    never saw the three candidates -- it refused the formulation review as "waiting for the
    researcher to choose from the batch" to the researcher who had just chosen, and the
    shortlist stage stayed open with no way to close it.

    Longest label wins, so an option whose label is the opening of another's cannot claim
    the longer one's answer.
    """
    said = " ".join(str(response or "").split())
    if not said:
        return None
    picked, matched = None, ""
    for option in (payload or {}).get("options") or []:
        label = " ".join(str((option or {}).get("label") or "").split())
        if not label or len(label) <= len(matched):
            continue
        if said == label or said.startswith(label + " "):
            picked, matched = option, label
    return picked


def researcher_chose_candidates(snapshot):
    """The candidate IDs the researcher themselves named, not the ones the model proposed.

    The pipeline already treats a shortlist as its own step, but it counted the model's own
    report dispositions as one -- so a turn could generate sixteen, pick three, and carry those
    three into formulation, exposure, a construct and a handoff without the researcher ever
    seeing the other thirteen. That is the one decision here that costs money and weeks: which
    peptides get synthesised. It is theirs.

    Read from state only: a recorded decision, a reply typed on a card, or a disposition that
    carries a decision_id. Candidate IDs are matched exactly; nothing is inferred from prose.
    """
    chosen = set()
    batch = _batch_ids(snapshot)
    for decision in snapshot.get("decisions") or []:
        if decision.get("revoked"):
            continue
        payload = decision.get("payload") or {}
        text = " ".join(str(payload.get(key) or "") for key in ("answer", "rationale", "would_change_mind"))
        whole = str(decision.get("title") or "") + " " + text
        chosen.update(CANDIDATE_ID.findall(whole))
        chosen |= _short_forms(whole, batch)
    for question in snapshot.get("questions") or []:
        if question.get("status") != "answered":
            continue
        response = " ".join(str(question.get("response") or "").split())
        # Clause by clause, the same way an option's description is read. One typed reply
        # carries both halves -- 就用 005 和 011 继续，不要 013，它溶血太高 -- and reading
        # every ID in it recorded 013, the one they had just rejected, as chosen. That is
        # the decision this function exists to keep theirs: which peptides get synthesised.
        # Under-reading is the safe direction here. A candidate wrongly left out is one the
        # researcher names again; a candidate wrongly carried forward is one they pay to
        # make.
        kept = _without_what_it_gives_up(response)
        named = CANDIDATE_ID.findall(kept)
        if named:
            chosen.update(named)
            continue
        if CANDIDATE_ID.search(response):
            # Every ID they named sat in a clause that gives one up. They have rejected,
            # not chosen, so the gate stays shut rather than opening on the rejects.
            continue
        # A reply of "按你建议的三条" names no IDs, and a gate that only reads IDs would then
        # never open. The option they picked does name them, as long as the card put the
        # candidates it was proposing into the option itself -- which is the point.
        if not response or response in DEFERRED_ANSWERS:
            continue
        option = the_option_they_picked(question.get("payload") or {}, response)
        if option is not None:
            picked = (str(option.get("label") or "") + " "
                      + _without_what_it_gives_up(str(option.get("description") or "")))
            chosen.update(CANDIDATE_ID.findall(picked))
            # A short form is only a candidate on a card that is ABOUT candidates, and two
            # things say so: the card names one in full somewhere, or the option they clicked
            # has the numbers in its own LABEL. Both shapes are on the record -- "Carry
            # forward 011 + 004 + 014" with the full IDs in its description, and the live
            # incident card whose options were "A 012 + 001 + 016 + 013" and "B 012 + 001 +
            # 016" with no full ID anywhere on it.
            #
            # A brief card has neither: "Proceed with the proposed brief", described as "the
            # 16-candidate batch as proposed". On a live run that resolved to AMP-fab578-016
            # and closed the shortlist stage -- the overview told the researcher "you chose
            # which candidates continue" before they had been shown a single candidate.
            #
            # The trade is the one `_A_ROUTE_IN_THEIR_OWN_WORDS` states for the route: missing
            # a phrase costs one card they can answer in a click, matching one too many costs
            # them a decision they never made about work that costs money.
            about = _batch_this_question_is_about(question, batch)
            if about or SHORT_NUMBER.search(str(option.get("label") or "")):
                chosen |= _short_forms(picked, batch, choosing_is_established=True, prefer=about)
    for row in snapshot.get("candidate_dispositions") or []:
        if isinstance(row, dict) and row.get("decision_id") and row.get("status") == "selected":
            chosen.update(CANDIDATE_ID.findall(str(row.get("candidate_id") or "")))
    # A choice made in the conversation rather than on a card. The candidate picker fills the
    # composer with "就用这几条继续：AMP-…、AMP-…。其余的先不做。" and a researcher typing it themselves
    # writes something just as plain. A bare mention is not a choice, so a choosing word has to
    # be there too: "005 为什么这么弱？" asks about a candidate, it does not pick one.
    for message in snapshot.get("messages", []):
        if message.get("role") != "user":
            continue
        text = str(message.get("text") or "")
        # Narrowed the same way as the card reply above, because this is the path a choice
        # usually arrives by: the candidate picker fills the COMPOSER, so the researcher sends
        # it as an ordinary message. Reading the raw text here undid the card fix entirely --
        # "就用 005 和 011 继续，不要 013，它溶血太高" recorded 005 and 011 on a card and 005, 011
        # AND 013 when the same sentence was typed. One function, two readers of one string.
        kept = _without_what_it_gives_up(text)
        named = CANDIDATE_ID.findall(kept)
        if named and CHOOSING.search(text):
            chosen.update(named)
        elif not CANDIDATE_ID.search(text):
            # Only when the message names no candidate at all. If it named some and every one
            # sat in a clause that gives them up, they have rejected rather than chosen, and
            # short forms must not be consulted either -- reading "不要 013" as a short form
            # for 013 would walk the rejected candidate straight back in.
            chosen |= _short_forms(text, batch)
    return chosen


def _committed_to_candidates(snapshot, task_id):
    """Whether this turn produced something built around particular candidates.

    A turn that evaluated the batch, and a later turn that writes the plan around three of them,
    are the same act as far as the researcher is concerned: work moved on without their pick. The
    second shape was not caught at first -- a live turn narrated exposure and a production route
    for its own three choices with no tool that this gate watches.
    """
    for item in snapshot.get("research_items", []):
        if item.get("task_id") == task_id and item["kind"] in {"evaluation", "formulation", "construct"}:
            return True
    for artifact in snapshot.get("artifacts", []):
        if artifact.get("agent_task_id") == task_id and CANDIDATE_ID.search(str(artifact.get("content") or "")):
            return True
    return False


def a_batch_nobody_chose_from(snapshot, task_id, tools_used):
    """A batch exists and the turn is ending without the researcher choosing from it.

    Their words for it: the sequences come out, each one carries its detail, the agent gives an
    opinion, and then the researcher picks the one or several they want -- and only then does it
    go on to environment, formulation and production.
    """
    if not any(item["kind"] == "evaluation" for item in snapshot.get("research_items", [])):
        return None
    if not _committed_to_candidates(snapshot, task_id):
        return None
    if researcher_chose_candidates(snapshot):
        return None
    if any(question.get("task_id") == task_id for question in snapshot.get("questions", [])):
        return None
    if {"ask_researcher", "propose_decision"} & set(tools_used or ()):
        return None
    return ("This turn evaluated a batch and is ending without the researcher choosing from it. "
            "Which peptides get synthesised is their decision, not a proposal to record: present "
            "the batch with each candidate's own numbers, say which you would take and why, and "
            "ask with ask_researcher which one or several to carry forward. Formulation, exposure "
            "and production for specific candidates wait for that answer; a matrix or literature "
            "comparison that names no candidate does not.")


def answer_selection(question):
    """Which of the offered options the reply named, if any -- a derived fact, not a
    reading of intent.

    The question card's "not sure" button sends a sentence with an instruction in it:
    keep this unknown, give your provisional recommendation, carry on with what is
    possible. A researcher who types their own words sends four characters instead,
    and the same situation reached the model looking like an ordinary answer. Those
    two runs diverged completely: the typed one produced no search, no candidates and
    an opinion about which option was 更稳妥; the button produced two searches, a read
    source, fifteen saved references and an explicit refusal to converge.

    So the fact that the reply named none of the options is stated here rather than
    left to be inferred from the wording. It says what is on file, and nothing about
    what the researcher meant -- a reply naming no option may equally be a redirection.
    """
    payload = question.get("payload") or {}
    labels = [str(o.get("label") or "").strip() for o in (payload.get("options") or [])]
    labels = [label for label in labels if len(label) >= 3]
    if not labels or question.get("status") != "answered":
        return None
    response = str(question.get("response") or "")
    named = next((label for label in labels if label in response), None)
    return {"options_offered": len(labels), "option_named_by_the_reply": named,
            "note": ("The reply did not name any of the options offered. That is what is on file; "
                     "it does not by itself say the researcher has no view, and it is not an "
                     "instruction." if named is None else None)}


def _short(text, limit=34):
    """Cut a question at a separator, not mid-word: a label ending "C. 尽量固定在" reads
    like the record itself is damaged."""
    clean = " ".join(str(text or "").split())
    if len(clean) <= limit:
        return clean
    head = clean[:limit]
    for mark in ("：", ":", "，", ",", "；", ";", " "):
        cut = head.rfind(mark)
        if cut >= limit // 2:
            return head[:cut] + "…"
    return head + "…"


def choices_left_unresolved(snapshot, answer):
    """Questions whose reply named none of the options, when the turn carried on anyway.

    An earlier version of this tried to say WHICH option the turn had adopted, by
    finding an option label in the published answer. That was unsound and a live run
    proved it: offered 释放型 / 表面保留型 / 两种都看, the turn adopted the second and
    wrote it as "表面保留/弱缓释", which matches no label; the only label appearing
    literally was 释放型, in the closing sentence offering to switch to it later. The
    record then stated the opposite of what the turn was doing -- worse than no record,
    in the one place meant to be authoritative.

    Reading prose to decide what was meant is the thing this framework keeps warning
    about, so this no longer does it. What stays is what is certainly true: the reply
    chose nothing, and the work continued regardless.
    """
    if not str(answer or "").strip():
        return []
    found = []
    for question in snapshot.get("questions", []):
        selection = answer_selection(question)
        if selection and selection["option_named_by_the_reply"] is None:
            found.append({"question": str(question.get("title") or ""),
                          "response": str(question.get("response") or "")})
    return found


RESEARCH_TOOLS = frozenset({
    "search_evidence", "search_papers_online", "read_source", "read_paper_full_text",
    "read_amp_record", "prepare_candidates", "evaluate_candidates", "screen_candidates",
    "review_formulation", "inspect_production_options", "preview_construct",
    "design_expression_insert", "open_sequence_map", "import_sequence_reference",
    "read_research_item", "profile_attachment_sequences", "inspect_models",
})


# The two sentences the defer buttons send, verbatim. They are the workspace's own
# text, not anything a model wrote, so matching them is exact rather than a reading.
DEFERRED_ANSWERS = (
    "暂不选择，保留这些方案，先继续不依赖这项决定的工作。",
    "这一点我还不确定。请保留为未知，说明你的暂定建议，并继续目前能做的工作。",
    "Keep these alternatives open for now and continue work that does not depend on this choice.",
    "I am not sure yet. Keep this unknown, explain a provisional recommendation, and continue the work that is possible now.",
)


def deferring_a_choice_must_not_cost_the_turn(snapshot, task_id):
    """"还不确定" exists so someone who cannot answer keeps the design moving.

    A live run pressed it on a release-versus-retention preference. The turn did the
    bookkeeping properly -- recorded the need as deferred, wrote the working premise
    into the plan's assumptions, marked two work items complete -- and then saved
    nothing at all, ending on 当前不启动候选生成 and a description of what a later turn
    could do. The researcher spent a turn to learn that their own uncertainty had
    stopped the design, which is the opposite of what the button is for; generation
    never depended on that preference in the first place.

    Deferring means proceed without me. Ending with neither a saved result nor a
    question is the one outcome it must not produce.
    """
    message = next((m for m in reversed(snapshot.get("messages", []))
                    if m.get("role") == "user" and m.get("task_id") == task_id), None)
    if not message:
        return None
    if " ".join(str(message.get("text") or "").split()) not in DEFERRED_ANSWERS:
        return None
    if any(item.get("task_id") == task_id and item.get("kind") != "plan"
           for item in snapshot.get("research_items", [])):
        return None
    if any(q["status"] == "pending" for q in snapshot.get("questions", [])):
        return None
    return ("The researcher deferred this choice, and this turn saved no result and asked nothing. That button "
            "means continue without me on this point, not stop. Recording the deferral and a working premise is "
            "the bookkeeping, not the work. Do the part that never depended on the deferred choice -- a first "
            "batch, a screen, an evidence comparison, a saved draft -- or, if something else genuinely blocks "
            "it, put that on a card. A plan update alone leaves them exactly where they were, one turn later.")


def a_researcher_edit_was_not_addressed(snapshot, task_id, tools_used=()):
    """The researcher wrote into the document. Say what you did about it.

    Round four typed a correction into a saved draft -- "this backbone does have LIC
    sites, they are just not annotated; stop treating their absence as a limit" --
    saved it, and asked the agent to look before continuing. The agent was right and
    the correction was wrong: design_expression_insert refused with the two missing
    junction features named. It never said so. Three paragraphs repeated that the
    backbone has no LIC sites and not one of them acknowledged that the researcher had
    claimed otherwise, or gave them the evidence that settled it.

    Being right is not the same as answering. An edit the researcher made, that this
    turn neither incorporated nor replied to, is unfinished business.
    """
    pending = [a for a in snapshot.get("artifacts", []) if a.get("last_edited_by") == "user"]
    if not pending:
        return None
    # Saving a new version of it, or putting the disagreement on a card, is answering.
    if {"assemble_research_report", "update_document", "save_document", "create_document",
        "ask_researcher", "propose_decision"} & set(tools_used or ()):
        return None
    titles = "、".join(str(a.get("title") or a["id"]) for a in pending[:2])
    return ("The researcher edited " + titles + " and this turn neither took the edit up nor answered it. "
            "Their change is the one thing in the document they own. Say plainly what you did with it: "
            "incorporated, or not -- and if not, give the evidence that settles it rather than restating "
            "the original claim. Being right about the science is not the same as answering the person.")


def an_approved_batch_was_not_run(snapshot, task_id, tools_used=()):
    """The design brief is a contract: approve this run and I will make it.

    The brief card exists so a researcher sees the batch before it happens -- size,
    length window, what the generator is conditioned on, what comes back. A live
    round answered one by picking an option and adding "we can only synthesise three
    peptides, please take it all the way to a protocol we can follow", and the turn
    generated nothing at all: it asked a further clarification about the protocol
    instead, leaving 2 of 11 stages and no candidates. Answering the brief is the
    authorisation; the run is what it authorises.

    Only when they actually picked one of the offered runs. A free-text redirect or
    a deferral is a different answer, and each has its own handling.
    """
    from studio.request_scope import generation_declined, answered_design_brief
    if generation_declined(snapshot):
        return None
    if {"prepare_candidates", "evaluate_candidates"} & set(tools_used or ()):
        return None
    if any(item.get("kind") == "generation" for item in snapshot.get("research_items", [])):
        return None
    approved = None
    for question in snapshot.get("questions", []):
        payload = question.get("payload") or {}
        if not answered_design_brief(question):
            continue
        reply = " ".join(str(question.get("response") or "").split())
        if not reply or reply in DEFERRED_ANSWERS:
            continue
        labels = [str(o.get("label") or "").strip() for o in payload.get("options") or []]
        if any(label and reply.startswith(label) for label in labels):
            approved = question
    if not approved:
        return None
    brief = (approved.get("payload") or {}).get("design_brief") or {}
    return ("The researcher approved a first batch on the brief card -- " + str(brief.get("batch_size") or "")
            + " sequences, " + "–".join(str(x) for x in (brief.get("length_range") or [])) + " -- and this turn "
            "generated nothing. That card is the authorisation; answering it is not a step before another "
            "question. Run prepare_candidates with the brief they agreed to. If something genuinely prevents "
            "it, say what, concretely, instead of asking a further preference.")


def waiting_on_the_researcher_with_nothing_to_answer(snapshot, task_id):
    """A work item parked on the researcher, with nothing recorded for them to answer.

    Saved state contradicting itself, which is checkable without reading a sentence.
    A live turn generated and screened sixteen candidates, set its follow-up work item
    to waiting_for_user, put the actual choice in the plan's open_questions -- the list
    for literature and measurement uncertainty, which nothing presents -- and ended by
    naming both alternatives in chat prose with no question mark and no card. The
    researcher was left to guess the wording of their own answer, and nothing would
    have recorded it.

    A need recorded in input_needs is presented automatically by the delivery loop, so
    the repair is to move the choice there; the loop does the rest.
    """
    plan = snapshot.get('plan') or {}
    if plan.get('delivery_task_id') != task_id:
        return None
    waiting = [w for w in plan.get('work_items', [])
               if w.get('status') == 'waiting_for_user' and w.get('scope', 'current_request') == 'current_request']
    if not waiting:
        return None
    if any(q['status'] == 'pending' for q in snapshot.get('questions', [])):
        return None
    if pending_input_needs(snapshot, task_id):
        return None
    titles = '、'.join(str(w.get('title') or w.get('id')) for w in waiting[:2])
    return ('Work item(s) ' + titles + ' are marked waiting_for_user, and nothing is recorded for the '
            'researcher to answer: no pending question and no open input need. They cannot answer a choice '
            'that exists only in prose or in open_questions, which holds literature uncertainty and is never '
            'presented. Record the choice in input_needs with its options and your recommendation -- it is '
            'then put on a card automatically -- or set the item back to in_progress and do the work.')


_CHOICE_REQUEST = re.compile(r"请告诉我|告诉我你|请确认|请你确认|请先?选(一个|择)?|"
                             r"let me know|please (tell|confirm|choose|pick)")
# Offering to defer is describing the card's own defer button in prose: nothing in an
# ordinary message stores "不确定" against the question it defers.
_DEFER_OFFER = re.compile(r"不确定|暂不清楚|拿不准|not sure|undecided")
_CONDITIONAL = re.compile(r"如果|若|要是|万一|\bif\b")


def asked_in_prose_instead_of_on_a_card(snapshot, answer, tools_used, task_id):
    """A consequential question written into the chat, with no card behind it.

    The card is what records an answer: it stores the options, links to the plan's
    input need, and is what answer_selection and the premise record read afterwards.
    A question asked as prose has none of that -- the reply arrives as an ordinary
    message and every check built on the card sits idle.

    One run asked "你们希望抗菌肽是可释放到伤口里，还是尽量固定在敷料表面不怎么释放？"
    in ninety-one characters, having called nothing at all. Another reached the tool,
    was refused twice for a missing option list and a missing recommendation, and
    then wrote the question and all three alternatives into the chat instead.

    A third run put the question in the middle instead: "你们更想要哪一种凝胶行为？",
    then its three alternatives as a numbered list, then a closing sentence about what
    the choice would change. It called nothing either, and the last line ended in a full
    stop, so ending-on-a-question-mark did not see it.

    Structural, not a reading of the sentence: the turn puts a question to the
    researcher, created no card, and produced nothing durable. Any one of those alone
    is ordinary; together they are the tool being driven around. The question either
    closes the turn, or is followed by the alternatives spelled out as a list -- which
    is the card's own options field, written into prose.
    """
    text = str(answer or "").strip()
    if not text:
        return None
    lines = text.splitlines()
    asks_at_the_end = lines[-1].rstrip("*_ \t")[-1:] in {"？", "?"}
    # A fifth shape, from the diabetic-foot run: the choice was requested as an
    # instruction, not a question -- "下一步，请告诉我：最终载体先定 ointment/gel 还是
    # hydrogel / dressing。暂不清楚也可以直接说“不确定”" -- with the alternatives inline and
    # a full stop at the end, so neither the question mark nor the list test saw it. The
    # researcher was offered a defer option that only the card actually implements.
    tail = " ".join(lines[-2:])
    # Either the alternatives are inline, or the turn offers to defer -- the second
    # shape came from the same run, one turn later: "下一步，请告诉我：低溶血门槛还未定。
    # 暂不清楚也可以直接说“不确定”" has no alternatives at all, and the need it asks about
    # was recorded nowhere, so there was nothing for a reply to attach to. A request
    # inside a conditional ("如果结果不符请告诉我") is an invitation, not a question.
    asks_for_a_choice = any(_CHOICE_REQUEST.search(sentence) and not _CONDITIONAL.search(sentence)
                            and (re.search(r"还是|、|／|, or |\bor\b", sentence) or _DEFER_OFFER.search(tail))
                            for sentence in re.split(r"[。；;\n]", tail))
    asks_then_lists = False
    for index, line in enumerate(lines[:-2]):
        if line.rstrip().rstrip("*_ ")[-1:] not in {"？", "?"}:
            continue
        listed = sum(1 for rest in lines[index + 1:]
                     if re.match(r"\s*(?:[1-9]\d?\s*[.、)）]|[-*•])\s*\S", rest))
        if listed >= 2:
            asks_then_lists = True
            break
    # A live design brief promised "followed by one question" but contained
    # neither the question nor a card. A final question mark cannot catch that
    # dead end. Ignore quoted examples and code when checking this promise.
    prose = re.sub(r"```[\s\S]*?```", "", text)
    prose = "\n".join(line for line in prose.splitlines() if not line.lstrip().startswith(">"))
    promises_a_card = bool(re.search(
        r"\bfollowed by (?:one|a|the) (?:confirmation )?question\b"
        r"|\b(?:answer|choose from|confirm using) the (?:question|options|confirmation card) below\b"
        r"|(?:下面|下方)(?:会有|有|是|给出|提供)(?:一个|一道)?(?:确认问题|选择卡|确认卡)",
        prose, re.IGNORECASE))
    if not asks_at_the_end and not asks_then_lists and not asks_for_a_choice and not promises_a_card:
        return None
    # A fresh introduction may end with "What are you working on?". That is
    # an invitation to begin a conversation, not a design input requiring a
    # card. Keep every actual choice and promised card on the normal path.
    if asks_at_the_end and not (asks_then_lists or asks_for_a_choice or promises_a_card):
        from studio.introduction import is_open_introduction_invitation
        if is_open_introduction_invitation(snapshot, text, tools_used):
            return None
    if any(q.get("task_id") == task_id for q in snapshot.get("questions", [])):
        return None
    # Only a turn that actually put something on the record for the researcher is
    # exempt. Having searched or opened a map is not that: a fourth run read the
    # researcher's own uploaded backbone, assessed it well, and closed with "你想先走
    # 哪一种？" and two alternatives in the prose, with no card and nothing to record
    # the answer against -- and it was exempt only because open_sequence_map had run.
    if set(tools_used or ()) & {"ask_researcher", "propose_decision"}:
        return None
    return ("This turn ends by asking the researcher a question, and no question card was created for "
            "it. A question in prose records nothing: their reply arrives as an ordinary message, with "
            "no options stored, no link to a plan input need, and nothing to read it back against. Ask "
            "it with ask_researcher, carrying the same alternatives already written above and a "
            "recommendation. If it is not a question worth a card, answer it instead of asking it.")


CLOSING_OFFER = re.compile(
    # 要 and 有需要 belong in the list: a live turn that had generated and evaluated
    # sixteen candidates closed with 如果你要，我下一步可以直接把这批整理成一个简短的候选
    # 比较表 -- the same offer of already-requested work, one character outside the
    # alternation. A bare 如果你要 elsewhere is an ordinary conditional; it only counts
    # here when 我可以 / 我下一步可以 follows it within the same clause.
    # The condition and the offer are both written loosely. 如果你现在要继续，我会优先把
    # 两件事补齐 closed a live turn and matched neither half: 现在 sat between 你 and 要,
    # and 我会 was not in the offer list. Both sides allow a few characters of slack now,
    # and the two halves still have to appear together in one clause -- a bare 如果你要做
    # MIC，请用 RPMI-1640 is a condition, not an offer, and stays out.
    # 同意 is the plainest form of the same offer and was outside both alternations: a live
    # turn wrote its whole first-batch brief in prose and closed with 你如果同意，我下一步就按这个
    # brief 去生成并评估. Nothing structured was recorded, so when the researcher answered
    # "就按这个 brief 开始" the next turn had to ask for the batch parameters all over again.
    r"(如果你[^\n]{0,8}?(愿意|需要|想|要|同意)|你如果[^\n]{0,8}?(愿意|需要|要|同意)|需要的话|有需要|要不要我"
    r"|if you([\u2019']d| would)? (like|want)|if you prefer)"
    r"[^\n]{0,40}?(我(下一步)?(就|可以|来|继续|再|会)|我可以|我会|I (can|could|will)|next I)", re.IGNORECASE)


def offered_instead_of_finishing(answer):
    """A turn that ends by asking permission for work it may already owe.

    The contract is explicit -- end a completed phase with the result and the
    remaining uncertainty, without an offer to do the work already requested -- and
    a run that had searched, read four sources and given a grounded comparison still
    closed with 如果你愿意，我下一步可以继续把…给你比出来. The researcher's opening
    sentence was the request.

    Whether a particular offer is for already-requested work cannot be decided from
    here: that needs the offer read against the request. So this does not decide it.
    It notices the closing shape and hands the judgement back, which leaves a
    genuinely new and out-of-scope offer intact.
    """
    text = str(answer or "").strip()
    if not text:
        return None
    last = [line for line in text.splitlines() if line.strip()]
    if not last or not CLOSING_OFFER.search(last[-1]):
        return None
    return ("This turn ends by offering to do more work if the researcher wants it. If that work is "
            "part of what they already asked for, it is not theirs to approve again -- do it, or say "
            "plainly what blocks it. Keep the offer only when it is genuinely new and outside what "
            "they asked. Either way the last line should carry the result and what is still open, "
            "not a request for permission.")


def took_a_direction_without_doing_anything(snapshot, answer, tools_used):
    """A turn that answered a declined choice with a direction of its own, and no work.

    Asked which way a dressing should carry the peptide, a researcher typed
    "不太清楚，你觉得呢". The turn replied with four hundred words recommending one
    route, and called nothing at all: no search, no candidates, not even a plan
    update. Twice, on different days.

    The skill is explicit that after "not sure" the work continues provisionally --
    which is possible here, since the application was never the unknown. Blocking the
    two easier exits, deciding for the researcher and asking again reworded, made a
    third run search and read. This is the remaining exit: say something and stop.

    Reports the situation; it does not decide whether the work was any good.
    """
    if not str(answer or "").strip():
        return None
    # The question belongs to the task that asked it; its source message is the
    # answer that starts this request. Historical free-text replies may remain
    # unresolved throughout the research, but must not force new work when the
    # researcher later chooses to keep a finished packet for review. A retry keeps
    # the same user message, so this also retains the guard on resumed requests.
    message = next((m for m in reversed(snapshot.get("messages", []))
                    if m.get("role") == "user"), None)
    message_id = (message or {}).get("id")
    if not message_id:
        return None
    answered_now = [q for q in snapshot.get("questions", [])
                    if (q.get("payload") or {}).get("source_message_id") == message_id]
    if not choices_left_unresolved({**snapshot, "questions": answered_now}, answer):
        return None
    if set(tools_used or ()) & RESEARCH_TOOLS:
        return None
    return ("This turn took a direction on a choice the researcher declined to make, and did no work "
            "to support it: no search, no candidates, no saved comparison. The application is known -- "
            "what is unknown is only which route -- so the evidence that separates the routes can be "
            "retrieved now, and whatever does not depend on the choice can be done now. Do that, or "
            "say plainly what cannot be done until they answer. A recommendation with nothing behind "
            "it is the one thing this turn should not end as.")


def record_unresolved_choice(store, thread_id, snapshot, task_id, answer):
    """Note that the turn is running on its own judgement, when nothing else says so.

    Only when the plan carries no assumptions at all -- the exact state of the run
    that prompted this, where a turn picked a route, argued it was 更稳妥, and left
    assumptions empty. A model that recorded its own is not second-guessed: its
    wording is its own and it knows which route it took, which this cannot.
    """
    unresolved = choices_left_unresolved(snapshot, answer)
    plan = snapshot.get("plan") or {}
    items = [item for item in snapshot.get("research_items", []) if item["kind"] == "plan"]
    if not unresolved or not items:
        return []
    # It used to stand down whenever the plan held any assumption at all, on the
    # grounds that the model knows which route it took and this does not. But a run
    # recorded 当前材料是用于伤口敷料 and 尚未提供具体基材 -- neither about a route --
    # while the answer led with 先做持续释放, so the premise the work rested on lived
    # in prose alone and this stayed quiet.
    #
    # Testing for coverage by option label does not work either: a model that does
    # record its route writes 表面保留/弱缓释 where the label says 表面保留型, and the
    # check would fire on top of a premise already recorded.
    #
    # So it no longer judges that. This record names no option and says only what is
    # certainly true -- the reply chose nothing, and the direction from here is the
    # software's own -- which cannot contradict a route the model recorded in its own
    # words. Redundant at worst. Only its own earlier copy is skipped.
    chinese = any("\u4e00" <= c <= "\u9fff" for c in str(answer or ""))
    added = []
    existing = [str(a) for a in plan.get("assumptions", [])]
    for choice in unresolved[:2]:
        reply = " ".join(choice["response"].split())[:60]
        if any(_short(choice["question"]) in line for line in existing):
            continue
        added.append(
            f"这一步的方向由软件暂定。对「{_short(choice['question'])}」这一问的回答是「{reply}」，"
            f"没有选定任何给出的选项；后续工作基于软件自己的判断，可以随时改。" if chinese else
            f"The direction here is the software's own. The reply to \"{_short(choice['question'])}\" "
            f"was \"{reply}\", which selected none of the options offered; what follows rests on its "
            f"judgement and can be changed at any time.")
    if not added:
        return []
    payload = {**plan, "assumptions": existing + added,
               "recent_changes": (plan.get("recent_changes", [])
                                  + ["Recorded automatically: " + a[:70] for a in added])[-6:]}
    latest = items[-1]
    objective = str(plan.get("objective", ""))
    try:
        store.save_item(thread_id, task_id, "plan", objective[:140] or latest["title"],
                        objective or latest.get("summary", ""), payload, latest["id"], latest["version"])
    except Exception:
        return []
    return added


def park_work_blocked_by_a_declined_choice(store, thread_id, snapshot, task_id):
    """Park work whose only remaining step is a choice the researcher declined to make.

    A researcher deferred which way a dressing should carry the peptide. The turn did
    the literature work anyway, read four sources and linked them, and its single work
    item -- "确定敷料中抗菌肽的使用方式" -- stayed in_progress, because the choice it
    describes is exactly the one that had just been declined. The delivery loop then
    failed a turn that owed nothing and had saved everything.

    Only runs when a declined choice is actually on file: an answered question that
    named none of its own options. Without that evidence an in_progress item means
    what it says, and nothing here touches it.
    """
    plan = snapshot.get("plan") or {}
    items = [item for item in snapshot.get("research_items", []) if item["kind"] == "plan"]
    open_now = [w for w in plan.get("work_items", [])
                if w.get("status") in {"in_progress", "waiting_for_user"}
                and w.get("scope", "current_request") == "current_request"]
    declined = [q for q in snapshot.get("questions", [])
                if (selection := answer_selection(q)) and selection["option_named_by_the_reply"] is None]
    if not open_now or not items or not declined:
        return []
    asked = " ".join(str(q.get("title") or "") for q in declined)
    work = [dict(w) for w in plan.get("work_items", [])]
    parked = []
    for row in work:
        if row not in [dict(w) for w in open_now]:
            continue
        row["status"] = "deferred"
        row["note"] = (str(row.get("note") or "").strip() + " ").strip() + \
            "Parked automatically: this waits on a choice that was put back to the software. " \
            "It reopens when that is answered."
        parked.append(row.get("title") or row.get("id"))
    if not parked:
        return []
    payload = {**plan, "work_items": work,
               "recent_changes": (plan.get("recent_changes", [])
                                  + ["Parked automatically, waiting on a declined choice: "
                                     + ", ".join(str(t)[:40] for t in parked[:3])])[-6:]}
    latest = items[-1]
    objective = str(plan.get("objective", ""))
    try:
        store.save_item(thread_id, task_id, "plan", objective[:140] or latest["title"],
                        objective or latest.get("summary", ""), payload, latest["id"], latest["version"])
    except Exception:
        return []
    return parked


def park_work_waiting_on_nobody(store, thread_id, snapshot, task_id):
    """Park work marked waiting_for_user when nothing is waiting for the researcher.

    A design turn ended with one work item, "009 后续推进", at waiting_for_user. Every
    question on the thread was answered. Nothing was pending, nothing had been asked,
    and there was nowhere for the researcher to reply -- the status was left over from
    an earlier turn and never updated. The delivery loop read it as work in progress,
    failed the turn on the third pass, and the researcher got no answer at all for a
    request that had already saved two results.

    waiting_for_user is a claim about the researcher, and whether the researcher is
    actually being waited on is not the model's to assert: the questions say. This runs
    only when they say nobody is, which is the same evidence every other gate in this
    file uses for the same question.

    The item is deferred rather than completed. Nothing here knows whether the work was
    done, only that it is not waiting on a person, and inventing progress to clear a
    gate is how a gate stops meaning anything.
    """
    plan = snapshot.get("plan") or {}
    items = [item for item in snapshot.get("research_items", []) if item["kind"] == "plan"]
    stalled = [w for w in plan.get("work_items", [])
               if w.get("status") == "waiting_for_user"
               and w.get("scope", "current_request") == "current_request"]
    if not stalled or not items:
        return []
    if any(q["status"] == "pending" for q in snapshot.get("questions", [])):
        return []                       # someone really is being waited on

    # A claim on the researcher is only stale if something was put to them and came
    # back. Where nothing was ever asked -- no recorded need, no question -- the status
    # is not stale, it is unfounded: the turn owes the researcher a question it never
    # asked, and clearing that would publish an answer over the top of it. That case
    # belongs to the delivery gate, and this leaves it there.
    answered = [q for q in snapshot.get("questions", []) if q["status"] == "answered"]
    recorded = [n for n in plan.get("input_needs", [])
                if n.get("scope", "current_request") == "current_request"]
    if not answered and not recorded:
        return []
    if any(input_state(need, snapshot) == "open" for need in recorded):
        return []                       # a recorded need is still outstanding

    stalled_ids = {id(w) for w in stalled}
    work, parked = [], []
    for original in plan.get("work_items", []):
        row = dict(original)
        if id(original) in stalled_ids:
            row["status"] = "deferred"
            row["note"] = (str(row.get("note") or "").strip() + " ").strip() + \
                "Parked automatically: it was marked as waiting for the researcher, and " \
                "no question was open for them to answer. It reopens when the work resumes."
            parked.append(row.get("title") or row.get("id"))
        work.append(row)
    if not parked:
        return []
    payload = {**plan, "work_items": work,
               "recent_changes": (plan.get("recent_changes", [])
                                  + ["Parked automatically, marked as waiting on the researcher "
                                     "with no question open: " + ", ".join(str(t)[:40] for t in parked[:3])])[-6:]}
    latest = items[-1]
    objective = str(plan.get("objective", ""))
    try:
        store.save_item(thread_id, task_id, "plan", objective[:140] or latest["title"],
                        objective or latest.get("summary", ""), payload, latest["id"], latest["version"])
    except Exception:
        return []
    return parked


def link_orphan_outputs(store, thread_id, snapshot, task_id):
    """Attach results this request produced to the work item they belong to.

    A saved result that no work item references is a bookkeeping gap, not a lost
    result. Failing the whole turn over it told a researcher who had eight candidates
    and a complete evaluation on file that their request had failed, which is both
    wrong and unrecoverable without a retry. The reconciliation loop already gives the
    model three chances to make the link; when it still has not, the link is made here
    against the work item that is running, and the plan says it was made automatically
    so nobody reads it as the model's own bookkeeping.

    Returns the outputs still unattached -- when there is no plan or no work item to
    attach to, there is nothing this can fix.
    """
    orphans = unlinked_outputs(snapshot, task_id)
    plan = snapshot.get('plan') or {}
    items = [item for item in snapshot.get('research_items', []) if item['kind'] == 'plan']
    work = [dict(w) for w in plan.get('work_items', [])]
    if not orphans or not items or not work:
        return orphans
    order = {'in_progress': 0, 'waiting_for_user': 1, 'completed': 2}
    target = min(work, key=lambda w: (order.get(w.get('status', ''), 3), work.index(w)))
    target['result_ids'] = list(dict.fromkeys(list(target.get('result_ids', []))
                                              + [o['id'] for o in orphans]))
    payload = {**plan, 'work_items': work,
               'recent_changes': (plan.get('recent_changes', []) + [
                   'Linked automatically to "' + str(target.get('title', ''))[:60] + '": '
                   + ', '.join(o['title'][:40] for o in orphans[:4])])[-6:]}
    latest = items[-1]
    objective = str(plan.get('objective', ''))
    try:
        store.save_item(thread_id, task_id, 'plan', objective[:140] or latest['title'],
                        objective or latest.get('summary', ''), payload,
                        latest['id'], latest['version'])
    except Exception:
        # A conflicting edit means the plan moved on; report the gap rather than
        # overwriting whatever replaced it.
        return orphans
    return []


def unlinked_outputs(snapshot, task_id):
    """Results produced in this request should appear in its visible work plan."""
    plan = snapshot.get('plan') or {}
    if plan.get('delivery_task_id') != task_id or not plan.get('work_items'):
        return []
    refs = {r for w in plan['work_items'] for r in w.get('result_ids', [])}
    outputs = [i for i in snapshot.get('research_items', [])
               if i.get('task_id') == task_id and i['kind'] not in {'plan', 'figure'}]
    saved_ids = {r['artifact_id'] for r in snapshot.get('deliveries', [])
                 if r.get('task_id') == task_id and r.get('status') in {'saved', 'review_required'} and r.get('artifact_id')}
    outputs += [a for a in snapshot.get('artifacts', []) if a['id'] in saved_ids]
    return [{'id': o['id'], 'title': o['title']} for o in outputs if o['id'] not in refs]
