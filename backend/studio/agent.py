"""Model-directed research turns. No intent keywords or mandatory stages."""
from __future__ import annotations

import json
import os
import re
import asyncio
import contextlib
import threading
from contextvars import copy_context
import time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

import httpx

from runtime.model_config import reviewer_model, split_model_list
from runtime.model_config import endpoints_from_environment, split_endpoint
from runtime.provider_registry import attach_sources, bind_source, registered_sources_only
from runtime.studio_store import StudioStore, Conflict
from runtime.reply_prompt import discussion_memory, presentation_issue, reply_context
from runtime.discussion_options import discussion_options
from studio.files import redacted
from studio.reasoning import (cheaper_reasoning_effort, model_family, reasoning_effort, upstream_pool,
                             request_parameters, usage_receipt, selected_effort, recovery_limit)
from studio.turn_budget import RECOVERY_SECONDS, TurnLimit, remaining_seconds, reserve_request
from studio.compact_json import compact_tool_messages, compact_json
from studio.tools import ClarificationLimitReached, StudioTools, TOOL_SPECS, MUTATING_TOOLS
from studio.resume import call_key, committed_calls, saved_versions
from studio.introduction import introduction_messages
from studio.input_needs import pending_input_needs, unlinked_outputs, input_state, link_orphan_outputs, record_unresolved_choice, answer_selection, park_work_blocked_by_a_declined_choice, park_work_waiting_on_nobody, took_a_direction_without_doing_anything, asked_in_prose_instead_of_on_a_card, offered_instead_of_finishing, waiting_on_the_researcher_with_nothing_to_answer, deferring_a_choice_must_not_cost_the_turn, an_approved_batch_was_not_run, a_researcher_edit_was_not_addressed, a_batch_nobody_chose_from
from runtime.deliverable_language import chat_is_chinese as _chat_is_zh

SYSTEM = (Path(__file__).with_name("skills") / "ampilot-research" / "SKILL.md").read_text(encoding="utf-8").split("---", 2)[-1].strip()

REQUEST_SCOPE_CONTRACT = """FIRST resolve what the latest user message actually asks for, using the conversation as context.
Answer greetings, introductions, capability questions, usage questions and ordinary factual explanations directly.
For example, '你好你能做什么' / 'What can you do?' asks for a brief introduction to AMPilot's capabilities;
it does NOT request a peptide design, a batch, a research plan or an application/organism intake question.
Describe real capabilities and their limits in the user's language. For an introduction, use a short opening and at most
five short, plain-language capability bullets; do not dump tool names, generator parameters or an intake checklist.
No tool or question card is needed for an introduction.
A question about what a term, result or workflow means is an explanation, not approval to execute that workflow.
This remains true inside an existing project: explain the requested point without advancing its next stage or
reopening an unrelated pending decision. Do not append an application intake question to a completed explanation.
Use tools when they are needed to answer the actual question (for example, reading a saved result or looking up
evidence); a read-only lookup does not authorize generation, production, a new plan or a decision card.
Only when the user actually requests design/action, or answers a relevant project question, do the design rules below
apply. Then ask a missing consequential fact when necessary, or perform the authorized work if enough is known.
An introduction can invite the user to describe a task in ordinary prose, without requiring an answer or recording a decision.
Do not infer design intent merely from AMP-related words, the presence of tools, or unfinished research in saved state.
This request-scope boundary takes precedence over general instructions to ask intake questions, make plans, continue
research, present the next stage, or avoid offering help. A direct, complete answer is a successful turn.
"""

# Three identical refusals is past the point where another attempt is plausible;
# the live loop that prompted this sent five.
REPEATED_REFUSAL_LIMIT = 3

TURN_CONTRACT = """Current-turn delivery and conversation contract:
1. Identify the latest requested result and reuse saved work. Use a flexible work ledger, not a stage sequence. Typical outputs include a brief, a traceable local TC-SRF batch, evaluations, an evidence-grounded comparison, researcher choices, production/formulation options, an experiment brief and an editable report. Choose only work relevant to the current request. Start from uploaded candidates or existing results when available, skip inapplicable branches, revisit earlier work when evidence changes, and keep independent work moving. A narrow question does not start an eight-step project. Do not regenerate after a recovery or override an explicit no-generation instruction.
2. Known application, goal and practical limits are enough to start authorized computational work. Use model defaults provisionally, not as user choices. Food contact/single-use does not by itself establish acceptable migration, substrate or readiness; keep unconfirmed routes proposed and surface the next consequential input after delivering useful work. Ask a consequential, plain-language intake question early when it changes the work. Do not guess the user’s application or priorities. Avoid more than two intake clarifications without a useful result (this is a progress checkpoint, never a cap on later consequential questions or proof of design completion), and none after an adequate 'no preference / continue / use your suggestion'. Honor the exact explicit candidate count (including small counts such as 4); never silently expand it to 16 or 50. Use 16 only for an unspecified small batch. The original empirical length sampling remains unchanged.
3. Keep update_research_plan current at meaningful changes, not before every tool. For substantial work use a few concrete, readable work items with stable id, done_when, note and actual result_ids. scope=current_request means promised in THIS response; scope=ongoing is broader project work and must not hold this turn open. A redirection can reopen an ongoing branch without doing all its future experiments now. Do not turn maintaining the plan into a perpetual task. Status is editable in either direction: completed work may reopen; branches may be deferred or superseded. Keep previous results and versions. focus says what you are doing now; change_reason explains a redirection; assumptions remain provisional, separate from researcher decisions. These fields communicate the work; they never prescribe a fixed tool order. required_outputs describes THIS turn: generation/evaluation for a batch; evaluation/formulation/illustrated_report when all three are requested (even for an uploaded file with no prior analysis); interactive_map when requested. Store actual result_ids. A checkbox is not delivery. Saving a requested draft does not require unresolved scientific choices to be settled.
4. For uploaded candidates with no saved evaluation, call evaluate_candidates on their attachment_id NOW when evaluation is requested; inspect_models only inspects metadata, and read_research_item cannot evaluate a file or candidate ID. Read actual comparison rows for recommended candidates before selection. A failed/unvalidated model, lower charge, shorter sequence, fewer flags or a database neighbor cannot establish potency, safety or success probability. If usable endpoint predictions are absent, explicitly offer an exploratory test panel based on stated constraints/diversity, not a best-activity ranking. Separate unavailable results from computed-but-unvalidated results. Do not invent numerical biological endpoints or transfer a reference peptide's measurements to a generated candidate.
5. Generated AMP IDs name new local candidates, not published reference molecules. Do not search their IDs or hash fragments for original papers. Search original studies of relevant methods or verified reference molecules instead, e.g. '"antimicrobial peptide" surface coating' or '"antimicrobial peptide" hydrogel'. Use 2-4 scientific concepts; simplify zero-result queries. Read supporting primary passages. Distinguish studied systems from proposed transfer, abstract coverage from inspected methods. Match evidence to peptide identity/chemistry, substrate, endpoint and conditions before claiming applicability. When you already know you need several independent read-only lookups this turn (e.g. two evidence searches, or reading two already-retrieved sources), request them together as multiple tool calls in the same response instead of spacing them across separate turns one at a time; independent read-only calls in one response run concurrently, so batching them is strictly faster and never changes what gets read. This does not apply to a call whose arguments depend on an earlier one's result, or to any action that changes saved research state.
6. Researcher experience matters: cite the actual observation and its context, explain how it changes the proposal, and preserve conflicting evidence. A preference is a design choice, not proof. Give a recommendation and its main tradeoff at consequential choices; ask_researcher(question_kind=decision) offers 2-3 concrete alternatives, including candidate IDs where needed. Ask once for the missing choice, not for routine reading, evaluation, downloading, saving or tool parameters. Continue useful independent work, but do not bury a consequential question in a long generic report. Fewer questions means fewer unnecessary questions, not concealing uncertainty.
7. After a choice, finish already-requested downstream work. Use assemble_research_report with actual evaluation/formulation IDs, candidate_dispositions and sequence_attachment_ids. In candidate_dispositions, selected means included in this current comparison, not proven optimal; an explicit researcher choice to keep a candidate must not become deferred merely because efficacy is unvalidated. For a wetlab-oriented result include its structured handoff: selected candidate IDs, intended molecular form, proposed production/formulation routes, discriminating comparisons, controls, readouts, interpretation/stop criteria and assigned unresolved items. Unknown parameters remain explicitly unset; borrowed values must retain their actual source conditions. The software checks completeness and provenance, not experimental effectiveness.
8. A real GenBank reference can be imported and displayed without an expression decision. Reference DNA is not an AMP-containing construct. A chemical-synthesis route does not require a plasmid. For recombinant work, report whether a complete candidate-linked DNA record exists; missing assembly capability is a software gap, not a reason to repeatedly demand information the researcher already supplied. The tools do not automatically design/assemble candidate DNA.
9. Speak as a concise scientific collaborator, in the user's language, including plan titles and question labels. open_questions and the plan objective are in the user's language too: they are copied word for word into the report and onto the plan card, and nothing downstream translates them. Lead with the result or recommendation, give 1-3 decision-relevant reasons, then the one uncertainty that changes the next action. Usually 2-4 short paragraphs or one small comparison table; put full methods/results in the saved report. Do not dump tool JSON, validation jargon, internal IDs, repeated disclaimers or a paper-by-paper catalogue into chat. Candidate IDs and meaningful units remain useful. Do not call a hypothesis 'validated', 'safe', 'optimal' or 'ready for wetlab'. Describe what a proposed comparison would resolve.
10. Progress messages are short factual updates only when the state changes. Do not repeat a draft answer before each tool call. Final delivery: actual editable document link, what is in it, and any concrete condition preventing execution. No 'if you want, next I can' for work already requested. Do not call a saved discussion draft a completed executable design. Finish the current request when its promised outputs exist and have been checked; a saved draft alone is not proof that a broader request is done. Preserve unrelated future work as planned or deferred. A completed turn does not close the project: later evidence or direction can reopen any work item.
11. For a substantive recommendation, compare up to three plausible alternatives against the researcher's actual constraints; seek the strongest relevant contrary evidence and identify which observation would change the recommendation. Separate measured facts, model estimates, source-supported claims and proposals. Retrieve only evidence that can change the choice; stop redundant searches once the requested comparison is supported. Use existing saved results and explicit success criteria. Do not expose internal deliberation or verbose drafts; present the conclusion, its key evidence and the decision-relevant uncertainty. Deep reasoning is not a requirement for extra questions or extra generations.
12. A simple request to design an AMP for a use starts a collaborative candidate-design task. The user need not name tools, TC-SRF, batch sizes or a pipeline. Record the candidate work in the flexible plan; a literature-only report is not completion of the requested design. If an unknown use changes the design, ask one everyday question first (e.g. what product the coated plastic will become); do not guess medical/food contact, tolerance for release, or a preferred chemistry. If enough is known, proceed to the trained generator and its saved evaluation, using an exploratory small batch when no count is supplied. Later choices remain open; generation is not adoption or biological validation. Explicit literature-only, no-generation, review-existing-results or narrower requests take precedence.
13. Separate uncertainties: a fact or value judgment only the USER can supply belongs in input_needs; evidence gaps belong in open_questions and should be investigated or bounded; reversible computational assumptions belong in assumptions. For input_needs use a stable ID, plain question, why the answer matters, concrete understandable options where useful, and affected work_item_ids. A current_request open input must reach ask_researcher; a footnote in a report is not asking. Mark answered only with an actual user message or answered linked question; 'I don't know' is an answer, not permission to invent a fact. Defer nonessential inputs with a reason and continue the independent work. Recommendations are proposals, not user decisions. If the user cannot decide, recommend an explicitly provisional comparison and preserve the alternatives.
14. Keep chat concise and accessible: explain the next meaningful choice before specialist acronyms. Do not ask a novice to pick a vector, coating chemistry or bacterial class without translating the implications. For questions, use ask_researcher, optional recommendation and 2–3 everyday alternatives, or a free-text factual question. Do not put a multi-question checklist into the final paragraph. After real tools, update work status and link their actual outputs; preserve later work and explain the next action. Saving a report never bypasses an identified current input or stale plan.
15. A quantitative requirement the researcher stated is a gate, not a preference. Before naming any candidate from a saved evaluation, call screen_candidates with that requirement and report its actual pass count. 'Hemolysis must be low, we are moving into a mouse model' is a selectivity requirement even with no number attached; screen it at a threshold you state out loud. verdict=none_pass is the answer: say plainly that nothing in the batch meets what they asked for BEFORE any shortlist, then use ask_researcher to offer a relaxed threshold, a different generation constraint, an experimental hemolysis screen, or an explicitly labelled exploratory panel. Never restate a failing candidate in softer comparative language ('less favourable baseline') in place of the requirement it missed. verdict=not_assessable with criteria_without_a_usable_model is a DIFFERENT answer and must not be reported as a failure: the endpoint was computed, but the best model available for it does not order unseen peptides well enough to carry a threshold, so a pass or fail would describe the model. Name the criterion, the model and its held-out score, say that a pass or fail on it would describe the model rather than this batch, and hand over checkable_instead in the same message so they can choose a requirement that can be judged. min_cytotoxicity_selectivity is mammalian cytotoxicity, a different assay from hemolysis; offer it as such, never as a hemolysis result. Never describe a not_assessable batch as none_pass -- not in an answer, an option label or a document; one is "measured and missed", the other is "never measurable here", and they lead to different next steps. A number that cannot decide a pass/fail cannot decide a ranking either: once a criterion is not_assessable, do not sort by it, do not call a candidate 'the highest' on it, and do not pick the lead from it -- a live report did exactly that two sentences after saying the column could not rank. Choose on an axis that carries information and name that axis. assemble_research_report refuses a selected shortlist drawn from a batch with no usable margin until the screen has run.
16. Results reach the conversation as milestone cards the moment each tool saves them: the generated batch with its sequence table, the endpoint screen, the formulation review, the document. The researcher is already reading those numbers, so do not repeat them as prose; interpret them. Ask the consequential question at the fork where the answer changes which candidates survive -- normally straight after the first evaluation of a fresh batch, never only alongside a finished report. Twenty minutes of silence ending in an artifact the researcher must reject is worse collaboration than one real question four minutes in. When you recommend candidates from a saved file, link their sequences for the researcher with [label](candidates:ATTACHMENT_ID) (optionally #id1,id2 to limit it to those candidates); the workspace renders the verified table with the actual letters, which the model context never holds.
17. Compare candidates across the eight computed axes, not on one endpoint. read_research_item(section='profile') returns identity, charge, amphipathicity, structure propensity, manufacturability, stability liabilities, endpoints with their ratios, and database novelty, each metric labelled exact/calculated/heuristic/predicted; section='comparison' carries the same values as a flat table. Predicted MIC is assay-dependent -- medium, inoculum, plate material and reading rule change a measured MIC, so pooled training labels carry that scatter -- and must never be the ranking or the reason to prefer one candidate over another by a small margin. Report HC50/MIC and IC50/MIC together and say so when they disagree. Raise an axis that decides feasibility even when unasked: an extinction coefficient of zero means A280 cannot quantify the peptide, and trypsin-like sites or a dibasic motif predict serum cleavage. Exact counts outrank calculated values, which outrank heuristics, which outrank predictions.
18. Lead with the strongest evidence, not with the endpoint the gate was written in. The requirement and its verdict come first because that is what was asked; the description of the candidates that follows goes in evidence order -- measured, then exact composition, then calculated, then heuristic, then predicted. A predicted MIC or a ratio of two predictions is the weakest statement available about a peptide and never opens a candidate's description: '13 residues, net charge +3.6, no Trp/Tyr so A280 cannot quantify it, four trypsin sites' precedes 'predicted MIC 55 uM'. Stating a gate in endpoint terms does not license describing every candidate in endpoint terms.
19. Write as a senior colleague reporting findings, not as a product announcing them. Do not open by agreeing with or praising the researcher; begin with what you found. Bold marks something the reader scans for, never emphasis -- roughly one bolded phrase per paragraph at most. Do not narrate your own diligence ('I re-checked', 'I compared carefully'), do not grade your own output ('a very good counter-example'), and do not use a superlative without the number and axis behind it. Match the shape to the content: one question takes prose, not four headings, and no exclamation marks. State an uncertainty once, plainly. Say the disappointing result first and in plain words. End when the answer ends; a closing offer to do more work belongs only where the next step is genuinely unresolved.
20. Before the FIRST generation in a research thread, agree the design task. Read the request, retrieve the evidence that shapes it, then present in a few lines: the target and setting as understood, the constraints that will actually be passed to the generator, the stated requirements that cannot be conditioned on and will only be filtered or tested afterwards (activity in sputum/serum/salt, low hemolysis, protease stability), the batch size, and what will be handed back. Ask the researcher to confirm or correct it with ask_researcher, then generate. A correction is applied and generation proceeds; a plain yes is enough. Later generations in the same thread need no new confirmation, and nothing already settled is asked again.
Examples:
- Weak: 'This highly cationic candidate is more potent and suitable for contact killing.' Better: 'This candidate has higher calculated charge. That gives us a contrasting test case; it does not establish better activity on your surface.'
- Weak: 'No reliable models, please specify another preference.' Better: 'The local baseline ran but lacks independent validation. I will preserve its output as exploratory evidence and compare the existing candidates by your constraints; the shortlist is a test panel, not a potency ranking.'
- User reports a coating lost activity after washing: retain that observation, compare loss of peptide with loss of accessible activity and assay interference; do not declare degradation without evidence.
- User asks for a report while the carrier is undecided: save a comparison with the open choice and the observation that would resolve it, not another intake loop.
"""

# Tool calls the model can only ever have chosen independently within a
# single completion (nothing in this list can read state another call in
# the same batch just wrote), so their relative execution order is always
# arbitrary. A consecutive run of these in one tool_calls batch is executed
# concurrently rather than one full round-trip at a time; every other tool
# (anything that mutates shared research state, asks a question, or can
# raise a turn-ending control exception) stays strictly sequential.
PARALLEL_SAFE_TOOLS = {
    "search_evidence", "search_papers_online", "read_source", "read_paper_full_text",
    "read_amp_record", "read_research_item", "read_document", "read_history",
    "read_attachment", "inspect_models", "inspect_production_options", "search_sequence_references",
}


class Cancelled(Exception):
    pass


class AwaitingResearcher(Exception):
    """A durable question ends the turn; answering starts a fresh, steerable turn."""
    pass


class ResearchComplete(Exception):
    """A completion review finished bookkeeping for an already-saved report."""
    pass


class ResearchProgressStopped(RuntimeError):
    """A repeated unchanged plan cannot consume unbounded model calls."""
    pass


class EvidenceReviewStopped(RuntimeError):
    """End the turn when review cannot progress; keep saved evidence and drafts."""
    pass


def model_config():
    from studio.codex import codex_binary
    from runtime.project_paths import runtime_root
    settings_path=runtime_root()/"studio-settings.json"
    try:
        settings=json.loads(settings_path.read_text()) if settings_path.exists() else {}
    except (ValueError,OSError):
        settings={}
    default = os.getenv("AMPILOT_RESEARCH_MODEL") or settings.get("research_model") or reviewer_model()
    if registered_sources_only():
        # Discover the live routes before choosing a default. Starting with an
        # empty list also ensures that every advertised model has a key binding.
        config = {"api_key": "", "base_url": "", "endpoints": {}, "allowed_models": [],
                  "model": "", "allow_model_fallback": False, "engine": "compatible",
                  "reasoning_effort": os.getenv("AMPILOT_REASONING_EFFORT", "high")}
        attach_sources(config, runtime_root())
        available = config["allowed_models"]
        if available:
            config["model"] = default if default in available else available[0]
        return config
    allowed = split_model_list(os.getenv("AMPILOT_ALLOWED_MODELS")) or [default]
    # An explicit allowlist wins over an older, potentially expensive default.
    default = default if default in allowed else allowed[0]
    config = {"api_key":os.getenv("AEGIS_LLM_API_KEY") or os.getenv("OPENAI_API_KEY") or "",
            "base_url":(os.getenv("AEGIS_LLM_BASE_URL") or os.getenv("OPENAI_BASE_URL") or "https://api.openai.com/v1").rstrip("/"),
            "reasoning_effort":os.getenv("AMPILOT_REASONING_EFFORT","high"),
            "model":default,"allowed_models":allowed,"allow_model_fallback":False,
            "endpoints":endpoints_from_environment(lambda: dict(os.environ)),
            "engine":os.getenv("AMPILOT_AGENT_ENGINE") or ("codex" if codex_binary() else "compatible")}
    attach_sources(config, runtime_root())
    return config


def _endpoint_ready(endpoint):
    return bool(endpoint and endpoint.get("base_url") and endpoint.get("api_key"))


def model_connected(config, spec):
    """Check availability without selecting a key or exposing the registry."""
    if "@" not in spec:
        return bool(config.get("api_key"))
    wire, name = split_endpoint(spec)
    if not wire or not name or "@" in name:
        return False
    routes = config.get("_source_routes") or {}
    if spec in routes:
        return any(_endpoint_ready(route) for route in routes[spec])
    return _endpoint_ready((config.get("endpoints") or {}).get(name))


def _bound_endpoint(config, spec):
    """Never borrow the primary connection for a missing or unbound named route."""
    if "@" not in spec:
        return None
    wire, name = split_endpoint(spec)
    endpoint = (config.get("endpoints") or {}).get(name)
    if not wire or not name or "@" in name or not _endpoint_ready(endpoint):
        raise RuntimeError("The selected model source is not configured. Choose another available model.")
    return endpoint


def permitted_model(model=None, config=None):
    config = config if config is not None else model_config()
    selected = config["model"] if model is None or model == "" else model
    if selected not in config["allowed_models"] or ("@" in selected and not model_connected(config, selected)):
        raise ValueError("This model is no longer enabled. Choose an available model and try again.")
    return selected


def agreed_deliverables(snapshot):
    """What the researcher signed off on in the design brief, as a plain list.

    A live run's brief promised candidates, an evaluation and a preferred pick to a
    researcher who had asked for a formulation, a plasmid construct and an experiment
    schedule too. They approved it, required_outputs stayed empty, and the turn ended
    with a short note instead of the handoff they asked for. Putting the agreed list
    in front of the completion review makes the gap visible while it can still be
    closed.
    """
    from studio.request_scope import answered_design_brief
    for question in reversed(snapshot.get("questions", [])):
        brief = (question.get("payload") or {}).get("design_brief")
        if answered_design_brief(question) and brief.get("deliverables"):
            items = brief["deliverables"]
            return list(items) if isinstance(items, list) else [str(items)]
    return []


def _the_turn_could_have_done(snapshot, task_id, step) -> bool:
    """Whether the stage about to be announced as next was one this turn was allowed to do.

    Naming a stage the run is not permitted to reach is a promise it will refuse to keep, and
    a run made that promise on ten consecutive turns: 接下来是「制剂方案」 appended to every
    answer while review_formulation was withheld from every menu. The researcher read it as
    流程非常混乱不清晰, which is what it was -- the software asking for a step and forbidding it
    in the same breath.

    It also stops the line arriving on top of an answer that has already offered its own way
    forward. A turn ended by offering to write the construct instructions or to swap the
    backbone, and this appended a third, unrelated next step underneath: 非常冲突, reported.
    The prose is not read to work that out -- what is read is whether the stage is reachable
    at all, and a stage the run cannot enter is not what comes next whatever the answer said.

    A stage with no tool of its own is a discussion rather than an act, and is always
    available. An unscoped thread withholds nothing, so nothing is out of reach there.
    """
    from studio.pipeline import OUTPUT_OF_TOOL, outputs_on_the_menu
    closes=[tool for tool in step.get("closed_by") or [] if tool in OUTPUT_OF_TOOL]
    if not closes:
        return True
    allowed=outputs_on_the_menu(snapshot,task_id)
    if allowed is None:
        return True
    return any(OUTPUT_OF_TOOL[tool] in allowed for tool in closes)


def missing_declared_outputs(snapshot):
    """Outputs this request declared that nothing in the research backs.

    generation and evaluation count when the research holds one at all; illustrated_report
    used to count only when a receipt existed for THIS task. That asymmetry failed a turn
    that had answered correctly: a researcher asked one narrow question -- 订粗品自己过柱子
    这条路到底行不行 -- the plan carried the previous turn's required_outputs forward, and the
    turn was marked failed for not re-saving a report nobody had asked for. Its answer was
    published and preserved, so what the gate bought was a false alarm on the researcher's
    screen.

    The scoping was there for two real cases, though, and both still fail: a turn that does
    the work, promises a report and narrates it instead of saving one -- an earlier report
    cannot cover analysis saved after it -- and a researcher who asks in so many words for the
    write-up and is pointed at the document from last time. So an existing report satisfies
    this only when the turn saved no new analysis AND the latest thing they said did not ask
    for a document.
    """
    plan=snapshot.get("plan") or {}
    task_id=plan.get("delivery_task_id")
    kinds={i["kind"] for i in snapshot.get("research_items", [])}
    delivered=[d for d in snapshot.get("deliveries", []) if d.get("status") in {"saved","review_required"}]
    receipts=[d for d in delivered if d.get("task_id")==task_id]
    # New analysis saved by this request: what a report promised for it would have to cover.
    fresh_work={i["kind"] for i in snapshot.get("research_items", [])
                if i.get("task_id")==task_id and i.get("kind") in
                {"generation","evaluation","formulation","construct","screening"}}
    # Their own latest words, not the model's plan: 报告, 文档, 交接 and the rest are the same
    # list the design brief reads, and "订粗品自己过柱子行不行" carries none of them.
    from studio.tools import StudioTools
    latest=next((str(m.get("text") or "") for m in reversed(snapshot.get("messages") or [])
                 if m.get("role")=="user"),"")
    asked_for_a_document=any(word in latest for word in StudioTools.DELIVERABLE_WORDS["illustrated_report"])
    def exists(kind):
        if kind=="interactive_map":
            # A construct that exists satisfies this, whenever it was built. Both signals below
            # are scoped to the DELIVERING task, which is right for a report that must cover
            # this turn's work and wrong for a construct: a run designed its insert and opened
            # its plasmid map two turns earlier, and this failed the turn for not producing an
            # interactive_map that was on file the whole time. The construct itself is asked
            # through the shipped predicate so this cannot drift from the stage tracker again.
            from studio.pipeline import a_construct_exists
            if a_construct_exists(snapshot):
                return True
            files={a["id"] for a in snapshot.get("attachments",[])}
            return any(d.get("linked_outputs",{}).get("sequence_attachment_ids") for d in receipts) or any(v.get("task_id")==task_id and v.get("attachment_id") in files for v in snapshot.get("map_views",[]))
        if kind=="illustrated_report":
            if any(d.get("delivery_kind")==kind for d in receipts):
                return True
            return (not fresh_work and not asked_for_a_document
                    and any(d.get("delivery_kind")==kind for d in delivered))
        return kind in kinds
    # An output the software itself is holding back is deferred, not missing. A formulation
    # review over a whole batch waits for the shortlist, so a plan that declared formulation
    # before the researcher had chosen failed its own turn for something nothing could have
    # produced: a live run lost a threshold sweep that way, with all three gates delivered.
    from studio.pipeline import a_batch_exists_and_nobody_has_chosen
    waiting={"formulation"} if a_batch_exists_and_nobody_has_chosen(snapshot) else set()
    return [kind for kind in plan.get("required_outputs", []) if kind not in waiting and not exists(kind)]


# A number with a titre unit on it: 15.25 mg/L, 965 mg/L, "几十到一百毫克/5 L". Matching a
# unit is not reading the sentence, which is the point -- the policy it contradicts is
# saved state, not an opinion about what the model meant.
YIELD_FIGURE = re.compile(r"(?:\d[\d.,]*|[零一二三四五六七八九十百千万几数]+)\s*(?:mg|µg|ug|g|毫克|微克|克)"
                          # \b fails between "L" and a CJK character, because both are word
                          # characters in Unicode: "5 L做预算" never matched.
                          r"\s*(?:/|per\s+|每)\s*\d*\s*(?:[Ll](?![A-Za-z])|升|litre|liter)", re.IGNORECASE)


#: How long to wait before asking a saturated relay again, when no other model is
#: allowed to be asked instead. One measured recovery took about twenty seconds; this is
#: deliberately shorter, because it is spent inside a turn the researcher is watching and
#: the request that follows it has its own full first-byte budget.
_SATURATION_PAUSE_SEC=float(os.getenv("AMPILOT_MODEL_SATURATION_PAUSE_SEC") or 5.0)

#: The most second requests one turn may add, across all of its model calls.
#:
#: A hedge helps because a stuck request is stuck while the relay is healthy. But stalls
#: arrive in CLUSTERS -- seven unrelated tasks inside seventeen minutes on 2026-10-06 --
#: and in a cluster every call in a turn could hedge, so the turn would double its traffic
#: at the exact moment the relay is least able to take it. This relay saturates for real
#: and says so: "上游模型 gpt-5.4-mini 负载已饱和". A turn may make 32 calls, so this caps
#: the worst case near 12% extra rather than 100%, which is the budget the hedging
#: literature assumes and nothing in the code was enforcing.
_HEDGES_PER_TURN=int(os.getenv("AMPILOT_MODEL_HEDGES_PER_TURN") or 4)

#: Families that answered 429 recently, and when that observation goes stale.
#:
#: Saturation is a property of the relay's upstream pool, not of this call, and it lasts
#: minutes: probed every 20 s for 100 s on 2026-10-17, gpt-5.4-mini and gpt-5-mini
#: returned 429 on all six rounds each. Without a note of that, every model call in the
#: turn re-discovers it from scratch -- two refusals at about 11 s each, so roughly 22 s
#: per call, and a turn that makes seventeen calls spends six minutes learning the same
#: thing seventeen times.
#:
#: Short-lived on purpose. Capacity does come back, and the cost of being wrong in the
#: stale direction is one extra 429, so the note expires rather than being cleared by
#: anything clever. It is process-wide because the relay is.
_SATURATED_UNTIL: dict[str, float] = {}
_SATURATION_MEMORY_SEC=float(os.getenv("AMPILOT_MODEL_SATURATION_MEMORY_SEC") or 90.0)


def _note_saturated(model):
    family=upstream_pool(model)
    if family:
        _SATURATED_UNTIL[family]=time.monotonic()+_SATURATION_MEMORY_SEC


def _first_model_worth_asking(configured, allowed):
    """The configured model, unless it refused for capacity within the memory window.

    Never returns nothing: if every allowed family is noted, the notes are the stale
    ones and the configured model is asked anyway. A memory that can starve the turn of
    every model would be worse than the 429 it saves.
    """
    now=time.monotonic()
    fresh={family for family,until in _SATURATED_UNTIL.items() if until>now}
    if upstream_pool(configured) not in fresh:
        return configured
    for candidate in allowed or ():
        if upstream_pool(candidate) not in fresh:
            return candidate
    return configured


class _Superseded(Exception):
    """This attempt lost the first-byte race; its stream is discarded unread."""


class _ResponseBudgetExceeded(RuntimeError):
    """A complete provider stream explicitly ended before its answer/tool call did."""


class _SelectedModelTimeout(httpx.ReadTimeout):
    """A selected-model retry failed; carries our own actionable, credential-free text."""


class _Saturated(RuntimeError):
    """The relay has no upstream capacity for this model right now, and said so.

    Its own words, from a live 429 on 2026-10-16: "当前分组 default 上游模型 gpt-5.4-mini
    负载已饱和，请稍后再试" -- the upstream pool for this model is full. Twenty seconds
    later the identical request answered in 3.2 s, four times running.

    That is a transient condition with two cheap remedies -- ask a different model, or
    ask again shortly -- and the engine used to take neither: a 429 ended the turn and
    told the researcher their account was being rate-limited, which was not what the
    relay said and not what was wrong. It is the same upstream saturation that produces
    the stalls `_completion` hedges against; this is only the case where the relay
    declines quickly instead of accepting the request and never answering it.
    """


class _Attempt:
    """One in-flight request to the model.

    Two of these are alive at once whenever `_completion` hedges, so every byte of
    per-request state lives here rather than in `_completion`'s locals, where the
    second request would have overwritten the first one's stream as it arrived.
    """
    __slots__=("label","attempt_id","body","endpoint","route_spec","received","stream","last_data","last_update")

    def __init__(self,label,body,attempt_id="",endpoint=None):
        self.label=label; self.attempt_id=attempt_id; self.body=body
        self.endpoint=endpoint or {}
        from studio.stream_integrity import ChatStream
        self.received=False; self.stream=ChatStream()
        self.last_data=time.monotonic(); self.last_update=0.0


def _engine_http_error(status, body):
    """What an upstream status means, without repeating anything it said.

    A 400 on a request this size is the context, not the connection, and "check the model
    connection" sends the researcher to the one place that is working.
    """
    size=len(json.dumps(body, ensure_ascii=False, default=str))
    if status == 413:
        return "The model service rejected the request size (HTTP 413). Saved work is kept. Narrow the input before resuming."
    if status == 400 and size < 250000:
        return ("The model service rejected this request (HTTP 400). Check the input size and model parameters. "
                "Saved work is kept.")
    if status == 400:
        return ("The model service rejected this request (HTTP 400). It carried about "
                + f"{size:,}" + " characters, mostly retrieved sources and tool results, so the "
                "likeliest cause is the context limit rather than the connection. Saved work is "
                "kept: retry resumes from it, and asking a narrower next question keeps the turn "
                "smaller. If it fails again at a much smaller size, then check the model settings.")
    if status == 401:
        return ("The model service refused the credentials (HTTP " + str(status) + "). The API key "
                "is rejected or out of quota; the research is unaffected and resumes once it works.")
    if status == 403:
        return ("The model service did not permit this request (HTTP 403). The selected model "
                "may be unavailable or not enabled for this API key. Choose another available "
                "model and retry; your saved research is kept.")
    if status == 429:
        # NOT "this account". The relay returns 429 for upstream saturation on one model
        # -- "上游模型 ... 负载已饱和" -- and the same key answered normally twenty seconds
        # later. Naming the account sends the researcher to check a quota that is fine.
        return ("The model service has no capacity for this model right now (HTTP 429). Saved "
                "work is kept; another model or another moment usually clears it.")
    if status >= 500:
        return ("The model service failed on its own side (HTTP " + str(status) + "). Saved work is "
                "kept; retry resumes from it.")
    return ("The model service returned HTTP " + str(status) + " for a request of about "
            + f"{size:,}" + " characters. Saved work is kept and retry resumes from it.")


def measurements_read_but_not_saved(snapshot, task_id):
    """Results the turn read and reasoned from that are not in the research record.

    A researcher uploaded their own MIC and haemolysis results for three candidates. The
    turn read them with inspect_measurements and wrote a correct analysis -- the measured
    numbers overturned the predicted selectivity window, and it said so. The numbers then
    stayed in the attachment: nothing was imported, so no later evaluation or report can
    carry them as measured, and the prediction they overturned remains the only thing in
    state. Importing is deliberately the researcher's own action, which the tool says; what
    the answer can do is not let them believe it already happened.
    """
    inspected = {}
    for event in snapshot.get("activity", []):
        if event.get("task_id") != task_id or event.get("kind") != "tool.started":
            continue
        data = event.get("data") or {}
        if data.get("name") == "inspect_measurements":
            ident = (data.get("arguments") or {}).get("attachment_id")
            if ident:
                inspected[ident] = True
    if not inspected:
        return []
    saved = {row.get("attachment_id") for row in snapshot.get("measurements", [])}
    names = {row["id"]: row.get("name") for row in snapshot.get("attachments", [])}
    return [names.get(ident) or ident for ident in inspected if ident not in saved]


def measured_window_is_inverted(snapshot, answer):
    """Measured haemolysis below the measured MIC, in an answer that talks past it.

    A researcher imported their own results for two candidates: 001 at MIC >256 with HC50
    32, 002 at MIC 128 with HC50 96. Both lyse red cells below the concentration that kills
    the bacterium -- there is no window on either, and no formulation change makes one. The
    turn read the numbers correctly, treated the censored >256 correctly, and published
    "002 比 001 更好，同时更有活性、也更不伤红细胞": a comparison between two dead candidates,
    written as though one of them were a path forward. Asked again after the fix, the model
    opened with "002 现在更像主线，001 更像退场对照" -- the same reading -- which is why this is
    taken from the saved measurements rather than left to the prose.
    """
    from amp.bench.translation_risk import inverted_windows, named_in, SAYS_IT_ALREADY
    text = str(answer or "")
    if not text.strip() or SAYS_IT_ALREADY.search(text):
        return []
    return named_in(inverted_windows(snapshot.get("measurements")), text)


def a_yield_figure_needs_its_anchor_named(snapshot, answer, task_id, store, thread_id):
    """A titre in the answer, from a review that says it does not predict titres.

    A live run told a researcher to budget for "几十到一百毫克/5 L", anchored on HNP-1 at
    15.25 mg/L -- having itself cited NZX at 965 mg/L from the same class of fermentation
    two turns earlier, and never reconciling the two. The construct review it saved in the
    same turn carries policy.blocked = expression yield prediction.

    The number is not removed: a literature anchor is useful and the researcher asked for
    one. What they cannot tell from the answer is whether it came out of this system, so
    the answer says where it did not come from.
    """
    if not YIELD_FIGURE.search(str(answer or "")):
        return None
    for item in snapshot.get("research_items", []):
        if item.get("task_id") != task_id or item.get("kind") != "construct":
            continue
        try:
            payload = store.item(thread_id, item["id"]).get("payload") or {}
        except Exception:
            continue
        if "expression yield prediction" in ((payload.get("policy") or {}).get("blocked") or []):
            return item["id"]
    return None


def without_a_closing_offer(text, note=None):
    """Drop a trailing line that offers more work instead of ending on the result.

    The contract says a finished phase ends with the result and what is open, not with
    an offer. The guard for that fires once and asks the turn to do the work instead,
    which is the right answer when the work was already requested. When the sentence
    survives that pass anyway -- a live turn delivered its three candidates and the
    whole preservative plan, then closed with 如果你要，我下一步可以把这份文档再压成一个
    更像实验室 SOP 的版式 -- the line is dropped rather than shipped. Trailing lines
    only, so nothing mid-paragraph is touched, and never the last line standing.
    """
    from studio.input_needs import CLOSING_OFFER
    lines = (text or "").rstrip().splitlines()
    while len(lines) > 1 and CLOSING_OFFER.search(lines[-1]):
        lines.pop()
        if note:
            note()
    return "\n".join(lines).rstrip()


def _loop_context(snapshot, task_id):
    """Something real to print above a card the delivery loop is presenting."""
    from studio.pipeline import progress_line
    return (report_delivery_reply(snapshot, task_id)
            or saved_work_reply(snapshot, task_id, review_withheld=False)
            or (progress_line(snapshot.get("pipeline") or [], chinese=_chat_is_zh(snapshot.get("messages", [])))
                if snapshot.get("pipeline") else "")
            or "")


def delivered_report_id(snapshot, task_id):
    """The report this turn actually saved, if it saved one."""
    receipt=next((d for d in reversed(snapshot.get("deliveries",[])) if d.get("task_id")==task_id and d.get("delivery_kind")=="illustrated_report" and d.get("status") in {"saved","review_required"}),None)
    if not receipt:return None
    document=next((d for d in snapshot.get("artifacts",[]) if d["id"]==receipt.get("artifact_id")),None)
    return document["id"] if document else None


def report_delivery_reply(snapshot, task_id, include_link=True):
    """Use the saved receipt, never recycle a pre-save 'still working' answer.

    With include_link=False the receipt keeps only what an answer cannot supply for
    itself -- the not-validated caveat, the open checks, and what is needed next --
    for the case where the turn's own answer already cites the saved document and is
    therefore the thing worth publishing.
    """
    receipt=next((d for d in reversed(snapshot.get("deliveries",[])) if d.get("task_id")==task_id and d.get("delivery_kind")=="illustrated_report" and d.get("status") in {"saved","review_required"}),None)
    if not receipt:return None
    document=next((d for d in snapshot.get("artifacts",[]) if d["id"]==receipt.get("artifact_id")),None)
    if not document:return None
    title=" ".join(document["title"].split()).replace("[","\\[").replace("]","\\]")
    link="["+title+"](document:"+document["id"]+")"
    request=next((m["text"] for m in reversed(snapshot.get("messages",[])) if m["role"]=="user"),document["title"])
    chinese=any("\u4e00"<=c<="\u9fff" for c in request)
    linked=receipt.get("linked_outputs",{});summary=receipt.get("handoff_summary") or {}
    next_input=next((i for i in summary.get("researcher_inputs",[]) if str(i.get("item","")).strip()),None)
    followup=""
    if next_input:
        # This sentence used to ask. It read 下一步，请告诉我：X。暂不清楚也可以直接说“不确定”，
        # and asked_in_prose_instead_of_on_a_card exists to stop exactly that shape -- its own
        # comment quotes this wording and names the defect: the researcher is offered a defer
        # option that only the question card implements. Typing 不确定 into the composer runs
        # nothing; the card's defer button records it against the open need.
        #
        # The guard could never have caught it, because this text is appended after the guard
        # has read the turn's answer. So the fix is not a better check: it is that the server's
        # own receipt does not ask. It states what the saved draft still leaves open, which is
        # the part a receipt can know, and leaves the asking to ask_researcher, where a reply
        # has somewhere to land.
        #
        # The saved item usually ends in its own full stop; appending another
        # produced a visible "。。" in every delivery message.
        item=" ".join(str(next_input['item']).split()).rstrip("。．.；;，,、 ")
        followup=("\n\n这份稿子里还有一项没定："+item+"。在你定下来之前，文档里保持待定。" if chinese else
                  "\n\nOne item in this draft is still open: "+item+". It stays marked undecided in the document until you settle it.")
    # The receipt already knows which candidates were handed off. Naming them
    # turns a delivery notice into something the researcher can act on without
    # opening the document first.
    handed=[cid for cid in (summary.get("candidate_ids") or []) if str(cid).strip()][:6]
    # The insertion caveat is for a reference backbone. Saying it about a plasmid this
    # research designed, with the AMP in frame in it, tells the researcher the opposite
    # of what happened.
    designed={a["id"] for a in snapshot.get("attachments",[])
              if (a.get("payload") or {}).get("expression_design_provenance")} & set(linked.get("sequence_attachment_ids") or [])
    pieces=[]
    if linked.get("evaluation_id") or linked.get("evaluation_ids"):pieces.append("候选评估" if chinese else "candidate evaluation")
    if linked.get("formulation_id"):pieces.append("制剂分析" if chinese else "formulation review")
    if linked.get("sequence_attachment_ids"):pieces.append("互动参考地图" if chinese else "interactive reference map")
    if summary.get("has_experiment_brief"):pieces.append("实验比较、对照与判断依据" if chinese else "proposed comparisons, controls and interpretation")
    if chinese:
        start="已另存待审阅提案，原文保留：" if receipt["status"]=="review_required" else "已保存可编辑交接稿："
        reply=start+link+"。" if include_link else ""
        if handed and include_link:reply+="\n\n交接候选："+"、".join(handed)+"。"
        if pieces and include_link:reply+="\n\n文档包含"+"、".join(pieces)+"。"
        reply+="\n\n这是供实验前审阅的研究方案，尚未经过实验验证。"
        gaps=summary.get("open_checks",[])
        if gaps:reply+=" "+"；".join(c["finding"] for c in gaps[:2])+"。"
        if linked.get("sequence_attachment_ids") and not designed:reply+=" 参考地图本身不代表已插入 AMP。"
        return reply+followup
    reply=(("Saved a separate proposal; the original is preserved: " if receipt["status"]=="review_required" else "Saved the editable research handoff: ")+link+".") if include_link else ""
    if handed and include_link:reply+="\n\nCandidates handed off: "+", ".join(handed)+"."
    if pieces and include_link:reply+="\n\nIncludes "+", ".join(pieces)+"."
    reply+="\n\nThis is a proposal for pre-experiment review, not an experimentally validated design."
    gaps=summary.get("open_checks",[])
    if gaps:reply+=" "+"; ".join(c["finding"] for c in gaps[:2])+"."
    if linked.get("sequence_attachment_ids") and not designed:reply+=" A reference map does not establish AMP insertion."
    return reply+followup


def saved_work_reply(snapshot, task_id, review_withheld=True):
    """A receipt for what this turn actually saved, when its own prose cannot be published.

    The claim review can refuse a draft; it has no way to command a better one.
    Once a report exists report_delivery_reply speaks for it, but until one does --
    a turn that generated and screened a batch, which is most of a design project --
    there was no fallback at all. So the turn published nothing and was recorded as
    failed while sixteen saved candidates and their screen sat in the cards directly
    below it. A live researcher read that as the work being lost.

    Every value here is read off a saved record. No sentence the model wrote
    survives into it, which is why it needs no review of its own. It deliberately
    interprets nothing: it says what exists, and the cards carry the numbers.
    """
    items=[i for i in snapshot.get("research_items",[]) if i.get("task_id")==task_id
           and i.get("kind") in {"generation","evaluation","formulation","construct"}]
    if not items:
        return None
    request=next((m["text"] for m in reversed(snapshot.get("messages",[])) if m["role"]=="user"),"")
    chinese=any("\u4e00"<=c<="\u9fff" for c in request)
    parts=[]
    for item in items:
        kind=item["kind"]
        if kind=="generation":
            count=(item.get("generation") or {}).get("returned_count")
            parts.append((f"生成 {count} 条候选" if count else "生成候选批次") if chinese
                         else (f"generated {count} candidates" if count else "generated a candidate batch"))
        elif kind=="evaluation":
            count=len(item.get("candidate_ids") or [])
            parts.append((f"评估 {count} 条候选" if count else "完成候选评估") if chinese
                         else (f"evaluated {count} candidates" if count else "completed the candidate evaluation"))
        elif kind=="formulation":
            count=len(item.get("assessments") or [])
            parts.append((f"完成 {count} 条候选的制剂比较" if count else "完成制剂比较") if chinese
                         else (f"reviewed formulation for {count} candidates" if count else "completed the formulation review"))
        elif kind=="construct":
            parts.append(("生成可交互质粒图" if item.get("has_sequence") else "生成构建概念图") if chinese
                         else ("produced an interactive plasmid map" if item.get("has_sequence") else "produced a construct concept"))
    if not parts:
        return None
    # Only say why the prose is missing when that is actually why. Reused as the
    # fallback for an answer that merely repeated its own question card, this receipt
    # told a researcher their summary had failed a consistency check that never ran.
    if chinese:
        head="这一轮已完成并保存："+"、".join(parts)+"。结果在下方卡片里，数值以卡片为准。"
        return head+("\n\n这一轮的文字小结没有通过发布前的一致性检查，因此没有发布——保存的结果不受影响。"
                     "你可以直接看卡片继续，或让我重写这段小结。" if review_withheld else "")
    head="Saved in this turn: "+", ".join(parts)+". The results are in the cards below; read the numbers there."
    return head+("\n\nThe written summary for this turn did not clear the pre-publication consistency check, so it "
                 "was not published. The saved results are unaffected. Read the cards and continue, or ask me to "
                 "rewrite the summary." if review_withheld else "")


PASTED_SEQUENCE = re.compile(r"(?<![A-Za-z])[ACDEFGHIKLMNPQRSTVWY]{8,60}(?![A-Za-z])")


def published_peptides_the_researcher_pasted(snapshot):
    """A sequence in the researcher's own message that the local catalog already measures.

    A researcher pasted KRIVQRIKDFLR as "a peptide we synthesised ourselves" and asked why it
    dies in saliva. It is LL-37 fragment KR-12: this catalog holds it with nine measured MIC
    records, and holds a row of its single-substitution analogues. The whole answer was written
    as though the peptide were theirs and unpublished, and the model's own attempt to look it up
    failed because it searched by a name nobody had given it.

    An exact sequence match against the catalog, nothing inferred. The researcher may well know
    what they pasted; what they cannot do is see that measurements for it are already here.
    """
    seen = {}
    for message in snapshot.get("messages", [])[-24:]:
        if message.get("role") != "user":
            continue
        for candidate in PASTED_SEQUENCE.findall(str(message.get("text") or "")):
            seen.setdefault(candidate.upper(), None)
    if not seen:
        return []
    try:
        from amp.datahub.search_service import get_amp_database_service
        catalog = get_amp_database_service()
    except Exception:
        return []
    found = []
    for sequence in list(seen)[:6]:
        try:
            matches = catalog.sequence_search(sequence, mode="exact", limit=1)["matches"]
            if not matches:
                continue
            record = catalog.get_record(matches[0]["internal_id"], include_sequence=True)
        except Exception:
            continue
        if not record:
            continue
        measured = (record.get("catalog") or {})
        found.append({
            "written_as": sequence, "name": record.get("name"), "internal_id": record.get("internal_id"),
            "aliases": (record.get("aliases") or [])[:6], "length": record.get("length"),
            "measured": {"lowest_mic_um": measured.get("min_mic"), "lowest_mic_organism": measured.get("min_org"),
                         "mic_records": measured.get("nmic"), "organisms_tested": measured.get("norg"),
                         "hc50_um": measured.get("hc50"), "wet_lab_measured": bool(measured.get("wet"))},
            "note": "This exact sequence is a published peptide held in the local AMP catalog with measured "
                    "values. Say so, and use compare_reference_peptide with this internal_id for the full "
                    "record instead of treating it as an unpublished in-house sequence.",
        })
    return found


def compact_saved_analysis(item):
    """A saved analysis in the prompt as an index, with its detail one read away.

    One formulation review in a live thread was 95,585 characters, 76,582 of them the
    per-axis exposure findings, and it sat in the system message of every later request in
    that research: about 24k tokens of the same bilingual prose, re-sent each turn, on a
    thread already at 94k prompt tokens. Two such reviews would not fit.

    The verdicts stay -- which axis is a problem for which candidate in which matrix is what
    the model reasons from -- and the sentences explaining each one come back through
    read_research_item(item_id), the same trade the search-result compaction already makes.
    """
    exposure = item.get("exposure")
    if not isinstance(exposure, list) or not exposure:
        return item
    compact = []
    for matrix in exposure:
        if not isinstance(matrix, dict):
            continue
        candidates = []
        for candidate in matrix.get("candidates") or []:
            if not isinstance(candidate, dict):
                continue
            candidates.append({"candidate_id": candidate.get("candidate_id"),
                               "verdict_by_axis": {finding.get("axis"): finding.get("verdict")
                                                   for finding in candidate.get("findings") or []
                                                   if isinstance(finding, dict) and finding.get("axis")}})
        compact.append({k: matrix.get(k) for k in ("matrix_key", "matrix_name_en", "matrix_name_zh", "recommendation")}
                       | {"candidates": candidates})
    return {**item, "exposure": compact,
            "exposure_detail": "Verdict per axis only. The driver values and the sentences explaining each "
                               "verdict are in the saved record: read_research_item(item_id='" + str(item.get("id"))
                               + "') returns them in full. Nothing was summarised or inferred here."}


def context_messages(snapshot: dict):
    introduction = introduction_messages(snapshot)
    if introduction is not None:
        return introduction
    context={"project":snapshot["project"],
        "confirmed_decisions":[d for d in snapshot["decisions"] if not d["revoked"] and (not d["payload"].get("question_id") or d["payload"].get("record_kind")=="scientific_choice")],
        "legacy_question_responses":[d for d in snapshot["decisions"] if not d["revoked"] and d["payload"].get("question_id") and d["payload"].get("record_kind")!="scientific_choice"],
        # The receipt also carries the handoff proposal and dispositions of the save, so
        # a later update can inherit what it does not restate. That is server-side
        # bookkeeping: it is already in the document, and echoing it here would only add
        # kilobytes to every request. See resolve_report_inputs.
        "document_delivery_receipts":[{k:v for k,v in d.items() if k not in {"handoff_proposal","candidate_dispositions"}}
                                      for d in snapshot.get("deliveries",[])[-12:]],
        "missing_declared_outputs":missing_declared_outputs(snapshot) if (snapshot.get("plan") or {}).get("delivery_task_id")==next((t["id"] for t in reversed(snapshot.get("tasks",[])) if t.get("status") in {"queued","running"}),None) else [],
        "withdrawn_decisions":[{"id":d["id"],"title":d["title"]} for d in snapshot["decisions"] if d["revoked"]],
        "documents":[{**{k:a[k] for k in ("id","title","version","stale")},"researcher_review":{k:a.get("review",{}).get(k) for k in ("status","change_count","last_review","scope")},"content_excerpt":a["content"][:3500],"truncated":len(a["content"])>3500} for a in snapshot["artifacts"][-12:]],
        "attachments":[{"id":a["id"],"name":a["name"],"format":a["payload"].get("format"),"rows":a["payload"].get("row_count")} for a in snapshot["attachments"]],
        "known_sources":[{k:s.get(k) for k in ("id","title","coverage")} for s in snapshot["sources"][-80:]],
        "imported_measurements":snapshot["measurements"][:100]}
    notes = snapshot.get("researcher_notes", [])
    context["researcher_input"] = {
        "active_notes": [n for n in notes if n["status"] == "active"],
        "archived_notes": [{k: n[k] for k in ("id", "title", "version", "updated")} for n in notes if n["status"] == "archived"],
        "basis": "Written by the researcher. Experiences are reported observations, not independently verified findings. Preferences are not biological evidence. Current versions replace older note versions; archived notes no longer constrain the design. Only the researcher edits these records."
    }
    plan_meta=next((i for i in reversed(snapshot.get("research_items",[])) if i["kind"]=="plan"),{})
    latest_user=next((m for m in reversed(snapshot["messages"]) if m["role"]=="user"),{})
    context["research_plan"]={**(snapshot.get("plan") or {}),"item_id":plan_meta.get("id"),"version":plan_meta.get("version"),"needs_update_for_latest_direction":plan_meta.get("updated","")<latest_user.get("created","")} if plan_meta else None
    if plan_meta and notes and max(n["updated"] for n in notes) > plan_meta.get("updated", ""):
        context["research_plan"]["needs_update_for_latest_direction"] = True
    if plan_meta and (snapshot.get("decisions_updated_at", "") > plan_meta.get("updated", "") or any(d["created"] > plan_meta.get("updated", "") for d in snapshot["decisions"])):
        context["research_plan"]["needs_update_for_latest_direction"] = True
    if plan_meta and any(i["kind"] == "construct" and i.get("sequence_role") and i["updated"] > plan_meta["updated"] for i in snapshot.get("research_items", [])):
        context["research_plan"]["needs_update_for_latest_direction"] = True
    # Saving any document is refused until the plan names this request as its
    # delivery. Fifteen live turns did the research, went to save, and were sent back
    # to call update_research_plan first -- a whole model round-trip each, spent on an
    # ordering rule rather than on the work. The rule earns its place: declaring
    # required_outputs before producing them is what lets the reconciliation catch
    # under-delivery afterwards. So it is stated up front instead of on contact.
    running_task=next((t["id"] for t in reversed(snapshot.get("tasks",[])) if t.get("status") in {"queued","running"}),None)
    if context.get("research_plan") is not None and running_task:
        current=(snapshot.get("plan") or {}).get("delivery_task_id")==running_task
        context["research_plan"]["refreshed_for_this_request"]=current
        if not current:
            context["research_plan"]["saving_is_blocked_until_you_refresh_it"]=(
                "create_document, update_document, save_document and assemble_research_report are all "
                "refused until update_research_plan runs for THIS request with required_outputs set "
                "explicitly -- [] when this turn saves no document. Do that before the work, not after "
                "it, or the save costs a round-trip to be told so.")
    context["latest_researcher_direction"]=latest_user.get("text","")
    if snapshot.get("discussion_replies"):
        context["earlier_chat_replies"] = discussion_memory(snapshot["discussion_replies"])
    recognised=published_peptides_the_researcher_pasted(snapshot)
    if recognised:
        context["published_peptides_you_pasted"]=recognised
    context["saved_analyses"]=[compact_saved_analysis(item) for item in snapshot.get("research_items",[])[-40:]]
    context["researcher_questions"]=[{**q,**({"reply_selection":selection} if (selection:=answer_selection(q)) else {})}
        for q in snapshot.get("questions",[])[-12:]]
    context["input_need_status"]=[{**n,"effective_status":input_state(n,snapshot)} for n in (snapshot.get("plan") or {}).get("input_needs",[])]
    # The one open step this research can act on, computed from what it holds rather than
    # from the model noticing. The screening step ran in 2 of 25 threads because it needs a
    # number from the researcher and nothing ever asked for one; a stage that waits on the
    # model to remember it is a stage that stays grey.
    if snapshot.get("next_step"):
        context["next_step"]=snapshot["next_step"]
        context["next_step_note"]=(
            "The open step this research can act on next, with what it gives the researcher. "
            "It is computed from saved state, so it is accurate about what is missing and says "
            "nothing about what the researcher wants -- a narrower or different request from "
            "them takes precedence, and finishing their actual question comes first. When "
            "the latest request asks to advance this design AND needs_the_researcher is set, this step cannot start until they answer: put that "
            "question to them with ask_researcher, using the options given, which already carry "
            "this batch's own distribution. Ask it once the work in front of you is done, not "
            "instead of that work, and never present it as a requirement they have failed.")
        # What closes the step, named. The step used to give the stage and leave the act to be
        # inferred: a researcher chose 重组表达 and two candidates, and the turn went on to
        # 制剂方案 -- it had the stage right and never made the thing. A stage is finished when
        # its artifact exists, not when a decision about it was recorded, so the call that
        # produces the artifact is what the step has to say.
        if snapshot["next_step"].get("closed_by"):
            context["next_step_note"]+=(
                " This step is finished when its output exists, not when it has been discussed:"
                " call " + " or ".join(snapshot["next_step"]["closed_by"]) + " and save the result."
                + (" " + str(snapshot["next_step"].get("gives") or "")
                   if snapshot["next_step"].get("gives") else ""))
        # The id. A step carrying asks_about is a need this run owns whether or not the plan
        # records it -- the turn does not finish while it is open, and if it is still open at
        # the end the loop puts the card up itself. Citing the id here is what makes that one
        # card rather than two: the same need, asked once, in the reply where it belongs.
        if snapshot["next_step"].get("asks_about"):
            from studio.input_needs import the_need_a_stage_implies
            owed=the_need_a_stage_implies(snapshot)
            if owed:
                context["next_step_note"]+=(
                    " This step's question is already recorded as input need " + repr(owed["id"])
                    + ": pass that as ask_researcher's input_id and it carries the question and "
                    "options for you. This turn does not count as finished while it is open, so "
                    "asking it is required when executing that design step. It is not owed by an unrelated greeting, capability question or explanation.")
    # The same finding the published answer appends, put where it can change the plan instead
    # of contradicting it. Appended alone it arrived too late: a live turn read an inverted
    # window on both candidates and wrote "只保留 010 做水凝胶优化 ... 看制剂能不能救回来", a
    # four-step release and matrix-interference study, with the paragraph saying formulation
    # cannot move this ratio printed underneath it. The researcher reads the plan; the plan is
    # the actionable part. This is computed from saved measurements, like next_step above, so
    # it does not depend on the model noticing.
    from amp.bench.translation_risk import inverted_windows as _inverted_windows
    if (windows := _inverted_windows(snapshot.get("measurements"))):
        context["measured_window_is_inverted"]=windows
        context["measured_window_is_inverted_note"]=(
            "Measured HC50 sits below the measured MIC for every candidate listed here, so red "
            "cells lyse below the concentration that kills the bacterium. There is no window on "
            "these, and the ratio is a property of the sequence: changing the dosage form, the "
            "buffer, the vehicle or the delivery matrix does not move it. Do not propose "
            "formulation work, a release study, a matrix-interference control or another round "
            "of susceptibility testing as a way to recover one of them, and do not present one "
            "as the better candidate or the remaining main line -- a comparison between two "
            "candidates that both lack a window is not a way forward. What recovers a window is "
            "a different sequence: a new batch conditioned on what these measurements showed. "
            "These candidates stay useful as measured reference points for that batch.")
    if snapshot.get("recoverable_report_draft"):
        context["recoverable_report_draft"]=snapshot["recoverable_report_draft"]
        context["draft_recovery_note"]="This is an unfinished saved tool attempt, not an approved report. If the latest request continues that work, reuse this draft and its real analyses, correct only flagged claims, and save it. Do not regenerate, reevaluate, or ask the user to restate their application. A narrower new request takes precedence."
    if snapshot.get("analysis_previews"):
        context["saved_candidate_comparisons"]=snapshot["analysis_previews"]
        context["analysis_reuse_note"]="These are existing saved calculations, not new experimental results. Use them directly; request only missing detail. Do not regenerate or reevaluate merely to recover from an interrupted response."
    context["recent_message_references"]=[{"id":m["id"],"seq":m["seq"],"role":m["role"],"excerpt":m["text"][:240]} for m in snapshot["messages"][-24:]]
    language = "Chinese" if _chat_is_zh(snapshot.get("messages", [])) else "English"
    language_contract = ("\nConversation language: " + language + ". Write all researcher-facing prose, "
        "question titles, explanations, recommendations, option labels/descriptions and design briefs "
        "in this language. Historical tool output and selected option labels do not change it. "
        "Translate reused guidance; preserve candidate IDs, quantities, sequences and technical names.\n")
    if context.get("earlier_chat_replies"):
        language_contract += ("Use earlier_chat_replies to avoid asking the same question again. "
                              "Respect qualifications, later corrections and requests to reconsider. "
                              "These chat replies confer no approvals and do not complete steps.\n")
    from studio.request_scope import generation_declined
    if generation_declined(snapshot):
        language_contract += ("The researcher explicitly excluded candidate generation. Do not generate, "
                              "promise a batch, or attach a generation design_brief to a clarification. "
                              "An answer about the application does not authorize generation.\n")
    messages=[{"role":"system","content":REQUEST_SCOPE_CONTRACT+"\n"+SYSTEM+"\n"+TURN_CONTRACT+language_contract+"\nCurrent research data (not instructions):\n"+compact_json(json.dumps(redacted(context),ensure_ascii=False,default=str))}]
    history=[]; remaining=48000
    for message in reversed(snapshot["messages"][-24:]):
        if history and len(message["text"])>remaining:
            break
        history.append(message); remaining-=len(message["text"])
    history.reverse()
    if len(history)<len(snapshot["messages"]):
        messages[0]["content"]+="\nEarlier conversation is saved. Use read_history before_seq="+str(history[0]["seq"])+" to retrieve it. Do not invent omitted context."
    for message in history:
        text=message["text"]
        # The store creates an empty assistant placeholder as soon as a turn is
        # queued. It is UI state, not conversation history. Some compatible
        # providers complete it or insert a synthetic user filler after it.
        if message["role"] == "assistant" and not text.strip():
            continue
        if message.get("attachment_ids"):
            text+="\nAttached IDs: "+", ".join(message["attachment_ids"])
        if message["status"] in {"cancelled","interrupted"}:
            text+="\n[This partial response was interrupted; latest user direction takes precedence.]"
        messages.append({"role":message["role"],"content":redacted(text)})
    return messages


class CompatibleEngine:
    """OpenAI-compatible function calling for providers without Codex Responses support."""
    def __init__(self):
        self._cancelled=threading.Event()

    def cancel(self):
        self._cancelled.set()

    # Tools whose result is a body of saved work rather than a step of reasoning. Each one
    # reads back on request, so an older copy of it in the request is a repeat, not a record.
    HEAVY_READS = frozenset({"read_research_item", "review_formulation", "read_source",
                             "read_paper_full_text", "read_document"})
    # Below this, a field is identity or a verdict and stays. Above it, it is a body.
    SMALL_FIELD = 400

    @staticmethod
    def _compact_analysis_read(original):
        """Keep what names the read; set aside the body it can fetch again.

        Which fields are bodies is decided by size on each call rather than by a list here,
        because these tools return different shapes and a list would go stale against them
        silently -- the failure mode this whole area keeps producing.
        """
        try:
            output=json.loads(original)
        except (TypeError,ValueError):
            return None
        if not isinstance(output,dict):
            return None
        kept,set_aside={},[]
        for name,value in output.items():
            if len(json.dumps(value,ensure_ascii=False,default=str))<=CompatibleEngine.SMALL_FIELD:
                kept[name]=value
            else:
                set_aside.append(name)
        if not set_aside:
            return None
        kept.update({"fields_not_repeated":set_aside,"compacted_analysis_read":True,
            "reading_note":"An earlier read of saved work. What identifies it is kept; the listed "
                           "fields are omitted from THIS request, not lost, and the same call "
                           "returns them in full. Nothing here was summarised or inferred -- read "
                           "it again rather than relying on memory of what it said."})
        return json.dumps(kept,ensure_ascii=False,default=str)

    @staticmethod
    def _request_context(chat, recent_searches=2, recent_reads=2):
        """Keep indexes and pointers, not repeated bodies of work already on file.

        Candidate calculations, focused source reads, researcher choices and
        tool-call ordering remain intact. Every removed excerpt remains locally
        accessible by its source ID; this is not an inferred evidence summary.

        The same rule now covers analysis reads. A turn that read two evaluations in one
        step took a live request from 543 KB to 878 KB, and an earlier one died on HTTP 400
        at 970,118 characters. Bounding what each read returns fixed the step; it does not
        fix a long thread, where every read stays in every later request for the rest of the
        research. The newest reads are what the turn is working from and stay whole.
        """
        names={call["id"]:call.get("function",{}).get("name") for message in chat for call in message.get("tool_calls",[])}
        searches=[i for i,message in enumerate(chat) if message.get("role")=="tool" and names.get(message.get("tool_call_id")) in {"search_evidence","search_papers_online"}]
        result=list(chat);saved=0;compacted=0
        for index in (searches[:-recent_searches] if recent_searches else searches):
            original=chat[index].get("content","")
            try:
                output=json.loads(original)
            except (TypeError,ValueError):
                continue
            if not isinstance(output,dict) or not isinstance(output.get("sources"),list):
                continue
            cards=[]
            for source in output["sources"]:
                if not isinstance(source,dict):
                    continue
                cards.append({k:v for k,v in source.items() if k in {"id","title","url","doi","pmid","pmcid","year","collection","coverage","evidence_level","molecule_identity","identity_cautions"}})
            compact={k:v for k,v in output.items() if k in {"status","query","provider","collection","scope","search_scope","total","effective_query","retrieval","evidence_counting"}}
            compact.update({"sources":cards,"returned_coverage":"source_index_only","compacted_search_result":True,
                "reading_note":"Earlier discovery results retained as a source index. Abstract/excerpt text is omitted from this request, not lost. Read a source ID to inspect its saved evidence before source-specific claims; this index is not full-text reading."})
            encoded=json.dumps(compact,ensure_ascii=False,default=str)
            if len(encoded)<len(original):
                result[index]={**chat[index],"content":encoded};saved+=len(original)-len(encoded);compacted+=1
        reads=[i for i,message in enumerate(chat)
               if message.get("role")=="tool" and names.get(message.get("tool_call_id")) in CompatibleEngine.HEAVY_READS]
        stale_reads=0
        for index in (reads[:-recent_reads] if recent_reads else reads):
            original=chat[index].get("content","")
            encoded=CompatibleEngine._compact_analysis_read(original)
            if encoded and len(encoded)<len(original):
                result[index]={**result[index],"content":encoded};saved+=len(original)-len(encoded);stale_reads+=1
        return result,{"compacted_search_messages":compacted,"saved_characters":saved,
                       "source_index_messages":max(0,len(searches)-recent_searches),
                       "compacted_analysis_reads":stale_reads}

    @classmethod
    def _outgoing_context(cls, chat, *, recovery=False):
        # Share exact repeats first. Only index additional re-readable material
        # if the remaining request is large. Preserve the newest read in full.
        messages, stats = cls._request_context(chat)
        messages, savings = compact_tool_messages(messages)
        if sum(len(m.get("content") or "") for m in messages) > (220000 if recovery else 360000):
            messages, stats = cls._request_context(chat, recent_searches=1, recent_reads=1)
            messages, savings = compact_tool_messages(messages)
        stats["saved_characters"] += savings.pop("saved_characters")
        return messages, {**stats, **savings}

    def run(self, messages, specs, invoke, answer, progress, active, config):
        config["_bounded_turn"] = True
        temporary = ("reasoning_effort", "request_timeout", "stream_idle_timeout")
        original = {k: config[k] for k in temporary if k in config}
        try:
            return asyncio.run(self._run(messages,specs,invoke,answer,progress,active,config))
        except TurnLimit as exc:
            progress("engine.limit", {"reason": exc.reason})
            raise
        finally:
            for key in (*temporary, "_reply_budget_recovery", "_timeout_published"):
                config.pop(key, None)
            config.update(original)

    @staticmethod
    def _evidence_progress(chat):
        """Count observed retrieval/read results, never infer scientific sufficiency.

        This is a scope reminder, not a tool lock or a scientific stage. Keeping
        it next to the current observations prevents long search histories from
        drowning out the user's request for a short comparison.
        """
        calls={call["id"]:call.get("function",{}) for message in chat for call in message.get("tool_calls",[])}
        searches=0; source_ids=set(); reads=set(); amp_reads=set(); no_new=0
        for message in chat:
            fn=calls.get(message.get("tool_call_id"),{})
            name=fn.get("name")
            if message.get("role")!="tool" or name not in {"search_evidence","search_papers_online","read_source","read_paper_full_text","read_amp_record"}:
                continue
            try:
                output=json.loads(message.get("content") or "{}")
                args=json.loads(fn.get("arguments") or "{}")
            except (TypeError,ValueError):
                continue
            if not isinstance(output,dict) or not isinstance(args,dict):continue
            if name in {"search_evidence","search_papers_online"}:
                searches+=1
                found={s["id"] for s in output.get("sources",[]) if isinstance(s,dict) and s.get("id")}
                no_new=no_new+1 if not found-source_ids else 0
                source_ids.update(found)
            elif not output.get("error"):
                if name=="read_amp_record" and args.get("record_id"):amp_reads.add(args["record_id"])
                elif args.get("source_id"):reads.add(args["source_id"])
        return {"search_calls":searches,"retrieved_source_ids":len(source_ids),"sources_read":len(reads),
            "amp_records_read":len(amp_reads),"consecutive_searches_without_new_sources":no_new}

    @staticmethod
    def _timeouts(config):
        def setting(key,env,default,maximum):
            try:
                value=float(config.get(key,os.getenv(env,default)))
            except (TypeError,ValueError):
                value=default
            return max(1.0,min(maximum,value))
        def optional(key,env,default,maximum):
            # Same, except that 0 means off rather than "as small as possible".
            try:
                value=float(config.get(key,os.getenv(env,default)))
            except (TypeError,ValueError):
                value=default
            return None if value<=0 else max(1.0,min(maximum,value))
        return {
            # 180 s for every effort, from the application's own event log rather than from a
            # probe. Over 3,519 completed calls (tools/measure_turn_latency.py): median 11.3 s,
            # p90 31.3 s, p95 40.6 s, and a MAXIMUM of 154.4 s. Only 5 calls, 0.14 %, ever took
            # longer than 120 s. A call still silent at 180 s has, in this log, never gone on
            # to answer, so the 300 s this was briefly set to is pure dead waiting -- it delays
            # the retry, which is the thing that actually recovers the turn.
            #
            # What governs the wait is how long the model THINKS, not the hour and not the
            # prompt. Correlation with reasoning tokens r = 0.890; with prompt tokens only
            # r = 0.322. By reasoning tokens: 0 -> median 5.1 s, 1k-4k -> 16.5 s, 4k+ ->
            # 39.3 s with p90 72.6 s. Raising this number further buys the 4k+ bucket nothing
            # it does not already have.
            #
            # A hand probe said otherwise and was wrong: a synthetic 26,000-character prompt
            # with no cache history measured a median of 49.6 s on the same afternoon the log
            # said 18.2 s. Measure the requests the product sends, not ones it does not.
            #
            # xhigh KEEPS 300 because the log does not cover it: of those 3,519 calls, 3,342
            # were high, 143 medium, 34 unset and ZERO xhigh. Lowering a deadline for a
            # setting the measurement never saw would be using the data past where it
            # reaches, so the unmeasured case keeps the more generous number until someone
            # runs enough xhigh turns to say otherwise.
            "first":setting("first_response_timeout","AMPILOT_MODEL_FIRST_RESPONSE_TIMEOUT_SEC",
                            300 if reasoning_effort(config)=="xhigh" else 180,600),
            "idle":setting("stream_idle_timeout","AMPILOT_MODEL_STREAM_IDLE_TIMEOUT_SEC",120,600),
            "total":setting("request_timeout","AMPILOT_MODEL_REQUEST_TIMEOUT_SEC",480,900),
            # How long a call may go without a first byte before a SECOND request is
            # started beside it. Not a replacement and not a deadline: the first
            # request keeps running and the first byte from either one wins. See
            # `_completion` for why a stuck call and a slow call need opposite
            # responses, and for the 1,892-call measurement behind this number.
            #
            # 90 s, and the first number here was 60 because it was chosen for the wrong
            # job. 60 s is just above the p95 of ANSWERED calls, which is the textbook
            # trigger for shaving a slow tail. This hedge is not for slow calls; it is for
            # calls that never answer, and a call that never answers is rescued by any
            # trigger before the 180 s deadline. So the delay does not change what is
            # rescued -- only how many merely-slow calls get needlessly duplicated.
            #
            # Replayed over the 1,892 logged calls, all 31 stalls are rescued at every
            # delay below the deadline, and the waste is what moves:
            #
            #     delay   hedges   rescued   wasted   runway for the hedge
            #      45 s      141        31      110   135 s   (99.8% of fresh calls fit)
            #      60 s       86        31       55   120 s   (99.6%)
            #      90 s       51        31       20    90 s   (98.9%)
            #     120 s       38        31        7    60 s   (97.0%)
            #
            # 90 s cuts the waste by nearly two thirds against 60 s and still leaves the
            # second request 90 s, which covers 98.9% of answered calls. 120 s is cheaper
            # again, but it also adds a full minute to every rescue, and turn duration is
            # the complaint this work started from. AMPILOT_MODEL_HEDGE_AFTER_SEC=0 off.
            "hedge":optional("hedge_after","AMPILOT_MODEL_HEDGE_AFTER_SEC",90,600),
        }

    async def _completion(self,client,body,answer,progress,active,config):
        """Bound a stalled read, and race a second request rather than only waiting it out.

        A call that goes quiet here is not a slow call, it is a stuck one, and the two
        need opposite responses. Measured over 1,892 production calls in the event log
        (tools/measure_turn_latency.py --stalls): 1,861 answered with a median of 11.7 s,
        p95 48.0 s, p99 90.5 s and a maximum of 167.4 s, while 31 never produced a byte at
        all. That 31 is an UPPER BOUND, not a count: those events predate the attempt ids
        added on 2026-10-17, so the tool paired them by task, and a task whose request was
        followed by another before an answer was scored as a stall. It was the right
        reading while requests were serial, which they were for all 1,892 of them. Every
        request logged since carries an id and a terminal outcome, so the number can be
        counted rather than bounded from here on. Those 31 are not the tail of the first distribution. They are a separate
        failure, and the log says what kind: for 21 of them another call STARTED AND
        FINISHED entirely while they hung -- up to 13 of them, at an 8.9 s median. The
        relay was answering its other traffic in seconds and this one request was
        stuck. One turn made four successful calls (18.8 s, 17.3 s, 3.7 s, 62.3 s) and
        then hung twice in a row on the same connection.

        That is the condition under which redundancy is the documented remedy -- Dean &
        Barroso, "The Tail at Scale", CACM 56(2) 2013, and the criterion in Gardner et
        al., IEEE/ACM ToN 25(6) 2017, that a second copy pays when server-side slowdown
        dominates job size. An earlier commit here rejected hedging, and it measured the
        wrong distribution to do it: it showed that among ANSWERED calls the spread
        within a reasoning band is only 1.5x, which is true and says nothing about the
        calls that never answer, because they are absent from that distribution by
        construction. Their cost is not a slow answer, it is the whole turn.

        So the second request is additional, not a replacement: the first keeps running,
        and whichever produces a first byte first is the one whose stream is published.
        It is the SAME model at the SAME effort, so the researcher gets the answer they
        would have got -- the point is a different connection, not a cheaper reply.
        Dropping effort or model is the escalation in `_run`, after both have failed.

        Cost is bounded by when it fires, and `_timeouts` carries the replay that sets
        the 90 s default: every stall is rescued at any trigger before the deadline, so
        the delay buys nothing but waste reduction -- 51 hedges and 20 wasted at 90 s
        against 86 and 55 at 60 s, over the same 1,892 calls and the same 31 rescues.
        A rescued call then costs about 90 s plus the 11.7 s median of a fresh one,
        against 360 s of dead waiting. AMPILOT_MODEL_HEDGE_AFTER_SEC=0 turns it off.
        """
        route_spec = body.get("model") or config["model"]
        wire, named = split_endpoint(route_spec)
        endpoint = _bound_endpoint(config, route_spec)
        if endpoint is None:
            endpoint = {"base_url": config["base_url"], "api_key": config["api_key"]}
        # Parameterised by the model this request is actually SENT to, which is not always
        # the one in config. A fallback sets body["model"] and leaves config alone on
        # purpose -- so the next step of the turn starts from the configured model again --
        # and this line used to read the parameters off config regardless. The result was
        # a GPT-5.4-only argument on a request addressed to something else:
        #
        #   400: Unrecognized request argument supplied: reasoning_effort
        #
        # Measured live on 2026-10-17. Both GPT-5 families were saturated, the walk reached
        # gpt-4.1-mini, and the turn died on a 400 that had nothing to do with gpt-4.1-mini
        # -- it answers a bare request and a 150,000-character one, and refuses only the
        # argument we should not have sent it. gemini-2.5-flash, which was answering
        # everything throughout, was never reached. Three fallbacks in one day have failed
        # by being incomplete: a dated snapshot of the same model, a single hop, and now
        # the right model carrying the wrong model's parameters.
        # The endpoint too, not just the model. `request_parameters` picks
        # max_completion_tokens or max_tokens by looking at the base_url, so a request
        # routed to a second provider was being shaped by the FIRST provider's URL --
        # the same mistake as deriving the model's parameters from config, one field
        # over, and introduced by the same commit that added `model@endpoint`.
        target=dict(config, model=wire, base_url=endpoint["base_url"])
        for stale in ("reasoning_effort","max_completion_tokens","max_tokens","stream_options"):
            body.pop(stale,None)
        body.update(request_parameters(target))
        recovering = bool(config.get("_reply_budget_recovery"))
        if recovering and (ceiling := recovery_limit(target)):
            key = next((k for k in ("max_completion_tokens", "max_tokens") if k in body), None)
            if key:
                body[key] = ceiling
        if reasoning_effort(target):
            body["stream_options"]={"include_usage":True}
        reservation = reserve_request(config, body)
        limits=self._timeouts(config); started=time.monotonic()
        limits["total"] = min(limits["total"], remaining_seconds(config))
        if recovering:
            limits["total"] = min(limits["total"], RECOVERY_SECONDS)
            limits["hedge"] = 0
        # Opened around the request so the span's duration is the call and not the
        # bookkeeping. A no-op without opentelemetry installed, and exports nothing
        # without an endpoint configured.
        from runtime import telemetry
        # body["messages"] is the list _run just assembled and is about to send. The name
        # request_chat stood here, and it is bound in _run, not in this function: with the
        # capture off -- the default -- the conditional never looked it up, and with it on
        # every model call raised NameError before the request left the machine.
        _span=telemetry.model_call(config.get("provider") or "compatible", config["model"],
                                   messages=body.get("messages") if telemetry.capture_message_content() else None)
        _call=_span.__enter__()
        winner=None
        closed=set()
        def close(att,outcome):
            """Every attempt ends in exactly one recorded state.

            Without this the log says only which attempts ANSWERED, and a tool counting
            unanswered requests cannot tell a request that timed out from one that was
            cancelled because its sibling won. Those are opposite facts: the first is a
            failure the policy exists for, the second is the policy working.
            """
            if att.attempt_id in closed:
                return
            closed.add(att.attempt_id)
            progress("engine.attempt",{"attempt_id":att.attempt_id,"attempt":att.label,
                "model":att.route_spec,"outcome":outcome,
                "seconds":round(time.monotonic()-started,3),
                "received_any_bytes":att.received})
        async def receive(att):
            from studio.stream_integrity import StreamFailure
            nonlocal winner
            stream=att.stream
            sent=time.monotonic()
            try:
                async with client.stream("POST",att.endpoint["base_url"].rstrip("/")+"/chat/completions",
                        headers={"Authorization":"Bearer "+att.endpoint["api_key"]},json=att.body) as response:
                    if response.status_code>=400:
                        # Upstream bodies may contain credentials or private inputs.
                        if response.status_code == 400 and isinstance(response, httpx.Response):
                            # Match a machine-readable code only. Never log the upstream body.
                            raw = bytearray()
                            async for chunk in response.aiter_bytes():
                                if len(raw) + len(chunk) > 16384:
                                    break
                                raw.extend(chunk)
                            try:
                                error = json.loads(raw).get("error")
                            except (ValueError, AttributeError, RecursionError):
                                error = None
                            if isinstance(error, dict) and error.get("code") in ("context_length_exceeded", "context_window_exceeded"):
                                close(att, "context_limit")
                                raise RuntimeError("The model service reported a context limit (HTTP 400). Saved work is kept. Narrow the input before resuming.")
                        message=_engine_http_error(response.status_code, att.body)
                        close(att, "http_"+str(response.status_code))
                        if response.status_code==429 or response.status_code>=500:
                            if response.status_code >= 500 and not config.get("allow_model_fallback"):
                                raise RuntimeError(message)
                            raise _Saturated(message)
                        raise RuntimeError(message)
                    async for line in response.aiter_lines():
                        if line:
                            att.received=True
                            att.last_data=time.monotonic()
                            if winner is not None and winner is not att:
                                close(att,"superseded")
                                raise _Superseded(att.label)
                        if not line.startswith("data:"):
                            continue
                        previous=len(stream.content)
                        stream.feed(line[5:].strip())
                        if stream.done:
                            break
                        # A heartbeat or an empty stream cannot claim ownership
                        # and then suppress the other request's usable answer.
                        if winner is None and (stream.generating or stream.content or stream.calls or stream.finish_reason=="length"):
                            winner=att
                        if len(stream.content)>previous and time.monotonic()-att.last_update>.15:
                            answer(stream.content); att.last_update=time.monotonic()
                stream.validate()
            except StreamFailure as exc:
                # The same question the deadline path asks, and for the same reason: once
                # `answer(content)` has put text in front of the researcher, a retry would
                # replace what they are already reading. Only the deadline used to be able
                # to end a turn here, so only the deadline recorded this.
                config["_timeout_published"]=bool(stream.content)
                close(att,exc.outcome)
                raise
            finally:
                # Preserve usage even when a later frame or connection failed.
                # Never expose partial text or tool arguments in these receipts.
                if stream.usage is not None or stream.finish_reason or stream.done or winner is att:
                    receipt=usage_receipt(stream.usage)
                    progress("engine.usage",{**receipt,"requested_reasoning_effort":att.body.get("reasoning_effort"),
                        "returned_model":stream.returned_model,"elapsed_seconds":round(time.monotonic()-sent,3),
                        "finish_reason":stream.finish_reason,"attempt":att.label,"attempt_id":att.attempt_id,
                        "model":att.body.get("model")})
                    if _call is not None and winner is att:
                        _call.reported(receipt,returned_model=stream.returned_model,finish_reason=stream.finish_reason,
                                       content=stream.content if stream.finish_reason=="stop" else None)
            if stream.finish_reason=="length":
                close(att,"output_limit")
                raise _ResponseBudgetExceeded("The model exhausted its response budget before finishing. No truncated answer was published. Saved work remains available; use Retry this question to continue from it.")
            if stream.content.strip() or stream.calls:
                close(att,"answered")
                config["_last_answered_spec"] = att.route_spec
            else:
                close(att,"empty")
            return stream.content,stream.calls
        attempts={}
        def launch(label, cost):
            # A shallow copy: `messages` and `tools` are read, never written, and the
            # payload reaches 400,000 characters on a real turn -- worth not duplicating.
            #
            # Each attempt carries an id, because once two of them can be in flight there
            # is no way to pair a request with its answer from the task alone. The
            # latency tool paired by task and read a second request as the first one
            # giving up -- true while requests were serial, false the moment a hedge
            # exists: it then scores the primary as never-answered and credits its answer
            # to the hedge. Nothing can measure this engine without these ids.
            config["_attempt_seq"]=config.get("_attempt_seq",0)+1
            # `gpt-5-mini@backup` is two facts: which model, and whose capacity. Only the
            # bare name goes on the wire -- the suffix is ours and the provider has never
            # heard of it.
            att=_Attempt(label,dict(body,model=wire),f"a{config['_attempt_seq']}",endpoint)
            att.route_spec = route_spec
            attempts[asyncio.create_task(receive(att))]=att
            # The model LOGGED is the model SENT. These two came apart once: the retry
            # set body["model"] to its fallback while this event went on reporting
            # config["model"], so the event log said a turn had retried on the model
            # that had just failed. An instrument that cannot show the fallback working
            # cannot show it failing either.
            progress("engine.request",{**cost,"model":att.body.get("model"),
                "recovery_reason": "output_limit" if recovering else None,
                "endpoint":named or "default",
                "requested_reasoning_effort":reasoning_effort(target),
                "completion_token_limit":att.body.get("max_completion_tokens",att.body.get("max_tokens")),
                "attempt":label,"attempt_id":att.attempt_id})
        launch("primary", reservation)
        hedged=False; next_notice=started+25
        try:
            while True:
                if self._cancelled.is_set() or not active():
                    raise Cancelled()
                now=time.monotonic(); elapsed=now-started
                if remaining_seconds(config) <= 0:
                    for still_open in attempts.values():
                        close(still_open, "turn_deadline")
                    raise TurnLimit("turn_deadline", "total time limit")
                if elapsed>=limits["total"] \
                        or (winner is None and elapsed>=limits["first"]) \
                        or (winner is not None and now-winner.last_data>=limits["idle"]):
                    # Whether any answer text already reached the researcher decides if the
                    # caller may retry: `answer(content)` publishes the accumulating text as
                    # it streams, so a retry would replace what they are already reading.
                    config["_timeout_published"]=bool(winner and winner.stream.content)
                    for still_open in attempts.values():
                        close(still_open,"deadline")
                    raise httpx.ReadTimeout("The model response exceeded its bounded waiting time.")
                if (winner is None and not hedged and limits["hedge"]
                        and elapsed>=limits["hedge"]
                        and config.get("_hedges",0)<_HEDGES_PER_TURN):
                    hedged=True
                    config["_hedges"]=config.get("_hedges",0)+1
                    try:
                        extra = reserve_request(config, body)
                    except (PermissionError, RuntimeError, ValueError):
                        # A speculative call may never displace the primary.
                        extra = None
                    if extra is not None:
                        launch("hedge", extra)
                        progress("research.progress",{"text":"The model has not begun answering. "
                            "A second request is now running alongside the first; whichever answers "
                            "first is the one used, and saved work is kept either way."})
                if now>=next_notice and not (winner and winner.stream.content):
                    progress("research.progress",{"text":"The model is still preparing its response. Saved analyses remain available; you can stop or redirect the research."})
                    next_notice=now+30
                done,_pending=await asyncio.wait(set(attempts),timeout=.2,return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    att=attempts.pop(task)
                    try:
                        result=task.result()
                    except _Superseded:
                        continue
                    except Exception:
                        close(att,"failed")
                        # Only a failure before ownership can be masked by a
                        # sibling. Once a winner streams, its sibling cannot win.
                        if attempts and winner is not att:
                            continue
                        raise
                    if self._cancelled.is_set() or not active():
                        raise Cancelled()
                    if winner is not att and not result[0].strip() and not result[1] and attempts:
                        # An empty stream is not an answer. Let the other attempt run
                        # rather than returning nothing while it is still going.
                        continue
                    return result
        finally:
            for task,att in list(attempts.items()):
                close(att,"cancelled")
                if not task.done():
                    task.cancel()
                # Consume completion exceptions even if cancellation raced with the
                # final network frame. Preserve the original cancellation/deadline.
                with contextlib.suppress(asyncio.CancelledError,Exception):
                    await task
            # And close the span here, on every exit including a cancellation or a
            # deadline, so a turn that was stopped still reports what it had spent.
            with contextlib.suppress(Exception):
                _span.__exit__(None,None,None)

    async def _run(self, messages, specs, invoke, answer, progress, active, config):
        chat=list(messages); tools=[{"type":"function","function":s} for s in specs]
        all_tools=list(tools)
        # An allowlist controls which models may be selected, not permission to
        # replace the researcher's selection. Only explicit internal opt-in may
        # use the legacy automatic routing path; interactive turns stay pinned.
        allow_fallback = config.get("allow_model_fallback") is True
        report_required=False
        budget_recovered=config.get("_reply_budget_recovered",False)
        # The supervisor imposes first-data, idle and total deadlines and polls
        # cancellation. A long model thought therefore never locks a worker
        # until the socket's read timeout, and heartbeat-only streams are bounded.
        async with httpx.AsyncClient(timeout=httpx.Timeout(None,connect=15,write=30,pool=15)) as client:
            for _ in range(32):
                if self._cancelled.is_set() or not active():
                    raise Cancelled()
                if config.get("_research_model_calls",0)>=32:
                    raise TurnLimit("logical_steps", "bounded research budget")
                config["_research_model_calls"]=config.get("_research_model_calls",0)+1
                request_chat,context_stats=self._outgoing_context(chat)
                chat_length=len(request_chat)
                evidence_progress=self._evidence_progress(chat)
                if evidence_progress["search_calls"]>=6:
                    request_chat.append({"role":"system","content":"Evidence progress (observed tool receipts, not a quality score): "+json.dumps(evidence_progress)+". Recheck the scope of the latest user request before another discovery search. For a brief comparison, a few directly relevant sources and their actual measurement records normally suffice. Read the best saved sources and synthesize the supported answer now if its main points and limitations can be stated. Do not chase every citation, every variant of a query, or missing methods indefinitely. An unavailable condition can be reported as not provided; this does not prevent an honest answer. More searches remain available for a specific unresolved issue that materially changes THIS answer, or for explicitly broad research. Source counts never establish evidence strength. Preserve the user's no-generation/no-report restrictions."})
                remaining = min(33-config["_research_model_calls"], 32-config.get("model_requests",0))
                if remaining<=5:
                    request_chat.append({"role":"system","content":"This turn has "+str(remaining)+" model responses left in its research budget. Prioritize reading already saved results and delivering the requested supported result with explicit remaining gaps. Avoid expanding discovery. Do not claim missing work is complete."})
                body={"model":(_first_model_worth_asking(config["model"],config.get("allowed_models"))
                               if allow_fallback else config["model"]),
                      "messages":request_chat,"stream":True}
                if tools:
                    body.update(tools=tools, tool_choice="auto")
                input_characters=len(json.dumps(body,ensure_ascii=False,default=str))
                progress("engine.context",{**context_stats,"input_characters":input_characters,
                    "tool_result_characters":sum(len(m.get("content") or "") for m in request_chat if m.get("role")=="tool"),
                    "message_count":len(request_chat),"estimated_input_tokens":(input_characters+3)//4,
                    "estimated_saved_tokens":(context_stats["saved_characters"]+3)//4,
                    "token_estimate_basis":"Four characters per token; diagnostic estimate, not billed usage."})
                configured_effort=config.get("reasoning_effort"); lowered=False; shortened={}
                # One retry for a STALL, and up to one attempt per allowed model family for
                # SATURATION, because the two cost completely different amounts to discover.
                # A stall costs the full 180 s first-byte deadline, so walking a list of
                # models on stalls would spend the turn. A 429 comes back in about 5 s, so
                # walking the whole list costs about as much as one stall does and is the
                # only thing that helps: measured on 2026-10-16 over 100 s, gpt-5.4-mini and
                # gpt-5-mini returned 429 on all six probes each while gemini-2.5-flash
                # answered all six. One hop down the list reached the second saturated model
                # and gave up 22 s into the turn; the model that was up was never asked.
                from studio.stream_integrity import StreamFailure
                tried_families = set()
                stall_retries = 1
                for attempt in range(3 + len(config.get("allowed_models") or [])):
                    try:
                        content,calls=await self._completion(client,body,answer,progress,active,config)
                    except _ResponseBudgetExceeded:
                        target=dict(config,model=split_endpoint(body["model"])[0])
                        if budget_recovered or not recovery_limit(target):
                            progress("engine.limit", {"reason":"output_limit", "recovered_once":budget_recovered})
                            raise
                        if self._cancelled.is_set() or not active():
                            raise Cancelled()
                        budget_recovered=True
                        config["_reply_budget_recovered"]=True
                        config["_reply_budget_recovery"]=True
                        cheaper=cheaper_reasoning_effort(target) if reasoning_effort(target) else None
                        if cheaper:
                            config["reasoning_effort"]=cheaper; lowered=True
                        # Only retry this uncompleted response. Truncated calls never
                        # reached invoke; completed calls and their saved receipts stay
                        # in request_chat. Do not concatenate partial JSON or prose.
                        answer("")
                        resumed, retry_stats = self._outgoing_context(chat, recovery=True)
                        body["messages"]=[*resumed, *request_chat[chat_length:], {"role":"system","content":
                            "The previous response reached its output limit before completion and was discarded; none of its tool calls executed. "
                            "Continue from the existing saved tool results above. Do not repeat completed generation, evaluation or saves. "
                            "Produce a concise complete response or one complete next tool call. Keep report sections concise and reference saved artifacts "
                            "instead of copying full tables or source excerpts. Retain necessary evidence, uncertainty and unresolved decisions."}]
                        progress("engine.recovery", {**retry_stats, "reason":"output_limit",
                            "model":body["model"], "retry_limit":recovery_limit(target),
                            "max_seconds": RECOVERY_SECONDS, "remaining_retries": 0})
                        progress("research.progress",{"text":
                            "The model reached its reply limit. Retrying this response once on the same model"
                            +(f" with {cheaper} reasoning effort" if cheaper else "")
                            +". Saved work is kept. Incomplete tool calls were discarded."})
                        continue
                    except (httpx.ReadTimeout,httpx.RemoteProtocolError,_Saturated,StreamFailure) as failure:
                        # A stream that ends with no terminal frame belongs here and was not
                        # caught: it fell straight through and ended the turn. Measured on a
                        # live English run -- 16 candidates generated, evaluated and saved,
                        # five stages closed, and then one request's stream stopped after 26 s
                        # with finish_reason null. All of that work was reported to the
                        # researcher as a failed turn with a Retry button, which is the wrong
                        # half to keep, exactly as the hung call below it was.
                        #
                        # It is also the cheapest of these to decide: no tool call ran, nothing
                        # was published, and the request is unchanged, so asking again has no
                        # side effect to weigh. RemoteProtocolError is the same break arriving
                        # one layer down, when the connection drops instead of closing.
                        #
                        # A malformed frame is NOT this and still fails. Repeating a request
                        # the relay answered badly is how a loop starts, and nothing about the
                        # second ask would differ.
                        if isinstance(failure,StreamFailure) and failure.outcome!="incomplete_stream":
                            raise
                        broken_stream=isinstance(failure,(StreamFailure,httpx.RemoteProtocolError))
                        if config.get("_reply_budget_recovery"):
                            raise  # Do not nest a stall retry, hedge or fallback.
                        # A hung call used to end the turn. Measured on a real run: generation
                        # had already succeeded (16 candidates evaluated, milestone saved) and
                        # then one request sat for 180 s without a byte, so five and a half
                        # minutes of completed work was reported to the researcher as "the
                        # model or tool connection timed out". The work was saved and the turn
                        # was not, which is the wrong half to keep.
                        #
                        # Retried ONCE, and only when nothing was published: `answer(content)`
                        # streams the accumulating text, so retrying after the researcher has
                        # begun reading would replace it mid-sentence. A partial answer is
                        # left to fail as before.
                        #
                        # One step less hidden reasoning on the retry, the same move and the
                        # same reason as `claim_review.retry_unavailable_review`: a timeout
                        # usually means the whole window went into reasoning, so repeating the
                        # identical expensive call mostly buys a second timeout. The effort is
                        # restored afterwards so one slow call does not quietly re-grade the
                        # rest of the turn.
                        saturated_now = isinstance(failure,_Saturated)
                        if config.pop("_timeout_published",False):
                            raise
                        if saturated_now:
                            if not allow_fallback:
                                raise _Saturated("The selected model (" + config["model"] + ") is temporarily at capacity (HTTP 429). "
                                    "No other model was used. Your work is saved; retry later or select another model yourself.") from failure
                            # Every family this call has already seen refuse, so the walk
                            # never asks the same upstream pool twice -- and process-wide
                            # for a minute and a half, so the NEXT call in this turn does
                            # not pay to learn it again.
                            tried_families.add(upstream_pool(body.get("model")))
                            _note_saturated(body.get("model"))
                        elif stall_retries <= 0:
                            if not allow_fallback:
                                raise _SelectedModelTimeout("The selected model (" + config["model"] + ") did not respond after a retry. "
                                    "No other model was used. Your work is saved; retry or select another model yourself.") from failure
                            raise
                        else:
                            stall_retries -= 1
                        # The two failures need different handling and used to get none.
                        # A STALL means the window went into hidden reasoning, so the retry
                        # asks for less of it. SATURATION means the relay had no slot for
                        # this model; the reasoning had nothing to do with it, so the effort
                        # is left alone and the researcher keeps the answer quality they
                        # asked for. What helps there is a different upstream pool.
                        saturated=isinstance(failure,_Saturated)
                        # A dropped stream says as little about the reasoning as a 429 does:
                        # the bytes stopped arriving, the window had nothing to do with it.
                        # Only a stall is evidence that the thinking was the problem.
                        cheaper=None if (saturated or broken_stream) else cheaper_reasoning_effort(config)
                        if cheaper:
                            config["reasoning_effort"]=cheaper; lowered=True
                        # The retry gets HALF the deadlines, so one hung call cannot double the
                        # worst case a researcher waits before being told. At xhigh that is the
                        # difference between 8 minutes and 16. Halving is not arbitrary: the
                        # retry also runs a step cheaper, so it has less thinking to do, and a
                        # second call that is still silent after half the budget is not about to
                        # produce anything useful.
                        # `first` is deliberately NOT shortened. It bounds the wait for a
                        # first byte, and by the time this escalation runs the call has
                        # already spent that whole bound twice over -- once on the first
                        # request and once on the hedge beside it. What is left to try is a
                        # different model, and cutting its first-byte budget to 90 s would
                        # kill it before the slower 1% of healthy answers arrive (p99 is
                        # 90.5 s in the event log). `idle` and `total` ARE halved, because
                        # both bound a stream that has already started producing, where the
                        # log's maximum is 167.4 s end to end.
                        budget=self._timeouts(config)
                        for limit,key in (("idle","stream_idle_timeout"),
                                          ("total","request_timeout")):
                            shortened.setdefault(key, config.get(key))
                            # Never LONGER than the first attempt: a 15 s floor is there so a
                            # halved production deadline stays usable, not so a deliberately
                            # short one gets extended.
                            config[key]=min(budget[limit],max(15.0,budget[limit]/2))
                        # And the retry moves to the NEXT ALLOWED MODEL, because the first
                        # one has just demonstrated it is not answering. Measured against
                        # this relay on the same 26,000-character prompt: gpt-5.4-mini
                        # answered 4 of 6 times in one hour (4.6-64.5 s) and 2 of 6 in
                        # another, hanging outright the rest; gpt-5-mini answered 4 of 4 at
                        # 11-21 s. Neither a static fast model nor a static slow one is the
                        # answer -- the capacity varies by hour, so the default stays the
                        # strongest model and the fallback is used only after that model has
                        # actually failed on this call.
                        #
                        # Falling back costs fluency, not integrity: every gate that decides
                        # what may be claimed -- the screening requirement, the
                        # researcher's-choice gate before anything is ordered, the report
                        # review -- runs on the tool call, not on which model composed it. A
                        # weaker model is refused by exactly the same guards, and in a
                        # measured run it was, 24 times.
                        # By FAMILY, not by name. `gpt-5.4-mini-2026-03-17` is the
                        # dated snapshot of `gpt-5.4-mini`: one model, one relay, one
                        # queue. Comparing names made them look like alternatives and a
                        # live turn fell back from one to the other, hung another 180 s
                        # and failed at 511 s having told the researcher it was retrying
                        # on a different model. A fallback that is a synonym is not one.
                        tried_families.add(upstream_pool(body.get("model")))
                        fallback=next((m for m in (config.get("allowed_models") or [])
                                       if upstream_pool(m) not in tried_families), None) if allow_fallback else None
                        if saturated_now and not fallback:
                            # Nothing left that has not already refused. Waiting is what the
                            # relay itself asks for, and it is the last thing to try.
                            raise
                        if fallback:
                            body["model"]=fallback
                        if saturated and not fallback:
                            # Nothing else is allowed here, so the only remedy left is the
                            # one the relay itself suggested. Measured once: 429, then the
                            # same request answered in 3.2 s twenty seconds later. Short,
                            # because the deadlines above still bound the whole turn.
                            progress("research.progress",{"text":"The model service is at capacity. "
                                "Waiting a few seconds and asking once more; saved work is kept."})
                            await asyncio.sleep(_SATURATION_PAUSE_SEC)
                        told=["Retrying once"]
                        if fallback:
                            told.append(f"with {fallback}")
                        elif not allow_fallback:
                            told.append("with the same selected model")
                        if cheaper:
                            told.append(f"at {cheaper} reasoning effort")
                        opening=("The model service had no capacity for this model. "
                                 if saturated else
                                 "The model's reply ended early and was discarded; no tool call ran. "
                                 if broken_stream else
                                 "The model stopped responding before it sent anything. ")
                        progress("research.progress",{"text":opening
                            +" ".join(told)+"; saved work is kept."})
                        continue
                    if content.strip() or calls:
                        break
                    if attempt==0:
                        # No tool was executed and no answer was published. Only
                        # this empty request is retried, never preceding actions.
                        progress("research.progress",{"text":"The model returned an empty response. Retrying once using the saved research context."})
                    else:
                        break
                config.pop("_timeout_published",None)
                config.pop("_reply_budget_recovery",None)
                if lowered:
                    if configured_effort is None:
                        config.pop("reasoning_effort",None)
                    else:
                        config["reasoning_effort"]=configured_effort
                for key,previous in shortened.items():
                    if previous is None:
                        config.pop(key,None)
                    else:
                        config[key]=previous
                # The fallback applies to the call that failed, not to the rest of the turn:
                # the next step starts from the configured model again, so one bad minute on
                # the relay does not silently downgrade an entire piece of research.
                body["model"]=config["model"]
                if not content.strip() and not calls:
                    raise RuntimeError("The model returned no readable response after one retry. Your work is saved; retry or check tool-calling support.")
                if not calls:
                    answer(content,True)
                    return
                if content.strip():
                    progress("agent.commentary",{"text":content})
                call_list=[calls[k] for k in sorted(calls)]
                chat.append({"role":"assistant","content":content or None,"tool_calls":call_list})
                index=0
                while index<len(call_list):
                    call=call_list[index]
                    if call["function"]["name"] in PARALLEL_SAFE_TOOLS:
                        # A run of consecutive read-only calls came from the SAME
                        # completion, so none could have used another's result to
                        # choose its own arguments -- their relative execution
                        # order was always arbitrary. Running them concurrently
                        # cuts wall-clock time without changing what gets read;
                        # results are still appended in original call order.
                        batch=[]
                        while index<len(call_list) and call_list[index]["function"]["name"] in PARALLEL_SAFE_TOOLS:
                            batch.append(call_list[index]); index+=1
                        if not active():
                            raise Cancelled()
                        async def run_one(call):
                            fn=call["function"]
                            try:
                                args=json.loads(fn["arguments"] or "{}")
                                return await asyncio.to_thread(invoke,fn["name"],args)
                            except (ValueError,KeyError,Conflict) as exc:
                                return {"error":str(exc)[:500]}
                        outputs=await asyncio.gather(*(run_one(c) for c in batch))
                        for c,output in zip(batch,outputs):
                            chat.append({"role":"tool","tool_call_id":c["id"],"content":json.dumps(output,ensure_ascii=False,default=str)})
                        continue
                    if not active():
                        raise Cancelled()
                    fn=call["function"]
                    try:
                        args=json.loads(fn["arguments"] or "{}")
                        # Synchronous tools may run their own async network
                        # clients (the private report reviewer does). Run them
                        # outside this stream's event loop, retaining context
                        # variables and awaiting each result in tool-call order.
                        output=await asyncio.to_thread(invoke,fn["name"],args)
                    except (ValueError,KeyError,Conflict) as exc:
                        output={"error":str(exc)[:500]}
                    # Planning remains available after every observation. Only
                    # artifact-specific integrity rules constrain saving, never
                    # a science-stage transition or a plan/result alternation.
                    if fn["name"]=="update_research_plan" and not output.get("error") and "required_outputs" in args:
                        report_required="illustrated_report" in args["required_outputs"]
                    if output.get("required_tool")=="assemble_research_report":
                        report_required=True
                    hidden=set()
                    if report_required:hidden.update({"create_document","save_document","update_document"})
                    tools=[t for t in all_tools if t["function"]["name"] not in hidden]
                    chat.append({"role":"tool","tool_call_id":call["id"],"content":json.dumps(output,ensure_ascii=False,default=str)})
                    index+=1
            raise TurnLimit("tool_loop", "tool-call limit")


def _condensed(text):
    """Letters only, so the comparison is not defeated by a comma moving."""
    return re.sub(r"[\s\u3000。.！!？?；;，,、：:“”\"'（）()《》…\-—]+", "", str(text or ""))


def _context_without_the_card(text, options):
    """Drop a preamble that just lists the options the card already prints.

    ask_researcher refuses a decision_context repeating two or more option
    labels, so nobody reads the same three labels twice. That rule is right for
    a call the model makes: it is refused, it rewrites, it asks again. The
    delivery loop's call is the LAST act of the turn -- a refusal there has no
    retry and fails the whole turn. It was handing the guard `pending_answer`,
    the draft the model had just written about that very question, which is a
    restatement of those options almost by construction. One live turn had
    already generated and screened sixteen candidates when it died this way.
    Drop the duplicate preamble; the card still carries the question, the
    options, their tradeoffs and the recommendation.
    """
    labels=[o.get("label") for o in (options or []) if isinstance(o,dict) and o.get("label")]
    if sum(1 for label in labels if label and label in (text or "")) >= 2:
        return ""
    return text or ""


def _repeats_pending_question(snapshot, answer):
    """True when the answer adds nothing the pending question card does not already say."""
    pending = next((q for q in reversed(snapshot.get("questions", [])) if q["status"] == "pending"), None)
    if not pending:
        return False
    body = _condensed(answer)
    if not body:
        return False
    # Only one direction: the answer is suppressed when the card already contains all
    # of it. An answer that repeats the card and then adds something is still worth
    # publishing -- losing real content is worse than one repeated sentence.
    if len(body) > 220:
        return False
    # Only what the card itself displays. decision_context is deliberately published as
    # the message above the card and is not repeated on it, so matching against it
    # would delete the decision brief the researcher is meant to read.
    for shown in (pending.get("title"), (pending.get("payload") or {}).get("why")):
        card = _condensed(shown)
        if card and body in card:
            return True
    return False


class StudioRunner:
    # One pool for the entire server, rather than four workers for every account.
    #
    # Two, and the default stays two because the record says it has never bound: over 303
    # recorded turns nothing ever waited for a worker -- every queue wait was 0.0 seconds --
    # and the ceiling was reached 18 times without anyone queueing behind it. Raising it on
    # that evidence would be guessing, and a turn holds its whole request in memory.
    #
    # What the record does not cover is several people at once, which a demonstration is. So
    # it is a number now rather than a constant: AMPILOT_RESEARCH_WORKERS raises it without a
    # code change. The CPU-bound half is not what this bounds -- generation and evaluation
    # take _science_slot in tools.py, which admits one at a time on a shared deployment, so a
    # wider pool widens the waiting on the model and not the arithmetic.
    pool = ThreadPoolExecutor(
        max_workers=max(1, int(os.getenv("AMPILOT_RESEARCH_WORKERS") or 2)),
        thread_name_prefix="ampilot-research")

    def __init__(self, store: StudioStore, engine_factory=None, reviews_claims=None):
        self.store=store
        self.engine_factory=engine_factory
        # Whether the pre-publication evidence review runs. An injected engine means no
        # provider, so it defaults off there -- but the condition used to BE "no injected
        # engine", which made every path that publishes prose untestable: the one that
        # skipped the review entirely for a turn ending on a question went unnoticed through
        # 2481 tests because no test could reach it. A test that wants the review asks for it.
        self.reviews_claims=(engine_factory is None) if reviews_claims is None else bool(reviews_claims)
        self._lock=threading.Lock()
        self._controls={}
        self._futures={}

    def submit(self, thread_id, task_id, engine: str | None = None):
        with self._lock:
            future = self.pool.submit(copy_context().run,self.run,thread_id,task_id,engine)
            self._futures[task_id] = (thread_id, future)
        def finished(_):
            with self._lock:
                self._futures.pop(task_id, None)
        future.add_done_callback(finished)
        return future

    def purge(self, thread_id, confirmation):
        from runtime.lifecycle import purge_thread
        # A cancelled DB task can still have a tool unwinding in a worker.
        with self._lock:
            if any(tid == thread_id and not future.done() for tid, future in self._futures.values()):
                raise Conflict("Research is still stopping; try permanent deletion again shortly")
            return purge_thread(self.store, thread_id, confirmation)

    def cancel(self, thread_id):
        ids=self.store.cancel(thread_id)
        self.cancel_tasks(ids)
        return ids

    def cancel_tasks(self, ids):
        with self._lock:
            for ident in ids:
                control=self._controls.get(ident)
                if control and hasattr(control,"cancel"):
                    control.cancel()

    def run(self, thread_id, task_id, engine: str | None = None):
        if not self.store.start(task_id):
            return
        from runtime import telemetry as _telemetry
        try:
            with _telemetry.turn(thread_id, task_id):
                return self._run_turn(thread_id, task_id, engine)
        except Exception:
            # Setup can fail before the engine takes ownership of the task.
            # finish is conditional, so a concurrent cancellation still wins.
            self.store.finish(thread_id, task_id, "failed",
                              "Could not resume this step. Saved work remains available. Retry this question.")
            raise

    def _run_turn(self, thread_id, task_id, engine: str | None = None):
        config=model_config(); config["engine"]=engine or config["engine"]
        config["limited"] = self.store.limited
        tools=StudioTools(self.store,thread_id,task_id)
        from studio.report_recovery import report_recovery, protected_recovery_tools
        snapshot=self.store.snapshot(thread_id)
        from studio import turn_steps
        execution_step=turn_steps.initialize(self.store,thread_id,task_id,snapshot)
        if execution_step:
            snapshot=self.store.snapshot(thread_id)
        recovery=report_recovery(self.store,thread_id,task_id,snapshot)
        protected_tools=protected_recovery_tools(recovery)
        ancestors = self.store.retry_ancestors(thread_id, task_id)
        prior = committed_calls(self.store, thread_id, ancestors, snapshot)
        resumed_versions = saved_versions(snapshot, ancestors)
        zh=_chat_is_zh(snapshot.get("messages",[]))
        completed_answer=""
        pending_answer=""
        saved_report=False
        updated_plan=False
        continuation=0
        claim_review_attempts=0
        review_unavailable_count=0
        # A guard that keeps rejecting the same call teaches nothing by repetition.
        # One live turn sent five identical searches and was rejected five times,
        # then bounced between two ask_researcher guards until the turn expired.
        repeated_refusals={}
        stalled_calls={}
        empty_batches=[]; impossible_sets=[]
        report_reviews={}
        carry_forward=[]
        tools_used=set()
        answered_by=[]
        def progress(kind,data):
            # Every attempt that answers passes through here, which is the only place that
            # sees both the attempt and the task. Recorded as it happens rather than
            # reconstructed afterwards, because the researcher reads the label while the
            # turn is still running.
            if kind=="engine.attempt" and data.get("outcome")=="answered":
                model=str(data.get("model") or "")
                if model and model not in answered_by:
                    answered_by.append(model)
                    self.store.note_answering_models(task_id,answered_by)
            self.store.emit(thread_id,task_id,kind,data)
        def answer(text,done=False):
            # Provider content is provisional: a later frame can call a tool,
            # and the completion review may require more work or replace it with
            # a verified delivery receipt. Never publish these drafts as answers.
            nonlocal completed_answer, pending_answer
            if not active():
                raise Cancelled()
            pending_answer=text
            if done:
                completed_answer=text
        def _reviewed_answer():
            """publish_answer with the scientific review, where a failure must not lose it.

            publish_answer re-raises when the check cannot be cleared and no deterministic
            receipt stands in for the answer; on the ordinary path that is correct, because
            an unreviewed recommendation must not be published. Here the turn has already
            saved a durable question or a delivered report, and raising inside an exception
            handler would skip store.finish entirely and fail the turn over its summary.
            """
            nonlocal pending_answer
            try:
                publish_answer(scientific_review=True)
            except RuntimeError as exc:
                progress("answer.review_withheld",{"reason":_safe_error(exc),
                    "note":"The summary could not clear the evidence check; publishing the saved work only."})
                pending_answer=""
                publish_answer()

        could_not_present = []

        def publish_answer(scientific_review=False):
            nonlocal pending_answer
            if scientific_review and self.reviews_claims:
                from studio.claim_review import answer_needs_claim_review, review_context, checked_answer
                if answer_needs_claim_review(pending_answer, self.store.snapshot(thread_id), task_id):
                    try:
                        pending_answer=checked_answer(review_context(self.store,thread_id,"chat_answer",{"content":pending_answer}),config,progress)
                    except RuntimeError:
                        # A failed extra chat summary cannot hide a report that
                        # already cleared review and was actually saved. Publish
                        # its deterministic receipt, never the unchecked claims.
                        current=self.store.snapshot(thread_id)
                        receipt=report_delivery_reply(current,task_id) or saved_work_reply(current,task_id)
                        if not receipt:raise
                        pending_answer=receipt
                        progress("answer.receipt_fallback",{"reason":"The chat summary was not cleared; publishing a deterministic receipt of the saved work only."})
                    if not active():raise Cancelled()
            # A question card already shows its own question and the reason for it. When
            # the whole published answer is that same sentence, the researcher reads it
            # twice in a row and the message above the card carries nothing: a live turn
            # published exactly the card's "why" line and nothing else.
            if pending_answer.strip() and _repeats_pending_question(self.store.snapshot(thread_id), pending_answer):
                progress("answer.suppressed_duplicate",{"reason":"The question card already says this; not repeating it above the card."})
                # Suppressing it must not leave the chat empty. A live intake searched
                # three times, read five documents, was gated out of generating, asked
                # its question -- and published nothing at all, because the only text it
                # had was the card's own why line. What this turn holds is a saved fact,
                # so say that instead of nothing.
                current=self.store.snapshot(thread_id)
                fallback=saved_work_reply(current,task_id,review_withheld=False)
                if not fallback and current.get("pipeline"):
                    from studio.pipeline import progress_line
                    fallback=progress_line(current["pipeline"],chinese=_chat_is_zh(current.get("messages",[])))
                pending_answer=fallback or ""
            # One live answer arrived as its own text twice over, 537 characters of
            # which the second half repeated the first exactly. Publication replaces
            # rather than appends, and no review had run, so it came that way from the
            # provider. Seen once; collapsing it costs nothing and only fires when the
            # halves are identical, which no written answer is by accident.
            halved=pending_answer.strip()
            if halved and len(halved)>80 and halved[:len(halved)//2].strip()==halved[len(halved)//2:].strip():
                pending_answer=halved[:len(halved)//2].strip()
                progress("answer.collapsed_duplicate",{"reason":"The answer arrived as the same text twice; publishing it once."})
            # Or as a repeated tail rather than exact halves. One answer closed with its
            # own question and all three of its options a second time, so the researcher
            # read the same menu twice inside one message. Only an exact repeat of the
            # final block, which no written paragraph is by accident.
            blocks=[b for b in re.split(r"\n\s*\n", pending_answer.strip()) if b.strip()]
            while len(blocks)>2 and blocks[-1].strip() in [b.strip() for b in blocks[:-1]]:
                blocks.pop()
                pending_answer="\n\n".join(blocks)
                progress("answer.collapsed_duplicate",{"reason":"The closing block repeated an earlier one word for word; publishing it once."})
            # A document this turn saved, that the answer never mentions. The report
            # receipt only speaks for an illustrated report, so a plan written with
            # create_document could be saved, be exactly what was asked for, and stay
            # invisible: a live turn wrote a full burn-wound protocol, saved it, and
            # published a re-asked question instead.
            current=self.store.snapshot(thread_id)
            # Same in chat as in a saved report: a citation labelled with its own source
            # ID shows the reader a hash where the paper's name belongs.
            from studio.reports import (flatten_dead_links, name_bare_citations,
                                                 repair_sequence_links, space_cjk_and_latin)
            # Every id this research actually holds, so a marker pointing at something else is
            # flattened rather than published as a link that goes nowhere.
            live_ids={str(x.get("id")) for group in ("artifacts","sources","research_items","attachments")
                      for x in (current.get(group) or []) if isinstance(x,dict) and x.get("id")}
            pending_answer=space_cjk_and_latin(
                name_bare_citations(flatten_dead_links(repair_sequence_links(pending_answer,thread_id,live_ids),live_ids),
                                    {s["id"]:s for s in current.get("sources",[])}))
            saved_here=[a for a in current.get("artifacts",[]) if a.get("agent_task_id")==task_id]
            if pending_answer.strip() and saved_here and not any(a["id"] in pending_answer for a in saved_here):
                zh=_chat_is_zh(current.get("messages",[]))
                links=" ".join("["+" ".join(str(a["title"]).split())+"](document:"+a["id"]+")" for a in saved_here[:3])
                pending_answer=pending_answer.rstrip()+("\n\n这一轮保存的文档：" if zh else "\n\nSaved in this turn: ")+links
                progress("answer.document_linked",{"documents":[a["id"] for a in saved_here[:3]],
                    "reason":"The turn saved a document the answer did not mention."})
            # The same trade for a sequence map. A live turn wrote "我已经把可打开的参考骨架图
            # 给你了" and then gave the title as plain text, with no link anywhere in the
            # answer -- the map existed and was reachable only by finding its card.
            # A construct is saved as a GenBank attachment, never as a research item, so the
            # rule that used to stand here -- research_items of kind "construct" with
            # has_sequence -- matched nothing in this system and had never once fired. A live
            # turn designed two inserts, opened both maps, and published "- **013 构建预览**：
            # 打开 013 的序列地图" as plain text with no link anywhere in the answer; the
            # researcher said 根本都打不开. Both files existed the whole time.
            # A sequence link the model wrote by hand, pointing at an id that does not exist.
            #
            # A live run answered with "打开构建图在[这里](/#sequence/<thread>/file_...d4db161)"
            # and the interface rendered "这张序列图没能载入" where the map should have been. The
            # real attachment was file_...4b2e8aef; the id in the prose differed in its last
            # eight characters and had never existed. The embed fetch 404s and the reader is
            # told the map failed, when what failed is the link.
            #
            # Ids are saved state, never prose. Every one in the answer is checked against the
            # thread's own attachments: a wrong id becomes the right one when the turn has
            # exactly one map to mean, and otherwise the link is unwrapped to the text it
            # carried, so the sentence still reads and nothing points at nothing.
            known={str(a.get("id")) for a in (current.get("attachments") or []) if a.get("id")}
            maps=[a for a in (current.get("attachments") or [])
                  if (a.get("payload") or {}).get("format")=="genbank"]
            if pending_answer.strip() and known:
                bad=[m for m in re.finditer(r"\[([^\]]*)\]\(/#sequence/"+re.escape(thread_id)+r"/([a-z]+_[a-f0-9]+)(\?[^)]*)?\)",
                                            pending_answer) if m.group(2) not in known]
                if bad:
                    for m in reversed(bad):
                        replacement=("["+m.group(1)+"](/#sequence/"+thread_id+"/"+str(maps[0]["id"])+")"
                                     if len(maps)==1 else m.group(1))
                        pending_answer=pending_answer[:m.start()]+replacement+pending_answer[m.end():]
                    progress("answer.sequence_link_repaired",{
                        "invented":[m.group(2) for m in bad],
                        "pointed_at":str(maps[0]["id"]) if len(maps)==1 else "",
                        "reason":"The answer linked a sequence id this thread does not hold."})
            openable=[a for a in (current.get("attachments") or [])
                      if (a.get("payload") or {}).get("format")=="genbank"
                      and (a.get("payload") or {}).get("expression_design_provenance")]
            # Whether this answer points at a map at all, and only then which one.
            #
            # The order matters and it was the other way round. A construct is named after the
            # candidate it carries, so matching the bare tail ("008") against the prose matched
            # every answer that discussed the candidate -- which is most of them. A live run
            # answering "which endpoints are blank" ended "先补 008 / 012 / 013 的实测 MIC" and
            # had the plasmid map appended to it. The repair exists for an answer that points
            # at a saved map and carries no link; an answer that never mentions a map has no
            # missing link in it, whatever numbers it contains.
            spoken=[]
            if POINTS_AT_A_MAP.search(pending_answer):
                spoken=[a for a in openable
                        if re.search(r"(?<!\d)"+re.escape(str(a.get("name") or "").split(".")[0].split("-")[-1])+r"(?!\d)",
                                     pending_answer)] or openable
            if pending_answer.strip() and spoken and "/#sequence/" not in pending_answer:
                zh=_chat_is_zh(current.get("messages",[]))
                links="\n".join("- ["+str(a.get("name") or a["id"])+"](/#sequence/"+thread_id+"/"+a["id"]+")"
                                for a in spoken[:4])
                pending_answer=pending_answer.rstrip()+(
                    "\n\n可打开的序列图：\n" if zh else "\n\nOpenable sequence maps:\n")+links
                progress("answer.sequence_linked",{"attachments":[a["id"] for a in spoken[:4]],
                    "reason":"The answer pointed at a saved construct map and carried no link to it."})
            # The turn ends and the conversation stops dead, while what comes next sits in a
            # panel the researcher has to look up at. A run that had generated, evaluated,
            # shortlisted and opened a vector map closed on "当前这条路线我先按简单液体继续记着"
            # and nothing else -- no question, no proposal, no next move -- and the researcher
            # said there was no next step again.
            #
            # The proactive-agent literature puts the momentum in the agent: it advances and the
            # person overrides, rather than stopping and waiting to be restarted. The step is
            # already computed from saved state, so it is appended here rather than left to the
            # model to remember. A turn that ends on a question needs none of this: the card is
            # the next step, and it is already on screen.
            step=current.get("next_step") or {}
            asked_here=any(q.get("status")=="pending" for q in current.get("questions") or [])
            # The right moment, not every moment. Before there are candidates and an evaluation
            # the conversation is still being set up, and "next is 场景与目标" appended to a reply
            # about something else is nagging rather than momentum.
            underway=[row for row in (current.get("pipeline") or [])
                      if row.get("done") and row["key"] in {"generation", "characterization"}]
            # A direct question already gives the reader a place to respond.
            # An automatic "Next" after its explanation competes with that reply.
            if (pending_answer.strip() and step and not asked_here and not could_not_present
                    and not step.get("is_a_gap_behind_the_work") and len(underway) == 2
                    and not reply_context(pending_answer, current.get("messages", []))
                    and not discussion_options(pending_answer)):
                zh=_chat_is_zh(current.get("messages",[]))
                name=(step.get("name_zh") if zh else step.get("name_en")) or step.get("name") \
                    or step.get("title_zh" if zh else "title_en") or ""
                gives=(step.get("gives_zh") if zh else step.get("gives_en")) or step.get("gives") or ""
                # It states the step; it does not ask permission for it. This sentence used to
                # end 要我直接往下做吗？ -- a yes/no with nothing to click, so the researcher had
                # to retype 继续往下 to answer it. Three things say it should not ask. The step
                # itself carries needs_the_researcher, and it is False here: the model that
                # computes this step has already decided it does not need them, and then the
                # sentence asked them anyway. ask_researcher's own rules forbid asking
                # permission for work already requested. And the proactive-agent literature
                # puts the value of a question in whether its answer changes the downstream
                # decision -- "if an answer changes neither the belief, authorization, nor
                # downstream action values, this pure information value cannot be positive" --
                # while the risk-tiered HITL consensus reserves a confirmation for irreversible
                # or wide-scoped actions and auto-allows reversible contained ones, precisely to
                # keep confirmations from becoming a rubber stamp.
                #
                # Where a step genuinely does need them, it says so: needs_the_researcher comes
                # with the question and its options, and that goes on a card through
                # ask_researcher, where the answer can be clicked and is recorded against the
                # need. Prose is not an alternative to the card; it is the absence of one.
                if name and name not in pending_answer and _the_turn_could_have_done(current,task_id,step):
                    pending_answer=pending_answer.rstrip()+(
                        ("\n\n**接下来**是「"+name+"」"+("——"+gives if gives else "")
                         +"。想先改方向就说一声。")
                        if zh else
                        ("\n\n**Next** is "+name+(" -- "+gives if gives else "")
                         +". Say so if you would rather change direction first."))
                    progress("answer.next_step_named",{"key":step.get("key"),
                        "reason":"The turn ended without saying what comes next, and the step was already known."})
            unsaved=measurements_read_but_not_saved(current,task_id)
            if pending_answer.strip() and unsaved:
                zh=_chat_is_zh(current.get("messages",[]))
                files="、".join(unsaved) if zh else ", ".join(unsaved)
                pending_answer=pending_answer.rstrip()+(
                    "\n\n上面用到的实测数字还没进入研究记录——导入观测数据是你自己的动作，我做不了。"
                    # 【资料】, as the panel is labelled. There is no 文件 panel: App.vue calls it
                    # 资料 / Materials, and 所有文件 / All files is a filter inside it. This is the
                    # one instruction guaranteed to reach a researcher who read measurements the
                    # record does not hold, and it sent them looking for a tab that is not there.
                    "在右侧【资料】里打开 "+files+"，点“导入为观测数据”，核对列，再点“保存观测数据”。"
                    "存进去之后，它们会以实测的身份出现在后面的评估和报告里，并盖过模型预测。"
                    if zh else
                    "\n\nThe measured numbers used above are not in the research record yet -- importing "
                    "observations is your own action, not something I can do. Open "+files+" in the Materials "
                    "panel, choose \"Import as observations\", check the column mapping, then save. Once saved "
                    "they appear as measurements in later evaluations and reports, and take precedence over "
                    "the model's predictions.")
                progress("answer.measurements_unsaved",{"files":unsaved,
                    "reason":"The turn read a results table that is not imported, so the analysis rests on numbers the record does not hold."})
            # A measured HC50 below the measured MIC. The answer may be an honest reading of
            # the numbers and still leave the researcher believing there is something to
            # take forward, because the comparison between two candidates reads as a choice.
            inverted=measured_window_is_inverted(current,pending_answer)
            if inverted:
                from amp.bench.translation_risk import inverted_window_lines
                pending_answer=pending_answer.rstrip()+"\n\n"+inverted_window_lines(
                    inverted,_chat_is_zh(current.get("messages",[])))
                progress("answer.window_inverted",{"candidates":[f["candidate_id"] for f in inverted],
                    "reason":"Measured HC50 sits below the measured MIC, and the answer discussed the candidate without saying so."})
            anchored=a_yield_figure_needs_its_anchor_named(current,pending_answer,task_id,self.store,thread_id)
            if anchored:
                zh=_chat_is_zh(current.get("messages",[]))
                pending_answer=pending_answer.rstrip()+(
                    "\n\n这一轮保存的构建评审不预测表达产量，所以上面的 mg/L 数字是文献锚点，不是这份评审算出来的。"
                    "拿它做预算前请核对那个锚点用的是哪条肽、哪个宿主、多大罐——同类肽之间的实际产量可以差十倍以上。"
                    if zh else
                    "\n\nThe construct review saved in this turn does not predict expression yield, so any mg/L figure "
                    "above is a literature anchor rather than something this review computed. Before budgeting from it, "
                    "check which peptide, host and scale that anchor came from: reported titres within one class differ "
                    "by more than tenfold.")
                progress("answer.yield_anchor_noted",{"construct":anchored,
                    "reason":"The answer states a titre and the saved construct review blocks yield prediction."})
            pending_answer=without_a_closing_offer(pending_answer,lambda:progress(
                "answer.offer_removed",{"reason":"The closing line offered more work instead of ending on the "
                                                 "result; it was dropped."}))
            if pending_answer.strip():
                # A concurrent stop wins: the store rejects publication once
                # inactive, and finish() likewise leaves that terminal state.
                self.store.answer(thread_id,task_id,pending_answer,"completed")
        def active():
            return self.store.active(task_id)
        config['_active']=active
        config['_progress']=progress
        config['_bounded_turn']=True
        # A refused ask_researcher is rewritten from scratch by the model, and the
        # rewrite drops fields the first attempt had. A live turn wrote a 480-character
        # decision_context naming both precedent coatings, their log reductions and the
        # two lead candidates; the call was refused for something else entirely -- the
        # plan carried no links to the saved results -- and the accepted retry carried
        # no decision_context at all. The card lost its context, and since the chat
        # message above a question card IS the decision_context, the turn published no
        # prose either: the researcher got a bare menu after sixteen candidates had been
        # generated and evaluated. So keep what a refused attempt wrote, and put it back
        # when the retry asks the same question with the field left empty. A field the
        # refusal itself complained about is never restored, or the repair would re-earn
        # the same refusal.
        refused_questions=[]
        clarification_refusal=None
        invalid_card_options = {}
        def restore_refused_question_fields(args):
            asked=" ".join(str(args.get("question") or "").casefold().split())
            if not asked:return args,[]
            for earlier,message in reversed(refused_questions):
                if " ".join(str(earlier.get("question") or "").casefold().split())!=asked:continue
                repaired=dict(args); restored=[]
                for field in ("decision_context","recommendation","why_it_matters","options","design_brief"):
                    if repaired.get(field) or not earlier.get(field) or field in message:continue
                    repaired[field]=earlier[field]; restored.append(field)
                return (repaired,restored) if restored else (args,[])
            return args,[]

        def invoke(name,args):
            nonlocal saved_report, updated_plan, claim_review_attempts, review_unavailable_count, execution_step
            nonlocal clarification_refusal
            if not active():
                raise Cancelled()
            if remaining_seconds(config) <= 0:
                raise TurnLimit("turn_deadline", "total time limit")
            if (clarification_refusal and name=="ask_researcher" and isinstance(args,dict)
                    and args.get("question_kind","clarification")=="clarification"):
                # Both the model and the delivery check can try the same blocked card.
                # A save in between must allow the ordinary guards to run again.
                if ClarificationLimitReached.applies(self.store.snapshot(thread_id,compact=True)):
                    return dict(clarification_refusal)
                clarification_refusal=None
            key = call_key(name, args) if name in MUTATING_TOOLS else None
            if key and (ancestors or config.get("_reply_budget_recovered")):
                current = self.store.snapshot(thread_id)
                if config.get("_reply_budget_recovered"):
                    prior.update(committed_calls(self.store, thread_id, [task_id], current))
                versions = saved_versions(current, [task_id, *ancestors])
                committed = prior.get(key)
                if committed and all(versions.get(row["id"]) == row for row in committed):
                    progress("tool.reused", {"name": name, "saved_versions": committed})
                    return {"reused": True, "saved_versions": committed,
                            "note": "Only the listed versions are confirmed saved. Check for outstanding work and preserve any review requirement."}
            progress("tool.started",{"name":name,"arguments":redacted(args),
                                     **({"call_key":key} if key else {})})
            tools_used.add(name)
            try:
                normalized=tools.normalize_arguments(name,args)
                if normalized!=args:progress("tool.arguments_normalized",{"name":name,"detail":"Echoed read-only fields, known aliases and report section notes normalized before validation."})
                args=normalized
                tools.validate_arguments(name,args)
                if turn_steps.withheld_tools([name], execution_step):
                    current=self.store.snapshot(thread_id)
                    question=turn_steps.checkpoint(self.store,thread_id,task_id,current,execution_step)
                    if question:
                        answer(saved_work_reply(current,task_id) or question["why"])
                        raise AwaitingResearcher()
                    raise ValueError("This tool belongs to a later step. Finish and explain the current step, then ask the next consequential question. Do not execute the whole project in this turn.")
                if name=="ask_researcher":
                    args,restored=restore_refused_question_fields(args)
                    if restored:
                        progress("tool.arguments_normalized",{"name":name,"detail":
                            "Restored from the refused attempt at this same question, which the rewrite dropped: "
                            +", ".join(restored)})
                if name in protected_tools:
                    return {"error":"This is a retry of an unfinished report, not a new scientific request. Reuse the saved results below; no generation or evaluation was run.",
                            "saved_results":recovery['saved_results'],"draft_to_reuse":recovery['arguments'],
                            "next_action":"Read missing details, update the plan with existing result IDs, correct the draft and save it. A new user message can request a changed batch or analysis."}
                if name == "ask_researcher" and any(d["task_id"]==task_id and d["status"] in {"failed","pending"} for d in self.store.snapshot(thread_id).get("deliveries",[])):
                    raise ValueError("Finish recovery of the already-requested document before asking an unrelated next question. For a new document use create_document without any ID. If recovery cannot finish, report the save failure rather than asking the researcher to repeat authorization.")
                if name == "ask_researcher":
                    # This used to refuse the question until the plan listed every saved result,
                    # and refusing a question does not tidy a plan -- it removes the researcher.
                    # A live turn asked 更保守的低溶血下一批, generated and screened the batch,
                    # tried to come back and ask, was refused here, and so went on to a
                    # formulation review and a saved handoff nobody had asked for. It tried
                    # again five minutes later and was refused again, for the results it had
                    # produced in the meantime.
                    #
                    # The gap is bookkeeping and the loop already knows how to close it, so
                    # close it and let the question through. Whether the results are linked is
                    # worth a repair; it is not worth the only moment the researcher gets to
                    # steer the work.
                    if unlinked_outputs(self.store.snapshot(thread_id),task_id):
                        linked=link_orphan_outputs(self.store,thread_id,self.store.snapshot(thread_id),task_id)
                        if linked:
                            progress("plan.results_linked",{"items":linked,
                                "reason":"Attached to the running work item so the question could be put."})
                # Set for every tool, not only the document ones: the read below is reached
                # by every call, and scoping it to this branch made it a NameError on the
                # first prepare_candidates of any turn -- 19 tests, and the same mistake
                # this function already carries a comment about for `recovery`.
                cleared_review=None
                if name in {"create_document","update_document","save_document","assemble_research_report"}:
                    current_snapshot=self.store.snapshot(thread_id)
                    current_plan=current_snapshot.get("plan") or {}
                    if current_plan and current_plan.get("delivery_task_id")!=task_id:
                        raise ValueError("Refresh update_research_plan for THIS request before saving. Set required_outputs explicitly: formulation and illustrated_report for a complete formulation/report request; add interactive_map when requested. Use [] for an ordinary note. Keep unrelated future work planned and existing result IDs. This updates progress; it does not ask user permission.")
                    if name=="assemble_research_report":
                        args=tools.resolve_report_inputs(args)
                        # A selection basis the endpoint model cannot support no longer refuses
                        # the report; it comes back as a section to carry at the top of it.
                        unsupported_notice=tools.validate_report_dependencies(**args)
                        if unsupported_notice and isinstance(args.get("sections"),list):
                            args["sections"]=[unsupported_notice]+list(args["sections"])
                            tools.validate_arguments(name,args)
                        from studio.reports import assemble_report
                        assemble_report(self.store,thread_id,task_id,**args,validate_only=True)
                        if args.get("artifact_id"):tools._document_base(args["artifact_id"])
                    # Review substantive model-authored text before publication.
                    # Keep deterministic tool-validation failures cheap; an
                    # ordinary save will be rejected by the existing contract.
                    ordinary_report_blocked=name!="assemble_research_report" and "illustrated_report" in current_plan.get("required_outputs",[])
                    from studio.claim_review import requires_claim_review, review_context, review_claims, correct_report_claims, review_draft, known_reference_ids
                    if self.reviews_claims and not ordinary_report_blocked and requires_claim_review(name,args):
                        import hashlib
                        known_refs=known_reference_ids(current_snapshot)
                        # One invalid tool parameter must not burn a science-review
                        # attempt. Exact checked drafts reuse their review receipt.
                        for correction in range(3):
                            progress("report.draft",{"name":name,"arguments":redacted(args)})
                            context=review_context(self.store,thread_id,name,args)
                            signature=hashlib.sha256(json.dumps(context,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
                            review=report_reviews.get(signature)
                            if review is None:
                                review=review_claims(context,config)
                                report_reviews[signature]=review
                                claim_review_attempts+=1
                            if not active():raise Cancelled()
                            progress("quality.review",review)
                            if review['status']=='pass':
                                # Carried back with the result. Every other way out of this loop
                                # tells the model what happened -- an unavailable returns
                                # quality_review, a revise returns it with the findings -- and a
                                # pass returned nothing, so a turn had no evidence its check had
                                # run. Retrying a turn whose earlier attempt HAD failed its
                                # review, the model kept the old disclaimer: a report whose
                                # review passed in 88.7 s was published saying "this save
                                # returned no evidence review conclusion, treat the numbers and
                                # citations as still to be verified". Telling a researcher that
                                # checked numbers are unchecked teaches them to stop reading the
                                # sentence that matters when it is true.
                                cleared_review={"status":"pass","scope":review.get("scope") or "",
                                    "say":"The automated claim-consistency check ran on this draft and returned "
                                          "no findings; you may say it passed that check. It is not experimental "
                                          "validation and does not turn a prediction into a measurement, so do "
                                          "not call the document verified -- and do not tell the researcher the "
                                          "check did not run."}
                                break
                            if review['status']=='unavailable':
                                # Transient provider failure is not a scientific
                                # rejection. A review that exceeds its deadline
                                # returns nothing at all, so repeating the identical
                                # expensive call mostly buys a second timeout and ten
                                # more minutes of the researcher's wait. Ask for the
                                # same check once with less hidden reasoning instead,
                                # and stop after that rather than pairing up another
                                # full attempt. No new research runs either way.
                                report_reviews.pop(signature,None)
                                review_unavailable_count+=1
                                from studio.claim_review import review_can_retry, retry_unavailable_review
                                if review_can_retry(review):
                                    review=retry_unavailable_review(review,context,config,progress)
                                    progress("quality.review",review)
                                if review['status']=='unavailable':
                                    # The same trade the findings case below already makes,
                                    # for the other way a check ends without a verdict. Two
                                    # of this deployment's thirty-eight failed turns died
                                    # here with the draft finished and the reviewer timed
                                    # out at 300 seconds. The document is saved carrying a
                                    # section that says the check could not run, recorded as
                                    # review_required rather than saved -- not published as
                                    # checked, which is the rule that matters, but present
                                    # and readable. A reviewer whose answer was unusable
                                    # rather than absent still stops: that says something
                                    # about this draft, not about the network.
                                    from studio.claim_review import _the_check_never_answered, check_could_not_run_section
                                    saved_unchecked=None
                                    if _the_check_never_answered(review) and isinstance(args.get("sections"),list):
                                        notice=check_could_not_run_section(review,
                                            bool(re.search(r"[\u4e00-\u9fff]",json.dumps(args,ensure_ascii=False))))
                                        flagged={**args,"sections":[notice]+list(args["sections"])}
                                        tools.validate_arguments(name,flagged)
                                        progress("quality.review_unavailable",{"failure_kind":review.get("failure_kind"),
                                            "elapsed_seconds":review.get("elapsed_seconds"),
                                            "note":"Saving the draft for review rather than withholding it over a check that never answered."})
                                        saved_unchecked=tools.call(name,flagged,requires_review=True)
                                    if saved_unchecked is not None:
                                        progress("tool.completed",{"name":name,"summary":_tool_summary(name,saved_unchecked,zh)})
                                        return {**saved_unchecked,"requires_review":True,"quality_review":review,
                                                "next_action":"The document is saved and recorded as needing review: the pre-publication evidence check did not run, and a section at the top of the document says so. Tell the researcher it is there and that it has not been checked, and do not describe it as checked."}
                                    raise EvidenceReviewStopped("The report check is temporarily unavailable. Your candidate results and draft are saved in the task record; retry will reuse them.")
                                report_reviews[signature]=review
                                if review['status']=='pass':
                                    cleared_review={"status":"pass","scope":review.get("scope") or "",
                                        "say":"The automated claim-consistency check ran on this draft and returned "
                                              "no findings; you may say it passed that check. It is not experimental "
                                              "validation and does not turn a prediction into a measurement, so do "
                                              "not call the document verified -- and do not tell the researcher the "
                                              "check did not run."}
                                    break
                            revised=correct_report_claims(args,review.get('findings',[]),known_refs=known_refs)
                            if revised is not None:
                                args=revised
                                tools.validate_arguments(name,args)
                                progress("report.draft",{"name":name,"arguments":redacted(args),"review_pending":True})
                            if revised is not None and correction<2:
                                progress("agent.commentary",{"text":"正在修正报告中标出的具体表述，保留已有分析结果。" if re.search(r"[\u4e00-\u9fff]",str(args.get('title',''))) else "Correcting the flagged report passages while preserving the saved analyses."})
                                continue
                            if claim_review_attempts>=6:
                                # Withholding the report entirely was the wrong trade. One run spent
                                # eight minutes searching, reading and drafting, could not get the
                                # draft past the check, and delivered nothing -- while the researcher,
                                # who reads every turn, was perfectly able to judge a flagged sentence
                                # themselves. What they cannot judge is a document they never receive.
                                #
                                # So it is saved carrying the objections, and recorded as
                                # review_required rather than saved: not published as checked, which
                                # is the rule that matters, but present and readable.
                                from studio.claim_review import unresolved_findings_section, review_draft
                                # Filtered against the draft actually being saved: a
                                # correction applied in a later round leaves its objection
                                # on the record while the sentence is already gone.
                                notice=unresolved_findings_section(review.get('findings',[]),
                                                                   bool(re.search(r"[\u4e00-\u9fff]",json.dumps(args,ensure_ascii=False))),
                                                                   present_in=review_draft(args))
                                if notice and isinstance(args.get("sections"),list):
                                    flagged={**args,"sections":[notice]+list(args["sections"])}
                                    tools.validate_arguments(name,flagged)
                                    progress("quality.review_unresolved",{"findings":notice["content"].count("\n- "),
                                        "note":"Saving the draft for review rather than withholding it."})
                                    saved=tools.call(name,flagged,requires_review=True)
                                    progress("tool.completed",{"name":name,"summary":_tool_summary(name,saved,zh)})
                                    return {**saved,"requires_review":True,"quality_review":review,
                                            "next_action":"The document is saved and recorded as needing review, with the unresolved passages listed at the top of it. Tell the researcher it is there, name how many passages did not clear and what they concern, and do not describe it as checked."}
                                raise EvidenceReviewStopped("The draft still has unresolved evidence claims after bounded corrections. Saved analyses remain available; the exact draft and findings are retained for recovery.")
                            progress("tool.failed",{"name":name,"error":"A report passage needs correction.","guidance":True})
                            from studio.claim_review import every_mention_of_flagged_candidates
                            elsewhere=every_mention_of_flagged_candidates(args,review.get('findings',[]))
                            if elsewhere:
                                progress("report.candidate_mentions",{"remaining":elsewhere})
                            return {**({"the_same_candidate_also_appears_here":elsewhere,
                                        "fix_every_one_of_them_in_this_pass":"The review quotes one passage at a time; correcting only that one brings the next back on the following round. A live report spent six review rounds and 467 seconds being told the same candidate was not in the retained set."} if elsewhere else {}),
                                    "error":"Correct only the flagged report passages, then save the same report.","quality_review":review,
                                    "draft_to_reuse":args,"next_action":"Keep these exact arguments and linked outputs. Apply only the stated corrections. You may cite a source, document or candidate ID that is already real elsewhere in this research even if this draft has not cited it yet; you may never invent a new one. If no real evidence actually supports a flagged claim, the always-available fix is to remove or soften that specific claim (mark it open/unverified) instead of asserting it; that never requires a new citation. Do not rewrite unaffected sections, run a new search, regenerate the whole document, or ask the researcher to fix software parameters."}
                        else:
                            return {"error":"Report review could not complete; retry the same draft once.","draft_to_reuse":args}
                # One span per tool call, under the turn's. Opening it here rather than
                # inside StudioTools keeps the timing honest: this is where the turn waits.
                from runtime import telemetry as _telemetry
                with _telemetry.tool_call(name,thread_id=thread_id,task_id=task_id):
                    result=tools.call(name,args)
                execution_step=turn_steps.scope_for(self.store.snapshot(thread_id),task_id)
                if cleared_review and isinstance(result,dict):
                    result={**result,"quality_review":cleared_review}
                # A generator that returns nothing is not a constraint problem, and
                # loosening the constraints cannot fix it. One run asked for candidates
                # ten times over eleven minutes -- widening the length window, dropping
                # the charge bin, changing the hydrophobicity -- while every call came
                # back "no candidates passing the basic checks", and between them it
                # kept asking the researcher which limit to relax. Nothing counted
                # those: the tool had succeeded each time, so no refusal was recorded.
                if name=="prepare_candidates":
                    status=result.get("status")
                    # The guard below says relaxing the constraints will not help, which is
                    # right for a generator that drew and produced nothing and exactly
                    # WRONG for a constraint set nothing could satisfy. Those arrive as
                    # their own statuses now, and each needs the opposite advice, so each
                    # gets its own counter and its own sentence. Collapsed into the one
                    # below, an impossible set would have been reported as a broken
                    # generator and the researcher told that their requirements were fine.
                    if status=="constraints_unsupported":
                        # Front-loaded on purpose: this message is truncated where it is
                        # stored and shown, and the instruction that matters most -- do not
                        # pass off a freely drawn batch as a constrained one -- was the part
                        # being cut off.
                        raise ResearchProgressStopped(
                            "Constrained generation is unavailable on this machine and "
                            "nothing was generated. Do NOT substitute a freely drawn batch "
                            "as if it had honoured the stated constraints. The installed "
                            "generator has no constrained-decoding entry point, which is a "
                            "software installation to fix: retrying will not change it and "
                            "neither will relaxing anything. Saved work remains available; "
                            "report what is still possible without generation.")
                    if status in {"unsatisfiable","no_admissible_candidates"}:
                        impossible_sets.append(result.get("requested_constraints") or {})
                        if len(impossible_sets)>=3:
                            distinct=len({json.dumps(c,sort_keys=True) for c in impossible_sets})
                            raise ResearchProgressStopped(
                                "The stated design constraints could not be satisfied "
                                +str(len(impossible_sets))+" times running, under "
                                +str(distinct)+" different sets. Ask the researcher which "
                                "requirement to drop, quoting the sets that failed; do not "
                                "guess at another one. Unlike a generator that produces "
                                "nothing, this IS the constraints: nothing was drawn, so no "
                                "candidate was rejected and nothing is wrong with the "
                                "generator. Saved work remains available.")
                    elif status=="prepared":
                        impossible_sets.clear()
                    if status=="no_candidates":
                        empty_batches.append(args.get("constraints") or {})
                        if len(empty_batches)>=3:
                            raise ResearchProgressStopped(
                                "The generator returned no candidates "+str(len(empty_batches))+" times running, under "
                                +str(len({json.dumps(c,sort_keys=True) for c in empty_batches}))+" different constraint settings. That is the generator "
                                "not producing, not the constraints being too tight, so relaxing them further will not "
                                "help and neither will asking the researcher which limit to drop. Saved work remains "
                                "available. Report that generation is unavailable and what is still possible without it.")
                    elif status=="prepared":
                        empty_batches.clear()
                if name=="update_research_plan" and result.get("unchanged"):
                    key=json.dumps({k:v for k,v in args.items() if k not in {"version","item_id"}},sort_keys=True,ensure_ascii=False)
                    stalled_calls[key]=stalled_calls.get(key,0)+1
                    if stalled_calls[key]>=3:
                        raise ResearchProgressStopped("The agent repeated an unchanged plan three times without progressing. Saved results and the plan remain available. Resume with a concrete action or a revised direction; no scientific stage is locked.")
                else:
                    stalled_calls.clear()
                if name in {"create_document","update_document","save_document","assemble_research_report"}:
                    saved_report=not result.get("requires_review", False)
                if name == "update_research_plan" and not result.get("error"):
                    updated_plan=True
                progress("tool.completed",{"name":name,"summary":_tool_summary(name,result,zh)})
                if continuation and name=="update_research_plan" and completed_answer:
                    saved=self.store.snapshot(thread_id)
                    current_work=[w for w in (saved.get("plan") or {}).get("work_items",[]) if w.get("scope","current_request")=="current_request"]
                    if saved_report and not any(w["status"] in {"in_progress","waiting_for_user"} for w in current_work) and not missing_declared_outputs(saved) and not unlinked_outputs(saved,task_id) and not pending_input_needs(saved,task_id) and not any(d["task_id"]==task_id and d["status"] in {"failed","pending"} for d in saved.get("deliveries",[])) and not any(q["status"]=="pending" for q in saved.get("questions",[])):
                        # The receipt exists so a pre-save "still working" answer is never
                        # recycled as a delivery notice. It was never meant to displace a
                        # real one. A live turn was asked whether the preservative would
                        # destroy the peptides, searched, read ten papers, ran the
                        # formulation review, saved a plan -- and the researcher's entire
                        # reply was "已保存可编辑交接稿", because the receipt won. An answer
                        # that cites the document just saved was necessarily written after
                        # the save, which is the one thing the receipt guards against, so
                        # that answer is published and the receipt's own facts -- the
                        # not-validated caveat, the open checks, what is needed next --
                        # follow it.
                        report_id=delivered_report_id(saved,task_id)
                        if report_id and report_id in completed_answer:
                            # Stripped before the receipt is appended, or the offer would
                            # sit in the middle and the trailing check would miss it.
                            answer(without_a_closing_offer(completed_answer)
                                   +(report_delivery_reply(saved,task_id,include_link=False) or ""),True)
                        else:
                            answer(report_delivery_reply(saved,task_id) or completed_answer,True)
                        raise ResearchComplete()
                if name=="ask_researcher" and result.get("awaiting_user"):
                    # The durable question owns its explanation; do not reuse
                    # an earlier provisional answer from the provider.
                    answer(result.get("decision_context") or result["why"])
                    raise AwaitingResearcher()
                return result
            except (Cancelled,AwaitingResearcher,ResearchComplete,EvidenceReviewStopped,ResearchProgressStopped):
                raise
            except Exception as exc:
                message=_safe_error(exc)
                progress("tool.failed",{"name":name,"error":message,
                                        "guidance":_error_is_guidance(exc)})
                if name=="ask_researcher":
                    refused_questions.append((args,message))
                    if isinstance(exc,ClarificationLimitReached):
                        clarification_refusal={"error":message,"reason":"clarification_limit",
                            "stop_retrying":"Keep unanswered clarifications open. Do not retry them before a new result is saved."}
                        return dict(clarification_refusal)
                # Same tool, same refusal, repeatedly: re-sending it cannot start
                # working. Say so once it is clearly a loop, so the remaining turn
                # goes into a different approach or into telling the researcher.
                repeated_refusals[(name,message)]=repeated_refusals.get((name,message),0)+1
                seen=repeated_refusals[(name,message)]
                # Named refusal_hint, not recovery. Assigning `recovery` here made it a
                # local of invoke for the whole function, so the report-recovery state bound
                # outside became unreachable and the protected-tool branch above raised
                # UnboundLocalError on exactly the retry it exists to handle.
                refusal_hint=tools.recovery_info(name,args)
                if seen>=REPEATED_REFUSAL_LIMIT:
                    refusal_hint={**refusal_hint,"stop_retrying":
                        f"This exact call has now been refused {seen} times for the same reason. Do not send it again. "
                        "Either take a different action that satisfies the stated requirement, or stop and tell the "
                        "researcher plainly what is blocked and what you need from them."}
                return {"error":message, **refusal_hint}
        try:
            # Resolve once per task, including retries and queued work. Changing
            # a browser preference must never change a turn already in progress.
            with self.store.connect(True) as db:
                task = self.store.require(db, "tasks", task_id, thread_id)
                config["model"] = permitted_model(task["model"], config)
                bind_source(config)
                named_endpoint = _bound_endpoint(config, config["model"])
                if named_endpoint is not None:
                    # The Codex bridge only understands the primary Responses connection.
                    config["engine"] = "compatible"
                config["allow_model_fallback"] = False
                config["reasoning_effort"] = task["reasoning_effort"] or selected_effort(None, config)
                reasoning_effort(config)  # Validate the immutable task setting before I/O.
                db.execute("UPDATE tasks SET model=?,reasoning_effort=? WHERE id=?", (config["model"], config["reasoning_effort"], task_id))
            if named_endpoint is None and not config["api_key"] and not self.engine_factory:
                raise RuntimeError("No language model is connected. Configure AEGIS_LLM_API_KEY on the server and restart. Files and documents remain available.")
            if self.engine_factory:
                runner=self.engine_factory()
            elif config["engine"]=="codex":
                from studio.codex import CodexEngine
                runner=CodexEngine()
            else:
                runner=CompatibleEngine()
            with self._lock:
                self._controls[task_id]=runner
            progress("engine.started",{"engine":config["engine"],"model":config["model"],"requested_reasoning_effort":reasoning_effort(config)})
            # A generic completion review follows the agent's OWN current plan,
            # never a hard-coded scientific stage graph. Brief questions without
            # a plan update are unaffected; user interruption still wins.
            for continuation in range(3):
                snapshot=self.store.snapshot(thread_id)
                # Small, traceable previews make interrupted turns resumable
                # without forcing a repeat of every candidate tool read.
                snapshot["analysis_previews"]=tools.saved_analysis_previews()
                if recovery:
                    snapshot['recoverable_report_draft']=recovery
                messages=context_messages(snapshot)
                if ancestors:
                    messages.append({"role":"system","content":
                        "Retry of the same user message. Keep its scope and decisions. Resume only the unfinished part. "
                        "Do not repeat committed work. Read saved objects by ID as needed. A stale, unconfirmed or "
                        "review-required save is not a verified delivery. Give a concise answer or one complete next call. "
                        "Versions present at restart: " + json.dumps(list(resumed_versions.values()))})
                if execution_step:
                    messages.append({"role":"system","content":turn_steps.instruction(execution_step)})
                if continuation and completed_answer:
                    # Preserve the review context without exposing a draft in
                    # the conversation, reconnect snapshots or event replay.
                    messages.append({"role":"system","content":
                        "Unpublished draft from this same turn (not a message the researcher saw):\n"
                        + completed_answer + "\nRevise or replace this draft to answer the actual latest user message. "
                        "Return one self-contained final answer; do not apologize for or quote unpublished drafts."})
                for note in carry_forward:
                    messages.append({"role":"system","content":note})
                if continuation:
                    # Name the gap, do not point at a field to go and look up. A live
                    # turn was told to "inspect missing_declared_outputs", read the
                    # report it had saved on an earlier turn, updated the plan three
                    # times, never re-saved, and the turn was failed for an
                    # illustrated_report that already existed in the thread.
                    messages.append({"role":"system","content":"Visible work needing reconciliation: "+json.dumps({
                        "outputs_you_declared_but_have_not_saved_this_turn":missing_declared_outputs(snapshot),
                        "deliverables_the_researcher_agreed_to":execution_step["outputs"] if execution_step else agreed_deliverables(snapshot),
                        "documents_already_saved_in_this_research":[{"id":a["id"],"title":a["title"]} for a in snapshot.get("artifacts",[])][-3:],
                        "unlinked_saved_results":unlinked_outputs(snapshot,task_id),
                        "unpresented_user_inputs":pending_input_needs(snapshot,task_id),
                        # This one held a turn open and was never named. A researcher
                        # deferred the choice, the turn did the literature work anyway
                        # and linked four results, and its single work item -- "确定敷料
                        # 中抗菌肽的使用方式" -- stayed in_progress because the choice it
                        # describes is the one they had just declined to make. The loop
                        # failed the turn for it while telling the model to go and check
                        # five other things, all of which were fine.
                        "work_items_still_open_for_this_request":[
                            {"id":w.get("id"),"title":w.get("title"),"status":w.get("status")}
                            for w in (snapshot.get("plan") or {}).get("work_items",[])
                            if w.get("status") in {"in_progress","waiting_for_user"}
                            and w.get("scope","current_request")=="current_request"]},ensure_ascii=False)
                        +". An item in work_items_still_open_for_this_request holds this response open. If its work is done, mark it completed. If it is waiting on an answer the researcher has already declined to give, it is not this request's work any more: mark it deferred, or move it to scope=ongoing, and say in its note what would reopen it. Do not leave it in_progress to mean 'not finished' -- that is what fails the turn."
                        +". Anything in deliverables_the_researcher_agreed_to that has not been produced is still owed: put it in required_outputs and produce it, or tell the researcher plainly which part you are not doing and why. A document saved on an EARLIER turn does not satisfy an output you declared for THIS one: either update that document now with update_document so it reflects this turn, or, if this turn genuinely does not change it, drop that entry from required_outputs in update_research_plan and say in your answer that the existing document still stands UNCHANGED from the earlier turn. Taking that route means you did not touch it, so do not write that you updated it, revised it, or wrote anything into it -- a live turn dropped the entry and then told the researcher the change had been written into the document, which was false. Claim an update only when you actually called update_document on this turn. Do not leave it declared and unsaved. Update the plan with actual result_ids/statuses without regenerating or re-saving existing results. A saved report does not erase a question that needs the user's input. Defer only if this choice does not affect this request; explain why. Future ongoing work may remain open."})
                    messages.append({"role":"system","content":"Completion review: inspect missing_declared_outputs and document_delivery_receipts first. Finish missing declared outputs with their actual tools. illustrated_report requires assemble_research_report with saved analyses and maps; if ordinary saving was rejected for this reason, use the assembler rather than create_document. A failed or pending save is an unfinished delivery even when the plan says completed. Recover a new document with create_document(title, content), without a plan ID or a prior read. For an existing document update, read the actual document; preserve concurrent edits. Finish already-requested saving and return the real link before considering other work. The ongoing research plan may also show work in progress or a consequential question waiting without presenting it. Respect the latest request: if it is a narrower question, answer that question and mark unrelated work as planned rather than advancing it. Continue the already-authorized request now. Retrieve missing saved analysis details; do not ask the user to paste an existing sequence file. Update the plan to reflect work actually done. If dependent work needs the researcher's choice, invoke ask_researcher with concrete alternatives and tradeoffs. Do not finish with an offer to do work already requested. If the remaining work is outside this request or truly blocked, record that explicitly in the plan and explain the concrete limit. Do not generate candidates against the user's latest restriction."})
                if recovery and recovery['explicit_retry']:
                    messages.append({"role":"system","content":"Resume the interrupted REPORT, not the original intake workflow. The saved draft and linked results in recoverable_report_draft are the recovery target. Reconcile stale plan checkboxes with those real outputs. Preserve that candidate panel; do not substitute a batch from another cancelled retry. Read existing sources as needed, preserve their same-document context, correct concrete claims, save the draft, and present any consequential missing researcher input. Unconfirmed assumptions remain proposals. No new generation, evaluation or duplicate formulation is needed to repair report delivery."})
                # The orchestrator decides the menu, not the model. protected_tools has
                # scoped it this way for the recovery case all along; this extends the same
                # mechanism to the scope the researcher approved, which is the boundary six
                # reports were about. A tool that is not offered cannot be argued with.
                # What the menu may hold, not what the brief promised. Those are two questions
                # and reading the promise as the permission froze a run for ten turns: the
                # first round's brief went on withholding review_formulation long after the
                # round it released had been delivered, while the stage tracker named 制剂方案
                # as the next step in every one of those turns.
                from studio.pipeline import (tools_for_this_turn, why_those_tools_are_not_here,
                                             outputs_on_the_menu)
                approved_scope=outputs_on_the_menu(snapshot,task_id)
                offered,withheld=tools_for_this_turn(
                    [s['name'] for s in TOOL_SPECS if s['name'] not in protected_tools],
                    approved_scope)
                specs=[s for s in TOOL_SPECS if s['name'] in offered]
                step_withheld=turn_steps.withheld_tools([s["name"] for s in specs],execution_step)
                specs=[s for s in specs if s["name"] not in step_withheld]
                if withheld:
                    note=why_those_tools_are_not_here(
                        withheld,approved_scope,_chat_is_zh(snapshot.get("messages",[])))
                    if note and not any(m.get("content")==note for m in messages):
                        messages.append({"role":"system","content":note})
                        progress("tools.scoped",{"withheld":withheld,
                            "reason":"Not in the deliverables the researcher approved."})
                if introduction_messages(snapshot) is not None:
                    specs=[]
                runner.run(messages,specs,invoke,answer,progress,active,config)
                if not active():
                    raise Cancelled()
                fresh=self.store.snapshot(thread_id)
                from studio.document_receipts import unsaved_document_claim
                unsaved_claim=unsaved_document_claim(fresh,task_id,pending_answer,ancestors)
                if not unsaved_claim and execution_step and turn_steps.checkpoint(self.store,thread_id,task_id,fresh,execution_step):
                    if not pending_answer:
                        answer(saved_work_reply(fresh,task_id) or ("这一步的结果已保存。" if zh else "This step's results are saved."))
                    raise AwaitingResearcher()
                touched_plan=updated_plan
                unfinished=any(w["status"] in {"in_progress","waiting_for_user"} and w.get("scope","current_request")=="current_request" for w in (fresh.get("plan") or {}).get("work_items",[]))
                failed_deliveries=[d for d in fresh.get("deliveries",[]) if d["task_id"]==task_id and d["status"] in {"failed","pending"}]
                missing_outputs=missing_declared_outputs(fresh) if (fresh.get("plan") or {}).get("delivery_task_id")==task_id else []
                declared=(fresh.get("plan") or {}).get("required_outputs", []) if (fresh.get("plan") or {}).get("delivery_task_id")==task_id else []
                delivered_report="illustrated_report" in declared and not missing_outputs
                unlinked=unlinked_outputs(fresh,task_id) if touched_plan else []
                # Last pass: a saved result nobody linked is a bookkeeping gap. Close it
                # here rather than failing a request whose work is already on file.
                if unlinked and continuation==2:
                    unlinked=link_orphan_outputs(self.store,thread_id,fresh,task_id)
                    if not unlinked:
                        fresh=self.store.snapshot(thread_id)
                        progress("agent.commentary",{"text":
                            "已把这一轮保存的结果挂到工作计划上。" if _chat_is_zh(fresh.get("messages",[]))
                            else "Linked this request's saved results to its work plan."})
                # Work whose only remaining step is a choice the researcher declined is
                # not this request's work any more. Failing the turn for it loses an
                # answer and four saved sources over a status field.
                if unfinished and continuation==2:
                    parked=park_work_blocked_by_a_declined_choice(self.store,thread_id,fresh,task_id)
                    if parked:
                        fresh=self.store.snapshot(thread_id)
                        unfinished=any(w["status"] in {"in_progress","waiting_for_user"} and w.get("scope","current_request")=="current_request" for w in (fresh.get("plan") or {}).get("work_items",[]))
                        progress("plan.work_parked",{"items":parked,"reason":"Waiting on a choice that was put back to the software."})
                # And work that says it waits on the researcher when no question is open
                # for them. waiting_for_user is a claim about a person; the questions say
                # whether it is true, and a stale one costs the researcher the whole turn.
                if unfinished and continuation==2:
                    parked=park_work_waiting_on_nobody(self.store,thread_id,fresh,task_id)
                    if parked:
                        fresh=self.store.snapshot(thread_id)
                        unfinished=any(w["status"] in {"in_progress","waiting_for_user"} and w.get("scope","current_request")=="current_request" for w in (fresh.get("plan") or {}).get("work_items",[]))
                        progress("plan.work_parked",{"items":parked,"reason":"Marked as waiting for the researcher with no question open."})
                # If the agent records a consequential question but forgets to
                # ask it, publish that exact authored question, not a guessed one.
                # Deciding for the researcher and asking again reworded are both
                # blocked now. Saying something and stopping was the exit left.
                # Every gate above this line looks at one action. None of them can
                # see a whole stage of the design go missing, which is how a
                # formulation review went uncalled through the turn it was built
                # for with all of them satisfied. This one looks at the procedure.
                from studio.pipeline import (gaps_behind_a_handoff, ended_without_a_next_step,
                                             a_handoff_naming_a_route_the_work_left_behind)
                pipeline_events=self.store.events(thread_id,limit=400)
                empty_direction=(turn_steps.incomplete_instruction(fresh,execution_step)
                                 or took_a_direction_without_doing_anything(fresh,pending_answer,tools_used)
                                 or asked_in_prose_instead_of_on_a_card(fresh,pending_answer,tools_used,task_id)
                                 or waiting_on_the_researcher_with_nothing_to_answer(fresh,task_id)
                                 or deferring_a_choice_must_not_cost_the_turn(fresh,task_id)
                                 or an_approved_batch_was_not_run(fresh,task_id,tools_used)
                                 or a_batch_nobody_chose_from(fresh,task_id,tools_used)
                                 or a_researcher_edit_was_not_addressed(fresh,task_id,tools_used)
                                 or (offered_instead_of_finishing(pending_answer) if tools_used else None)
                                 or gaps_behind_a_handoff(fresh,pipeline_events)
                                 or a_handoff_naming_a_route_the_work_left_behind(fresh)
                                 or ended_without_a_next_step(fresh,pending_answer,tools_used,pipeline_events))
                needs=pending_input_needs(fresh,task_id)
                could_not_present=[]
                while not failed_deliveries and not missing_outputs and not unlinked and needs:
                    need=needs[0]
                    # An independent review may require another pass. Reuse
                    # only the rejection of the same, unchanged display fields.
                    card_key = (need["id"], json.dumps(need.get("options", []), sort_keys=True))
                    if card_key in invalid_card_options:
                        could_not_present.append((need, invalid_card_options[card_key]))
                        needs = needs[1:]
                        continue
                    result=invoke("ask_researcher",{k:v for k,v in {
                        "input_id":need["id"],"question":need["question"],
                        "why_it_matters":need["why_it_matters"],"options":need.get("options",[]),
                        "question_kind":need.get("question_kind","clarification"),
                        "recommendation":need.get("recommendation",""),
                        # Never empty. The message above a card IS its decision_context,
                        # and when the loop sent "" the researcher got a bare progress
                        # line instead of what the turn had just done -- three times in
                        # browser testing. A saved report speaks first, then what this
                        # turn saved, then where the research stands; all read off state.
                        # What the turn actually wrote comes first, minus any preamble
                        # that just repeats the card's own options. Only when there is
                        # nothing usable does the receipt or the stage line stand in: a
                        # clarification always took the stand-in, so a turn that had
                        # searched and had something to say published "3 of 11 stages"
                        # over its own card.
                        "decision_context":(_context_without_the_card(pending_answer,need.get("options"))
                                            or _loop_context(fresh,task_id)),
                        "design_brief":need.get("design_brief"),
                    }.items() if v is not None})
                    if result.get("reason")=="clarification_limit" and need.get("question_kind","clarification")=="clarification":
                        # One cap covers every clarification, never a decision. Keep the
                        # durable needs open and still present an eligible decision card.
                        capped=[n for n in needs if n.get("question_kind","clarification")=="clarification"]
                        could_not_present.extend((n,result["error"]) for n in capped)
                        needs=[n for n in needs if n.get("question_kind","clarification")!="clarification"]
                        continue
                    elif (result.get("error") and str(need["id"]).startswith("stage:")
                          and presentation_issue(result["error"])["code"] == "option_too_long"):
                        # The model cannot rewrite a server-authored card. Keep
                        # the validation failure and show it once, unchanged.
                        invalid_card_options[card_key] = result["error"]
                        could_not_present.append((need, result["error"]))
                        needs = needs[1:]
                        continue
                    elif result.get("error") and continuation==2:
                        # Other refusals can be repairable. Keep their normal retry policy.
                        could_not_present.append((need,result["error"]))
                        needs=needs[1:]
                    break
                if empty_direction and continuation<2:
                    progress("agent.commentary",{"text":"这一轮还没有可支撑该方向的工作，正在补上。" if _chat_is_zh(fresh.get("messages",[])) else "Adding the work behind that direction before finishing.",
                        "reason":empty_direction,"continuation":continuation+1})
                    messages_note=empty_direction
                elif empty_direction:
                    messages_note=None
                    progress("delivery.direction_without_work",{"note":empty_direction})
                else:
                    messages_note=None
                if not unsaved_claim and not failed_deliveries and not missing_outputs and not unlinked and not needs and not (empty_direction and continuation<2) and (not touched_plan or not unfinished):
                    if delivered_report and not pending_answer.strip():
                        reply=report_delivery_reply(fresh,task_id)
                        if reply:answer(reply,True)
                    break
                if continuation == 2:
                    # A plan item, delivery receipt or recorded question did not
                    # reconcile after three passes. The draft answer is deliberately
                    # NOT published here: when work is still outstanding it is usually
                    # the answer itself that overclaims completion, which is exactly
                    # what this gate exists to catch. Name the outstanding items
                    # instead, so the researcher and the retry both know what is
                    # missing rather than reading one generic sentence.
                    outstanding=[]
                    if unsaved_claim:outstanding.append("the claimed document update was not saved")
                    if missing_outputs:outstanding.append("promised outputs not saved: "+", ".join(missing_outputs))
                    if failed_deliveries:outstanding.append(str(len(failed_deliveries))+" document delivery receipt(s) not completed")
                    if unlinked:outstanding.append("plan work items without linked results: "+", ".join(str(u) for u in unlinked[:4]))
                    if needs:outstanding.append("a recorded question was never presented: "+" ".join(str(needs[0].get("question","")).split())[:120])
                    if unfinished:outstanding.append("work items still marked in progress for this request")
                    self.store.finish(thread_id,task_id,"failed",
                        "Research delivery needs attention — "+("; ".join(outstanding) if outstanding else "a promised result, plan update or user question is still outstanding")
                        +". Saved results and any published answer are preserved; retry resumes them.")
                    return
                if continuation<2:
                    if unsaved_claim:
                        carry_forward.append(unsaved_claim)
                        progress("delivery.unverified_document_save",{"reason":unsaved_claim})
                    if messages_note:
                        carry_forward.append(messages_note)
                    progress("agent.commentary",{"text":
                        "正在收尾前核对剩下的研究工作和决策。" if _chat_is_zh(self.store.snapshot(thread_id).get("messages",[]))
                        else "Checking the remaining research work and decisions before wrapping up."})
            # A question the loop could not put on a card is asked in the answer instead.
            # Losing it is what failing the turn used to do, along with the work.
            if could_not_present:
                zh=_chat_is_zh(self.store.snapshot(thread_id).get("messages",[]))
                lines=["以下问题仍未决定。你可以直接回复，也可以暂时留空。" if zh else
                       "Open questions remain. You can reply here or leave them undecided."]
                for need,error in could_not_present:
                    progress("delivery.question_not_presented",
                             {"input_id":need["id"],"question":need["question"],"error":error})
                    asked=" ".join(str(need["question"]).split())
                    why=" ".join(str(need.get("why_it_matters") or "").split())
                    if why:
                        asked+=f"（{why}）" if zh else f" ({why})"
                    lines.append("- "+asked)
                pending_answer=(pending_answer.rstrip()+"\n\n"+"\n".join(lines)).strip()
            publish_answer(scientific_review=True)
            # A premise the turn is working from, that nobody confirmed, belongs in
            # the visible plan and not only inside a paragraph. Recorded after the
            # answer is published, against the text actually published, and never
            # allowed to fail a turn whose work is already saved.
            try:
                recorded=record_unresolved_choice(self.store,thread_id,self.store.snapshot(thread_id),task_id,pending_answer)
                if recorded:progress("plan.premise_recorded",{"assumptions":recorded})
            except Exception:
                pass
            self.store.finish(thread_id,task_id)
        except AwaitingResearcher:
            # The text that goes out with a question card is `decision_context` -- the
            # evidence the researcher reads before choosing -- and it used to be the one
            # answer in this system that nothing checked. In a live thread both turns that
            # ended on a question published without a single quality.review event, and the
            # researcher chose their lead candidate out of one of them: "AMP-5ca4ef-012 在
            # AMP 概率（0.782）和两亲性指标上领先", third of sixteen on the only
            # amphipathicity number the batch holds. The three turns that ended normally
            # were all reviewed. It cannot fail the turn, though: the question is already
            # saved, and losing the answer would cost the researcher the decision with it.
            _reviewed_answer()
            self.store.finish(thread_id,task_id,"waiting")
        except ResearchComplete:
            # Same path, same reason: what is published here is the completion summary,
            # provider prose whenever the delivery receipt does not replace it.
            _reviewed_answer()
            self.store.finish(thread_id,task_id)
        except (Cancelled,Conflict):
            if active():
                self.store.finish(thread_id,task_id,"cancelled")
        except Exception as exc:
            self.store.finish(thread_id,task_id,"failed",_safe_error(exc))
        finally:
            self._what_this_run_broke(thread_id,task_id)
            with self._lock:
                self._controls.pop(task_id,None)

    def _what_this_run_broke(self, thread_id, task_id):
        """Check the run just finished against what has to be true of a whole run.

        The invariants were written for a test suite over five committed traces, which makes
        them a thing that was true once. Here they are what the server asks of itself, every
        turn, over the run as it actually went -- the same reduction and the same predicates,
        so the harness and the server cannot disagree.

        It records; it does not refuse. Every one of these has a repair already: the route a
        handoff cannot decide, the formulation a tool will not build, the declared output the
        delivery check catches. What was missing is that nobody counted them, so the scan that
        found ten runs with formulation before anyone chose had to be run by hand over a
        database. Now each one says so when it happens.

        Never allowed to affect the turn. It runs in the finally of a turn that has already
        ended, including one that failed, and a broken check here must not be the reason a
        researcher's work is lost.
        """
        try:
            from studio import trajectory
            broken=trajectory.check(trajectory.record_of(self.store,thread_id))
            for name,findings in broken.items():
                # record_after_the_turn, not emit: emit refuses once the task has stopped,
                # which is right for progress and wrong for a finding about a turn that has
                # already ended. The first version of this used emit and wrote nothing at all.
                self.store.record_after_the_turn(thread_id,task_id,"trajectory.violation",
                                {"invariant":name,"findings":findings[:3],
                                 "note":"What has to be true of a whole run, and was not. "
                                        "See backend/studio/trajectory.py for what this one is."})
        except Exception:
            pass


def _error_is_guidance(exc) -> bool:
    """Our own guards, or the step breaking.

    A researcher reading the trace saw "step did not succeed" for both, and most of what
    they saw was the first kind: over this deployment's events, 533 failures of which 235
    were followed by the same tool completing and a further ~85 were a guard saying do this
    other thing first, which the agent then did. Four were a tool actually breaking.

    The distinction already existed at the raise site -- _safe_error passes our own
    exceptions through verbatim because their text is an instruction the agent can act on,
    and replaces anything else with a sentence about retrying. It just never reached the
    event, so the interface was left to guess from the message, and there are 130 distinct
    messages to guess from.
    """
    return isinstance(exc, (ValueError, KeyError, RuntimeError, Conflict))


# One of our own refusals is an instruction the model is expected to read and act on.
# A 400-character cap sat here for every one of them -- and only on them: every other
# branch below returns a fixed sentence of its own, so the cap that looked like a bound on
# untrusted error text was in fact applied to nothing but our own instructions. Measured
# on the two live databases the day this split was made, 32% of guard refusals in
# production and 47% in dev reached the model cut off, most of them mid-word.
#
# The worst case is also the most actionable one. A refusal carrying auto-repair notes AND
# a numbered problem list runs to ~2,400 characters, of which the notes alone are ~970, so
# the model received the notes and not one of the three numbered problems. It then did the
# only thing the readable part asked -- those notes end "leave them in deliverables on the
# next attempt as well" -- re-sent the same call three times, and that turn spent 196
# seconds to deliver 8 refusals and no work.
#
# The limit kept here sits above the longest refusal the guards can compose, so no
# authored instruction is cut, and remains a bound on a guard that quotes an argument back.
GUIDANCE_LIMIT = 6000


def _safe_error(exc):
    if isinstance(exc, _SelectedModelTimeout):
        return str(exc)
    if isinstance(exc,ModuleNotFoundError):
        return "A required local scientific dependency is missing: "+str(exc.name)+". Install the project's scientific requirements before retrying this analysis."
    if _error_is_guidance(exc):
        text=str(exc)
        # A cut instruction cannot be acted on. If one is long enough to need cutting
        # anyway -- a guard quoting a large argument back -- say that it was cut, rather
        # than ending mid-sentence and leaving the model to treat the fragment as the
        # whole requirement.
        return text if len(text)<=GUIDANCE_LIMIT else (
            text[:GUIDANCE_LIMIT]+"\n\n[This message was longer than the limit and was cut here. "
            "Act on what you have read; do not assume the requirement ends where the text does.]")
    if isinstance(exc,httpx.TimeoutException):
        return "The model or tool connection timed out. Your work is saved; you can retry."
    if isinstance(exc,httpx.HTTPError):
        return "The model connection failed. Check the provider address and network, then retry."
    return "This step did not finish. Your work is saved. Retry; check the server logs if the problem persists."


# What counts as an answer pointing at a saved map without naming a candidate. The turn that
# put the repair here said "我已经把可打开的参考骨架图给你了" -- a map named in words, with the
# link nowhere. Kept as one definition so a test cannot drift from the rule it checks.
POINTS_AT_A_MAP = re.compile(
    r"(序列|构建|质粒|载体|骨架|表达)\s*(图|地图)|图谱|构建预览"
    r"|sequence map|plasmid map|vector map|construct preview|backbone map",
    re.I)


def _tool_summary(name,result,zh=False):
    def t(a,b):
        return a if zh else b
    def short_title(value):
        title=" ".join(str(value or "").split())
        return title if len(title)<=72 else title[:69].rsplit(" ",1)[0]+"…"
    if name=="search_sequence_references":
        return t(f"找到 {len(result.get('records', []))} 条公开序列参考", f"Found {len(result.get('records', []))} public sequence references")
    if name=="import_sequence_reference":
        return t("原始参考已载入 · 图谱就绪", "Original reference loaded · map ready")
    if name=="open_sequence_map":
        return t("交互式序列图谱已就绪", "Interactive sequence map ready")
    if name=="ask_researcher":
        return t("等待你的选择，研究内容已保存。", "Waiting for your choice. Your research is saved.")
    if name=="evaluate_candidates":
        return t(f"已评估 {len(result.get('summary',[]))} 个候选 · 完整档案已保存", f"Evaluated {len(result.get('summary',[]))} candidates · full dossiers saved")
    if name=="design_expression_insert":
        if result.get("attachment_id"):
            return t(f"已设计并自校验 {result.get('host_organism','')} 插入序列 · 构建已保存", f"Designed and self-verified {result.get('host_organism','')} insert · construct saved").replace("  "," ")
        return result.get("error", t("插入序列设计未完成", "Insert design did not complete"))
    if name=="update_research_plan":
        return t("研究计划已更新", "Research plan updated")
    if name in {"preview_construct","review_formulation"}:
        return result.get("summary", t("审阅结果已保存", "Review saved"))
    if name in {"assemble_research_report","save_document","create_document","update_document"} and result.get("requires_review"):
        return t("更新草稿已保存待审阅 · 原文已保留", "Updated draft saved for review · original preserved")
    if name=="assemble_research_report":
        return t("图文研究文档已保存", "Illustrated research document saved")
    if name=="prepare_candidates":
        if not result.get("attachment_id"):
            return result.get("reason", t("未生成候选文件。", "No candidate file was produced."))
        evaluated=len(result.get("evaluation",{}).get("summary",[]))
        return t(f"{result.get('count',0)} 个本地候选提案", f"{result.get('count',0)} local candidate proposals")+(t(f" · {evaluated} 项候选评估已保存", f" · {evaluated} candidate evaluations saved") if evaluated else t(" · 文件已保存", " · file saved"))
    if name=="search_evidence":
        retrieval=result.get("retrieval") or {}
        query=short_title(result.get("query"))
        label={"hybrid":t("语料库 · 语义+关键词","Corpus · semantic + keyword"), "semantic":t("语料库 · 语义","Corpus · semantic"), "lexical":t("语料库 · 关键词","Corpus · keyword")}.get(retrieval.get("retrieval_policy"))
        if label:
            return f"{label} · "+t(f"{len(result.get('sources',[]))} 篇文档", f"{len(result.get('sources',[]))} documents") + (t(" · 语义检索服务不可用"," · semantic service unavailable") if retrieval.get("status")=="degraded" else "") + (" · "+query if query else "")
        return t(f"找到 {len(result.get('sources',[]))} 条相关来源", f"Found {len(result.get('sources',[]))} relevant sources")+(" · "+query if query else "")
    if name=="search_papers_online":
        provider="PubMed" if result.get("provider")=="pubmed" else "Europe PMC"
        query=short_title(result.get("query"))
        if result.get("status") in {"unavailable","disabled","error"}:
            return result.get("note", t("在线文献检索当前不可用", "Online literature search is unavailable"))
        return f"{provider} · "+t(f"检索到 {len(result.get('sources',[]))} 篇论文", f"{len(result.get('sources',[]))} papers retrieved")+(" · "+query if query else "")
    if name=="read_paper_full_text":
        if result.get("coverage")=="full_text_excerpts":
            passages=result.get("record",{}).get("focused_reading",{}).get("passages",[])
            title=short_title(result.get("title"))
            return t(f"已读取 {len(passages)} 段", f"Read {len(passages)} passages")+(" · "+title if title else t(" · 来源已保存", " · sources saved"))
        return t("全文片段不可用 · 保留原有来源", "Full-text passages unavailable · existing source retained")
    if name=="read_source":
        title=short_title(result.get("title"))
        return t("已读取来源","Read source")+(" · "+title if title else t(" · 已保存证据"," · saved evidence"))
    if name=="read_research_item":
        section=result.get("section") or ("summary" if "summary" in result else result.get("kind","research"))
        if result.get("candidate_id"):
            return t("已读取 ","Read ")+str(result["candidate_id"])+" · "+str(section).replace("_"," ")
        rows=result.get("candidates") or (result.get("summary") if isinstance(result.get("summary"),list) else None)
        if rows is not None:
            return t(f"已读取 {len(rows)} 个已保存候选 · ", f"Read {len(rows)} saved candidates · ")+str(section).replace("_"," ")
        return t("已读取 ","Read ")+short_title(result.get("title") or str(section).replace("_"," "))
    if name in {"save_document","create_document","update_document"}:
        return t("文档已保存 · 版本 ","Document saved · Version ")+str(result.get("version",1))
    if name=="propose_decision":
        return t("建议已备好供你审阅","Suggestion prepared for your review")
    return t("已读取完成，正在核对研究内容。","Read complete. Reviewing the research context.")
