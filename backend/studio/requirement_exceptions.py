"""Candidate-specific exceptions approved on a concrete researcher decision card.

An exception permits planning work; it never changes the computed requirement
ledger. Prose mentioning an exception, a model proposal, and a candidate pick
alone do not grant one.
"""
from __future__ import annotations

import json


def _signature(check):
    return json.dumps({k: v for k, v in check.items() if k not in {"note", "candidate_id"}}, sort_keys=True)


def prepare_options(snapshot, options, question_kind, load, *, chinese=False):
    from studio.pipeline import requirements_a_candidate_misses

    prepared = []
    for option in options:
        if not isinstance(option, dict) or not option.get("requirement_exceptions"):
            prepared.append(option)
            continue
        if question_kind != "decision":
            raise ValueError("A requirement exception needs question_kind=decision and an explicit researcher choice.")
        rows, disclosures = [], []
        for exception in option["requirement_exceptions"]:
            cid, constraint = exception["candidate_id"], exception["constraint"]
            matches = [m for m in requirements_a_candidate_misses(snapshot, cid, load=load)
                       if m.get("constraint") == constraint]
            if not matches:
                raise ValueError(f"No saved mismatch for {cid}: {constraint}. Use the exact candidate ID and constraint returned by the held production call.")
            rows.append({"candidate_id": cid, "constraint": constraint,
                         "checks": [_signature(m) for m in matches]})
            disclosures.append(f"{cid}: {constraint}")
        # This disclosure is made by the application, so a model cannot hide an
        # exception behind an innocuous option label. The original explanation stays.
        disclosure = (("接受未满足条件的例外：" if chinese else "Accept requirement exception: ")
                      + "; ".join(disclosures) + ".")
        prepared.append({**option, "requirement_exceptions": rows,
                         "description": str(option.get("description") or "") + " " + disclosure})
    return prepared


def approved(snapshot, candidate_id, check):
    questions = {q["id"]: q for q in snapshot.get("questions", [])}
    for decision in snapshot.get("decisions", []):
        payload = decision.get("payload") or {}
        if (decision.get("revoked") or payload.get("record_kind") != "scientific_choice"
                or payload.get("action") != "user_choice"):
            continue
        question = questions.get(payload.get("question_id"), {})
        if question.get("status") != "answered" or question.get("response") != payload.get("answer"):
            continue
        for option in (question.get("payload") or {}).get("options", []):
            if option.get("label") != question.get("response"):
                continue
            for exception in option.get("requirement_exceptions", []):
                if (exception.get("candidate_id") == candidate_id
                        and exception.get("constraint") == check.get("constraint")
                        and _signature(check) in exception.get("checks", [])):
                    return True
    return False
