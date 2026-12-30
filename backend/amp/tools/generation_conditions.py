from __future__ import annotations

import re
import time
import uuid
from typing import Any


UNKNOWN = "unknown"
ATTR_KEYS = ["activity", "length_bin", "charge_bin", "kr_bin", "hydrophobicity_bin", "cys_bin"]

ID_MAPS = {
    "length_bin": {"very_short": 0, "short": 1, "medium": 2, "long": 3},
    "charge_bin": {"negative": 0, "neutral": 1, "positive": 2, "high_positive": 3},
    "kr_bin": {"low": 0, "medium": 1, "high": 2},
    "hydrophobicity_bin": {"low": 0, "medium": 1, "high": 2},
    "cys_bin": {"none": 0, "low": 1, "high": 2},
}

GENERATOR_DEFAULTS = {
    "activity": "active",
    "length_bin": "medium",
    "charge_bin": "positive",
    "kr_bin": "medium",
    "hydrophobicity_bin": "medium",
    "cys_bin": "none",
}


def utc_now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _normalize(text: str) -> str:
    value = str(text or "").lower()
    value = value.replace("lys/arg", "lys arg").replace("k/r", "kr")
    value = value.replace("lys and arg", "lys arg").replace("lysine and arginine", "lys arg")
    value = value.replace("-", " ")
    return re.sub(r"\s+", " ", value).strip()


def _has(text: str, patterns: list[str]) -> bool:
    return any(re.search(pattern, text) for pattern in patterns)


def _structured_field(text: str, *names: str) -> str | None:
    for name in names:
        match = re.search(rf"(?:^|[;,\n])\s*{re.escape(name)}\s*:\s*([a-zA-Z_+-]+)", text)
        if match:
            return match.group(1).strip().lower().replace("-", "_")
    return None


def _choice(value: str | None, choices: set[str]) -> str:
    if not value:
        return UNKNOWN
    normalized = value.strip().lower().replace("-", "_").replace(" ", "_")
    return normalized if normalized in choices else UNKNOWN


def parse_rule_attrs(prompt: str, scenario: dict[str, Any] | None = None) -> dict[str, Any]:
    """Parse explicit natural-language constraints without filling unspecified attributes."""
    text = _normalize(prompt)
    scenario = scenario or {}
    attrs: dict[str, Any] = {key: UNKNOWN for key in ATTR_KEYS}
    attrs.update(
        {
            "target_context": UNKNOWN,
            "toxicity_objective": UNKNOWN,
            "constraints": {},
            "confidence": {},
            "unresolved_constraints": [],
        }
    )

    activity = _structured_field(text, "activity")
    if activity in {"active", "inactive"}:
        attrs["activity"] = activity
        attrs["confidence"]["activity"] = 1.0
    elif _has(text, [r"\binactive\b", r"\bnon antimicrobial\b", r"\binactive like\b", r"\bnon active\b"]):
        attrs["activity"] = "inactive"
        attrs["confidence"]["activity"] = 0.9
    elif _has(text, [r"\bamp\b", r"antimicrobial", r"antibacterial", r"bioactive antimicrobial", r"抗菌肽"]):
        attrs["activity"] = "active"
        attrs["confidence"]["activity"] = 0.9
    elif _has(text, [r"\bweakly active\b", r"\bweak activity\b"]):
        attrs["activity"] = UNKNOWN
        attrs["unresolved_constraints"].append("weakly_active_requires_potency_label")

    length = _choice(_structured_field(text, "length_bin", "length"), {"very_short", "short", "medium", "long"})
    if length == UNKNOWN:
        if _has(text, [r"very short", r"ultra short", r"ultrashort", r"less than 10", r"under 10"]):
            length = "very_short"
        elif _has(text, [r"\bshort\b", r"\bsmall\b", r"\bcompact\b", r"\bconcise\b", r"under 20", r"less than 20"]):
            length = "short"
        elif _has(text, [r"\blong\b", r"\bextended\b", r"\belongated\b", r"longer than", r"more than 30"]):
            length = "long"
        elif _has(text, [r"medium length", r"medium sized", r"moderate length", r"moderate sized", r"mid sized"]):
            length = "medium"
    if length != UNKNOWN:
        attrs["length_bin"] = length
        attrs["confidence"]["length_bin"] = 0.9

    charge = _choice(_structured_field(text, "charge", "charge_bin"), {"negative", "neutral", "positive", "high_positive"})
    if charge == UNKNOWN:
        # Environmental pH and Gram class describe the use case, not peptide charge.
        # Bare polarity words are deliberately insufficient to assign a charge bin.
        charge_text = re.sub(r"\bgram\s*(?:positive|negative)\b", "", text)
        charge_text = re.sub(r"\b(?:near |slightly |strongly )?(?:neutral|acidic|basic|alkaline)\s+(?:ph|environment|conditions?|solution|buffer)\b", "", charge_text)
        patterns = {
            "high_positive": r"\b(?:(?:highly|strongly) cationic|(?:strong|high)(?: net)? positive charge|rich in positive charge)\b",
            "positive": r"\b(?:cationic|positively charged|positive (?:net )?charge)\b",
            "negative": r"\b(?:anionic|negatively charged|negative (?:net )?charge)\b",
            "neutral": r"\b(?:uncharged|neutral (?:net )?charge|near zero (?:net )?charge|(?:electrically |charge )neutral|neutral peptides?)\b",
        }
        hits=[]
        for value, pattern in patterns.items():
            matches=list(re.finditer(pattern,charge_text))
            for match in matches:
                if re.search(r"\b(?:not|no|avoid|without|non)\s+(?:highly |strongly )?$", charge_text[max(0,match.start()-24):match.start()]):
                    attrs["unresolved_constraints"].append("negated_charge_preference_requires_clarification")
                    continue
                hits.append(value)
        if "high_positive" in hits:
            hits=[h for h in hits if h != "positive"]
        if len(set(hits)) == 1:
            charge=hits[0]
        elif hits:
            attrs["unresolved_constraints"].append("conflicting_charge_preferences")
    if charge != UNKNOWN:
        attrs["charge_bin"] = charge
        attrs["confidence"]["charge_bin"] = 0.9

    kr = _choice(_structured_field(text, "kr_ratio", "kr_bin", "kr"), {"low", "medium", "high"})
    if kr == UNKNOWN:
        if _has(text, [r"low kr", r"low lys", r"few lys", r"few arg", r"very little lys", r"very little arg", r"poor in k"]):
            kr = "low"
        elif _has(text, [r"moderate kr", r"medium kr", r"balanced lys", r"balanced kr"]):
            kr = "medium"
        elif _has(text, [r"kr rich", r"high kr", r"rich in lys", r"rich in arg", r"lys arg", r"many lys", r"many arg", r"enriched for kr", r"enriched for k"]):
            kr = "high"
    if kr != UNKNOWN:
        attrs["kr_bin"] = kr
        attrs["confidence"]["kr_bin"] = 0.9

    hydro = _choice(_structured_field(text, "hydrophobicity", "hydrophobicity_bin", "hydro"), {"low", "medium", "high"})
    if hydro == UNKNOWN:
        if _has(text, [r"low hydrophobic", r"hydrophilic", r"mostly hydrophilic", r"less hydrophobic"]):
            hydro = "low"
        elif _has(text, [r"moderate hydrophobic", r"medium hydrophobic", r"balanced hydrophobic", r"intermediate hydrophobic"]):
            hydro = "medium"
        elif _has(text, [r"high hydrophobic", r"hydrophobic rich", r"many hydrophobic", r"nonpolar rich", r"\bhydrophobic\b"]):
            hydro = "high"
    if hydro != UNKNOWN:
        attrs["hydrophobicity_bin"] = hydro
        attrs["confidence"]["hydrophobicity_bin"] = 0.9

    cys = _choice(_structured_field(text, "cys", "cys_bin", "cysteine"), {"none", "low", "high"})
    if cys == UNKNOWN:
        if _has(text, [r"no cysteine", r"without cysteine", r"cysteine free", r"no cys", r"without cys"]):
            cys = "none"
        elif _has(text, [r"low cysteine", r"few cysteine", r"few cys", r"one or two cysteine"]):
            cys = "low"
        elif _has(text, [r"cysteine rich", r"many cysteine", r"high cys", r"disulfide rich"]):
            cys = "high"
    if cys != UNKNOWN:
        attrs["cys_bin"] = cys
        attrs["confidence"]["cys_bin"] = 0.9

    target = _structured_field(text, "target", "target_context")
    if target in {"bacterial", "gram_positive", "gram_negative", "fungal", "unknown"}:
        attrs["target_context"] = target
    elif _has(text, [r"gram negative", r"gramnegative", r"gram -", r"\bgram-\b"]):
        attrs["target_context"] = "gram_negative"
    elif _has(text, [r"gram positive", r"grampositive", r"gram +", r"\bgram\+\b"]):
        attrs["target_context"] = "gram_positive"
    elif _has(text, [r"bacterial", r"bacteria", r"antibacterial"]):
        attrs["target_context"] = "bacterial"
    elif _has(text, [r"\bfungal\b", r"\bantifungal\b", r"\bcandida\b"]):
        attrs["target_context"] = "fungal"
    elif scenario.get("gram_type") in {"gram_positive", "gram_negative", "fungal"}:
        attrs["target_context"] = scenario["gram_type"]

    if _has(text, [r"low toxicity", r"non toxic", r"low hemolysis", r"non hemolytic", r"low haemolysis"]):
        attrs["toxicity_objective"] = "desired_low_unverified"
        attrs["unresolved_constraints"].append("toxicity_requires_downstream_screening")
    elif _has(text, [r"toxicity", r"hemolysis", r"haemolysis"]):
        attrs["toxicity_objective"] = "screen_later"

    return attrs


def normalize_adapter_attrs(adapter_attrs: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(adapter_attrs, dict):
        return {}
    out = {key: adapter_attrs.get(key, UNKNOWN) for key in ATTR_KEYS}
    out["confidence"] = adapter_attrs.get("confidence", {}) if isinstance(adapter_attrs.get("confidence"), dict) else {}
    for key in ATTR_KEYS:
        conf_key = f"{key}_confidence"
        if conf_key in adapter_attrs:
            out["confidence"][key] = float(adapter_attrs[conf_key])
    return out


def build_generation_condition(state: dict[str, Any], adapter_confidence_threshold: float = 0.85) -> dict[str, Any]:
    raw_prompt = str(state.get("initial_user_query") or state.get("raw_user_prompt") or state.get("user_query") or "")
    scenario = state.get("scenario", {}) or {}
    design_space = state.get("design_space", {}) or {}
    safety_scope = state.get("safety_scope", {}) or {}
    parser_attrs = parse_rule_attrs(raw_prompt, scenario)
    adapter_attrs = normalize_adapter_attrs(state.get("adapter_attrs"))
    brief_condition_attrs = state.get("brief_condition_attrs") if isinstance(state.get("brief_condition_attrs"), dict) else {}
    evidence_design_context = state.get("evidence_design_context") if isinstance(state.get("evidence_design_context"), dict) else {}
    evidence_flags = evidence_design_context.get("flags") if isinstance(evidence_design_context.get("flags"), dict) else {}
    evidence_directives = evidence_design_context.get("generation_directives") if isinstance(evidence_design_context.get("generation_directives"), dict) else {}

    condition = {
        "condition_id": f"COND-{uuid.uuid4().hex[:10]}",
        "raw_user_prompt": raw_prompt,
        "source": "rule_parser",
        "activity": UNKNOWN,
        "target_context": parser_attrs.get("target_context", UNKNOWN),
        "length_bin": UNKNOWN,
        "charge_bin": UNKNOWN,
        "kr_bin": UNKNOWN,
        "hydrophobicity_bin": UNKNOWN,
        "cys_bin": UNKNOWN,
        "toxicity_objective": parser_attrs.get("toxicity_objective", UNKNOWN),
        "constraints": {
            "scenario": {
                "min_length": scenario.get("min_length"),
                "max_length": scenario.get("max_length"),
                "priority_objectives": scenario.get("priority_objectives", []),
                "assay_capabilities": scenario.get("assay_capabilities", []),
            },
            "design_space": {
                "length_range": design_space.get("length_range", []),
                "generation_routes": design_space.get("generation_routes", []),
            },
            "evidence": {
                "directives": evidence_directives,
                "flags": evidence_flags,
                "review_requirements": evidence_design_context.get("review_requirements", []),
            },
        },
        "confidence": {},
        "attribute_sources": {},
        "parser_attrs": parser_attrs,
        "adapter_attrs": adapter_attrs or None,
        "brief_condition_attrs": brief_condition_attrs or None,
        "evidence_design_context": evidence_design_context or None,
        "conflicts": [],
        "unresolved_constraints": list(parser_attrs.get("unresolved_constraints", []) or []),
        "safety_scope": safety_scope.get("risk_class") if isinstance(safety_scope, dict) else None,
        "created_at": utc_now_iso(),
    }

    for key in ATTR_KEYS:
        parser_value = parser_attrs.get(key, UNKNOWN)
        adapter_value = adapter_attrs.get(key, UNKNOWN)
        adapter_conf = float((adapter_attrs.get("confidence") or {}).get(key, 0.0) or 0.0)
        if parser_value != UNKNOWN:
            condition[key] = parser_value
            condition["attribute_sources"][key] = "parser"
            condition["confidence"][key] = float((parser_attrs.get("confidence") or {}).get(key, 0.9))
            if adapter_value != UNKNOWN and adapter_value != parser_value:
                condition["conflicts"].append(
                    {
                        "attribute": key,
                        "parser_value": parser_value,
                        "adapter_value": adapter_value,
                        "adapter_confidence": adapter_conf,
                        "resolution": "parser_preferred",
                    }
                )
        elif adapter_value != UNKNOWN and adapter_conf >= adapter_confidence_threshold:
            condition[key] = adapter_value
            condition["attribute_sources"][key] = "adapter"
            condition["confidence"][key] = adapter_conf
            condition["source"] = "hybrid_parser_adapter"
        else:
            condition[key] = UNKNOWN
            condition["attribute_sources"][key] = "unknown"
            condition["confidence"][key] = 0.0

    valid_values = {
        "activity": {"active", "inactive"},
        "target_context": {"bacterial", "gram_positive", "gram_negative", "fungal", UNKNOWN},
        "length_bin": {"very_short", "short", "medium", "long", UNKNOWN},
        "charge_bin": {"negative", "neutral", "positive", "high_positive", UNKNOWN},
        "kr_bin": {"low", "medium", "high", UNKNOWN},
        "hydrophobicity_bin": {"low", "medium", "high", UNKNOWN},
        "cys_bin": {"none", "low", "high", UNKNOWN},
        "toxicity_objective": {"desired_low_unverified", "screen_later", UNKNOWN},
    }
    for key, choices in valid_values.items():
        value = brief_condition_attrs.get(key)
        if value is None:
            continue
        normalized = str(value).strip().lower().replace("-", "_").replace(" ", "_")
        if normalized not in choices or normalized == UNKNOWN:
            continue
        previous = condition.get(key, UNKNOWN)
        previous_source = condition.get("attribute_sources", {}).get(key, "unknown")
        if previous not in {UNKNOWN, normalized}:
            condition["conflicts"].append(
                {
                    "attribute": key,
                    "parser_value": previous,
                    "brief_compiler_value": normalized,
                    "resolution": "brief_compiler_preferred",
                }
            )
        condition[key] = normalized
        condition["attribute_sources"][key] = "brief_compiler"
        condition["confidence"][key] = max(float(condition["confidence"].get(key, 0.0) or 0.0), 0.95)
        if previous_source not in {"unknown", "brief_compiler"}:
            condition["source"] = "hybrid_brief_compiler"
        else:
            condition["source"] = "brief_compiler"

    if condition.get("charge_bin") == "positive" and condition.get("kr_bin") == "high":
        normalized_prompt = _normalize(raw_prompt)
        if _has(normalized_prompt, [r"cationic", r"positively charged", r"positive charge", r"rich in lys", r"rich in arg", r"lys arg", r"\bkr rich\b"]):
            condition["charge_bin"] = "high_positive"
            condition["attribute_sources"]["charge_bin"] = "parser_inferred_from_kr"
            condition["confidence"]["charge_bin"] = max(float(condition["confidence"].get("charge_bin", 0.0) or 0.0), 0.85)

    if condition["target_context"] == "gram_negative":
        condition["unresolved_constraints"].append("gram_negative_context_not_generator_specific")
    if condition["toxicity_objective"] == "desired_low_unverified":
        condition["unresolved_constraints"].append("low_toxicity_not_generator_verified")
    if evidence_flags.get("salt_evidence_sparse"):
        condition["unresolved_constraints"].append("salt_robustness_requires_wetlab_validation")
    if evidence_flags.get("organism_unspecified"):
        condition["unresolved_constraints"].append("target_organism_not_locked")
    if evidence_flags.get("stability_tables_empty"):
        condition["unresolved_constraints"].append("stability_table_empty_context_only")

    # Typed studio constraints take precedence over inference. They are visible in
    # the saved generation manifest; unknown attributes remain explicit defaults.
    explicit = state.get("explicit_generation_constraints") or {}
    for key, value in explicit.items():
        if key not in valid_values or value not in valid_values[key]:
            raise ValueError("Unsupported explicit generation attribute: " + key)
        if condition.get(key) not in {UNKNOWN, value}:
            condition["conflicts"].append({"attribute":key,"inferred":condition[key],"explicit":value,"resolution":"explicit_constraint_preferred"})
        condition[key]=value
        condition["attribute_sources"][key]="explicit_research_constraint"
    condition["constraints"]["environment"] = state.get("research_environment") or {}

    return condition


def structured_prompt_from_generation_condition(condition: dict[str, Any], defaults: dict[str, str] | None = None) -> str:
    defaults = defaults or GENERATOR_DEFAULTS
    values = {
        key: (condition.get(key) if condition.get(key) != UNKNOWN else defaults[key])
        for key in ATTR_KEYS
    }
    return (
        f"activity: {values['activity']}; target: {condition.get('target_context', UNKNOWN)}; "
        f"length_bin: {values['length_bin']}; charge: {values['charge_bin']}; "
        f"kr_ratio: {values['kr_bin']}; hydrophobicity: {values['hydrophobicity_bin']}; "
        f"cys: {values['cys_bin']}; toxicity: {condition.get('toxicity_objective', UNKNOWN)}"
    )


def condition_to_generator_ids(condition: dict[str, Any]) -> tuple[dict[str, int], dict[str, str]]:
    defaults_used: dict[str, str] = {}
    values: dict[str, str] = {}
    for key, default in GENERATOR_DEFAULTS.items():
        value = condition.get(key, UNKNOWN)
        if value == UNKNOWN:
            value = default
            defaults_used[key] = default
        values[key] = value
    ids = {
        "label": 0 if values["activity"] == "inactive" else 1,
        "length_bin_id": ID_MAPS["length_bin"][values["length_bin"]],
        "charge_bin_id": ID_MAPS["charge_bin"][values["charge_bin"]],
        "kr_bin_id": ID_MAPS["kr_bin"][values["kr_bin"]],
        "hydrophobicity_bin_id": ID_MAPS["hydrophobicity_bin"][values["hydrophobicity_bin"]],
        "cys_bin_id": ID_MAPS["cys_bin"][values["cys_bin"]],
    }
    return ids, defaults_used
