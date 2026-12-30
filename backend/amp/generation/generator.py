from __future__ import annotations

import os
from pathlib import Path
import uuid
from typing import Any

from amp.tools.esm_fallback import generate_esm2_fallback
from amp.tools.generation_conditions import (
    condition_to_generator_ids,
    structured_prompt_from_generation_condition,
    utc_now_iso,
)
from amp.tools.sequence_constraints import ConstraintSet, Unsatisfiable, check
from amp.tools.tc_srf_attr_generator import generate_with_tc_srf
from amp.tools.tc_srf_attr_generator import tc_srf_configured
from runtime.project_paths import workspace_root as runtime_root

from .candidates import append_message, build_candidate_card, normalize_candidates


_BASE_TEMPLATES = [
    "LLGDFFRKSKEKIGKEFKRIVQRIKDFLRNLVPRTES",
    "KWKLFKKIEKVGQNTQTTI",
    "GIGKFLHSAKKFGKAFVKIL",
    "FLPVLAGL",
    "KLAKLLA",
]


def _mutate_for_length(sequence: str, target_len: int | None) -> str:
    seq = "".join(ch for ch in sequence if ch.isalpha()).upper()
    if not seq:
        return ""
    if target_len is None:
        return seq
    n = len(seq)
    if n == target_len:
        return seq
    if n < target_len:
        extra = (target_len - n)
        return seq + ("K" * extra)
    return seq[:target_len]


def _candidate_from_template(template: str, idx: int, route: str, min_len: int | None, max_len: int | None) -> dict[str, Any]:
    length = min_len or 0
    if min_len and max_len:
        length = min_len + (max_len - min_len) * (idx % 3) // 3
    elif min_len:
        length = min_len
    mutated = _mutate_for_length(template, length)
    return {
        "sequence": mutated,
        "source": route,
        "generation_rationale": "Length-constrained template adaptation",
        "modifications": ["none"],
        "constraint_tags": ["template", "length_checked"],
        "status": "generated",
        "risk_flags": [],
    }


def _candidate_from_user_input(raw_seq: str, idx: int) -> dict[str, Any]:
    normalized = raw_seq.strip().upper().replace("-", "")
    return {
        "sequence": normalized,
        "source": "manual",
        "generation_rationale": "User-provided sequence accepted for analysis",
        "modifications": ["user_input"],
        "constraint_tags": ["user_input"],
        "status": "reviewed",
        "risk_flags": [],
    }


def _provenance(
    *,
    candidate_id: str,
    batch_id: str,
    source_type: str,
    source_model: str,
    model_checkpoint: str | None,
    generation_mode: str,
    raw_user_prompt: str | None,
    generation_condition: dict[str, Any],
    seed: int | None,
    sampling_params: dict[str, Any],
) -> dict[str, Any]:
    return {
        "candidate_id": candidate_id,
        "batch_id": batch_id,
        "source_type": source_type,
        "source_model": source_model,
        "model_checkpoint": model_checkpoint,
        "generation_mode": generation_mode,
        "raw_user_prompt": raw_user_prompt,
        "generation_condition": generation_condition,
        "parser_version": "rule_parser_v1",
        "adapter_version": None,
        "seed": seed,
        "sampling_params": sampling_params,
        "filter_status": {},
        "runtime_versions": {
            "tc_srf_enabled": bool(tc_srf_configured().get("enabled")),
            "aegis_generator_contract": "candidate_proposal_engine_v1",
        },
        "created_at": utc_now_iso(),
    }


def _attach_provenance(card: dict[str, Any], provenance: dict[str, Any]) -> dict[str, Any]:
    provenance = dict(provenance)
    provenance["candidate_id"] = card.get("candidate_id")
    card["provenance"] = provenance
    card["generated_by"] = provenance.get("source_model")
    card["condition_id"] = (provenance.get("generation_condition") or {}).get("condition_id")
    card["source_model"] = provenance.get("source_model")
    card["model_checkpoint"] = provenance.get("model_checkpoint")
    card["generation_mode"] = provenance.get("generation_mode")
    card["proposal_notice"] = "Proposed candidate; requires downstream AMP-Select, predictor, evidence, and human review."
    return card


def _candidate_from_tc_record(record: dict[str, Any], idx: int) -> dict[str, Any]:
    sequence = str(record.get("protein") or record.get("sequence") or "").strip().upper()
    return {
        "sequence": sequence,
        "source": "tc_srf_amp_strict_frozen_text_10k",
        "generation_rationale": "Generated under structured TC-SRF-AMP design constraints for downstream screening.",
        "modifications": ["none"],
        "constraint_tags": ["tc_srf_attr", "structured_condition", "proposal_only"],
        "status": "generated",
        "risk_flags": [],
    }


def _design_constraints(state: dict[str, Any]) -> ConstraintSet | None:
    """The hard constraint set this round decodes under, or None.

    `design_constraints` is DATA on the state in exactly the shape `ConstraintSet.to_data()`
    writes, because that is the shape that crosses the subprocess boundary to the generator
    and gets recorded beside the batch. It is deliberately not derived from the attribute
    bins: `charge_bin: high_positive` is a text-conditioning hint the model may or may not
    honour, and promoting a hint to a requirement the decoder enforces would change what the
    researcher asked for without telling them.

    A set that contradicts itself raises, and the caller is told rather than handed a batch
    generated under something else.
    """
    data = state.get("design_constraints")
    if not isinstance(data, dict) or not data:
        return None
    return ConstraintSet.from_data(data)


def _admissible_or_dropped(cards: list[dict[str, Any]],
                           constraints: ConstraintSet) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """The last gate before a card is attached, keyed off the constraint set, not the route.

    Keyed off the state carrying a constraint set rather than off which generator ran,
    because a requirement the researcher stated holds for every candidate in the round:
    a template or fallback sequence that violates it is no more attachable than a
    generated one. The adapter already dropped what the checker rejected on the generated
    path; this catches every other way a card can reach the list, including ways added
    later by someone who never read the adapter.

    Admissibility is all this decides. It says nothing about whether any candidate works.
    """
    kept, dropped = [], []
    for card in cards:
        sequence = str(card.get("sequence") or card.get("sequence_canonical") or "")
        verdict = check(sequence, constraints)
        if verdict.admissible:
            # A new list rather than an append: build_candidate_card stores the raw
            # candidate's own list object, so appending would also mutate the dict the
            # route built, and a route that reused one list would tag it once per card.
            card["constraint_tags"] = [*(card.get("constraint_tags") or []),
                                       "constraint_verified"]
            kept.append(card)
        else:
            dropped.append({"candidate_id": card.get("candidate_id"),
                            "source": card.get("source"),
                            "violated": list(verdict.violated)})
    violations: dict[str, int] = {}
    for item in dropped:
        for name in item["violated"]:
            violations[name] = violations.get(name, 0) + 1
    return kept, {
        "constraints": constraints.to_data(),
        "checked": len(cards),
        "attached": len(kept),
        "dropped": len(dropped),
        "violations": dict(sorted(violations.items())),
        "dropped_examples": dropped[:8],
        "verified_by": "amp.tools.sequence_constraints.check",
        "decides": "admissibility only; no candidate here has been shown to be active",
    }


def _tc_srf_source_model(checkpoint: str | None) -> str:
    checkpoint_text = str(checkpoint or "")
    if "strict_frozen_text_10k" in checkpoint_text:
        return "tc_srf_amp_strict_frozen_text_10k"
    if "cond_v6_attr_fix" in checkpoint_text:
        return "tc_srf_amp_cond_v6_attr_fix"
    return "tc_srf_amp_local_flow_matching"


def candidate_generator_node(state: dict[str, Any]) -> dict[str, Any]:
    scenario = state.get("scenario", {}) or {}
    design_space = state.get("design_space", {}) or {}
    generation_condition = state.get("generation_condition", {}) or {}
    batch_id = f"BATCH-{uuid.uuid4().hex[:10]}"
    min_len = scenario.get("min_length")
    max_len = scenario.get("max_length")
    if isinstance(min_len, str):
        min_len = int(min_len) if min_len.isdigit() else None
    if isinstance(max_len, str):
        max_len = int(max_len) if max_len.isdigit() else None

    intent = state.get("intent", {}) or {}
    extracted = [s.upper() for s in intent.get("extracted_sequences", []) if s]
    extracted = normalize_candidates(extracted)

    candidates: list[dict[str, Any]] = []
    # Always include user-provided sequences when present.
    for idx, seq in enumerate(extracted):
        card = build_candidate_card(_candidate_from_user_input(seq, idx), idx)
        card["source"] = "manual"
        _attach_provenance(
            card,
            _provenance(
                candidate_id=card["candidate_id"],
                batch_id=batch_id,
                source_type="user_input",
                source_model="user_input",
                model_checkpoint=None,
                generation_mode="manual_sequence_import",
                raw_user_prompt=generation_condition.get("raw_user_prompt"),
                generation_condition=generation_condition,
                seed=None,
                sampling_params={"route": "manual"},
            ),
        )
        candidates.append(card)

    intent_mode = str((intent or {}).get("mode") or "").strip()
    analysis_only = bool(extracted) and intent_mode in {"sequence_analysis", "compare_candidates"}
    length_range = [min_len or 12, max_len or 25]
    counts = design_space.get("num_candidates_per_route", {}) if isinstance(design_space, dict) else {}
    configured_routes = design_space.get("generation_routes", ["esm2"]) if isinstance(design_space, dict) else ["esm2"]
    if not isinstance(configured_routes, list) or not configured_routes:
        configured_routes = ["esm2"]
    routes = {str(route) for route in configured_routes}
    strict_primary_generator = bool(design_space.get("strict_primary_generator")) if isinstance(design_space, dict) else False
    if analysis_only:
        routes = set()

    tc_srf_count = int(counts.get("tc_srf_attr_generator", 12 if "tc_srf_attr_generator" in routes else 0) or 0)
    template_count = int(counts.get("template_mutation", 8 if "template_mutation" in routes else 0) or 0)
    esm_count = int(counts.get("esm2", 12 if "esm2" in routes else 0) or 0)
    flow_count = int(counts.get("flow_matching", 0) or 0)
    if "tc_srf_attr_generator" not in routes:
        tc_srf_count = 0
    if "template_mutation" not in routes:
        template_count = 0
    if "esm2" not in routes:
        esm_count = 0
    if "flow_matching" not in routes or os.getenv("AEGIS_FLOW_MATCHING_ENABLED", "0") != "1":
        flow_count = 0

    diagnostics = {}
    # Read before anything is generated, so a contradictory set is refused instead of
    # producing a batch under constraints nobody checked.
    try:
        constraints = _design_constraints(state)
    except Unsatisfiable as exc:
        constraints = None
        diagnostics["design_constraints_rejected"] = {
            "reason": str(exc),
            "requested": state.get("design_constraints"),
            "note": "The stated constraint set contradicts itself, so no sequence could "
                    "satisfy it and nothing was generated under it.",
        }
        state["candidate_generation_failed"] = {
            "generator": "design_constraints",
            "reason": str(exc),
            "fallback_suppressed": True,
        }
        state["candidate_sequences"] = []
        state["generated_peptide"] = ""
        state["generator_diagnostics"] = diagnostics
        return state
    requested_raw = tc_srf_count + template_count + esm_count + flow_count + len(extracted)
    seed_env = os.getenv("AEGIS_TC_SRF_SEED")
    seed = int(seed_env) if seed_env not in (None, "") else int(state.get("candidate_generation_round", 0) or 0)
    if state.get("candidate_generation_seed") is not None:
        seed=int(state["candidate_generation_seed"])
    sampling_params = {
        "n_samples": tc_srf_count,
        "seed": seed,
        "guidance_scale": float(os.getenv("AEGIS_TC_SRF_GUIDANCE_SCALE", "4.0") or "4.0"),
    }
    state["candidate_generation_settings"] = {
        "schema": "amp_candidate_generation_settings_v1",
        "backend": {
            "tc_srf_attr_generator": {
                "enabled": tc_srf_count > 0,
                "label": "TC-SRF-AMP structured generator",
                "count": tc_srf_count,
            },
            "esm2_fallback": {
                "enabled": esm_count > 0,
                "label": "ESM2 fallback / deterministic offline proxy",
                "count": esm_count,
            },
            "template_mutation": {
                "enabled": template_count > 0,
                "label": "Template mutation",
                "count": template_count,
            },
            "flow_matching": {
                "enabled": flow_count > 0,
                "label": "Flow matching route",
                "count": flow_count,
            },
        },
        "raw_candidate_budget": requested_raw,
        "diversity": {"high_diversity": True, "deduplicate": True, "hide_raw_sequences_by_default": True},
        "random_seed": sampling_params["seed"],
        "generation_round": int(state.get("candidate_generation_round", 0) or 0),
        "safety": {"downstream_screening_required": True, "proposal_only": True},
    }
    if tc_srf_count > 0 and generation_condition:
        tc_result = generate_with_tc_srf(
            condition=generation_condition,
            n_samples=tc_srf_count,
            seed=sampling_params["seed"],
            guidance_scale=sampling_params["guidance_scale"],
            output_root=runtime_root() / "generated_assets" / "tc_srf",
            constraints=constraints,
            max_edits=state.get("design_constraint_max_edits"),
            **({"is_cancelled":state["generation_is_cancelled"]} if callable(state.get("generation_is_cancelled")) else {}),
        )
        diagnostics["tc_srf_attr_generator"] = tc_result.get("diagnostics", {})
        if tc_result.get("ok"):
            checkpoint = (tc_result.get("diagnostics", {}).get("config") or {}).get("checkpoint")
            source_model = _tc_srf_source_model(checkpoint)
            for idx, record in enumerate(tc_result.get("records", []) or []):
                raw = _candidate_from_tc_record(record, idx)
                card = build_candidate_card(raw, len(candidates) + idx)
                card["source"] = source_model
                card["generation_rationale"] = raw["generation_rationale"]
                _attach_provenance(
                    card,
                    _provenance(
                        candidate_id=card["candidate_id"],
                        batch_id=batch_id,
                        source_type="generated",
                        source_model=source_model,
                        model_checkpoint=checkpoint,
                        generation_mode="structured_attribute_conditioning",
                        raw_user_prompt=generation_condition.get("raw_user_prompt"),
                        generation_condition=generation_condition,
                        seed=sampling_params["seed"],
                        sampling_params=sampling_params,
                    ),
                )
                candidates.append(card)
        else:
            routes.discard("tc_srf_attr_generator")
            diagnostics["fallback_reason"] = diagnostics["tc_srf_attr_generator"].get("reason", "tc_srf_unavailable")
            status = diagnostics["tc_srf_attr_generator"].get("status")
            if status in {"unsatisfiable", "no_admissible_candidates", "constraints_unsupported"}:
                # None of these is a generator that failed to run, so none of them is a
                # reason to substitute a fallback route: an ESM2 proxy cannot honour a
                # constraint set the constrained decoder could not, and a batch of
                # candidates that silently ignores the stated requirement is worse than no
                # batch. Stop and say which of the three happened.
                diagnostics["fallback_suppressed"] = True
                diagnostics["fallback_policy"] = "constraints_cannot_be_delegated"
                state["candidate_generation_failed"] = {
                    "generator": "tc_srf_attr_generator",
                    "status": status,
                    "reason": diagnostics["fallback_reason"],
                    "fallback_suppressed": True,
                }
            elif strict_primary_generator:
                diagnostics["fallback_suppressed"] = True
                diagnostics["fallback_policy"] = "strict_primary_generator"
                state["candidate_generation_failed"] = {
                    "generator": "tc_srf_attr_generator",
                    "reason": diagnostics["fallback_reason"],
                    "fallback_suppressed": True,
                }
            elif esm_count <= 0:
                esm_count = int(os.getenv("AEGIS_TC_SRF_FALLBACK_ESM_COUNT", "12") or "12")
                routes.add("esm2")
                diagnostics["fallback_route"] = "esm2"

    # Template generation branch.
    for idx in range(template_count):
        template = _BASE_TEMPLATES[idx % len(_BASE_TEMPLATES)]
        route = "template"
        raw = _candidate_from_template(template, idx, route, min_len, max_len)
        raw["source"] = route
        card = build_candidate_card(raw, len(candidates) + idx)
        card["source"] = route
        card["generation_rationale"] = raw["generation_rationale"]
        _attach_provenance(
            card,
            _provenance(
                candidate_id=card["candidate_id"],
                batch_id=batch_id,
                source_type="template_mutation",
                source_model="template_mutation_baseline",
                model_checkpoint=None,
                generation_mode="template_mutation",
                raw_user_prompt=generation_condition.get("raw_user_prompt"),
                generation_condition=generation_condition,
                seed=idx,
                sampling_params={"route": "template_mutation"},
            ),
        )
        candidates.append(card)

    # ESM2 fallback route. It is a real pluggable route with deterministic
    # offline behavior when local ESM2 weights are unavailable.
    for idx, raw in enumerate(generate_esm2_fallback(_BASE_TEMPLATES, length_range, count=esm_count)):
        card = build_candidate_card(raw, len(candidates) + idx)
        card["source"] = "esm2"
        card["model_status"] = raw.get("model_status", "")
        _attach_provenance(
            card,
            _provenance(
                candidate_id=card["candidate_id"],
                batch_id=batch_id,
                source_type="generated",
                source_model="esm2_fallback",
                model_checkpoint=None,
                generation_mode="esm2_fallback",
                raw_user_prompt=generation_condition.get("raw_user_prompt"),
                generation_condition=generation_condition,
                seed=idx,
                sampling_params={"route": "esm2", "length_range": length_range},
            ),
        )
        candidates.append(card)

    # Flow matching placeholder route. It is disabled by default and only
    # appears when `AEGIS_FLOW_MATCHING_ENABLED=1` plus route config request it.
    for idx in range(flow_count):
        template = _BASE_TEMPLATES[(idx + 2) % len(_BASE_TEMPLATES)]
        raw = _candidate_from_template(template[::-1], idx, "flow_matching", min_len, max_len)
        raw["generation_rationale"] = "Flow-matching route placeholder; post-generation filters still applied"
        raw["constraint_tags"] = ["flow_matching", "offline_proxy"]
        raw["risk_flags"] = ["model_proxy"]
        card = build_candidate_card(raw, len(candidates) + idx)
        card["source"] = "flow_matching"
        _attach_provenance(
            card,
            _provenance(
                candidate_id=card["candidate_id"],
                batch_id=batch_id,
                source_type="generated",
                source_model="flow_matching_placeholder",
                model_checkpoint=None,
                generation_mode="placeholder_offline_proxy",
                raw_user_prompt=generation_condition.get("raw_user_prompt"),
                generation_condition=generation_condition,
                seed=idx,
                sampling_params={"route": "flow_matching_placeholder"},
            ),
        )
        candidates.append(card)

    # Every card the round produced, against the constraint set the round was given --
    # before deduplication, so the numbers describe what each route emitted rather than
    # what survived a duplicate check.
    if constraints is not None:
        candidates, gate = _admissible_or_dropped(candidates, constraints)
        diagnostics["constraint_gate"] = gate

    # Deduplicate after generation and keep deterministic order
    deduped = []
    seen = set()
    for c in candidates:
        seq = (c.get("sequence") or "").upper()
        if not seq or seq in seen:
            continue
        seen.add(seq)
        deduped.append(c)
        if len(deduped) >= min(2048,max(1,int(state.get("candidate_raw_limit") or os.getenv("AEGIS_CANDIDATE_RAW_MAX", "96") or "96"))):
            break

    state["candidate_sequences"] = deduped
    state["generated_peptide"] = deduped[0]["sequence"] if deduped else ""
    generator_ids = {}
    defaults_used = {}
    if generation_condition:
        generator_ids, defaults_used = condition_to_generator_ids(generation_condition)
    batch = {
        "batch_id": batch_id,
        "condition": generation_condition,
        "candidates": deduped,
        "generation_summary": {
            "requested_routes": sorted(routes),
            "candidate_count": len(deduped),
            "tc_srf_count_requested": tc_srf_count,
            "defaults_used_for_unknown_attrs": defaults_used,
            "generator_ids": generator_ids,
            "structured_prompt": structured_prompt_from_generation_condition(generation_condition) if generation_condition else "",
            "role": "candidate_proposal_engine_only",
            **({"design_constraints": constraints.to_data(),
                "design_constraints_enforced_by": "constrained decoding in TC-SRF-AMP, "
                    "verified by amp.tools.sequence_constraints.check, which shares no "
                    "code with that decoder",
                "design_constraints_establish": "that each attached sequence satisfies "
                    "the stated constraints, and nothing about whether it is active"}
               if constraints is not None else {}),
        },
        "provenance": {
            "batch_id": batch_id,
            "created_at": utc_now_iso(),
            "diagnostics": diagnostics,
        },
        "created_at": utc_now_iso(),
    }
    state.setdefault("candidate_batches", []).append(batch)
    state["generator_diagnostics"] = diagnostics
    state.setdefault("messages", []).append(
        {
            "step": "candidate_generator",
            "detail": {
                "candidate_count": len(deduped),
                "routes": sorted({c.get("source") for c in deduped}),
                "batch_id": batch_id,
                "condition_id": generation_condition.get("condition_id"),
                "route_policy": {
                    "analysis_only": analysis_only,
                    "requested_routes": sorted(routes),
                    "tc_srf_enabled": bool(tc_srf_configured().get("enabled")),
                    "flow_matching_enabled": os.getenv("AEGIS_FLOW_MATCHING_ENABLED", "0") == "1",
                },
                "length_range": [min_len, max_len],
                "diagnostics": diagnostics,
                "generation_settings": state["candidate_generation_settings"],
            },
        }
    )
    state.setdefault("messages", [])
    append_message(
        state,
        "candidate_generator",
        {
            "count": len(deduped),
            "candidate_preview": [c["candidate_id"] for c in deduped[:4]],
        },
    )
    return state
