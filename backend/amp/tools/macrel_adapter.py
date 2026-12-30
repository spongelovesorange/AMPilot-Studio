"""Macrel: a published AMP classifier and hemolysis classifier, run as a subprocess.

Eight of this deployment's nine predictions were its own random forests with no citable
publication. Macrel is the first replacement that is published, offline-capable and licensed
compatibly:

    Santos-Júnior CD, Pan S, Zhao X-M, Coelho LP. "Macrel: antimicrobial peptide screening in
    genomes and metagenomes." PeerJ 2020;8:e10555. doi:10.7717/peerj.10555

MIT licence, pip-installable, pinned at 4 decimal places in requirements. It was one of the six
classifiers the global-microbiome survey (Cell 2024) required agreement from before calling a
sequence an AMP, so it is a tool the field actually uses rather than one that merely exists.

It replaces `amp_classifier_proxy`, which this deployment EXCLUDED from every evaluation as
"Rule proxy, not a validated biological endpoint" -- so AMP probability went from a number
nobody was allowed to see to one with a paper behind it. Its hemolysis call sits beside
HemoPI2's as a second published opinion rather than replacing it.

Two behaviours of the program that have to be handled rather than inherited:

  --keep-negatives is mandatory here. By default Macrel prints only the sequences it predicts
  ARE antimicrobial, so a batch of sixteen candidates comes back with eleven rows and a caller
  aligning by position gets another peptide's probability. Verified: of six reference
  sequences, the two non-amphipathic controls were absent from the default output entirely.

  Every sequence is matched back by its own sequence, never by row order, and a sequence
  missing from the output is reported as missing rather than defaulted. That is the same class
  of defect as APEX silently dropping peptides over 50 residues.

  No test fails if that matching is changed to row order, and the reason is worth recording
  rather than papering over with a contrived one: measured on macrel 1.6.1 with
  --keep-negatives, every standard-alphabet sequence comes back, including a 3-mer and a
  60-mer, in input order. So positional pairing is behaviourally identical today. The
  sequence-keyed matching is protection against the program changing -- which it already does
  without the flag, where rows vanish -- not against anything observed here.
"""
from __future__ import annotations

import csv
import functools
import gzip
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
CITATION = ("Santos-Júnior CD, Pan S, Zhao X-M, Coelho LP. Macrel: antimicrobial peptide "
            "screening in genomes and metagenomes. PeerJ 2020;8:e10555; "
            "doi:10.7717/peerj.10555")


def _macrel_bin() -> str:
    explicit = os.getenv("AMPILOT_MACREL_BIN", "")
    if explicit:
        return explicit
    candidate = repo_root() / ".venv" / "bin" / "macrel"
    return str(candidate) if candidate.exists() else (shutil.which("macrel") or "macrel")


def macrel_configured() -> dict[str, Any]:
    """Whether Macrel can be run, with everything a reader needs to check the claim."""
    binary = _macrel_bin()
    present = Path(binary).exists() or shutil.which(binary) is not None
    version = ""
    if present:
        try:
            probe = subprocess.run([binary, "--version"], capture_output=True, text=True,
                                   timeout=60)
            version = (probe.stdout or probe.stderr or "").strip().split("\n")[0]
        except (OSError, subprocess.SubprocessError):
            present = False
    return {
        "enabled": present,
        "program": "Macrel",
        "binary": binary,
        "version": version,
        "license": "MIT",
        "invocation": "subprocess",
        "citation": CITATION,
        "outputs": ["amp_probability", "amp_family", "hemolytic_probability"],
        "keep_negatives": True,
    }


@functools.lru_cache(maxsize=1)
def _model_identity() -> str:
    """A digest of the program version and the model files it will actually load.

    Keyed like the HemoPI2 adapter's: a cached prediction from a different Macrel build must
    not be served as if this build had produced it.
    """
    digest = hashlib.sha256()
    digest.update(macrel_configured().get("version", "").encode())
    try:
        import macrel

        models = Path(macrel.__file__).resolve().parent / "data" / "models"
        for path in sorted(models.rglob("*")) if models.is_dir() else []:
            if path.is_file():
                digest.update(path.name.encode())
                digest.update(str(path.stat().st_size).encode())
    except Exception:  # noqa: BLE001 - identity degrades to the version alone
        digest.update(b"models-unreadable")
    return digest.hexdigest()[:16]


def _cache_path(sequence: str) -> Path:
    directory = workspace_root() / "cache" / "macrel" / _model_identity()
    directory.mkdir(parents=True, exist_ok=True)
    return directory / (hashlib.sha256(sequence.encode()).hexdigest()[:32] + ".json")


def predict(sequences: list[str], *, timeout: int | None = None) -> dict[str, Any]:
    """AMP probability, family and hemolysis probability for each sequence, by identifier.

    Returns `{"status": ..., "results": {sequence: {...}}, "missing": [...], "receipt": {...}}`.
    A sequence Macrel did not answer for lands in `missing`; nothing is defaulted.
    """
    wanted = [s for s in {str(x or "").strip().upper() for x in sequences} if s]
    usable = [s for s in wanted if set(s) <= CANONICAL]
    skipped = sorted(set(wanted) - set(usable))
    results: dict[str, Any] = {}
    fresh: list[str] = []
    for sequence in usable:
        path = _cache_path(sequence)
        if path.exists():
            try:
                results[sequence] = json.loads(path.read_text())
                continue
            except ValueError:
                pass
        fresh.append(sequence)

    configured = macrel_configured()
    if fresh and not configured["enabled"]:
        return {"status": "unavailable", "results": results, "missing": fresh,
                "note": "Macrel is not installed; no replacement model was used.",
                "receipt": {"program": "Macrel", "citation": CITATION}}

    if fresh:
        with tempfile.TemporaryDirectory() as workspace:
            fasta = Path(workspace) / "in.faa"
            fasta.write_text("".join(f">s{index}\n{seq}\n" for index, seq in enumerate(fresh)))
            output = Path(workspace) / "out"
            command = [configured["binary"], "peptides", "--fasta", str(fasta),
                       "--output", str(output), "--keep-negatives", "-t", "1"]
            try:
                subprocess.run(command, capture_output=True, text=True, check=True,
                               timeout=timeout or 600)
            except (OSError, subprocess.SubprocessError) as error:
                return {"status": "failed", "results": results, "missing": fresh,
                        "note": f"Macrel did not complete: {type(error).__name__}",
                        "receipt": {"program": "Macrel", "citation": CITATION}}
            table = output / "macrel.out.prediction.gz"
            rows = []
            if table.exists():
                with gzip.open(table, "rt") as handle:
                    body = [line for line in handle if not line.startswith("#")]
                rows = list(csv.DictReader(body, delimiter="\t"))
            for row in rows:
                sequence = str(row.get("Sequence") or "").strip().upper()
                if sequence not in fresh:
                    continue
                record = {
                    "amp_probability": _number(row.get("AMP_probability")),
                    "is_amp": str(row.get("is_AMP") or "").strip().lower() == "true",
                    "amp_family": str(row.get("AMP_family") or "").strip(),
                    "hemolytic_probability": _number(row.get("Hemolytic_probability")),
                    "hemolytic": str(row.get("Hemolytic") or "").strip(),
                    "program": "Macrel",
                    "program_version": configured.get("version", ""),
                    "citation": CITATION,
                }
                results[sequence] = record
                _cache_path(sequence).write_text(json.dumps(record))

    missing = sorted([s for s in usable if s not in results] + skipped)
    return {
        "status": "ready" if not missing else "partial",
        "results": results,
        "missing": missing,
        "receipt": {
            "program": "Macrel", "version": configured.get("version", ""),
            "license": "MIT", "citation": CITATION,
            "model_identity": _model_identity(),
            "non_standard_residues_skipped": skipped,
            "note": ("Run with --keep-negatives: Macrel prints only predicted AMPs by default, "
                     "and a batch would come back short with the rows silently misaligned."),
        },
    }


def _number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None
