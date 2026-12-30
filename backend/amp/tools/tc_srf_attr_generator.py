from __future__ import annotations

import json
import functools
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

from runtime.project_paths import repo_root
from amp.tools.generation_conditions import (
    condition_to_generator_ids,
    structured_prompt_from_generation_condition,
    utc_now_iso,
)
from amp.tools.sequence_constraints import ConstraintSet, check

# The generator's own exit code for "no sequence satisfies this set". A constraint set
# nothing can satisfy is not a broken generator, and the two have different fixes: one is
# relaxed by the researcher, the other repaired by whoever runs this machine. They were
# reported as one thing -- `external_generator_failed` -- and that sent a live turn off
# relaxing constraints that were never the reason.
UNSATISFIABLE_EXIT = 3


def _candidate_workdirs() -> list[Path]:
    return [
        repo_root() / "models" / "tc_srf_amp" / "prot_flow",
        repo_root() / "tc_srf_amp" / "prot_flow",
        repo_root().parent / "tc_srf_amp" / "prot_flow",
    ]


def _default_workdir() -> Path:
    raw = os.getenv("AEGIS_TC_SRF_WORKDIR", "")
    if raw:
        return Path(raw)
    for candidate in _candidate_workdirs():
        if candidate.exists():
            return candidate
    return _candidate_workdirs()[0]


def _default_checkpoint(workdir: Path) -> Path:
    raw = os.getenv("AEGIS_TC_SRF_CHECKPOINT", "")
    if raw:
        return Path(raw)
    strict = workdir / "checkpoints/tc_srf_amp_strict_frozen_text_10k/tc_srf_amp_finetune_last_.pth"
    if strict.exists():
        return strict
    return workdir / "checkpoints/tc_srf_amp_cond_v6_attr_fix/tc_srf_amp_finetune_last_.pth"


# The generator's dependencies, which the main application venv does not and should not
# carry: torch alone is larger than everything else in requirements.txt put together.
GENERATOR_IMPORTS = ("torch", "ml_collections")


def _python_bin() -> str:
    """The interpreter that can actually run the generator.

    `.venv-generator` at the repository root was missing from this search, and it is where the
    environment is: `ops/generator-installed.lock` pins 122 packages including torch 2.1.0 and
    ml_collections, and the only interpreter on this machine that satisfies them is
    `<repo>/.venv-generator/bin/python` (Python 3.10). The two candidates under
    models/tc_srf_amp/ have never existed, so every generation fell through to
    `sys.executable` -- the application venv, which has no torch -- and died with
    `external_generator_failed`. Production's last successful generation was 2026-10-06.

    The fallback to sys.executable stays last: it is right for a deployment that installed
    everything into one environment, and `tc_srf_configured` now checks whether whatever is
    chosen can import the generator's dependencies rather than assuming it.
    """
    raw = os.getenv("AEGIS_TC_SRF_PYTHON", "")
    if raw:
        return raw
    workdir = _default_workdir()
    for candidate in (
        repo_root() / ".venv-generator" / "bin" / "python",
        workdir.parent / ".venv" / "bin" / "python",
        workdir / ".venv" / "bin" / "python",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


@functools.lru_cache(maxsize=8)
def generator_imports_available(python_bin: str) -> dict[str, bool]:
    """Whether this interpreter carries the generator's dependencies.

    A filesystem check rather than a subprocess, because this is called on the availability
    path and spawning a python to import torch costs seconds. For a venv interpreter the
    site-packages directory is two levels up from bin/python; for anything else the answer is
    unknown and reported as such rather than guessed.
    """
    path = Path(python_bin)
    roots = list((path.parent.parent / "lib").glob("python*/site-packages")) if path.exists() else []
    if not roots:
        return {name: None for name in GENERATOR_IMPORTS}
    found = {}
    for name in GENERATOR_IMPORTS:
        found[name] = any((root / name).exists() or (root / f"{name}.py").exists()
                          for root in roots)
    return found


def _backend_mode() -> str:
    return "local_subprocess"


def _should_force_cpu() -> bool:
    raw = os.getenv("AEGIS_TC_SRF_CPU")
    if raw is not None:
        return raw.strip().lower() in {"1", "true", "yes", "on"}
    try:
        import torch  # type: ignore

        return not bool(torch.cuda.is_available())
    except Exception:
        return True


def _generator_subprocess_env(python_bin: str) -> dict[str, str]:
    """Use Homebrew's matching Expat for its Python, only in this subprocess.

    Some macOS/Homebrew Python builds link pyexpat against /usr/lib/libexpat but
    require symbols newer than the OS library. Bio.SeqIO imports pyexpat before
    generation starts, so even the generator's --help then fails. Prefer the
    already installed Expat from the same Homebrew prefix; do not change the
    application environment, install libraries, or affect other Python builds.
    """
    environment = os.environ.copy()
    if sys.platform != "darwin":
        return environment
    executable = Path(python_bin).expanduser().resolve()
    for cellar in executable.parents:
        if cellar.name != "Cellar":
            continue
        formula = executable.relative_to(cellar).parts[0]
        if formula != "python" and not formula.startswith("python@"):
            break
        library_dir = cellar.parent / "opt" / "expat" / "lib"
        if (library_dir / "libexpat.1.dylib").is_file():
            library_path = str(library_dir)
            previous = environment.get("DYLD_LIBRARY_PATH", "")
            others = [part for part in previous.split(os.pathsep)
                      if part != library_path] if previous else []
            environment["DYLD_LIBRARY_PATH"] = os.pathsep.join([library_path, *others])
        break
    return environment


def tc_srf_configured() -> dict[str, Any]:
    workdir = _default_workdir()
    checkpoint = _default_checkpoint(workdir)
    strict_script = workdir / "scripts/run_strict_nl_prompt_benchmark.py"
    legacy_script = workdir / "scripts/run_nl_prompt_benchmark.py"
    script = strict_script if strict_script.exists() else legacy_script
    backend = _backend_mode()
    env_enabled = os.getenv("AEGIS_TC_SRF_ENABLED")
    python_for_check = _python_bin()
    imports = generator_imports_available(python_for_check)
    # Availability now includes "the interpreter can import what the script imports". It did
    # not, so the files-on-disk check reported `enabled: true` for eight days while every run
    # failed on `import torch`. A readiness surface that says available for something that
    # cannot run is worse than one that says nothing.
    imports_ok = all(value is not False for value in imports.values())
    local_available = (workdir.exists() and checkpoint.exists() and script.exists()
                       and imports_ok)
    if env_enabled is None:
        enabled = local_available
        enabled_source = "auto_detected_local" if enabled else "auto_detected_unavailable"
    else:
        enabled = env_enabled.strip().lower() in {"1", "true", "yes", "on"}
        enabled_source = "AEGIS_TC_SRF_ENABLED"
    python_bin = _python_bin()
    return {
        "enabled": enabled,
        "enabled_source": enabled_source,
        "auto_local_available": local_available,
        "backend": backend,
        "remote_url": "",
        "remote_configured": False,
        "workdir": str(workdir),
        "checkpoint": str(checkpoint),
        "script": str(script),
        "python": python_bin,
        "python_exists": Path(python_bin).exists() if "/" in python_bin else True,
        "generator_imports": imports,
        "missing_generator_imports": sorted(n for n, ok in imports.items() if ok is False),
        "script_name": script.name,
        "strict_script_exists": strict_script.exists(),
        "legacy_script_exists": legacy_script.exists(),
        "workdir_exists": workdir.exists(),
        "checkpoint_exists": checkpoint.exists(),
        "script_exists": script.exists(),
        "force_cpu": _should_force_cpu(),
    }


def generate_with_tc_srf(
    *,
    condition: dict[str, Any],
    n_samples: int,
    seed: int,
    guidance_scale: float,
    output_root: Path,
    is_cancelled=None,
    constraints: ConstraintSet | None = None,
    max_edits: int | None = None,
) -> dict[str, Any]:
    """Run external TC-SRF-AMP attr-conditioned generator when configured.

    The function is deliberately opt-in. If the external runtime is not configured
    or unavailable, it returns a diagnostic instead of falling back silently.

    `constraints` turns the generator's decoder from argmax-then-filter into a masked draw:
    each position's categorical is restricted, with exact feasibility lookahead, to the
    residues that still leave an admissible completion. The set crosses the process boundary
    as `ConstraintSet.to_data()` -- the same JSON shape both repositories read and write --
    written to a file beside the batch so the exact bytes the run was given stay on disk.

    Three outcomes that must never be collapsed into one, because each has a different fix:

      * a VIOLATION is a sequence the generator emitted and this side's checker rejects.
        That is a decoder bug. The sequence is dropped here and counted, and it never
        reaches a candidate card -- the whole design rests on the checker being the thing
        that decides, so a sequence the decoder calls admissible and the checker does not
        is the checker's to refuse.
      * a REFUSAL is the decoder declining to emit rather than relaxing the constraint. It
        produced no sequence, so it is not a violation and is reported separately.
      * UNSATISFIABLE is a set no sequence can satisfy. Nothing was sampled; relaxing the
        set is the only thing that can change it.

    Every sequence returned from here has been through `sequence_constraints.check`.
    Admissibility is all that establishes: nothing about activity, which no sequence alone
    can settle and which nothing in this repository has measured.
    """
    config = tc_srf_configured()
    ids, defaults_used = condition_to_generator_ids(condition)
    structured_prompt = structured_prompt_from_generation_condition(condition)
    diagnostics = {
        "backend": "tc_srf_attr_generator",
        "status": "unavailable",
        "config": config,
        "defaults_used_for_unknown_attrs": defaults_used,
        "structured_prompt": structured_prompt,
        "generator_ids": ids,
    }
    if constraints is not None:
        diagnostics["constrained_decoding"] = {
            "requested": constraints.to_data(),
            "max_edits": max_edits,
            "verified_by": "amp.tools.sequence_constraints.check",
            "decides": "admissibility only; nothing here is evidence of activity",
        }
    if not config["enabled"]:
        diagnostics["reason"] = "AEGIS_TC_SRF_ENABLED is not 1"
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    if config.get("backend") != "local_subprocess":
        diagnostics["reason"] = "TC-SRF adapter is configured for local_subprocess only"
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    if not config["workdir_exists"] or not config["checkpoint_exists"] or not config["script_exists"]:
        diagnostics["reason"] = "TC-SRF workdir, checkpoint, or script is missing"
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    if not config.get("python_exists"):
        diagnostics["reason"] = "TC-SRF Python interpreter is missing"
        return {"ok": False, "records": [], "diagnostics": diagnostics}

    batch_dir = output_root.expanduser().resolve() / f"tc_srf_{uuid.uuid4().hex[:10]}"
    batch_dir.mkdir(parents=True, exist_ok=True)
    if str(config.get("script_name")) == "run_strict_nl_prompt_benchmark.py":
        command = [
            config["python"],
            "scripts/run_strict_nl_prompt_benchmark.py",
            "--ckpt",
            config["checkpoint"],
            "--output-dir",
            str(batch_dir),
            "--num",
            str(int(n_samples)),
            "--seed",
            str(int(seed)),
            "--guidance-scale",
            str(float(guidance_scale)),
            "--prompt",
            f"mas_condition={structured_prompt}",
        ]
        if _should_force_cpu():
            command.append("--cpu")
        if constraints is not None:
            # Written to the batch directory rather than passed inline, so the exact bytes
            # the generator was given stay beside its output: a constraint set recovered
            # from a command line in a log is not the same evidence as the file the run
            # read.
            payload = batch_dir / "constraints.json"
            payload.write_text(json.dumps(constraints.to_data(), indent=2, sort_keys=True)
                               + "\n", encoding="utf-8")
            command += ["--constraints", str(payload)]
            diagnostics["constrained_decoding"]["constraints_file"] = str(payload)
            if max_edits is not None:
                command += ["--max-edits", str(int(max_edits))]
    else:
        command = [
            config["python"],
            "scripts/run_nl_prompt_benchmark.py",
            "--ckpt",
            config["checkpoint"],
            "--output-dir",
            str(batch_dir),
            "--num",
            str(int(n_samples)),
            "--seed",
            str(int(seed)),
            "--guidance-scale",
            str(float(guidance_scale)),
            "--text-mode",
            "structured",
            "--attr-source",
            "parser",
            "--prompt",
            f"mas_condition={structured_prompt}",
        ]
    if constraints is not None and str(config.get("script_name")) != "run_strict_nl_prompt_benchmark.py":
        # Silently decoding unconstrained and filtering afterwards would hand back
        # candidates that look constrained and are not. Refuse and say which script is
        # installed.
        diagnostics["status"] = "constraints_unsupported"
        diagnostics["reason"] = (
            "The installed generator entry point is " + str(config.get("script_name"))
            + ", which has no --constraints option. Constrained decoding needs "
            "run_strict_nl_prompt_benchmark.py from TC-SRF-AMP at 2026-10-15 or later. "
            "Nothing was generated; no candidate was filtered in place of being "
            "constrained.")
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    diagnostics["command"] = command
    diagnostics["started_at"] = utc_now_iso()
    environment = _generator_subprocess_env(config["python"])
    try:
        if is_cancelled is None:
            completed = subprocess.run(command,cwd=config["workdir"],env=environment,check=False,capture_output=True,text=True,timeout=int(os.getenv("AEGIS_TC_SRF_TIMEOUT_SEC", "900")))
        else:
            deadline=time.monotonic()+int(os.getenv("AEGIS_TC_SRF_TIMEOUT_SEC", "900"))
            with subprocess.Popen(command,cwd=config["workdir"],env=environment,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True) as process:
                while True:
                    if is_cancelled() or time.monotonic()>=deadline:
                        process.terminate()
                        try:
                            process.communicate(timeout=3)
                        except subprocess.TimeoutExpired:
                            process.kill();process.communicate()
                        diagnostics.update({"status":"cancelled" if is_cancelled() else "timeout","reason":"Generation stopped; no candidates attached."})
                        return {"ok":False,"records":[],"diagnostics":diagnostics}
                    try:
                        stdout,stderr=process.communicate(timeout=.5)
                        completed=subprocess.CompletedProcess(command,process.returncode,stdout,stderr)
                        break
                    except subprocess.TimeoutExpired:
                        continue
    except Exception as exc:
        diagnostics["reason"] = f"external_generator_exception:{exc}"
        return {"ok": False, "records": [], "diagnostics": diagnostics}

    diagnostics["returncode"] = completed.returncode
    diagnostics["stdout_tail"] = completed.stdout[-4000:]
    diagnostics["stderr_tail"] = completed.stderr[-4000:]
    combined = batch_dir / "combined.json"
    if combined.exists():
        diagnostics["combined_json"] = str(combined)
    decode_report = _read_json(batch_dir / "constrained_decoding.json")
    if decode_report.get("status") == "unsatisfiable":
        # Not a failure, and reporting it as one is what sends a caller off fixing the
        # wrong thing. Nothing was sampled, so there is nothing to filter and nothing to
        # relax but the set itself.
        diagnostics["status"] = "unsatisfiable"
        diagnostics["constrained_decoding"].update(decode_report)
        diagnostics["reason"] = str(decode_report.get("reason") or "constraint set is unsatisfiable")
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    if completed.returncode == UNSATISFIABLE_EXIT and constraints is not None:
        # The generator exited with the code it reserves for this but wrote no file to say
        # why. Still not a violation, and still not something sampling would have fixed.
        diagnostics["status"] = "unsatisfiable"
        diagnostics["reason"] = (
            "The generator reported the constraint set as unsatisfiable but left no "
            "report; see stderr_tail.")
        return {"ok": False, "records": [], "diagnostics": diagnostics}
    if completed.returncode != 0 or not combined.exists():
        diagnostics["reason"] = "external_generator_failed"
        return {"ok": False, "records": [], "diagnostics": diagnostics}

    try:
        records = json.loads(combined.read_text(encoding="utf-8"))
        if config.get("script_name") == "run_strict_nl_prompt_benchmark.py":
            summaries = json.loads((batch_dir / "summary.json").read_text(encoding="utf-8"))
            sampling = summaries[0]["length_sampling"]
            if not sampling.get("file") or not sampling.get("source", {}).get("sha256"):
                raise ValueError("Missing inference length-statistics provenance.")
            diagnostics["length_sampling"] = sampling
            diagnostics["load_mode"] = summaries[0]["load_mode"]
    except Exception as exc:
        diagnostics["reason"] = f"generator_output_read_failed:{exc}"
        return {"ok": False, "records": [], "diagnostics": diagnostics}

    if constraints is not None:
        records, verification = _verify_against_the_checker(records, constraints)
        verification.update(_refusals_from(decode_report))
        verification.update({key: value for key, value in decode_report.items()
                             if key in ("constraint_set", "max_len")})
        diagnostics["constrained_decoding"].update(verification)
        if not records:
            # Every sequence was refused or rejected. The generator ran, so this is not a
            # configuration fault, and nothing was emitted, so it is not a violation of
            # anything either -- which are three different things a caller has to be able
            # to tell apart from the diagnostics alone.
            diagnostics["status"] = "no_admissible_candidates"
            diagnostics["reason"] = (
                "The constrained decoder emitted nothing this checker accepts: of "
                f"{verification['sampled']} samples it refused "
                f"{verification['refused']} and this checker rejected "
                f"{verification['checker_rejected']}. A refusal is the decoder declining "
                "to emit rather than relaxing the constraint; a rejection is a decoder "
                "defect. Neither is a sequence that violated anything downstream.")
            return {"ok": False, "records": [], "diagnostics": diagnostics}

    diagnostics["status"] = "ok"
    diagnostics["record_count"] = len(records)
    diagnostics["combined_json"] = str(combined)
    return {"ok": True, "records": records, "diagnostics": diagnostics}


def _read_json(path: Path) -> dict[str, Any]:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return value if isinstance(value, dict) else {}


def _refusals_from(decode_report: dict[str, Any]) -> dict[str, Any]:
    """How often the decoder declined to emit, pooled over the run's seeds.

    Kept apart from the checker's rejections at every level, including the words: the
    decoder refusing is the constraint holding, and the checker rejecting is the constraint
    having been broken. One is the design working and the other is a bug.
    """
    runs = [run for run in (decode_report.get("runs") or []) if isinstance(run, dict)]
    refusals: dict[str, int] = {}
    for run in runs:
        for reason, count in (run.get("refusals") or {}).items():
            refusals[str(reason)] = refusals.get(str(reason), 0) + int(count)
    return {
        "sampled": sum(int(run.get("requested") or 0) for run in runs),
        "refused": sum(int(run.get("refused") or 0) for run in runs),
        # The lengths the set admits are a property of the set and the model's ceiling, so
        # every run of a batch reports the same list; the first one is the list.
        "feasible_lengths": next((run.get("feasible_lengths") for run in runs
                                  if run.get("feasible_lengths")), None),
        "refusals": dict(sorted(refusals.items())),
        "max_edits": next((run.get("max_edits") for run in runs), None),
        "lengths_emitted": sorted({length for run in runs
                                   for length in (run.get("lengths_emitted") or [])}),
        "refusal_note": "A refusal is the decoder declining to emit rather than relaxing "
                        "the constraint. It produced no sequence, so it is not a "
                        "violation and is never counted as one.",
    }


def _verify_against_the_checker(
        records: list[dict[str, Any]],
        constraints: ConstraintSet) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Keep only the sequences THIS side's checker accepts, and say what was dropped.

    The decoder in TC-SRF-AMP and the checker here share no code on purpose: a decoder bug
    that emits an inadmissible sequence has to be caught by something that does not share
    the decoder's assumptions, and the only way that is worth anything is if the checker's
    verdict is the one that decides. So a sequence the generator believes admissible and
    this rejects is DROPPED -- not repaired, not attached with a warning, not counted as a
    success -- and the drop is recorded against the constraint it broke so the bug is
    findable rather than merely survived.

    Zero rejections is the expected result and the measured one. A number above zero here
    is a defect in the decoder, visible in the diagnostics and in the manifest the
    researcher sees.
    """
    kept: list[dict[str, Any]] = []
    violations: dict[str, int] = {}
    rejected: list[dict[str, Any]] = []
    for record in records:
        sequence = str(record.get("protein") or record.get("sequence") or "")
        verdict = check(sequence, constraints)
        if verdict.admissible:
            kept.append({**record, "constraint_verdict": "admissible"})
            continue
        for name in verdict.violated:
            violations[name] = violations.get(name, 0) + 1
        rejected.append({"sequence": sequence, "violated": list(verdict.violated)})
    return kept, {
        "returned": len(records),
        "attached": len(kept),
        "checker_rejected": len(rejected),
        "checker_violations": dict(sorted(violations.items())),
        # Bounded: a long list of rejections is a decoder bug and the first few are enough
        # to find it, while the whole list would be carried through every diagnostic
        # downstream.
        "checker_rejected_examples": rejected[:8],
        "verified_by": "amp.tools.sequence_constraints.check",
        "decides": "admissibility only; nothing here is evidence of activity",
        "rejection_note": "A sequence this checker rejects is a decoder defect and is "
                          "dropped rather than attached. Refusals are separate: those "
                          "produced no sequence at all.",
    }
