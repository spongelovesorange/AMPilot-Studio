"""Concentration and assay-unit normalization for AMP evidence records."""
from __future__ import annotations

import re
from typing import Any


CONCENTRATION_ALIASES = {
    "um": "uM",
    "μm": "uM",
    "µm": "uM",
    "umol/l": "uM",
    "µmol/l": "uM",
    "μmol/l": "uM",
    "ug/ml": "ug/mL",
    "µg/ml": "ug/mL",
    "μg/ml": "ug/mL",
    "microgram/ml": "ug/mL",
    "mg/l": "ug/mL",
    "ng/ml": "ng/mL",
    "mm": "zone_mm",
    "%": "percent",
    "percent": "percent",
}

ASSAY_TYPES_REQUIRING_CONCENTRATION = {"MIC", "MBC", "HC50", "IC50", "cytotoxicity", "hemolysis"}


def parse_numeric_value(value: Any) -> float | None:
    text = str(value or "").strip()
    match = re.search(r"[-+]?\d+(?:\.\d+)?", text)
    return float(match.group(0)) if match else None


def canonical_unit(unit: str) -> str:
    raw = str(unit or "").strip()
    normalized = raw.lower().replace("μ", "u").replace("µ", "u").replace(" ", "")
    if normalized in {"ug/ml", "microgram/ml"}:
        return "ug/mL"
    if normalized in {"um", "umol/l", "umolar"}:
        return "uM"
    if normalized in {"ng/ml"}:
        return "ng/mL"
    if normalized in {"mg/l"}:
        return "ug/mL"
    if normalized in {"%", "percent", "percentage"}:
        return "percent"
    if normalized in {"mm", "zone", "zone_mm"}:
        return "zone_mm"
    return raw


def normalize_concentration(
    value: Any,
    unit: str,
    molecular_weight_da: float | None = None,
    assay_type: str | None = None,
) -> dict[str, Any]:
    numeric = parse_numeric_value(value)
    raw_unit = str(unit or "").strip()
    unit_c = canonical_unit(raw_unit)
    assay = str(assay_type or "").strip()
    if numeric is None:
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "unit": unit_c,
            "normalized_value_uM": None,
            "comparable": False,
            "reason": "non_numeric_value",
        }
    if unit_c == "uM":
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "value": numeric,
            "unit": unit_c,
            "normalized_value_uM": round(numeric, 6),
            "comparable": True,
            "reason": "already_uM",
        }
    if unit_c == "ug/mL":
        if not molecular_weight_da:
            return {
                "raw_value": value,
                "raw_unit": raw_unit,
                "value": numeric,
                "unit": unit_c,
                "normalized_value_uM": None,
                "comparable": False,
                "reason": "molecular_weight_required",
            }
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "value": numeric,
            "unit": unit_c,
            "normalized_value_uM": round(numeric * 1000.0 / float(molecular_weight_da), 6),
            "comparable": True,
            "reason": "converted_ug_ml_to_uM",
        }
    if unit_c == "ng/mL":
        if not molecular_weight_da:
            return {
                "raw_value": value,
                "raw_unit": raw_unit,
                "value": numeric,
                "unit": unit_c,
                "normalized_value_uM": None,
                "comparable": False,
                "reason": "molecular_weight_required",
            }
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "value": numeric,
            "unit": unit_c,
            "normalized_value_uM": round(numeric / float(molecular_weight_da), 6),
            "comparable": True,
            "reason": "converted_ng_ml_to_uM",
        }
    if unit_c == "percent":
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "value": numeric,
            "unit": unit_c,
            "normalized_value_uM": None,
            "comparable": False,
            "reason": "percent_endpoint_not_concentration",
        }
    if unit_c == "zone_mm":
        return {
            "raw_value": value,
            "raw_unit": raw_unit,
            "value": numeric,
            "unit": unit_c,
            "normalized_value_uM": None,
            "comparable": False,
            "reason": "zone_of_inhibition_not_concentration",
        }
    return {
        "raw_value": value,
        "raw_unit": raw_unit,
        "value": numeric,
        "unit": unit_c,
        "normalized_value_uM": None,
        "comparable": False,
        "reason": "unsupported_unit" if assay in ASSAY_TYPES_REQUIRING_CONCENTRATION else "not_required_for_assay",
    }


def assay_condition_match(a: dict[str, Any] | None, b: dict[str, Any] | None) -> dict[str, Any]:
    a = a or {}
    b = b or {}
    fields = ["target_species", "target_strain", "assay_type", "medium", "salt", "serum", "pH", "temperature"]
    result = {}
    comparable = True
    missing = []
    mismatched = []
    for field in fields:
        av = str(a.get(field, "") or "").strip().lower()
        bv = str(b.get(field, "") or "").strip().lower()
        if not av or not bv:
            missing.append(field)
            result[field] = "unknown"
            comparable = False
        elif av == bv:
            result[field] = "match"
        else:
            result[field] = "mismatch"
            comparable = False
            mismatched.append(field)
    return {"comparable": comparable, "fields": result, "missing": missing, "mismatched": mismatched}
