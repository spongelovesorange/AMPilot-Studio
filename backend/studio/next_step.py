"""What this research needs next, and what to ask for so it can happen.

The stage list says what is missing. It never said what to do about it, so a researcher read
a grey dot and had no way to act on it, and a stage that needed something from them -- a
number to screen against -- stayed grey for ever while nobody asked. Across 25 real threads
the screen ran twice.

Three things from the clarification literature shape this:

  Detection is decoupled from execution. Whether something is missing is computed from what
  the research holds, never from the model noticing mid-turn. This codebase already learned
  that lesson: a formulation review tool went uncalled through the exact turn it was built
  for, with every gate satisfied.

  A question is asked only when the answer changes what happens next. With three candidates
  a screen changes nothing -- all three are going to be looked at -- so asking for a
  threshold would spend a round-trip to reorder a list the researcher can read at a glance.

  The question has to be answerable. "What is your MIC threshold?" is unanswerable by someone
  who has never run one, which is most of the people this is for. So every option carries
  this batch's own distribution and says how many candidates would remain.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
import re


from studio.pipeline import BATCH_WORTH_SCREENING  # noqa: F401  (one definition, two users)
# What a card can show, read here so a builder sizes itself against the limit that will
# actually refuse it rather than against a number someone copied.
from studio.input_needs import CARD_LIMITS


def next_step(snapshot, pipeline=None, chinese: bool = True, store=None,
              thread_id: str = "") -> Optional[Dict[str, Any]]:
    """The one thing that would move this research forward, with how to start it.

    `store` is needed for the options: a snapshot item is metadata only, so the batch's own
    distribution has to be read from the saved evaluation. Without a store the step is still
    named, just without the numbers that make its question answerable.
    """
    from studio.pipeline import PHASES, STAGE_BY_KEY, stage_status
    stages = pipeline if pipeline is not None else stage_status(snapshot)
    order = [row["key"] for row in stages]
    open_rows = [row for row in stages
                 if row.get("applicable", True) and not row.get("done")
                 and STAGE_BY_KEY[row["key"]].actionable]
    # Forward, not earliest. A run that had generated, evaluated, screened, shortlisted, chosen a
    # production route and designed an expression construct was told its next step was 先例调研 --
    # the second stage -- because that was the first gap in the list. Going back to a literature
    # search is not what follows a construct preview. A gap behind the work is worth saying, but
    # it is not the next step, and calling it one is what kept the researcher from ever being
    # offered the thing that actually was next.
    # Over the stages someone can act on, not all of them. Testing conditions is marked
    # actionable=False -- it can never be offered as a next step -- and it is emitted
    # opportunistically during evaluation while sitting second-to-last in the order. So a run
    # that had it drove the frontier to index 10, which buried formulation and the production
    # route as "gaps behind the work" and left the handoff as the only thing ahead. A stage
    # nobody can act on should not be what decides where the work has got to.
    furthest = max((order.index(row["key"]) for row in stages
                    if row.get("done") and STAGE_BY_KEY[row["key"]].actionable), default=-1)
    ahead = [row for row in open_rows if order.index(row["key"]) > furthest]
    behind = [row for row in open_rows if order.index(row["key"]) < furthest]
    # The handoff is the end, not a step to take while the work is unfinished. A stage that
    # completes out of order drags the frontier past everything still open -- a researcher
    # chose a production route, which put production done at index 9, and 下一步 then read
    # 交接文档 with 使用环境 and 制剂方案 still empty behind it. They saw it as 进度条跳着走 and
    # 流程不清晰, and they were right: nothing was next except writing up work not yet done.
    #
    # So when the only thing ahead is the handoff, open stages in the frontier's own phase
    # come first, and they are not called gaps behind the work. They are the work. The phase
    # is what keeps this from pointing backwards: a run that reached a construct with no
    # literature search behind it has a real gap at 先例调研, and going back to it is still
    # not what follows a construct.
    if ahead and all(row["key"] == "handoff" for row in ahead):
        phases = [phase["key"] if isinstance(phase, dict) else phase for phase in PHASES]
        reached = STAGE_BY_KEY[order[furthest]].phase if furthest >= 0 else phases[0]
        same_phase = [row for row in behind
                      if phases.index(STAGE_BY_KEY[row["key"]].phase) >= phases.index(reached)]
        if same_phase:
            ahead, behind = same_phase, [row for row in behind if row not in same_phase]
    # A step the researcher has already released comes before one that has not started. They
    # chose 重组表达 and picked two candidates, and the next step read 制剂方案 -- the step
    # waiting on their decision was the one nobody had done, and it is the one that owes them
    # a plasmid map. open_because is set exactly when a decision has unblocked a stage whose
    # artifact does not exist yet.
    # Not before the stages it rests on. This ordering had its own idea of what may come next
    # and never read the preconditions table, so the two answered the same question differently:
    # a researcher opened with 希望走大肠杆菌重组表达, which released the production stage, and
    # 下一步 read 生产路线 with 候选收窄 open and nothing chosen -- the step production itself
    # waits for. A decision stated in the first sentence is a constraint, not progress, and
    # promoting the stage it releases over the stage it depends on is the same mistake the
    # assay card made. _REQUIRES is where the order lives; everything that orders stages reads
    # it.
    from studio.pipeline import _REQUIRES
    done_keys = {row["key"] for row in stages if row.get("done")}
    ready = [row for row in ahead
             if all(need in done_keys for need in _REQUIRES.get(row["key"], ()))]
    if ready:
        ahead = ready
    released = [row for row in ahead if row.get("open_because_zh")]
    if released:
        ahead = released + [row for row in ahead if row not in released]
    pending = ahead or behind
    if not pending:
        # Nothing actionable is left, and the research may have produced a great deal without ever
        # writing any of it down: one run generated, evaluated, shortlisted, chose a production
        # route and designed an expression construct, and ended with zero documents, because the
        # researcher had never said the word "report" so the handoff stage was out of scope. The
        # work then lives only in the conversation.
        #
        # The agent evaluation literature is explicit that an agent should not decide on its own
        # that a task is finished, so this does not write anything and does not announce
        # completion. It offers, once, and only when the state says there is something worth
        # keeping and nothing keeping it.
        return _offer_to_write_it_up(snapshot, stages, chinese)
    stage = pending[0]
    step: Dict[str, Any] = {
        "key": stage["key"],
        # Said plainly when the step being named is a gap behind the work rather than what comes
        # next, so "下一步" never again points backwards without saying that is what it is doing.
        **({"is_a_gap_behind_the_work": True,
            "gap_note_zh": "这一步在前面被跳过了，不是接下来要做的事",
            "gap_note_en": "this was skipped earlier; it is a gap, not what comes next"}
           if not ahead and behind else {}),
        "name": stage["name_zh"] if chinese else stage["name_en"],
        # What this step gives, or -- when a decision has already released it -- what it still
        # owes. 化学合成还是表达，以及它意味着什么 is the right line before they choose and the
        # wrong one after: by then the answer is 还差表达构建与质粒图.
        "gives": (stage.get("open_because_zh") if chinese else stage.get("open_because_en")) or
                 (stage["gives_zh"] if chinese else stage["gives_en"]),
        # Both, because the snapshot computes this once and a consumer may be writing in the
        # other language: an English answer was appended "**Next** is 场景与目标".
        "name_zh": stage["name_zh"], "name_en": stage["name_en"],
        "gives_zh": stage["gives_zh"], "gives_en": stage["gives_en"],
        "needs_the_researcher": False,
        # The call that closes it. A plan step that names a stage and leaves the act to be
        # guessed is where this run went wrong: the researcher had chosen 重组表达 and two
        # candidates, and the turn went to 制剂方案 instead of building the construct.
        **({"closed_by": _the_calls_that_close(stage, snapshot)} if stage.get("produced_by") else {}),
    }
    # Which stages carry a question of their own is declared once, in THE_STAGES_THAT_ASK,
    # and read here and by stage_questions. It used to be an if-chain here and a dict there --
    # two lists of the same fact, and the shortlist was missing from both. Only screening had
    # one at first, so the production route was decided for the researcher more than once
    # before they asked 化学合成还是重组这个问题呢; it is not a preference, it decides whether
    # the handoff is an order form or a construct.
    builder = THE_STAGES_THAT_ASK.get(stage["key"])
    if builder:
        question = builder(snapshot, chinese, store=store, thread_id=thread_id)
        if question:
            step.update(needs_the_researcher=True, **question)
    return step


def _the_calls_that_close(stage, snapshot) -> List[str]:
    """The tools that finish this stage, narrowed by anything already decided.

    The production stage has two shapes and the route says which: offering
    synthesis_order_form to a run whose researcher chose expression is asking it to guess
    again, which is the habit this whole field of the step is meant to break.
    """
    from studio.pipeline import _the_route_they_chose

    calls = list(stage.get("produced_by") or [])
    if stage["key"] != "production":
        return calls
    chosen = _the_route_they_chose(snapshot)
    if chosen in ("重组表达", "无细胞表达", "recombinant expression", "cell-free expression"):
        return [call for call in calls if call != "synthesis_order_form"]
    if chosen in ("化学合成", "chemical synthesis"):
        return [call for call in calls if call == "synthesis_order_form"]
    return calls


def stage_questions(snapshot, pipeline=None, chinese: bool = True, store=None,
                    thread_id: str = "") -> List[Dict[str, Any]]:
    """Every open stage that carries a question, not only the one named as next.

    next_step names one thing, which is right for a card in the interface and wrong for
    deciding what the run owes. A live run reached its handoff with the production route
    never entered; formulation was also open and sorts earlier, so next_step named that one
    and the route question -- already computed, already phrased -- was not owed by anything.

    Order follows the stages, so a need raised here is asked in the order the work goes.
    """
    from studio.pipeline import STAGE_BY_KEY, stage_status
    stages = pipeline if pipeline is not None else stage_status(snapshot)
    asked = THE_STAGES_THAT_ASK
    found: List[Dict[str, Any]] = []
    for row in stages:
        builder = asked.get(row["key"])
        if not builder or row.get("done") or not row.get("applicable", True):
            continue
        if not STAGE_BY_KEY[row["key"]].actionable:
            continue
        question = builder(snapshot, chinese, store=store, thread_id=thread_id)
        if question:
            found.append({"key": row["key"], "needs_the_researcher": True, **question})
    return found


def _latest_screening_profile(snapshot, store=None, thread_id: str = ""):
    """The batch's own distribution, read from the saved evaluation rather than the snapshot."""
    for item in reversed(snapshot.get("research_items") or []):
        if item.get("kind") != "evaluation":
            continue
        payload = item.get("payload")
        if not isinstance(payload, dict) and store is not None and thread_id:
            try:
                payload = store.item(thread_id, item["id"]).get("payload")
            except Exception:
                payload = None
        if not isinstance(payload, dict):
            return None
        from studio.screening import screening_profile
        try:
            return screening_profile(payload)
        except Exception:
            return None
    return None


def screening_question(snapshot, chinese: bool = True, store=None,
                       thread_id: str = "") -> Optional[Dict[str, Any]]:
    """The bar to screen against, asked with this batch's own numbers beside it.

    Every option says how many candidates would remain, because a threshold in the abstract
    is a number someone has to invent and a threshold next to "3 of 12 clear this" is a
    choice they can make.
    """
    profile = _latest_screening_profile(snapshot, store=store, thread_id=thread_id)
    if not profile:
        return None
    rows = profile.get("rows") or []
    if len(rows) < BATCH_WORTH_SCREENING:
        return None
    distribution = profile.get("selectivity_distribution") or {}
    mics = sorted(row["predicted_mic_um"] for row in rows
                  if isinstance(row.get("predicted_mic_um"), (int, float)))
    # Three bars at most, because three is what a card holds. One selectivity bar is offered
    # and the looser ones are named inside it, rather than each taking an option of its own:
    # a batch with candidates at every ratio produced five options against a card that takes
    # three, and ask_researcher refused it -- "Invalid tool arguments at options: maxItems=3,
    # got 5". That refusal cost a round-trip and then the model chose for itself which of the
    # server's computed bars to drop, so the researcher was shown a menu this run never
    # computed. The strictest bar that still leaves something is the informative one; the
    # looser ones are a sentence, and the free-text box takes any other number they want.
    options: List[Dict[str, str]] = []
    bars = [(ratio, distribution.get(f"at_or_above_{ratio}"))
            for ratio in (2, 5, 10) if distribution.get(f"at_or_above_{ratio}")]
    if bars:
        ratio, remaining = bars[-1]
        looser = "；".join(f"≥ {r} 留下 {n}/{len(rows)}" for r, n in bars[:-1]) if chinese else \
                 "; ".join(f">= {r} keeps {n} of {len(rows)}" for r, n in bars[:-1])
        also = ((f"更松的线：{looser}。" if chinese else f"Looser bars: {looser}. ") if looser else "")
        options.append({
            "label": (f"选择性指数 ≥ {ratio}" if chinese else f"Selectivity index >= {ratio}"),
            "description": (f"这批里 {remaining}/{len(rows)} 条达到。{also}选择性 = 预测 HC50 / 预测 MIC，"
                            "两边都是模型估计，能用来排序，不能当成安全性保证。"
                            if chinese else
                            f"{remaining} of {len(rows)} clear it. {also}Selectivity is predicted HC50 over "
                            "predicted MIC; both are model estimates, usable as an ordering and not as "
                            "a safety guarantee.")})
    if mics:
        # Rounded to what a person would type: "19.4114 uM" is a computed artefact, not a bar.
        cut = round(mics[max(len(mics) // 2 - 1, 0)], 1)
        remaining = sum(1 for value in mics if value <= cut)
        options.append({
            "label": (f"预测 MIC ≤ {cut:g} µM" if chinese else f"Predicted MIC <= {cut:g} uM"),
            "description": (f"这批预测 MIC 从 {round(mics[0],1):g} 到 {round(mics[-1],1):g} µM，这条线留下 {remaining}/{len(rows)} 条。"
                            "预测 MIC 换实验室就不可比，所以它是批内排序，不是绝对门槛。"
                            if chinese else
                            f"This batch runs {round(mics[0],1):g} to {round(mics[-1],1):g} uM; this line keeps {remaining} of "
                            f"{len(rows)}. A predicted MIC is not comparable between laboratories, so it "
                            "orders this batch rather than setting an absolute bar.")})
    options.append({
        "label": ("先不筛，我自己看全部" if chinese else "No filter -- show me all of them"),
        "description": (f"{len(rows)} 条全部保留，按表格自己挑。候选不多、或者你还不确定该卡在哪里时，这是合理的选择。"
                        if chinese else
                        f"Keep all {len(rows)} and choose from the table. A reasonable answer when the batch "
                        "is small, or when you do not yet know where the line should be.")})
    # A card takes two options at least. With neither a selectivity distribution nor a
    # predicted MIC there is only "no filter" left, and a one-option card is refused the same
    # way a five-option one is -- offering nothing to choose between is not a question.
    if len(options) < 2:
        return None
    return {
        "question": ("这批要按哪个指标筛一遍？下面每一项后面是这批的实际分布。"
                     if chinese else
                     "Which bar should this batch be screened against? Each option carries this batch's "
                     "own distribution."),
        # why_it_matters, because that is the field every consumer of a card reads. Under its
        # old name why_now it was built every time and read by nothing, so the one line saying
        # why the researcher is being stopped here never reached the card.
        "why_it_matters": ("你已经有了一批算过性质的候选，但还没有给过可以筛的硬指标，所以“计算筛选”这一步一直没法开始。"
                           "定下来之后，后面哪些候选进入合成和实验就有据可依，而不是凭印象挑。"
                           if chinese else
                           "There is a characterised batch and no stated bar to check it against, so the "
                           "screening step cannot start. With one on the record, which candidates go forward "
                           "rests on a stated criterion rather than an impression."),
        "options": options[:CARD_LIMITS["options"]],
    }


# What counts as "there is something worth keeping": a batch and its evaluation, plus at least one
# decision that cost the researcher something to make.
_WORTH_KEEPING = ("generation", "characterization")
_A_DECISION_WAS_MADE = ("shortlist", "production", "formulation")


def _offer_to_write_it_up(snapshot, stages, chinese):
    """Offer a handoff document when the work exists and no document does."""
    done = {row["key"] for row in stages if row.get("done")}
    if snapshot.get("artifacts"):
        return None
    if not set(_WORTH_KEEPING) <= done or not (set(_A_DECISION_WAS_MADE) & done):
        return None
    carried = [row["name_zh"] if chinese else row["name_en"]
               for row in stages if row.get("done")
               and row["key"] in _WORTH_KEEPING + _A_DECISION_WAS_MADE + ("assay_conditions", "environment")]
    return {
        "key": "handoff",
        "kind": "offer",
        "title_zh": "要不要把这一轮整理成一份能带走的文档",
        "title_en": "Shall I write this round up into something you can take away",
        "why_zh": ("这一轮已经做完了" + "、".join(carried) + "，但还没有任何文档保存下来——"
                   "现在这些只活在对话里。要的话我把候选、评估依据、已做的选择和测试条件整理成一份交接文档。"),
        "why_en": ("This round has " + ", ".join(carried) + " behind it and no document saved, so it "
                   "exists only in this conversation. I can put the candidates, what the evaluation "
                   "rested on, the choices made and the testing conditions into one handoff."),
        "waiting_on": "researcher",
        "not_a_completion_claim": ("An offer, not a verdict that the research is finished. Nothing is "
                                   "written unless the researcher asks for it."),
    }


def _chemistry_of_the_chosen(snapshot, store=None, thread_id: str = ""):
    """What the shortlisted candidates actually are, for a route question about them.

    Only the facts the evaluation already holds -- alphabet, chirality, cyclization,
    disulfides, modifications, length, charge. The sequence itself is retained locally and
    is not needed: a route is chosen on chemistry, not on the letters.
    """
    for item in reversed(snapshot.get("research_items") or []):
        if item.get("kind") != "evaluation":
            continue
        payload = item.get("payload")
        if not isinstance(payload, dict) and store is not None and thread_id:
            try:
                payload = store.item(thread_id, item["id"]).get("payload")
            except Exception:
                payload = None
        if not isinstance(payload, dict):
            return None
        lengths = [row.get("length") for row in payload.get("summary") or []
                   if isinstance(row.get("length"), int)]
        charges = [row.get("net_charge_at_ph_7_4") for row in payload.get("summary") or []
                   if isinstance(row.get("net_charge_at_ph_7_4"), (int, float))]
        chemistry = [(candidate.get("dossier") or {}).get("candidate_dossier", {}).get("candidate_chemistry") or {}
                     for candidate in payload.get("candidates") or []]
        if not lengths:
            return None
        return {
            # Which evaluation this reading came from. The route question is about a specific
            # set of candidates, so the need it raises has to be answerable once for that set
            # and re-askable when the set changes -- a second batch with different chemistry
            # is a different question, not the same one already answered.
            "about": item.get("id") or "",
            "count": len(lengths), "longest": max(lengths),
            "highest_charge": max(charges) if charges else None,
            "disulfides": any(entry.get("disulfide_bonds") for entry in chemistry),
            "modifications": any(entry.get("modifications") for entry in chemistry),
            "cyclic": any(entry.get("cyclization") not in ("", None, "linear") for entry in chemistry),
            "non_standard": any(entry.get("residue_alphabet") not in ("", None, "standard_amino_acids")
                                or entry.get("chirality") not in ("", None, "L_amino_acids")
                                for entry in chemistry),
        }
    return None


# The stages whose decision is the researcher's, each with the question that puts it to them.
# The authority field of the constraint schema, in the one place both readers look: a stage
# absent from here is one the run may do on its own. Adding a stage's question is adding a row.
THE_STAGES_THAT_ASK = {
    "screening": lambda *a, **k: screening_question(*a, **k),
    "shortlist": lambda *a, **k: shortlist_question(*a, **k),
    "production": lambda *a, **k: production_question(*a, **k),
}


def _the_evaluation_behind(snapshot):
    """The evaluation the shortlist would be drawn from, and its id."""
    for item in reversed(snapshot.get("research_items") or []):
        if item.get("kind") == "evaluation":
            return item
    return None


def shortlist_question(snapshot, chinese: bool = True, store=None,
                       thread_id: str = "") -> Optional[Dict[str, Any]]:
    """Which candidates go forward, asked as a card the run owns.

    The stage the repository already calls the one decision that costs the researcher money
    and weeks, and until now the only one of the consequential stages with no question of its
    own. Screening had one and production had one; the shortlist did not, so it was left to
    the model to ask if it thought of it. A researcher picked AMP-7e86dc-013 from the candidate
    table while the production-route card was the only thing open, and their choice was
    submitted as the answer to that -- the route was read as settled and the shortlist was not
    recorded at all. Both halves of that are fixed elsewhere; this is the missing half, which
    is that their choice had nowhere of its own to land.

    The default panel spans saved length and charge values. A ratio of two model
    predictions must not become an automatic synthesis recommendation. The options
    name candidates so an answer records a revisable selection, not just prose.
    """
    from studio.input_needs import researcher_chose_candidates
    # Settled is settled, the same way the route question stands down once it has an answer.
    if researcher_chose_candidates(snapshot):
        return None
    item = _the_evaluation_behind(snapshot)
    profile = _latest_screening_profile(snapshot, store=store, thread_id=thread_id)
    if not item or not profile:
        return None
    ranked = sorted((row for row in profile.get("rows") or [] if row.get("candidate_id")),
                    key=lambda row: (row.get("length") or 0, row.get("net_charge") or 0,
                                     row["candidate_id"]))
    if len(ranked) < BATCH_WORTH_SCREENING:
        return None

    def facts(row):
        parts = [f"{row['length']} aa" if row.get("length") else ""]
        if _finite_number(row.get("net_charge")):
            parts.append(("净电荷 %+.1f" if chinese else "net charge %+.1f") % row["net_charge"])
        if _finite_number(row.get("selectivity_index")):
            parts.append(("预测选择性 %.1f" if chinese else "predicted selectivity %.1f") % row["selectivity_index"])
        return " · ".join(part for part in parts if part)

    requested = 3
    for message in snapshot.get("messages") or []:
        if message.get("role") != "user":
            continue
        text = str(message.get("text") or "")
        matches = re.findall(r"\b(?:panel of|select|choose|keep exactly)\s+(two|three|[2-8])\b", text, re.I)
        matches += re.findall(r"(?:挑选|选取|选择|保留|选)\s*([两二三四五六七八2-8])\s*条", text)
        if matches:
            value = matches[-1].lower()
            requested = {"two": 2, "three": 3, "两": 2, "二": 2, "三": 3, "四": 4,
                         "五": 5, "六": 6, "七": 7, "八": 8}.get(value, int(value) if value.isdigit() else 3)
    count = min(requested, len(ranked))
    # Spread a comparison across directly computed length/charge; a model-derived
    # HC50/MIC ratio is not a defensible automatic synthesis recommendation.
    top = [ranked[round(i * (len(ranked) - 1) / (count - 1))] for i in range(count)]
    tail = lambda row: str(row["candidate_id"]).rsplit("-", 1)[-1]
    caveat = ("这是按长度和计算净电荷分散取样的对比组，不是按预测选择性排名。"
              "活性和低溶血都需要实测；你可以改选其他编号。"
              if chinese else
              "This is a contrast panel across length and calculated net charge, not a ranking "
              "by predicted selectivity. Activity and low hemolysis require measurements. "
              "You can choose different candidate IDs.")
    def the_panel_option(rows):
        """Name the panel in what the card can show, however many were asked for.

        One entry per candidate stops fitting: the researcher asks for a panel of five and
        the English description is 418 characters against a 360-character card, at eight it
        is 622, and the card is then refused -- so the stage that asks which candidates go
        forward cannot be asked at exactly the sizes a researcher asks for it by name. Above
        what fits, the panel names its candidates and the span it covers, which is what the
        per-candidate detail was there to show in the first place. It also joined English
        entries with a Chinese semicolon, which is the other half of writing one string for
        two readers.
        """
        head = ("往下走这 %d 条：" % len(rows)) if chinese else f"Take these {len(rows)} forward: "
        close = ("。适合想先比较一小组化学空间的时候。" if chinese else
                 ". Suits comparing a small set before committing to one.")
        detail = ("；" if chinese else "; ").join(
            (f"{row['candidate_id']}（{facts(row)}）" if chinese else f"{row['candidate_id']} ({facts(row)})")
            for row in rows)
        if len(head) + len(detail) + len(close) <= CARD_LIMITS["description"]:
            return head + detail + close
        lengths = [row["length"] for row in rows if row.get("length")]
        charges = [row["net_charge"] for row in rows if _finite_number(row.get("net_charge"))]
        span = []
        if lengths:
            span.append(("长度 %d–%d aa" if chinese else "%d-%d aa") % (min(lengths), max(lengths)))
        if charges:
            span.append(("净电荷 %+.1f 到 %+.1f" if chinese else "net charge %+.1f to %+.1f")
                        % (min(charges), max(charges)))
        covered = (("，覆盖 " + "、".join(span)) if chinese else (", spanning " + " and ".join(span))) if span else ""
        return head + ("、" if chinese else ", ").join(row["candidate_id"] for row in rows) + covered + close

    options = [
        {"label": " + ".join(tail(row) for row in top),
         "description": the_panel_option(top)},
        {"label": tail(top[0]),
         "description": (f"只往下走 {top[0]['candidate_id']}（{facts(top[0])}）。"
                         "最省样品和时间，代价是这一批里没有可比较的对照。"
                         if chinese else
                         f"Take only {top[0]['candidate_id']} ({facts(top[0])}). The least material "
                         "and time, at the cost of having nothing from this batch to compare it with.")},
        {"label": ("这批都先留着" if chinese else "Keep the whole batch for now"),
         "description": (f"不收窄，{len(ranked)} 条都留着。"
                         "适合还想先看制剂或实验条件再决定的时候；后面每一步都会更贵。"
                         if chinese else
                         f"Do not narrow: keep all {len(ranked)}. Reasonable while formulation or "
                         "testing conditions are still open; every later step costs more this way.")},
    ]
    if chinese:
        return {"question": "这一批里，哪几条往下走？",
                "asks_about": item.get("id") or "",
                "why_it_matters": "这是后面所有步骤的对象：制剂、生产路线和交接文档都是为你选中的这几条写的。"
                                  "订肽和做构建都按条计价，也按条花时间。",
                "options": options,
                "recommendation": ("先比较这 " + str(len(top)) + " 条：留住可比较的对照，同时把后面的工作"
                                   "收敛到一小组上。" + caveat)}
    return {"question": "Which of these go forward?",
            "asks_about": item.get("id") or "",
            "why_it_matters": "Everything after this is about the ones you pick: the formulation, the "
                              "production route and the handoff are written for them. Synthesis and "
                              "construction are both priced and timed per peptide.",
            "options": options,
            "recommendation": (f"Consider this {len(top)}-candidate panel: it keeps a comparison while narrowing the "
                               "later work to a small set. " + caveat)}


def _finite_number(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and value == value


def production_question(snapshot, chinese: bool = True, store=None,
                        thread_id: str = "") -> Optional[Dict[str, Any]]:
    """Synthesis or expression, asked with what these candidates make each route mean.

    Reported by a researcher as 化学合成还是重组这个问题呢: the route was decided for them,
    more than once, and the stage never carried a question at all -- only screening did, so
    the model picked and wrote it into the handoff. The route is not a preference. It
    changes what is ordered, what is built, how long it takes and what can be made at all,
    which by the proactive-agent criterion is exactly a question whose answer moves the
    downstream decision, unlike asking whether to carry on.

    The options carry this batch's own chemistry rather than a general comparison, the way
    the screening question carries its own distribution. Three facts decide most of it and
    all three are already computed: length, whether anything is outside what a ribosome can
    make, and how cationic these are. Nothing here predicts a yield.
    """
    # Settled is settled. The stage stays open until the construct or the order specification
    # exists -- that is what finishes it -- but the question that releases it has an answer,
    # and a step that goes on carrying one puts the card up again. A researcher got it twice
    # and said 什么鬼; making the stage wait for its artifact would have given it to them a
    # third time.
    from studio.pipeline import _the_route_they_chose
    if _the_route_they_chose(snapshot):
        return None
    facts = _chemistry_of_the_chosen(snapshot, store=store, thread_id=thread_id)
    if not facts:
        return None
    ribosome_cannot = facts["non_standard"] or facts["modifications"] or facts["cyclic"]
    longest, charge = facts["longest"], facts["highest_charge"]
    charged = isinstance(charge, (int, float)) and charge >= 6

    if chinese:
        synthesis = ("这批最长 %d aa、线性、标准 L 型氨基酸，属于固相合成的常规范围；拿到的是"
                     "成分明确的肽，不经过宿主。" % longest)
        if charged:
            synthesis += "净电荷最高 %+.1f，高阳离子肽在合成时更容易聚集，纯化收率要按这个预期。" % charge
        expression = ("不经过合成，适合更长、更复杂或需要克级以上用量的肽；对高阳离子 AMP 通常更划算。"
                      "代价是宿主：阳离子 AMP 对 E. coli 有毒、也会被宿主蛋白酶降解，所以要走融合"
                      "伴侣（如 His6-SUMO-TEV）再切下来，切口会留痕，成熟肽不是原始设计的精确 N 端。")
        if ribosome_cannot:
            expression = ("这批里有核糖体做不出来的部分（非标准残基、D 型、环化或翻译后修饰其中之一），"
                          "所以重组表达对这几条不成立。若要走表达，得先改设计。")
        options = [
            {"label": "化学合成", "description": synthesis},
            {"label": "重组表达（E. coli）", "description": expression},
            {"label": "先不定，两条都留着", "description":
                "交接稿把生产路线记成未定，后面的工作不假设任何一条。适合还要先看制剂或实验结果的时候。"},
        ]
        return {"question": "这几条的生产路线走化学合成还是重组表达？",
                **({"asks_about": facts["about"]} if facts["about"] else {}),
                "why_it_matters": "这决定的是订肽还是做构建：订购单和质粒图是两套完全不同的交接内容，"
                                  "周期、成本和能做出什么也不一样。",
                "options": options,
                "recommendation": ("先走化学合成：这批都在合成的常规范围内，拿到手最快，而且不引入切口痕迹；"
                                   "等用量上去或要改造再切到表达。" if not ribosome_cannot else
                                   "只能走化学合成：这批里有核糖体做不出来的部分。若你要的是表达路线，"
                                   "先说一声，我们把设计改成可表达的版本再来选。")}
    synthesis = ("Longest here is %d aa, linear, standard L-amino acids -- routine for solid-phase "
                 "synthesis, and it gives a defined peptide without going through a host." % longest)
    if charged:
        synthesis += (" Highest net charge is %+.1f; highly cationic peptides aggregate more readily "
                      "during synthesis, so expect that in the purification yield." % charge)
    # Written to fit the card. It did not: at 407 characters against the 360 the card
    # allows, this one string made the English production-route question impossible to
    # present, so every English run stopped before the route, the formulation and the
    # handoff. The Chinese branch above says the same things in 133 characters and was
    # never affected, which is why it went unseen. Keep it short enough to show; the
    # facts in it -- host toxicity, proteolysis, the fusion partner, the cleavage scar --
    # are the ones a researcher finds out late, so none of them comes out.
    expression = ("No synthesis step. It suits longer or more complex peptides and gram-scale "
                  "amounts, and is usually cheaper for highly cationic AMPs. The cost is the host: "
                  "cationic AMPs are toxic to E. coli and degraded by its proteases, hence the "
                  "fusion partner (His6-SUMO-TEV). Cleaving it off leaves a scar: the mature "
                  "peptide is not the N-terminus designed.")
    if ribosome_cannot:
        expression = ("Something in this set is outside what a ribosome makes -- a non-standard "
                      "residue, a D-amino acid, a cyclisation or a post-translational modification -- "
                      "so recombinant expression does not apply to these as designed.")
    return {"question": "Synthesis or recombinant expression for these?",
            **({"asks_about": facts["about"]} if facts["about"] else {}),
            "why_it_matters": "It decides whether the handoff is an order form or a construct: those "
                              "are different documents, different lead times and different limits on "
                              "what can be made at all.",
            "options": [
                {"label": "Chemical synthesis", "description": synthesis},
                {"label": "Recombinant expression (E. coli)", "description": expression},
                {"label": "Leave it open for now", "description":
                    "The handoff records the route as undecided and nothing downstream assumes one. "
                    "Reasonable while formulation or bench results are still outstanding."},
            ],
            "recommendation": ("Start with chemical synthesis: this set is within routine synthesis "
                               "range, it is the fastest to have in hand, and it introduces no cleavage "
                               "scar. Switch to expression when quantity or modification demands it."
                               if not ribosome_cannot else
                               "Chemical synthesis is the only route for this set as designed. If you "
                               "want expression, say so and we redesign for it before choosing.")}
