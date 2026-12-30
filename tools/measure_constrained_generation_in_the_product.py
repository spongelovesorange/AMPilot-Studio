"""What a researcher actually gets, each way, on the same request.

`tools/measure_constrained_decoding.py` measures the decoders against one another from a
report TC-SRF-AMP writes. This measures the product: `studio.candidates.prepare_candidates`,
the function behind the agent's `prepare_candidates` tool, with the installed checkpoint and
the whole chunking, sanity-filter and attachment path in place. The two answer different
questions and the second is the one a researcher lives with -- a decoder that works inside a
benchmark and is not reachable from the tool is not a feature.

Both arms are the same tool on the same request. The second passes
`constrained_decoding=False`, so the comparison is this tool against itself rather than
against a description of what it used to do. The old path is given everything it can take:
the length window and the attribute bins. It cannot be given a charge window or a fixed
position at all, which is the point -- those had no enforcement path before, and a batch
that misses them comes back looking complete.

Explicit --seed is passed to the product wrapper. Draw i uses (seed+i) modulo 2^32
for both arms; chunks use the versioned policy recorded in each manifest. Explicit seeds
use a bounded chunk count, not a wall-time stop. Raw candidates and manifests are retained.
Historical v1 reports predate this fix and cannot be replayed from their requested seed.

Every verdict is `amp.tools.sequence_constraints.check`, which reads the sequence alone and
shares no code with the decoder that produced it.

    python tools/measure_constrained_generation_in_the_product.py \
        --count 16 --output backend/amp/data/constrained_decoding/product.json

Needs the local generator configured (AEGIS_TC_SRF_*) and, on this machine,
DYLD_LIBRARY_PATH=/opt/homebrew/opt/expat/lib or Bio.SeqIO dies on pyexpat. It takes a few
minutes per arm.

Admissibility is all of this. No number here is evidence that any candidate is active;
nothing has been assayed.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
# The server assembles its own environment; a standalone tool has to do it itself, and the
# generator's location lives entirely in .env -- AEGIS_TC_SRF_WORKDIR, _CHECKPOINT and
# _PYTHON. Without this, the tool reports the generator as unconfigured while it sits on
# disk two directories away, which is what it did on the first run of this file.
_explicit = dict(os.environ)
load_dotenv(ROOT / ".env")
load_dotenv(ROOT / ".env.local", override=True)
os.environ.update(_explicit)
sys.path.insert(0, str(ROOT / "backend"))

from amp.tools.sequence_constraints import ConstraintSet, check  # noqa: E402
from runtime.project_paths import workspace_root  # noqa: E402


# Two requests a researcher would write, and the two the benchmark measured, so the product
# numbers sit beside method numbers for the same constraint sets rather than beside nothing.
REQUESTS = (
    {
        "name": "prompt_made_precise",
        "stated": "12-18 residues, no cysteine, net charge +4 to +8, 4-10 cationic "
                  "residues, no hydrophobic run past 4",
        "min_length": 12, "max_length": 18,
        "bins": {"cys_bin": "none", "charge_bin": "high_positive"},
        "design_constraints": {"net_charge": [4, 8], "counts": {"cationic": [4, 10]},
                               "max_run": {"hydrophobic": 4}},
    },
    {
        "name": "disulfide_scaffold",
        "stated": "18-22 residues, cysteine fixed at positions 4 and 18, net charge "
                  "+4 to +6, at most 2 tryptophans, 5-12 cationic residues, no "
                  "hydrophobic run past 4",
        "min_length": 18, "max_length": 22,
        "bins": {"charge_bin": "high_positive"},
        "design_constraints": {"fixed": {"4": "C", "18": "C"}, "net_charge": [4, 6],
                               "counts": {"W": [0, 2], "cationic": [5, 12]},
                               "max_run": {"hydrophobic": 4}},
    },
)


def _target(request: dict) -> ConstraintSet:
    """The requirement BOTH arms are judged against, built once from the request.

    Built here rather than read from either arm's own manifest, so the unconstrained arm is
    judged against what the researcher asked for and not against the subset it happened to
    be able to enforce.
    """
    data = {"length": [request["min_length"], request["max_length"]],
            **request["design_constraints"]}
    if request["bins"].get("cys_bin") == "none":
        data["counts"] = {**data.get("counts", {}), "cysteine": [0, 0]}
    return ConstraintSet.from_data(data)


def _one_arm(store, thread, request, *, count, constrained, seed) -> dict:
    from studio import candidates as module

    task, _ = store.submit(thread, request["stated"], "req-" + os.urandom(4).hex(), [])
    store.start(task["id"])
    call = {"seed": seed, "count": count, "min_length": request["min_length"],
            "max_length": request["max_length"], "constraints": request["bins"],
            "research_context": "Gram-negative wound dressing"}
    if constrained:
        call["design_constraints"] = request["design_constraints"]
    else:
        call["constrained_decoding"] = False
    started = time.monotonic()
    result = module.prepare_candidates(store, thread, task["id"], **call)
    seconds = round(time.monotonic() - started, 2)

    out = {"arm": "constrained" if constrained else "generate_then_filter",
           "seconds": seconds, "status": result["status"],
           "requested": count, "requested_seed": seed,
           "audit_directory": result.get("audit_directory") or result.get("manifest", {}).get("audit_directory")}
    # Export the files themselves, not only paths that disappear on another machine.
    if out["audit_directory"]:
        audit = Path(out["audit_directory"])
        out["audit_files"] = {str(p.relative_to(audit)): json.loads(p.read_text())
                              for p in sorted(audit.rglob("*.json"))}
    if result["status"] != "prepared":
        out["reason"] = result.get("reason")
        out["attempts"] = result.get("attempts", [])
        return out

    manifest = result["manifest"]
    rows = (store.attachment(thread, result["attachment_id"]).get("payload") or {}).get("rows") or []
    sequences = [row["sequence"] for row in rows]
    target = _target(request)
    verdicts = [check(sequence, target) for sequence in sequences]
    violations: dict[str, int] = {}
    for verdict in verdicts:
        for name in verdict.violated:
            violations[name] = violations.get(name, 0) + 1
    out.update({
        "sequences": sequences, "manifest": manifest,
        "returned": len(sequences),
        "satisfying_the_request": sum(1 for verdict in verdicts if verdict.admissible),
        "violations": dict(sorted(violations.items())),
        "sequences_drawn": (manifest.get("filter_summary") or {}).get("total"),
        "chunks": len(manifest.get("attempts") or []),
        "lengths": dict(sorted(Counter(len(s) for s in sequences).items())),
        "shortfall": (manifest.get("shortfall") or {}).get("stopped_early"),
    })
    design = manifest.get("design_constraints")
    if design:
        out["decoder"] = {key: design.get(key) for key in
                          ("sampled", "refused", "refusals", "checker_rejected",
                           "checker_violations", "feasible_lengths", "max_edits")}
    return out


def _pool(draws: list[dict]) -> dict:
    """Every draw added up, and the per-draw spread kept beside it.

    A pooled number alone would hide a draw that behaved differently, which is the whole
    reason for drawing more than once.
    """
    prepared = [draw for draw in draws if draw["status"] == "prepared"]
    violations: dict[str, int] = {}
    for draw in prepared:
        for name, count in (draw.get("violations") or {}).items():
            violations[name] = violations.get(name, 0) + count
    return {
        "draws_prepared": len(prepared),
        "returned": sum(draw["returned"] for draw in prepared),
        "satisfying_the_request": sum(draw["satisfying_the_request"] for draw in prepared),
        "sequences_drawn": sum(int(draw.get("sequences_drawn") or 0) for draw in prepared),
        "violations": dict(sorted(violations.items())),
        "satisfying_per_draw": [draw["satisfying_the_request"] for draw in prepared],
        "seconds_per_draw": [draw["seconds"] for draw in prepared],
        "refused_per_draw": [(draw.get("decoder") or {}).get("refused") for draw in prepared],
        "checker_rejected_per_draw": [(draw.get("decoder") or {}).get("checker_rejected")
                                      for draw in prepared],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--count", type=int, default=16,
                        help="Candidates asked for, per arm per request.")
    parser.add_argument("--seed", type=int, default=0,
                        help="Base seed (0..2^32-1); draw i uses seed+i modulo 2^32.")
    parser.add_argument("--draws", type=int, default=3,
                        help="Number of distinct seeded draws per arm.")
    parser.add_argument("--output", required=True)
    parser.add_argument("--only", default=None, help="One request by name.")
    args = parser.parse_args()

    if not 0 <= args.seed < 2**32 or args.draws < 1:
        parser.error("seed must be 0..2^32-1 and draws must be positive")
    from amp.tools.tc_srf_attr_generator import tc_srf_configured
    from runtime.studio_store import StudioStore
    from studio import candidates as module

    config = tc_srf_configured()
    if not config.get("enabled"):
        raise SystemExit(
            "The local generator is not configured, so there is nothing to measure. "
            "AEGIS_TC_SRF_ENABLED, _WORKDIR, _CHECKPOINT and _PYTHON come from .env, "
            "which is loaded above; export them if this checkout has none. "
            f"Read: enabled={config.get('enabled')} workdir={config.get('workdir')}")

    work = workspace_root() / "generated_assets" / "constrained_product_measurement"
    work.mkdir(parents=True, exist_ok=True)
    module.runtime_root = lambda: work
    store = StudioStore(work / "measurement.sqlite")
    thread = store.create_thread()["id"]

    report = {
        "format": "ampilot-constrained-generation-in-the-product-v2",
        "what_this_is": "Both arms are studio.candidates.prepare_candidates on the same "
                        "request at the same seed. Verdicts come from "
                        "amp.tools.sequence_constraints.check, which reads the sequence "
                        "alone and shares no code with the decoder.",
        "what_this_is_not": "Evidence about activity. Every number is about whether a "
                            "sequence satisfies stated constraints, which a sequence "
                            "settles by itself. Nothing here has been assayed.",
        "run": {"checkpoint": config.get("checkpoint"), "base_seed": args.seed,
                "count": args.count, "draws_per_arm": args.draws,
                "generator_script": config.get("script_name"),
                "platform": platform.platform()},
        "reproducibility": "Explicit per-draw seeds, effective chunk seeds and raw outputs are retained. "
                           "Replay requires the same code, assets and execution environment. "
                           "Historical v1 aggregates are not recovered by this change.",
        "requests": [],
    }

    for request in REQUESTS:
        if args.only and request["name"] != args.only:
            continue
        target = _target(request)
        print(f"\n== {request['name']}: {request['stated']}")
        arms = []
        for constrained in (True, False):
            draws = []
            for draw in range(args.draws):
                arm = _one_arm(store, thread, request, count=args.count,
                               constrained=constrained, seed=(args.seed+draw) % 2**32)
                arm["draw"] = draw
                draws.append(arm)
                print(f"   {arm['arm']:22} draw {draw} {arm['status']:12} "
                      + (f"{arm['satisfying_the_request']}/{arm['returned']} satisfying, "
                         f"{arm['sequences_drawn']} drawn, {arm['chunks']} chunks, "
                         f"{arm['seconds']}s"
                         if arm["status"] == "prepared" else str(arm.get("reason"))[:120]))
                if arm.get("violations"):
                    print(f"   {'':30} missed: {arm['violations']}")
            arms.append({"arm": draws[0]["arm"], "draws": draws,
                         **_pool(draws)})
        report["requests"].append({
            "name": request["name"], "stated": request["stated"],
            "judged_against": target.to_data(),
            "the_old_path_could_not_be_told": sorted(
                set(request["design_constraints"]) - {"counts"}),
            "arms": arms,
        })
        for arm in arms:
            print(f"   POOLED {arm['arm']:22} {arm['satisfying_the_request']}/"
                  f"{arm['returned']} satisfying over {len(arm['draws'])} draws"
                  + (f", missed {arm['violations']}" if arm["violations"] else ""))

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(f"\nwrote {output}")


if __name__ == "__main__":
    main()
