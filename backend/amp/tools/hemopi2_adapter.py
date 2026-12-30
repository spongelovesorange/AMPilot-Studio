"""Run the vendored HemoPI2 program and return its HC50 predictions.

HemoPI2 is a separate GPL-3.0 program (see models/hemopi2/NOTICE.md), so it is
invoked as a subprocess and nothing from it is imported here. AMPilot's own HC50
baseline reaches a held-out rank correlation of 0.195, below the 0.25 the screen
needs to order candidates; HemoPI2 reaches 0.423 on peptides absent from both of its
published datasets, which is why a hemolysis requirement can be judged again.

The program loads a protein language model on every run, so a whole batch goes in one
call and results are cached by sequence.
"""
from __future__ import annotations

import csv
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

from runtime.project_paths import repo_root, workspace_root

CANONICAL = set("ACDEFGHIKLMNPQRSTVWY")


def hemopi2_root() -> Path:
    return Path(os.getenv("AMPILOT_HEMOPI2_ROOT", str(repo_root() / "models" / "hemopi2"))).expanduser()


def _python_bin() -> str:
    """The interpreter that has numpy/pandas/scikit-learn/transformers available."""
    explicit = os.getenv("AMPILOT_HEMOPI2_PYTHON", "")
    if explicit:
        return explicit
    candidate = repo_root() / ".venv-generator" / "bin" / "python"
    return str(candidate) if candidate.exists() else sys.executable


def hemopi2_configured() -> dict[str, Any]:
    root = hemopi2_root()
    script = root / "hemopi2" / "python_scripts" / "hemopi2_regression.py"
    model = root / "hemopi2" / "Model" / "HemoPI2_reg.sav"
    weights = root / "hemopi2" / "Model" / "pytorch_model.bin"
    python = _python_bin()
    return {
        "enabled": script.exists() and model.exists() and weights.exists() and Path(python).exists(),
        "root": str(root), "script": str(script), "python": python,
        "script_exists": script.exists(), "model_exists": model.exists(),
        "weights_exist": weights.exists(),
        "program": "HemoPI2.0", "license": "GPL-3.0", "invocation": "subprocess",
        "citation": "Rathore et al., Commun Biol 8, 176 (2025); doi:10.1038/s42003-025-07615-w",
    }


@functools.lru_cache(maxsize=1)
def _model_identity() -> str:
    """A short digest of the weights this adapter will actually run.

    The cache key was the sequence alone, so a retrained or replaced model served the old
    number for every sequence already seen -- silently, and for a value a researcher reads as
    this model's prediction. The repository already pins every fetched asset by SHA-256, and
    this is the same question asked at the point of use.

    Hashed once per process and memoised: the two weight files are about 130 MB together, so
    this cannot run per call. Size and mtime would be cheaper and would also invalidate on a
    plain checkout that changed nothing, which costs recomputation for no reason.
    """
    config = hemopi2_configured()
    digest = hashlib.sha256()
    for name in ("HemoPI2_reg.sav", "pytorch_model.bin"):
        path = Path(config["root"]) / "hemopi2" / "Model" / name
        if not path.exists():
            return "absent"
        with path.open("rb") as handle:
            for block in iter(lambda: handle.read(1 << 20), b""):
                digest.update(block)
    return digest.hexdigest()[:12]


def _cache_path(sequence: str) -> Path:
    directory = workspace_root() / "cache" / "hemopi2" / _model_identity()
    directory.mkdir(parents=True, exist_ok=True)
    return directory / (hashlib.sha256(sequence.encode()).hexdigest()[:24] + ".json")


def predict_hc50(sequences: list[str], *, timeout: int | None = None) -> dict[str, Any]:
    """HC50 in uM for each usable sequence, plus a receipt describing the run.

    Unusable sequences are reported, never silently dropped or defaulted.
    """
    config = hemopi2_configured()
    wanted, skipped = [], {}
    for raw in sequences:
        sequence = str(raw or "").strip().upper()
        if len(sequence) < 5 or len(sequence) > 80 or set(sequence) - CANONICAL:
            skipped[raw] = "HemoPI2 takes 5-80 canonical residues; this sequence is outside that."
            continue
        wanted.append(sequence)

    values: dict[str, float] = {}
    pending = []
    for sequence in dict.fromkeys(wanted):
        cached = _cache_path(sequence)
        if cached.exists():
            try:
                values[sequence] = float(json.loads(cached.read_text())["hc50_uM"])
                continue
            except (ValueError, KeyError, OSError):
                pass
        pending.append(sequence)

    receipt = {"program": config["program"], "license": config["license"],
               "citation": config["citation"], "invocation": config["invocation"],
               "requested": len(wanted), "from_cache": len(values), "computed": 0,
               "skipped": skipped}
    if not config["enabled"]:
        receipt["status"] = "unavailable"
        receipt["reason"] = "The vendored HemoPI2 program or its interpreter is not present."
        return {"values": values, "receipt": receipt}
    if not pending:
        receipt["status"] = "ok"
        return {"values": values, "receipt": receipt}

    work = Path(tempfile.mkdtemp(prefix="hemopi2-"))
    try:
        fasta = work / "input.fasta"
        fasta.write_text("".join(f">S{i}\n{s}\n" for i, s in enumerate(pending)))
        # The program shells out to a bare `python3` for its feature step, so whichever
        # interpreter PATH resolves to has to carry its dependencies. Under launchd that
        # was a system python3 without pandas: the feature file was never written and the
        # run failed with a missing-file error several steps later.
        interpreter_dir = str(Path(config["python"]).parent)
        environment = {**os.environ, "HF_HOME": str(workspace_root() / "model-cache" / "huggingface"),
                       "TOKENIZERS_PARALLELISM": "false",
                       "PATH": interpreter_dir + os.pathsep + os.environ.get("PATH", "")}
        completed = subprocess.run(
            [config["python"], config["script"], "-i", str(fasta), "-o", "out.csv", "-wd", str(work)],
            cwd=str(hemopi2_root() / "hemopi2" / "python_scripts"), capture_output=True, text=True,
            env=environment, timeout=int(timeout or os.getenv("AMPILOT_HEMOPI2_TIMEOUT_SEC", "900")))
        output = work / "out.csv"
        if completed.returncode != 0 or not output.exists():
            receipt["status"] = "unavailable"
            receipt["reason"] = "HemoPI2 did not produce a result; no substitute value was used."
            receipt["stderr_tail"] = (completed.stderr or "")[-400:]
            return {"values": values, "receipt": receipt}
        with output.open() as handle:
            for row in csv.DictReader(handle):
                sequence = str(row.get("Sequence") or "").strip().upper()
                column = next((k for k in row if k and k.startswith("HC50")), None)
                try:
                    value = float(row[column])
                except (TypeError, ValueError, KeyError):
                    continue
                if sequence and value > 0:
                    values[sequence] = value
                    receipt["computed"] += 1
                    try:
                        _cache_path(sequence).write_text(json.dumps({"hc50_uM": value}))
                    except OSError:
                        pass
        receipt["status"] = "ok"
        return {"values": values, "receipt": receipt}
    except subprocess.TimeoutExpired:
        receipt["status"] = "unavailable"
        receipt["reason"] = "HemoPI2 exceeded its time budget; no substitute value was used."
        return {"values": values, "receipt": receipt}
    finally:
        shutil.rmtree(work, ignore_errors=True)
