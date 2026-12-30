"""Grade a TC-SRF-AMP constrained-decoding run with this repository's own checker.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/measure_constrained_decoding.py \
        --report <tc-srf-amp-constrained-decoding-v1.json> --output docs/constrained_decoding.md

TC-SRF-AMP owns the sampler and is where the masking had to be built; it is a separate
project under its own licence, run as a subprocess, and it produces SEQUENCES. This script
is the half that decides whether those sequences are admissible, and it does it with
`amp.tools.sequence_constraints.admissible_yield` -- the checker that was written against
the sequence alone and shares no line of code with the decoder that emitted it. A decoder
bug that produces an inadmissible sequence has to be caught by something that does not
share the decoder's assumptions, and this is that something.

Two gradings, because one of them would mislead on its own:

  unbounded   admissibility and uniqueness, nothing else. The primary metric: unique fully
              admissible candidates per unit of generator budget
  bounded     the same, with each arm's output required to sit within `max_edits` of the
              model's own unconstrained proposal for the same latent. This is what says
              whether an arm REPAIRED the model's suggestion or replaced it, and the
              generator-free control is expected to score near zero here by construction --
              it never had a suggestion to repair

Admissibility is a property of a sequence and is checkable. Activity is not. Nothing in
this script, and nothing in what it reads, is evidence that any of these peptides works.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, "backend")

from amp.tools.sequence_constraints import (  # noqa: E402
    CLASSES, ConstraintSet, admissible_yield, check, edit_distance)

ARM_ORDER = ("plain", "rejection", "repair", "constrained_unbounded", "constrained", "solver")
ARM_WHAT = {
    "plain": "generate then filter — what the pipeline does today",
    "rejection": "re-draw from the unmasked distribution until one passes",
    "repair": "patch the unconstrained proposal, cheap local moves, no lookahead",
    "constrained": "mask each slot with exact lookahead, bounded to the model's proposal",
    "constrained_unbounded": "the same mask with the edit bound removed",
    "solver": "uniform over the admissible set — no generator scores at all",
}


def classes_agree(report: dict) -> tuple[bool, list[str]]:
    """Do the two repositories mean the same thing by `cationic`.

    The constraint vocabulary crosses the process boundary as JSON and the residue classes
    are the part that can silently disagree: a class that means one thing in the decoder and
    another in the checker would show up only as inexplicable rejections. The decoder writes
    its table into the report so this can be an assertion instead of an assumption.
    """
    theirs = report.get("residue_classes") or {}
    differences = []
    for name in sorted(set(theirs) | set(CLASSES)):
        if theirs.get(name) != CLASSES.get(name):
            differences.append(f"{name}: decoder {theirs.get(name)!r}, checker {CLASSES.get(name)!r}")
    return (not differences), differences


def merge(reports: list[dict]) -> dict:
    """One report per seed, concatenated into one.

    Pooling is the honest primary: unique admissible candidates across the union, over the
    summed budget. A single seed is a single draw, and this project has already published
    two conclusions that were one partition's luck.
    """
    head = reports[0]
    for other in reports[1:]:
        if other["run"]["checkpoint"] != head["run"]["checkpoint"]:
            raise SystemExit("reports are from different checkpoints")
        if sorted(other["constraint_sets"]) != sorted(head["constraint_sets"]):
            raise SystemExit("reports cover different constraint sets")
    merged = json.loads(json.dumps(head))
    merged["budget"]["latent_trajectories"] = sum(
        r["budget"]["latent_trajectories"] for r in reports)
    merged["budget"]["model_forward_passes"] = sum(
        r["budget"]["model_forward_passes"] for r in reports)
    merged["budget"]["generation_seconds"] = round(
        sum(r["budget"]["generation_seconds"] for r in reports), 3)
    merged["run"]["seed"] = [r["run"]["seed"] for r in reports]
    for name, block in merged["constraint_sets"].items():
        for arm, data in block["arms"].items():
            data["sequences"] = [seq for r in reports
                                 for seq in r["constraint_sets"][name]["arms"][arm]["sequences"]]
            data["seconds"] = round(sum(r["constraint_sets"][name]["arms"][arm]["seconds"]
                                        for r in reports), 3)
            failures: dict[str, int] = {}
            for r in reports:
                for key, value in (r["constraint_sets"][name]["arms"][arm].get(
                        "decoder_failures") or {}).items():
                    failures[key] = failures.get(key, 0) + value
            data["decoder_failures"] = dict(sorted(failures.items()))
    return merged


def spread(reports: list[dict]) -> dict:
    """Unique admissible per arm, per seed, so the pooled table is not one draw's word."""
    out: dict[str, dict[str, list[int]]] = {}
    for report in reports:
        for name, block in report["constraint_sets"].items():
            constraints = ConstraintSet.from_data(block["constraints"])
            for arm, data in block["arms"].items():
                result = admissible_yield(data["sequences"], constraints)
                out.setdefault(name, {}).setdefault(arm, []).append(
                    result["unique_admissible"])
    return out


def grade(report: dict) -> dict:
    budget = report["budget"]
    max_edits = report["run"].get("max_edits")
    out = {"budget": budget, "run": report["run"], "sets": {}}
    for name, block in report["constraint_sets"].items():
        constraints = ConstraintSet.from_data(block["constraints"])
        arms = block["arms"]
        reference = arms["plain"]["sequences"]
        graded = {}
        for arm in ARM_ORDER:
            if arm not in arms:
                continue
            sequences = arms[arm]["sequences"]
            unbounded = admissible_yield(sequences, constraints)
            bounded = admissible_yield(sequences, constraints, reference=reference,
                                       max_edits=max_edits) if max_edits is not None else None
            distances = [edit_distance(r, s) for r, s in zip(reference, sequences) if s]
            graded[arm] = {
                "what": ARM_WHAT[arm],
                "seconds": arms[arm].get("seconds"),
                "decoder_failures": arms[arm].get("decoder_failures") or {},
                "attempts_total": arms[arm].get("attempts_total"),
                "unbounded": _trim(unbounded),
                "bounded": _trim(bounded) if bounded else None,
                "diversity": arms[arm].get("summary"),
                "edit_distance_from_proposal": {
                    "mean": round(sum(distances) / len(distances), 2) if distances else None,
                    "max": max(distances) if distances else None,
                },
                # Two different things, kept apart. A violation is the decoder emitting
                # something inadmissible, which is the bug this grading exists to catch. A
                # refusal is the decoder declining to emit at all, which costs yield and is
                # counted against the arm in the denominator, but is not a violation. Both
                # reach `admissible_yield` as `not_a_sequence`, and reporting only that
                # would make a decoder that knows its limits look like one that is broken.
                "emitted": sum(1 for sequence in sequences if sequence),
                "refused": sum(1 for sequence in sequences if not sequence),
                "violations_among_emitted": sorted(
                    {violated for sequence in sequences if sequence
                     for violated in check(sequence, constraints).violated}),
            }
            # Diversity among the sequences the CHECKER accepted, not among everything the
            # arm emitted: an arm that produces a thousand inadmissible variants is not
            # diverse where it counts.
            graded[arm]["diversity_admissible"] = _diversity(unbounded["sequences"])
        out["sets"][name] = {
            "constraints": block["constraints"],
            "feasible_lengths": block.get("feasible_lengths"),
            "arms": graded,
        }
    return out


def _trim(result: dict) -> dict:
    return {k: v for k, v in result.items() if k != "sequences"}


def _diversity(sequences: list[str]) -> dict:
    """Unique count alone cannot tell forty near-identical peptides from forty unrelated ones."""
    unique = sorted(set(sequences))
    if len(unique) < 2:
        return {"unique": len(unique), "mean_pairwise_distance": None, "distinct_lengths": len({len(s) for s in unique})}
    total, pairs = 0, 0
    for i in range(len(unique)):
        for j in range(i + 1, len(unique)):
            total += edit_distance(unique[i], unique[j]) / max(len(unique[i]), len(unique[j]), 1)
            pairs += 1
    return {"unique": len(unique), "mean_pairwise_distance": round(total / pairs, 4),
            "distinct_lengths": len({len(s) for s in unique})}


def verdict(name: str, block: dict) -> list[str]:
    """Say what the control says, in those words, computed rather than asserted.

    The question this whole comparison was built to answer is whether the generator is
    contributing anything. It is easy to leave that conclusion to a reader who will not
    draw it, so it is drawn here, from the numbers in the table directly above, and it is
    drawn against the method rather than for it.
    """
    arms = block["arms"]
    if "solver" not in arms or "constrained_unbounded" not in arms:
        return []
    control = arms["solver"]
    masked = arms["constrained_unbounded"]
    control_yield = control["unbounded"]["unique_admissible"]
    masked_yield = masked["unbounded"]["unique_admissible"]
    control_spread = control["diversity_admissible"]["mean_pairwise_distance"]
    masked_spread = masked["diversity_admissible"]["mean_pairwise_distance"]
    control_lengths = control["diversity_admissible"]["distinct_lengths"]
    masked_lengths = masked["diversity_admissible"]["distinct_lengths"]
    matches = control_yield >= masked_yield
    wider = (control_spread is not None and masked_spread is not None
             and control_spread >= masked_spread)

    lines = ["", "### What the control says", ""]
    if matches and wider:
        lines += [
            f"**The generator-free solver matches constrained decoding on yield and "
            f"exceeds it on diversity.** {control_yield} unique admissible candidates "
            f"against {masked_yield}, at a mean pairwise distance of {control_spread} "
            f"against {masked_spread}, using no generator scores whatever. On this "
            f"constraint set the constraint is doing the work and the model is not.",
            "",
            f"The two places the model still separates: it covers {masked_lengths} "
            f"distinct lengths against the control's {control_lengths}, and its "
            f"candidates score {masked['diversity']['model_logprob_per_residue']} log p "
            f"per residue under its own decoder head against the control's "
            f"{control['diversity']['model_logprob_per_residue']} — they are far more "
            f"typical of this generator. Typical of the generator is not active, and no "
            f"peptide here has been assayed, so that gap is not evidence that the model's "
            f"candidates are better. It is only evidence that they are its own.",
        ]
    elif matches:
        lines += [
            f"**The generator-free solver matches constrained decoding on yield** "
            f"({control_yield} unique admissible against {masked_yield}) using no "
            f"generator scores, but is less diverse ({control_spread} mean pairwise "
            f"distance against {masked_spread}). The constraint accounts for the yield; "
            f"the model accounts for the spread.",
        ]
    else:
        lines += [
            f"The generator-free solver does **not** match constrained decoding here: "
            f"{control_yield} unique admissible against {masked_yield}. The model is "
            f"contributing to the yield on this constraint set.",
        ]
    return lines


def render_product(product: dict) -> list[str]:
    """What the product does with the decoder the rest of this document measures.

    Separate from the arms above because it answers a different question. The arms ask
    which way of decoding produces admissible candidates; this asks whether a researcher
    who states a requirement gets candidates that satisfy it. A decoder that wins the
    comparison and is not reachable from the tool has not changed anything for anyone.
    """
    run = product["run"]
    reproduction = product["reproducibility"]
    if product.get("format") == "ampilot-constrained-generation-in-the-product-v1":
        reproduction = ("Historical limitation: the wrapper replaced the requested seed on every chunk, "
            "including the first. The original claim that `--seed` fixed the first draw was incorrect. "
            "These v1 aggregates do not retain every raw candidate file and cannot be reconstructed "
            "from `--seed 0`. The subsequent [seed and artifact repair](reproducibility/product-seed-replay.md) "
            "provides a separate new regression test; it does not recover these historical runs.")
    lines = [
        "",
        "## What the product does with it",
        "",
        "*From `tools/measure_constrained_generation_in_the_product.py`, which runs "
        "`studio.candidates.prepare_candidates` -- the function behind the agent's "
        "`prepare_candidates` tool -- with the whole chunking, sanity-filter and "
        "attachment path in place. Both arms are that same tool on the same request; the "
        "second passes `constrained_decoding=False`.*",
        "",
        f"- {run['count']} candidates asked for per arm, {run['draws_per_arm']} draws each, "
        f"on `{Path(str(run['checkpoint'])).name}`",
        f"- {reproduction}",
        "",
        "The old path is given everything it can take: the length window and the attribute "
        "bins. It cannot be told a charge window or a fixed position at all, which is the "
        "point -- those had no enforcement path before, and a batch that misses them comes "
        "back looking complete.",
        "",
    ]
    for request in product["requests"]:
        lines += [f"### {request['name']}", "", f"*{request['stated']}*", "",
                  "| arm | returned | satisfying the request | drawn | per draw | s per draw |",
                  "| --- | ---: | ---: | ---: | --- | --- |"]
        for arm in request["arms"]:
            lines.append(
                f"| {arm['arm'].replace('_', ' ')} | {arm['returned']} | "
                f"**{arm['satisfying_the_request']}** | {arm['sequences_drawn']} | "
                f"{', '.join(str(v) for v in arm['satisfying_per_draw'])} | "
                f"{', '.join(str(v) for v in arm['seconds_per_draw'])} |")
        lines.append("")
        for arm in request["arms"]:
            if arm["violations"]:
                lines.append(
                    f"- **{arm['arm'].replace('_', ' ')}** returned candidates the request "
                    "did not allow: "
                    + ", ".join(f"`{name}` {count}" for name, count in arm["violations"].items()))
            else:
                lines.append(
                    f"- **{arm['arm'].replace('_', ' ')}**: every candidate it returned "
                    "satisfies the request, by this repository's checker")
            refused = [v for v in arm["refused_per_draw"] if v is not None]
            rejected = [v for v in arm["checker_rejected_per_draw"] if v is not None]
            if refused or rejected:
                lines.append(
                    f"  - decoder refusals per draw {refused}, and sequences this "
                    f"checker rejected per draw {rejected}. A refusal produced no "
                    "sequence and is not a violation; a rejection would be a decoder "
                    "defect, and every candidate it rejects is dropped rather than attached")
        lines.append("")
    lines += [
        "This says that a stated requirement is now honoured, and it says nothing else. "
        "None of these candidates has been assayed; satisfying a constraint set is not "
        "evidence of activity, and the generator-free control above still holds -- on "
        "these constraint sets the constraint is doing the work and the model is not.",
    ]
    return lines


def render(graded: dict) -> str:
    budget = graded["budget"]
    run = graded["run"]
    lines = [
        "# Constrained decoding in TC-SRF-AMP, graded by AMPilot's checker",
        "",
        "*Generated by `tools/measure_constrained_decoding.py` from a "
        "`tc-srf-amp-constrained-decoding-v1` report. Sequences come from TC-SRF-AMP, which "
        "owns the sampler and is a separate project under its own licence; every "
        "admissibility verdict below comes from `amp.tools.sequence_constraints`, which "
        "shares no code with the decoder that produced them.*",
        "",
        "**What this does not show.** Admissibility is a property of a sequence and is "
        "checkable from the sequence alone. Activity is not. No peptide below has been "
        "assayed, and nothing here is evidence that any of them works.",
        "",
        "## The budget",
        "",
        f"- {budget['latent_trajectories']} latent trajectories, "
        f"{budget['ode_steps_per_trajectory']} ODE steps each, "
        f"**{budget['model_forward_passes']} model forward passes** "
        f"({budget['forward_passes_note']})",
        f"- {budget['generation_seconds']} s to generate them, on {run['device']}",
        "- Every model-based arm decodes **the same** trajectories, so the generator cost "
        "is shared rather than estimated. The arms differ only in what they do with the "
        "per-position distribution.",
        f"- Checkpoint `{Path(run['checkpoint']).name}`, guidance scale "
        f"{run['guidance_scale']}, seed {run['seed']}, edit bound {run['max_edits']}.",
        "",
    ]
    for name, block in graded["sets"].items():
        lines += [
            f"## `{name}`", "",
            "```json", json.dumps(block["constraints"], indent=2, sort_keys=True), "```", "",
            f"Admissible lengths: {block['feasible_lengths']}.", "",
            "| arm | unique admissible | yield | per 1k forward passes | decode s | "
            "mean pairwise distance | distinct lengths | model log p / residue |",
            "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        ]
        for arm, data in block["arms"].items():
            unbounded = data["unbounded"]
            per_k = (unbounded["unique_admissible"] * 1000 / budget["model_forward_passes"]
                     if arm != "solver" else None)
            diversity = data["diversity_admissible"]
            lines.append(
                f"| {arm} | {unbounded['unique_admissible']} | "
                f"{unbounded['yield']:.3f} | "
                f"{'n/a — uses none' if per_k is None else f'{per_k:.1f}'} | "
                f"{data['seconds']} | "
                f"{diversity['mean_pairwise_distance'] if diversity['mean_pairwise_distance'] is not None else '—'} | "
                f"{diversity['distinct_lengths']} | "
                f"{(data['diversity'] or {}).get('model_logprob_per_residue') or '—'} |")
        lines += ["", "### What each arm got wrong", ""]
        for arm, data in block["arms"].items():
            failures = data["unbounded"]["failures"]
            text = ", ".join(f"`{k}` {v}" for k, v in failures.items()) or "nothing"
            lines.append(f"- **{arm}** ({data['what']}): {text}")
            violations = data["violations_among_emitted"]
            lines.append(
                f"  - of the {data['emitted']} sequences it actually emitted, the checker "
                + (f"found: {', '.join('`' + v + '`' for v in violations)}"
                   if violations else "found **no violations**")
                + (f"; it refused {data['refused']} times, which `admissible_yield` counts "
                   f"as `not_a_sequence`" if data["refused"] else ""))
            if data["decoder_failures"]:
                refused = ", ".join(f"`{k}` {v}" for k, v in data["decoder_failures"].items())
                lines.append(f"  - the decoder refused to emit: {refused}")
        if any(data["bounded"] for data in block["arms"].values()):
            lines += [
                "", "### Within the edit bound", "",
                f"How much of each arm's output is a repair of the model's own proposal "
                f"rather than a replacement — the same checker, with every candidate also "
                f"required to sit within {graded['run']['max_edits']} edits of the "
                f"unconstrained proposal for its own latent. The generator-free control "
                f"scores near zero here by construction: it never had a proposal to repair.",
                "",
                "| arm | unique admissible and within bound | mean distance from proposal |",
                "| --- | ---: | ---: |",
            ]
            for arm, data in block["arms"].items():
                bounded = data["bounded"]
                if not bounded:
                    continue
                lines.append(f"| {arm} | {bounded['unique_admissible']} | "
                             f"{data['edit_distance_from_proposal']['mean']} |")
        lines += verdict(name, block)
        if graded.get("spread", {}).get(name):
            lines += [
                "", "### The same count, seed by seed", "",
                "Unique admissible candidates from each seed's own latents, before pooling. "
                "One seed is one draw; a gap that survives all of them is a gap.",
                "",
                "| arm | " + " | ".join(f"seed {s}" for s in graded["run"]["seed"]) + " |",
                "| --- | " + " | ".join("---:" for _ in graded["run"]["seed"]) + " |",
            ]
            for arm, counts in graded["spread"][name].items():
                lines.append(f"| {arm} | " + " | ".join(str(c) for c in counts) + " |")
        lines.append("")
    lines += [
        "## Reading the last column",
        "",
        "`model log p / residue` is the mean log-probability the generator's own decoder "
        "head assigns to the residues an arm chose, on the trajectory that arm was given.",
        "",
        "Two things it is not. It is not comparable between arms of very different "
        "length: the head puts most of its mass on a stop token after about ten slots, so "
        "an arm forced out to eighteen residues pays for slots where the model wanted to "
        "stop, and `plain` scores near zero partly because it *is* the argmax. The "
        "comparison that is fair is between arms producing sequences of the same lengths "
        "— constrained decoding against the generator-free control, which is the one the "
        "control was built for.",
        "",
        "And it is not a quality score. It says how typical a sequence is **of this "
        "generator** and nothing more. A peptide the model finds typical has been shown "
        "to be typical of the model; it has not been shown to be active, and no peptide "
        "here has been assayed.",
        "",
    ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", required=True, nargs="+",
                        help="One report per seed; they are pooled.")
    parser.add_argument("--output", default=None, help="Markdown to write; stdout if absent.")
    parser.add_argument("--json-output", default=None)
    parser.add_argument("--product", default=None,
                        help="An `ampilot-constrained-generation-in-the-product-v1` report. "
                             "Appends what the product does with the decoder measured here, "
                             "which is a different question from which arm wins.")
    parser.add_argument("--check", action="store_true",
                        help="Fail rather than rewrite when --output would change.")
    args = parser.parse_args()

    reports = []
    for path in args.report:
        report = json.loads(Path(path).read_text(encoding="utf-8"))
        if report.get("format") != "tc-srf-amp-constrained-decoding-v1":
            raise SystemExit(f"not a constrained-decoding report: {path}")
        agree, differences = classes_agree(report)
        if not agree:
            raise SystemExit(
                "the decoder and the checker disagree about the residue classes:\n  "
                + "\n  ".join(differences))
        reports.append(report)

    graded = grade(merge(reports))
    graded["spread"] = spread(reports)
    text = render(graded)
    if args.product:
        product = json.loads(Path(args.product).read_text(encoding="utf-8"))
        if product.get("format") != "ampilot-constrained-generation-in-the-product-v1":
            raise SystemExit(f"not a product report: {args.product}")
        text = text.rstrip("\n") + "\n" + "\n".join(render_product(product)) + "\n"
    if args.json_output:
        Path(args.json_output).write_text(json.dumps(graded, indent=2) + "\n", encoding="utf-8")
    if not args.output:
        print(text)
        return
    target = Path(args.output)
    if args.check:
        current = target.read_text(encoding="utf-8") if target.exists() else ""
        if current != text:
            raise SystemExit(f"{args.output} is out of date; re-run without --check")
        print(f"{args.output} is up to date")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    print(f"wrote {args.output}")


if __name__ == "__main__":
    main()
