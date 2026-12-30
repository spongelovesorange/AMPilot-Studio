"""A confirmed project is delivered in bounded, reviewable turns.

The scope is fixed when a turn starts and saved as an event. Producing a result
cannot widen it. Later deliverables stay in the approved brief, not in this
turn's completion contract. This does not impose stages on ordinary questions.
"""
from __future__ import annotations

GROUPS = (
    ("computation", {"generation", "evaluation"}, "候选生成与计算评估", "candidate generation and evaluation"),
    ("formulation", {"formulation"}, "制剂方案", "formulation review"),
    ("production", {"interactive_map", "production_order"}, "生产方案", "production design"),
    ("report", {"illustrated_report"}, "交接报告", "handoff report"),
)


def scope_for(snapshot, task_id):
    return next((row for row in reversed(snapshot.get("execution_steps", []))
                 if row.get("task_id") == task_id), None)


def _group(outputs):
    return next((row for row in GROUPS if row[1] & set(outputs)), None)


def remaining(snapshot, approved):
    return {kind for kind in approved if not _on_file(snapshot, kind)}


def _on_file(snapshot, kind):
    from studio.pipeline import _OUTPUT_IS_ON_FILE
    if kind == "production_order":
        return any(row.get("kind") == "production_route" for row in snapshot.get("milestones", []))
    return kind in _OUTPUT_IS_ON_FILE and _OUTPUT_IS_ON_FILE[kind](snapshot, None)


def initialize(store, thread_id, task_id, snapshot):
    existing = scope_for(snapshot, task_id)
    if existing:
        return existing
    # A retry resumes its original step, including its saved outputs. It must
    # not silently become permission for the next phase.
    ancestors = store.retry_ancestors(thread_id, task_id)
    resumed = next((scope for parent in ancestors if (scope := scope_for(snapshot, parent))), None)
    if resumed:
        data = {k: v for k, v in resumed.items() if k != "task_id"}
    else:
        lineage = {task_id, *ancestors}
        message = next((m for m in reversed(snapshot.get("messages", []))
                        if m.get("task_id") in lineage and m.get("role") == "user"), {})
        question = next((q for q in snapshot.get("questions", [])
                         if q.get("status") == "answered" and message.get("id")
                         and q.get("payload", {}).get("source_message_id") == message["id"]), None)
        from studio.pipeline import outputs_the_researcher_approved, _the_route_they_chose, the_approved_round_is_delivered
        approved = outputs_the_researcher_approved(snapshot) or set()
        if (question and not approved
                and question.get("payload", {}).get("question_kind") == "clarification"
                and question.get("payload", {}).get("design_brief")):
            # A factual intake answer is not the first computational confirmation,
            # even when the model attached a provisional batch outline to its card.
            return None
        if not question:
            # A typed follow-up inside an unfinished approved project is still
            # one turn. It must not inherit every remaining project deliverable
            # merely because it did not arrive through a question card.
            if (not message or not approved
                    or not any(_on_file(snapshot, kind) for kind in approved)
                    or the_approved_round_is_delivered(snapshot, approved, not_by_task=task_id)):
                return None
            from studio.pipeline import outputs_on_the_menu
            menu = outputs_on_the_menu(snapshot, task_id)
            if menu == set():
                return None
            data = {"key": "choose_step", "outputs": sorted(
                (menu or {o for row in GROUPS for o in row[1]}) | {"production_order"}),
                "project_outputs": sorted(approved), "source_message_id": message["id"],
                "baseline": _output_versions(snapshot)}
            store.emit(thread_id, task_id, "turn.step_scope", data)
            return {**data, "task_id": task_id}
        if "illustrated_report" in approved and _the_route_they_chose(snapshot) in {"chemical synthesis", "化学合成"}:
            approved = (approved - {"interactive_map"}) | {"production_order"}
        pending = remaining(snapshot, approved)
        checkpoint = question.get("payload", {}).get("execution_step")
        original = outputs_the_researcher_approved(snapshot, include_later_choices=False)
        if not checkpoint and the_approved_round_is_delivered(snapshot, original, not_by_task=task_id):
            # New requests after the first brief choose their own next step.
            # Mentioning a later expression branch must not force the present
            # synthesis handoff into a plasmid-only turn.
            pending = set()
        if checkpoint:
            # A changed/free-text answer is not approval to execute this step.
            requested = (set(checkpoint["outputs"]) if question.get("response") == checkpoint["continue_label"]
                         else set())
            group = _group(requested)
        else:
            # A later scientific choice may revise an earlier stage. Old outputs
            # cannot decide that a request for replacements is a production turn.
            # Only the explicit execution checkpoint fixes a stage in advance.
            if not pending or any(_on_file(snapshot, kind) for kind in approved):
                # The first brief may have promised only the initial batch.
                # Later answers still release one piece of work, not the entire
                # remaining project. Let the requested tool select that piece.
                from studio.pipeline import outputs_on_the_menu
                menu = outputs_on_the_menu(snapshot, task_id)
                if menu == set():
                    return None
                data = {"key": "choose_step", "outputs": sorted((menu or {o for row in GROUPS for o in row[1]}) | {"production_order"}),
                        "project_outputs": sorted(approved), "question_id": question["id"]}
                data["baseline"] = _output_versions(snapshot)
                store.emit(thread_id, task_id, "turn.step_scope", data)
                return {**data, "task_id": task_id}
            group = _group(pending)
            requested = group[1] & pending if group else set()
        if not group and not checkpoint:
            return None
        data = {"key": group[0] if group else "review", "outputs": sorted(requested),
                "project_outputs": sorted(approved), "question_id": question["id"]}
        data["baseline"] = _output_versions(snapshot)
    store.emit(thread_id, task_id, "turn.step_scope", data)
    return {**data, "task_id": task_id}


def output_for_tool(name):
    from studio.pipeline import OUTPUT_OF_TOOL
    return OUTPUT_OF_TOOL.get(name) or {
        "update_document": "illustrated_report",
        "synthesis_order_form": "production_order",
    }.get(name)


def claim(store, thread_id, task_id, name):
    snapshot = store.snapshot(thread_id)
    scope = scope_for(snapshot, task_id)
    output = output_for_tool(name)
    if not scope or scope["key"] != "choose_step" or not output:
        return scope
    group = _group({output})
    data = {**scope, "key": group[0], "outputs": sorted(group[1] & (set(scope["outputs"]) | {output})),
            "project_outputs": sorted(set(scope["project_outputs"]) | {output})}
    # A generated batch includes an evaluation. An evaluation of existing input
    # does not promise or authorize a newly generated batch.
    if name == "evaluate_candidates":
        data["outputs"] = ["evaluation"]
    elif group[0] == "production":
        data["outputs"] = [output]
    data.pop("task_id", None)
    store.emit(thread_id, task_id, "turn.step_scope", data)
    return {**data, "task_id": task_id}


def withheld_tools(names, scope):
    if scope is None:
        return []
    return [name for name in names
            if output_for_tool(name) and output_for_tool(name) not in scope["outputs"]]


def instruction(scope):
    if scope["key"] == "choose_step":
        return ("STEP BOUNDARY FOR THIS CONFIRMATION: finish only the next requested piece of work. "
                "The first output tool fixes this turn's stage; other stages cannot run afterwards. "
                "Interpret its saved result and ask the next question. Keep later work as scope=ongoing; "
                "do not combine evaluation, formulation, production and reporting in this reply.")
    return ("STEP BOUNDARY FOR THIS CONFIRMATION: execute only "
            + (", ".join(scope["outputs"]) or "a review of the saved result, with no new outputs")
            + ". The project's approved outputs remain " + ", ".join(scope["project_outputs"])
            + ". They are not all owed in this response. Keep later work as scope=ongoing. "
              "Read and interpret this step's saved results, then ask the next consequential "
              "question with ask_researcher, or give a concise result so the application can "
              "offer the next step. Do not execute downstream stages or request the whole "
              "brief again. required_outputs must contain only this step. A new turn, not a "
              "completion-review continuation, opens the next step. Generation already saves "
              "its evaluation; do not run it twice. This boundary overrides broader delivery instructions.")


def _output_versions(snapshot):
    return {key: {str(row.get("id", index)): row.get("version", 1)
                  for index, row in enumerate(snapshot.get(key, []))}
            for key in ("research_items", "artifacts", "attachments", "milestones")}


def _new_outputs(snapshot, scope):
    if "baseline" not in scope:
        return snapshot
    fresh = dict(snapshot)
    for key, old in scope["baseline"].items():
        fresh[key] = [row for index, row in enumerate(snapshot.get(key, []))
                      if old.get(str(row.get("id", index))) != row.get("version", 1)]
    return fresh


def delivered(snapshot, scope):
    return bool(scope and scope["outputs"]) and all(
        _on_file(_new_outputs(snapshot, scope), kind) for kind in scope["outputs"])


def incomplete_instruction(snapshot, scope):
    """An imported reference map must not silently end a construct-design step."""
    if (not scope or scope["key"] in {"review", "choose_step"} or not scope["outputs"]
            or delivered(snapshot, scope)
            or any(q.get("status") == "pending" for q in snapshot.get("questions", []))):
        return None
    missing = sorted(remaining(_new_outputs(snapshot, scope), scope["outputs"]))
    return ("The current approved step has not delivered: " + ", ".join(missing)
            + ". An imported reference backbone is not a candidate-specific construct. "
              "Finish only this step with the actual output tools if its inputs are settled. "
              "If candidate selection or another consequential input is still open, present "
              "that choice using ask_researcher, with concrete alternatives and tradeoffs. "
              "Do not just announce a next step in prose, silently adopt a candidate, or "
              "start later stages. If the output cannot be produced, explain the concrete "
              "blocker and offer a viable next choice.")


def checkpoint(store, thread_id, task_id, snapshot, scope):
    """Use a real scientific fork first; otherwise offer the next bounded step.

    Returns a saved question, never performs downstream work. Existing pending
    questions retain their original positions and are not duplicated.
    """
    if (not scope or (scope["key"] != "review" and not delivered(snapshot, scope))
            or any(q.get("status") == "pending" for q in snapshot.get("questions", []))):
        return None
    # A generated batch is not a selection. Do not offer formulation/production
    # before the model has presented the actual candidates for a researcher pick.
    # The completion loop's candidate-choice check supplies that concrete card.
    from studio.input_needs import _batch_ids, researcher_chose_candidates
    if _batch_ids(snapshot) and not researcher_chose_candidates(snapshot):
        return None
    pending = remaining(snapshot, scope["project_outputs"])
    # A completed report can be the whole requested project. The generic design
    # pipeline still names candidate generation as its first missing stage for a
    # literature-only conversation; that is not permission to restart the design.
    if scope["key"] == "report" and not pending:
        return None
    from runtime.deliverable_language import chat_is_chinese
    zh = chat_is_chinese(snapshot.get("messages", []))
    step = snapshot.get("next_step") or {}
    if step.get("needs_the_researcher") and len(step.get("options") or []) >= 2:
        return store.ask_question(thread_id, task_id, step.get("question") or step["name"],
                                  step.get("why_it_matters") or step.get("why") or step["gives"],
                                  step["options"], question_kind="decision",
                                  recommendation=step.get("recommendation", ""))
    if not pending:
        pending = {output_for_tool(name) for name in step.get("closed_by", [])
                   if output_for_tool(name) and output_for_tool(name) not in scope["outputs"]}
    group = _group(pending)
    if not group:
        return None
    label = ("继续：" if zh else "Continue: ") + group[2 if zh else 3]
    return store.ask_question(thread_id, task_id,
        "这一步的结果已保存，接下来做什么？" if zh else "This step is saved. What should happen next?",
        "每次只完成一个阶段。后续交付仍在计划里，你可以先查看或修改当前结果。" if zh else
        "Each turn completes one step. Later deliverables stay on your plan; you can review or revise this result first.",
        [{"label": label, "description": "只完成下一阶段，然后再展示结果。" if zh else "Complete only this next step, then show its result."},
         {"label": "先查看当前结果" if zh else "Review this result first",
          "description": "解释现有结果，暂不运行后续阶段。" if zh else "Discuss the saved result without running later stages."}],
        question_kind="execution", recommendation=label,
        execution_step={"outputs": sorted(group[1] & pending), "continue_label": label})
