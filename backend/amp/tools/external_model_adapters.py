"""Adapters for optional external AMP prediction tools.

These adapters are deliberately optional. The AMPilot service must keep running
when a third-party model has old dependencies, no local executable, or a missing
model file. In those cases the adapter returns a visible status row instead of a
fabricated prediction.
"""
from __future__ import annotations

import csv
import gzip
import json
import os
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path
from typing import Any

from amp.tools.sequence_utils import normalize_sequence
from runtime.project_paths import runtime_root


MODEL_SOURCE_ROOT = runtime_root() / "external_models" / "sources"
MODEL_BIN_ROOT = runtime_root() / "external_models" / "bin"
MODEL_SOURCE_MANIFEST = runtime_root() / "external_models" / "external_model_source_manifest.json"


EXTERNAL_MODEL_REGISTRY: list[dict[str, Any]] = [
    {
        "model_id": "macrel",
        "display_name": "Macrel",
        "role": "AMP and hemolysis classifier adapter",
        "tasks": ["amp_classification", "hemolysis_context"],
        "source_url": "https://github.com/BigDataBiology/macrel",
        "repo_url": "https://github.com/BigDataBiology/macrel.git",
        "documentation_url": "https://macrel.readthedocs.io/",
        "license": "MIT",
        "default_source_dir": "macrel",
        "command_env": "AEGIS_MACREL_CMD",
        "command_candidates": ["macrel"],
        "install_hint": "Install in a separate environment, for example: conda create -n aegis-macrel -c bioconda macrel",
        "runtime_notes": ["Runs as: macrel peptides --fasta input.faa --output output_dir"],
        "execution_mode": "cli",
    },
    {
        "model_id": "peptidebert",
        "display_name": "PeptideBERT",
        "role": "Hemolysis, solubility, and non-fouling second-opinion adapter",
        "tasks": ["hemolysis_context", "solubility_context", "non_fouling_context"],
        "source_url": "https://github.com/ChakradharG/PeptideBERT",
        "repo_url": "https://github.com/ChakradharG/PeptideBERT.git",
        "documentation_url": "https://github.com/ChakradharG/PeptideBERT",
        "license": "source-bound",
        "default_source_dir": "PeptideBERT",
        "command_env": "AEGIS_PEPTIDEBERT_CMD",
        "command_candidates": [],
        "install_hint": "Configure a reviewed local PeptideBERT batch inference command and checkpoint hash before enabling.",
        "runtime_notes": ["Second-opinion model only until local calibration, OOD, and checkpoint provenance are attached."],
        "execution_mode": "external_command_required",
    },
    {
        "model_id": "toxinpred3",
        "display_name": "ToxinPred3",
        "role": "General peptide toxicity adapter",
        "tasks": ["toxicity_context"],
        "source_url": "https://github.com/raghavagps/toxinpred3",
        "repo_url": "https://github.com/raghavagps/toxinpred3.git",
        "documentation_url": "https://github.com/raghavagps/toxinpred3",
        "license": "GPL-3.0",
        "default_source_dir": "toxinpred3",
        "command_env": "AEGIS_TOXINPRED3_CMD",
        "command_candidates": ["aegis-toxinpred3", "toxinpred3"],
        "install_hint": "Runs locally through toxinpred3 CLI. Product redistribution still needs license review.",
        "runtime_notes": ["General toxicity model; do not describe it as hemolysis-specific or cell-type-specific safety evidence."],
        "execution_mode": "cli",
    },
    {
        "model_id": "amplify",
        "display_name": "AMPlify",
        "role": "Deep-learning AMP classifier adapter",
        "tasks": ["amp_classification"],
        "source_url": "https://github.com/BirolLab/AMPlify",
        "repo_url": "https://github.com/BirolLab/AMPlify.git",
        "documentation_url": "https://github.com/BirolLab/AMPlify",
        "license": "GPL-3.0",
        "default_source_dir": "AMPlify",
        "command_env": "AEGIS_AMPLIFY_CMD",
        "command_candidates": ["AMPlify"],
        "license_gate_env": "AEGIS_ENABLE_GPL3_MODELS",
        "install_hint": "Install in a separate Python 3.6 / TensorFlow 1.12 environment, then expose the AMPlify command.",
        "runtime_notes": ["Runs as: AMPlify -s input.faa -od output_dir -of tsv"],
        "execution_mode": "cli",
        "dependency_note": "The upstream README lists Python 3.6, Keras 2.2.4, TensorFlow 1.12, and older numpy/h5py constraints.",
    },
    {
        "model_id": "am_peppy",
        "display_name": "amPEPpy",
        "role": "Portable random-forest AMP classifier adapter",
        "tasks": ["amp_classification"],
        "source_url": "https://github.com/tlawrence3/amPEPpy",
        "repo_url": "https://github.com/tlawrence3/amPEPpy.git",
        "documentation_url": "https://github.com/tlawrence3/amPEPpy",
        "license": "GPL-3.0",
        "default_source_dir": "amPEPpy",
        "command_env": "AEGIS_AMPEPPY_CMD",
        "command_candidates": ["ampep"],
        "model_env": "AEGIS_AMPEPPY_MODEL",
        "install_hint": "Install in a separate Python environment, then expose ampep and a reviewed pretrained model path.",
        "runtime_notes": ["Runs as: ampep predict -m model -i input.faa -o output.tsv --seed 2012"],
        "execution_mode": "cli_with_model",
    },
    {
        "model_id": "ampir",
        "display_name": "ampir",
        "role": "R package AMP classifier adapter",
        "tasks": ["amp_classification"],
        "source_url": "https://github.com/Legana/ampir",
        "repo_url": "https://github.com/Legana/ampir.git",
        "documentation_url": "https://github.com/Legana/ampir",
        "license": "source-bound",
        "default_source_dir": "ampir",
        "command_env": "AEGIS_AMPIR_RSCRIPT",
        "command_candidates": ["Rscript"],
        "install_hint": "Install R and the ampir package in a separate R environment before enabling this adapter.",
        "runtime_notes": ["Discovery only until an R runtime and ampir package are configured."],
        "execution_mode": "manual_r",
    },
    {
        "model_id": "amp_scanner_v2",
        "display_name": "AMP Scanner v2",
        "role": "Deep-learning AMP classifier adapter",
        "tasks": ["amp_classification"],
        "source_url": "https://github.com/dan-veltri/amp-scanner-v2",
        "repo_url": "https://github.com/dan-veltri/amp-scanner-v2.git",
        "documentation_url": "https://github.com/dan-veltri/amp-scanner-v2",
        "license": "GPL-3.0",
        "default_source_dir": "amp-scanner-v2",
        "command_env": "AEGIS_AMPSCANNER_CMD",
        "command_candidates": [],
        "install_hint": "Review the legacy TensorFlow runtime in a separate environment before enabling this adapter.",
        "runtime_notes": ["Source is tracked for review; execution requires a reviewed legacy runtime wrapper."],
        "execution_mode": "external_command_required",
        "dependency_note": "Legacy TensorFlow model; keep isolated from the AMPilot service environment.",
    },
    {
        "model_id": "hemopi2",
        "display_name": "HemoPI2",
        "role": "Hemolytic peptide classification/regression adapter",
        "tasks": ["hemolysis_context"],
        "source_url": "https://github.com/raghavagps/HemoPI2",
        "repo_url": "https://github.com/raghavagps/HemoPI2.git",
        "documentation_url": "https://github.com/raghavagps/HemoPI2",
        "license": "source-bound",
        "default_source_dir": "HemoPI2",
        "command_env": "AEGIS_HEMOPI2_CMD",
        "command_candidates": [],
        "install_hint": "Configure a reviewed local HemoPI2 command with AEGIS_HEMOPI2_CMD before enabling inference.",
        "runtime_notes": ["Source is tracked for review; no hidden remote submission is used."],
        "execution_mode": "external_command_required",
    },
    {
        "model_id": "toxinpred2",
        "display_name": "ToxinPred2",
        "role": "Deprecated peptide toxicity review adapter; use ToxinPred3 for new work",
        "tasks": ["toxicity_context"],
        "source_url": "https://github.com/raghavagps/toxinpred2",
        "repo_url": "https://github.com/raghavagps/toxinpred2.git",
        "documentation_url": "https://webs.iiitd.edu.in/raghava/toxinpred2/",
        "license": "standalone_source_and_webserver",
        "default_source_dir": "toxinpred2",
        "command_env": "AEGIS_TOXINPRED2_CMD",
        "command_candidates": [],
        "install_hint": "Configure a reviewed local command with AEGIS_TOXINPRED2_CMD. Remote web submission is not used by default.",
        "runtime_notes": ["Remote webserver calls remain disabled by default for candidate sequence privacy."],
        "execution_mode": "external_command_required",
    },
    {
        "model_id": "tamper",
        "display_name": "tAMPer",
        "role": "Toxicity model with sequence and structure-dependent inputs",
        "tasks": ["toxicity_context", "structure_dependent_review"],
        "source_url": "https://github.com/BirolLab/tAMPer",
        "repo_url": "https://github.com/BirolLab/tAMPer.git",
        "documentation_url": "https://github.com/BirolLab/tAMPer",
        "license": "source-bound",
        "default_source_dir": "tAMPer",
        "command_env": "AEGIS_TAMPER_CMD",
        "command_candidates": [],
        "install_hint": "Configure a reviewed tAMPer runner only when required structure-generation dependencies are available.",
        "runtime_notes": ["Not run from AMPilot unless a local reviewed structure-aware runner is configured."],
        "execution_mode": "external_command_required",
    },
    {
        "model_id": "amp_identifier",
        "display_name": "AMPIdentifier",
        "role": "Ensemble AMP classifier toolkit adapter",
        "tasks": ["amp_classification"],
        "source_url": "https://github.com/madsondeluna/AMPIdentifier",
        "repo_url": "https://github.com/madsondeluna/AMPIdentifier.git",
        "documentation_url": "https://github.com/madsondeluna/AMPIdentifier",
        "license": "MIT",
        "default_source_dir": "AMPIdentifier",
        "command_env": "AEGIS_AMPIDENTIFIER_CMD",
        "command_candidates": [],
        "install_hint": "Configure a reviewed local AMPIdentifier CLI wrapper before enabling inference.",
        "runtime_notes": ["Source is tracked for review; execution requires a reviewed wrapper."],
        "execution_mode": "external_command_required",
    },
]


def _source_path(row: dict[str, Any]) -> Path:
    return MODEL_SOURCE_ROOT / str(row.get("default_source_dir") or row["model_id"])


@lru_cache(maxsize=1)
def _source_metadata_by_model() -> dict[str, dict[str, Any]]:
    if not MODEL_SOURCE_MANIFEST.exists():
        return {}
    try:
        payload = json.loads(MODEL_SOURCE_MANIFEST.read_text(encoding="utf-8"))
    except Exception:
        return {}
    rows = payload.get("rows", []) if isinstance(payload, dict) else []
    return {str(row.get("model_id")): row for row in rows if isinstance(row, dict) and row.get("model_id")}


def _configured_command(row: dict[str, Any]) -> str:
    env_name = str(row.get("command_env") or "")
    if env_name and os.environ.get(env_name):
        return str(os.environ[env_name])
    for command in row.get("command_candidates", []) or []:
        candidate = MODEL_BIN_ROOT / str(command)
        if candidate.exists() and os.access(candidate, os.X_OK):
            return str(candidate)
        found = shutil.which(str(command))
        if found:
            return found
    return ""


def _model_dir(row: dict[str, Any]) -> str:
    env_name = str(row.get("command_env") or "")
    value = str(os.environ.get(env_name) or "").strip()
    return value if value and Path(value).exists() else ""


def _adapter_status(row: dict[str, Any]) -> dict[str, Any]:
    source_path = _source_path(row)
    command = _configured_command(row)
    source_present = source_path.exists()
    source_metadata = _source_metadata_by_model().get(str(row["model_id"]), {})
    metadata_present = str(source_metadata.get("status") or "").startswith("metadata_")
    execution_mode = str(row.get("execution_mode") or "")
    if execution_mode == "model_dir":
        configured_dir = _model_dir(row)
        status = "available" if configured_dir else ("source_available_model_dir_missing" if source_present else "not_configured")
        command = configured_dir
    elif execution_mode in {"manual_r", "external_command_required"}:
        status = "available" if command and execution_mode == "external_command_required" else "source_available_manual_runtime_required" if source_present else "not_configured"
    else:
        status = "available" if command else ("source_available_command_missing" if source_present else "not_configured")

    if row["model_id"] == "amplify" and not command:
        status = "incompatible_runtime_or_command_missing" if source_present else "not_configured"
    if status == "not_configured" and metadata_present:
        status = "source_metadata_available_command_missing"
    if row["model_id"] == "amplify" and status == "source_metadata_available_command_missing":
        status = "source_metadata_available_legacy_runtime_required"
    license_gate_env = str(row.get("license_gate_env") or "").strip()
    license_gate_required = bool(license_gate_env) and os.environ.get(license_gate_env, "").strip() != "1"
    if license_gate_required and status in {"available", "source_available_command_missing", "source_metadata_available_command_missing", "source_metadata_available_legacy_runtime_required", "incompatible_runtime_or_command_missing"}:
        status = "license_gate_required"

    return {
        "model_id": row["model_id"],
        "display_name": row.get("display_name", row["model_id"]),
        "status": status,
        "role": row.get("role", ""),
        "tasks": row.get("tasks", []),
        "source_url": row.get("source_url", ""),
        "repo_url": row.get("repo_url", row.get("source_url", "")),
        "documentation_url": row.get("documentation_url", ""),
        "license": row.get("license", ""),
        "source_path": str(source_path),
        "source_present": source_present,
        "source_metadata_present": bool(metadata_present),
        "source_metadata_status": source_metadata.get("status", ""),
        "source_commit": source_metadata.get("commit", ""),
        "source_default_branch": source_metadata.get("default_branch", ""),
        "source_description": source_metadata.get("description", ""),
        "command": command,
        "command_env": row.get("command_env", ""),
        "license_gate_env": license_gate_env,
        "license_gate_required": license_gate_required,
        "execution_mode": execution_mode,
        "install_hint": row.get("install_hint", ""),
        "dependency_note": row.get("dependency_note", ""),
        "runtime_notes": row.get("runtime_notes", []),
        "input_projection": "canonical_sequence_only",
        "limitations": [
            "External model output is review evidence only, not measured activity, measured safety, salt validation, or formulation performance.",
            "Unavailable adapters are reported explicitly and are never simulated.",
        ],
    }


def discover_external_model_adapters() -> dict[str, Any]:
    adapters = [_adapter_status(row) for row in EXTERNAL_MODEL_REGISTRY]
    return {
        "schema": "external_model_adapter_manifest_v1",
        "source_root": str(MODEL_SOURCE_ROOT),
        "online_model_calls_enabled": False,
        "raw_sequences_written_to_manifest": False,
        "adapters": adapters,
        "summary": {
            "configured": sum(1 for row in adapters if row.get("status") == "available"),
            "not_configured": sum(1 for row in adapters if row.get("status") != "available"),
            "total": len(adapters),
        },
        "policy": "Adapters execute local reviewed tools only. Remote webserver sequence submission is disabled by default.",
    }


def _write_fasta(candidates: list[dict[str, Any]], path: Path) -> dict[str, str]:
    id_map: dict[str, str] = {}
    lines: list[str] = []
    for index, cand in enumerate(candidates, start=1):
        cid = str(cand.get("candidate_id") or cand.get("id") or f"SEQ_{index:03d}").strip() or f"SEQ_{index:03d}"
        seq = normalize_sequence(str(cand.get("sequence") or cand.get("sequence_canonical") or ""))
        if not seq:
            continue
        safe_id = "".join(char if char.isalnum() or char in {"_", "-", "."} else "_" for char in cid)
        id_map[safe_id] = cid
        lines.extend([f">{safe_id}", seq])
    path.write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")
    return id_map


def _float_or_none(value: Any) -> float | None:
    try:
        return round(float(str(value).strip()), 6)
    except Exception:
        return None


def _pick_column(row: dict[str, Any], options: list[str]) -> Any:
    lowered = {str(key).lower().strip(): value for key, value in row.items()}
    for option in options:
        if option.lower() in lowered:
            return lowered[option.lower()]
    for key, value in lowered.items():
        if any(option.lower() in key for option in options):
            return value
    return None


def _read_table_rows(path: Path) -> list[dict[str, Any]]:
    if path.suffix == ".gz":
        with gzip.open(path, "rt", encoding="utf-8", errors="ignore") as handle:
            text = handle.read()
    else:
        text = path.read_text(encoding="utf-8", errors="ignore")
    text = "\n".join(line for line in text.splitlines() if line and not line.lstrip().startswith("#"))
    sample = text[:2048]
    delimiter = "\t"
    try:
        delimiter = csv.Sniffer().sniff(sample, delimiters="\t,;").delimiter
    except Exception:
        delimiter = "\t" if "\t" in sample else ","
    raw_rows = [row for row in csv.reader(text.splitlines(), delimiter=delimiter) if row]
    if not raw_rows:
        return []
    first = [cell.strip().lower() for cell in raw_rows[0]]
    has_header = any(token in " ".join(first) for token in ("id", "name", "prob", "prediction", "sequence"))
    if has_header:
        headers = [cell.strip() or f"column_{idx}" for idx, cell in enumerate(raw_rows[0], start=1)]
        return [dict(zip(headers, row)) for row in raw_rows[1:]]
    out = []
    for row in raw_rows:
        out.append({f"column_{idx}": value for idx, value in enumerate(row, start=1)})
    return out


def _candidate_result(
    *,
    model_id: str,
    candidate_id: str,
    task: str,
    value: dict[str, Any],
    source_url: str,
    warning: str,
) -> dict[str, Any]:
    return {
        "model_name": model_id,
        "model_family": "external_adapter",
        "external_adapter": True,
        "candidate_id": candidate_id,
        "task": task,
        "prediction_type": task,
        "value": value,
        "status": "computed",
        "confidence_interval": "not_reported_by_adapter",
        "uncertainty": "external_model_review_required",
        "out_of_domain": False,
        "calibration_status": "source_model_card_required",
        "evidence_grade": "E4",
        "warning": warning,
        "source_url": source_url,
        "limitations": [
            "External model output only; not a measured endpoint.",
            "No final candidate decision is made from this output.",
        ],
    }


def _find_prediction_files(output_dir: Path) -> list[Path]:
    patterns = ["*.prediction", "*.prediction.gz", "*.predictions", "*.predictions.gz", "*.tsv", "*.tsv.gz", "*.txt", "*.txt.gz", "*.csv", "*.csv.gz"]
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(output_dir.rglob(pattern)))
    return [path for path in files if path.is_file() and path.stat().st_size > 0]


def _parse_macrel_outputs(output_dir: Path, id_map: dict[str, str]) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for path in _find_prediction_files(output_dir):
        for row in _read_table_rows(path):
            raw_id = str(_pick_column(row, ["access", "accession", "sequence_access_code", "seq_id", "id", "name", "column_1"]) or "").strip()
            cid = id_map.get(raw_id, raw_id)
            if cid not in set(id_map.values()):
                continue
            amp_score = _float_or_none(
                _pick_column(row, ["amp_probability", "probability_amp", "probability", "amp_prob", "column_4"])
            )
            hemolysis_score = _float_or_none(
                _pick_column(row, ["hemolysis_probability", "hemolytic_probability", "hemolytic_activity_probability", "column_6"])
            )
            classification = _pick_column(row, ["is_amp", "classification", "prediction", "class", "column_4"])
            hemolysis_label = _pick_column(row, ["hemolysis", "hemolytic", "hemolytic_activity", "column_5"])
            value: dict[str, Any] = {
                "classification": classification,
                "amp_score": amp_score,
                "hemolysis_score": hemolysis_score,
                "hemolysis_label": hemolysis_label,
            }
            if amp_score is not None and 0.0 <= amp_score <= 1.0:
                value["amp_probability"] = amp_score
            if hemolysis_score is not None and 0.0 <= hemolysis_score <= 1.0:
                value["hemolysis_probability"] = hemolysis_score
            outputs.append(
                _candidate_result(
                    model_id="macrel",
                    candidate_id=cid,
                    task="external AMP and hemolysis classifier output",
                    value=value,
                    source_url="https://github.com/BigDataBiology/macrel",
                    warning="Macrel local adapter output. Raw scores are shown as scores unless they are bounded probabilities.",
                )
            )
    return outputs


def _parse_amplify_outputs(output_dir: Path, id_map: dict[str, str]) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for path in _find_prediction_files(output_dir):
        for row in _read_table_rows(path):
            raw_id = str(_pick_column(row, ["seq_id", "sequence_id", "id", "name", "header", "column_1"]) or "").strip()
            cid = id_map.get(raw_id, raw_id)
            if cid not in set(id_map.values()):
                continue
            amp_probability = _float_or_none(_pick_column(row, ["probability", "amp_probability", "score", "column_2", "column_3"]))
            label = _pick_column(row, ["prediction", "label", "class", "column_2"])
            outputs.append(
                _candidate_result(
                    model_id="amplify",
                    candidate_id=cid,
                    task="external AMP classifier output",
                    value={"amp_probability": amp_probability, "classification": label},
                    source_url="https://github.com/bcgsc/AMPlify",
                    warning="AMPlify local adapter output; legacy TensorFlow model requires separate environment review.",
                )
            )
    return outputs


def _run_command(command: list[str], timeout_seconds: int, *, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, check=False, capture_output=True, text=True, timeout=timeout_seconds, cwd=str(cwd) if cwd else None)


def _run_macrel(adapter: dict[str, Any], candidates: list[dict[str, Any]], timeout_seconds: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    command = str(adapter.get("command") or "")
    if not command:
        return [], adapter
    with tempfile.TemporaryDirectory(prefix="aegis_macrel_") as tmp:
        tmpdir = Path(tmp)
        fasta = tmpdir / "candidates.faa"
        output_dir = tmpdir / "macrel_output"
        id_map = _write_fasta(candidates, fasta)
        if not id_map:
            adapter["status"] = "skipped_no_candidate_sequences"
            return [], adapter
        proc = _run_command([command, "peptides", "--fasta", str(fasta), "--output", str(output_dir), "--keep-negatives"], timeout_seconds)
        adapter["last_run"] = {"returncode": proc.returncode, "stderr_tail": proc.stderr[-400:]}
        if proc.returncode != 0:
            adapter["status"] = "failed"
            adapter["error"] = proc.stderr[-800:] or proc.stdout[-800:] or "Macrel command failed."
            return [], adapter
        outputs = _parse_macrel_outputs(output_dir, id_map)
        adapter["status"] = "computed" if outputs else "completed_no_rows"
        adapter["output_count"] = len(outputs)
        return outputs, adapter


def _parse_toxinpred3_outputs(output_path: Path, id_map: dict[str, str]) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    if not output_path.exists() or output_path.stat().st_size <= 0:
        return outputs
    for row in _read_table_rows(output_path):
        raw_id = str(_pick_column(row, ["ID", "Subject", "Name", "seq_id", "id", "column_1"]) or "").strip().replace(">", "")
        cid = id_map.get(raw_id, raw_id)
        if cid not in set(id_map.values()):
            continue
        score = _float_or_none(_pick_column(row, ["Hybrid Score", "ML Score", "Score", "toxicity_score", "column_3"]))
        ppv = _float_or_none(_pick_column(row, ["PPV", "probability", "toxicity_probability"]))
        label = _pick_column(row, ["Prediction", "class", "label"])
        outputs.append(
            _candidate_result(
                model_id="toxinpred3",
                candidate_id=cid,
                task="general peptide toxicity classifier output",
                value={
                    "toxicity_score": score,
                    "toxicity_probability": ppv,
                    "classification": label,
                },
                source_url="https://github.com/raghavagps/toxinpred3",
                warning="ToxinPred3 local output; general peptide toxicity only, not hemolysis or cell-specific safety evidence.",
            )
        )
    return outputs


def _run_toxinpred3(adapter: dict[str, Any], candidates: list[dict[str, Any]], timeout_seconds: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    command = str(adapter.get("command") or "")
    if not command:
        return [], adapter
    with tempfile.TemporaryDirectory(prefix="aegis_toxinpred3_") as tmp:
        tmpdir = Path(tmp)
        fasta = tmpdir / "candidates.faa"
        output_path = tmpdir / "toxinpred3_output.csv"
        id_map = _write_fasta(candidates, fasta)
        if not id_map:
            adapter["status"] = "skipped_no_candidate_sequences"
            return [], adapter
        if len(id_map) == 1:
            with fasta.open("a", encoding="utf-8") as handle:
                handle.write(">__aegis_dummy_sequence_for_toxinpred3_shape__\nACDEFGHIK\n")
        proc = _run_command([command, "-i", str(fasta), "-o", str(output_path), "-m", "1", "-d", "2"], timeout_seconds, cwd=tmpdir)
        adapter["last_run"] = {"returncode": proc.returncode, "stderr_tail": proc.stderr[-400:], "stdout_tail": proc.stdout[-400:]}
        if proc.returncode != 0:
            adapter["status"] = "failed"
            adapter["error"] = proc.stderr[-800:] or proc.stdout[-800:] or "ToxinPred3 command failed."
            return [], adapter
        outputs = _parse_toxinpred3_outputs(output_path, id_map)
        adapter["status"] = "computed" if outputs else "completed_no_rows"
        adapter["output_count"] = len(outputs)
        return outputs, adapter


def _run_amplify(adapter: dict[str, Any], candidates: list[dict[str, Any]], timeout_seconds: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    command = str(adapter.get("command") or "")
    if not command:
        return [], adapter
    with tempfile.TemporaryDirectory(prefix="aegis_amplify_") as tmp:
        tmpdir = Path(tmp)
        fasta = tmpdir / "candidates.faa"
        output_dir = tmpdir / "amplify_output"
        id_map = _write_fasta(candidates, fasta)
        if not id_map:
            adapter["status"] = "skipped_no_candidate_sequences"
            return [], adapter
        proc = _run_command([command, "-s", str(fasta), "-od", str(output_dir), "-of", "tsv", "-sub", "off", "-att", "off"], timeout_seconds)
        adapter["last_run"] = {"returncode": proc.returncode, "stderr_tail": proc.stderr[-400:]}
        if proc.returncode != 0:
            adapter["status"] = "failed"
            adapter["error"] = proc.stderr[-800:] or proc.stdout[-800:] or "AMPlify command failed."
            return [], adapter
        outputs = _parse_amplify_outputs(output_dir, id_map)
        adapter["status"] = "computed" if outputs else "completed_no_rows"
        adapter["output_count"] = len(outputs)
        return outputs, adapter


def _find_ampeppy_model(adapter: dict[str, Any]) -> str:
    env_name = str(adapter.get("model_env") or "AEGIS_AMPEPPY_MODEL")
    if os.environ.get(env_name) and Path(os.environ[env_name]).exists():
        return os.environ[env_name]
    source_path = Path(str(adapter.get("source_path") or ""))
    for pattern in ("pretrained_models/*.model", "pretrained_models/*model*", "**/amPEP.model"):
        matches = sorted(source_path.glob(pattern)) if source_path.exists() else []
        for path in matches:
            if path.is_file():
                return str(path)
    return ""


def _parse_ampeppy_outputs(output_path: Path, id_map: dict[str, str]) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    if not output_path.exists():
        return outputs
    for row in _read_table_rows(output_path):
        raw_id = str(_pick_column(row, ["name", "id", "sequence_id", "seq_id", "column_1"]) or "").strip()
        cid = id_map.get(raw_id, raw_id)
        if cid not in set(id_map.values()):
            continue
        score = _float_or_none(_pick_column(row, ["probability", "score", "amp_probability", "column_2", "column_3"]))
        label = _pick_column(row, ["prediction", "classification", "label", "class", "column_2"])
        outputs.append(
            _candidate_result(
                model_id="am_peppy",
                candidate_id=cid,
                task="external AMP random-forest classifier output",
                value={"amp_probability": score, "classification": label},
                source_url="https://github.com/tlawrence3/amPEPpy",
                warning="amPEPpy local adapter output; review model provenance and calibration before use.",
            )
        )
    return outputs


def _run_ampeppy(adapter: dict[str, Any], candidates: list[dict[str, Any]], timeout_seconds: int) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    command = str(adapter.get("command") or "")
    model_path = _find_ampeppy_model(adapter)
    adapter["model_path"] = model_path
    if not command:
        return [], adapter
    if not model_path:
        adapter["status"] = "source_available_model_missing" if adapter.get("source_present") else "model_missing"
        adapter["error"] = "amPEPpy command is available but no reviewed model path was found."
        return [], adapter
    with tempfile.TemporaryDirectory(prefix="aegis_ampeppy_") as tmp:
        tmpdir = Path(tmp)
        fasta = tmpdir / "candidates.faa"
        output_path = tmpdir / "ampeppy_results.tsv"
        id_map = _write_fasta(candidates, fasta)
        if not id_map:
            adapter["status"] = "skipped_no_candidate_sequences"
            return [], adapter
        proc = _run_command([command, "predict", "-m", model_path, "-i", str(fasta), "-o", str(output_path), "--seed", "2012"], timeout_seconds)
        adapter["last_run"] = {"returncode": proc.returncode, "stderr_tail": proc.stderr[-400:]}
        if proc.returncode != 0:
            adapter["status"] = "failed"
            adapter["error"] = proc.stderr[-800:] or proc.stdout[-800:] or "amPEPpy command failed."
            return [], adapter
        outputs = _parse_ampeppy_outputs(output_path, id_map)
        adapter["status"] = "computed" if outputs else "completed_no_rows"
        adapter["output_count"] = len(outputs)
        return outputs, adapter


def run_external_model_adapters(
    candidates: list[dict[str, Any]],
    *,
    scenario: dict[str, Any] | None = None,
    timeout_seconds: int = 120,
) -> dict[str, Any]:
    """Run locally configured external adapters and return outputs plus manifest."""
    del scenario  # Reserved for target-aware adapters; do not route remote calls from scenario text.
    manifest = discover_external_model_adapters()
    outputs: list[dict[str, Any]] = []
    updated_adapters = []
    for adapter in manifest["adapters"]:
        row = dict(adapter)
        try:
            if row.get("status") == "available" and row.get("model_id") == "macrel":
                rows, row = _run_macrel(row, candidates, timeout_seconds)
                outputs.extend(rows)
            elif row.get("status") == "available" and row.get("model_id") == "toxinpred3":
                rows, row = _run_toxinpred3(row, candidates, timeout_seconds)
                outputs.extend(rows)
            elif row.get("status") == "available" and row.get("model_id") == "amplify":
                rows, row = _run_amplify(row, candidates, timeout_seconds)
                outputs.extend(rows)
            elif row.get("status") == "available" and row.get("model_id") == "am_peppy":
                rows, row = _run_ampeppy(row, candidates, timeout_seconds)
                outputs.extend(rows)
            elif row.get("status") == "available":
                row["status"] = "available_not_executed"
                row["limitations"] = list(row.get("limitations", [])) + ["This adapter is discovered but requires a task-specific reviewed runner before execution."]
        except subprocess.TimeoutExpired:
            row["status"] = "failed_timeout"
            row["error"] = f"Adapter exceeded {timeout_seconds} second timeout."
        except Exception as exc:
            row["status"] = "failed"
            row["error"] = str(exc)[:800]
        updated_adapters.append(row)
    manifest["adapters"] = updated_adapters
    manifest["summary"] = {
        "configured": sum(1 for row in updated_adapters if row.get("status") in {"available", "computed", "completed_no_rows", "available_not_executed"}),
        "computed": sum(1 for row in updated_adapters if row.get("status") == "computed"),
        "not_configured": sum(1 for row in updated_adapters if row.get("status") not in {"available", "computed", "completed_no_rows", "available_not_executed"}),
        "output_count": len(outputs),
        "total": len(updated_adapters),
    }
    return {"schema": "external_model_adapter_run_v1", "outputs": outputs, "manifest": manifest}
