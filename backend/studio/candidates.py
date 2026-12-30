"""Optional local candidate operations, independent of conversation flow."""
from __future__ import annotations

import csv
import json
import secrets
import shutil
import sys
import platform
import io
import re
import hashlib
import math
import os
import time
from pathlib import Path
from functools import lru_cache

from runtime.project_paths import workspace_root as runtime_root
from runtime.studio_store import uid, Conflict
from studio.files import parse_file
from runtime.deliverable_language import is_chinese, research_card


def sequence_rows(payload: dict):
    rows=[]
    if payload.get("rows"):
        for row in payload["rows"]:
            key=next((k for k in row if k.lower() in {"sequence","seq","peptide_sequence","序列","氨基酸序列"}),None)
            if key:
                rows.append((str(row.get("candidate_id") or row.get("id") or row.get("name") or ""),str(row[key])))
    else:
        text=payload.get("text","")
        if ">" in text:
            for block in text.split(">")[1:]:
                parts=block.splitlines()
                if parts:
                    rows.append((parts[0].strip(),"".join(parts[1:])))
        else:
            rows=[("",line.strip()) for line in text.splitlines() if line.strip()]
    if not rows:
        raise ValueError("No sequence column or FASTA entries were found in this file.")
    if len(rows)>200:
        raise ValueError("Profile up to 200 sequences at a time. Split this file to continue.")
    names=[name for name, _ in rows if name]
    if len(names) != len(set(names)):
        raise ValueError("Candidate IDs must be unique within the file. Rename duplicate IDs before evaluation.")
    return [(name or f"Sample-{i+1:03}", re.sub(r"\s+","",sequence).upper()) for i,(name,sequence) in enumerate(rows)]


def profile_sequences(payload: dict):
    from amp.analysis.deterministic_profile import build_sequence_review_profiles
    out=[]
    for i,(name,sequence) in enumerate(sequence_rows(payload)):
        seq=re.sub(r"\s+","",sequence).upper()
        if not seq or len(seq)>5000 or set(seq)-set("ACDEFGHIKLMNPQRSTVWY"):
            out.append({"candidate_id":name or f"Sample-{i+1:03}","error":"Use canonical amino acid letters; modified or ambiguous residues need separate review."})
        else:
            out.append({"candidate_id":name or f"Sample-{i+1:03}",**build_sequence_review_profiles(seq)})
    return {"profiles":out,"method":"local_deterministic_descriptors","note":"These properties are calculated from sequence. They are not activity, toxicity, stability, or efficacy measurements."}


@lru_cache(maxsize=8)
def _fingerprint(path: str, size: int, modified_ns: int):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _model_provenance(config):
    result = {"model": "TC-SRF", "backend": "local_subprocess"}
    for name in ("checkpoint", "script"):
        path = Path(config[name]); info = path.stat()
        result[name] = {"file": str(path), "sha256": _fingerprint(str(path), info.st_size, info.st_mtime_ns)}
    return result


_FILTER_REASONS={
    "length_outside_sanity_range":"fell outside the requested residue range",
    "excessive_repeated_residue":"had a long single-residue repeat",
    "extreme_charge_proxy":"had an extreme net charge",
    "extreme_hydrophobicity_proxy":"had extreme hydrophobicity",
    "obvious_aggregation_risk_proxy":"looked strongly aggregation-prone",
}


# Below this, the generator is not sampling inefficiently; it is being asked for a window it
# does not produce. A live 3.85 % batch was reported as a narrow window and nothing else.
LOW_ACCEPTANCE_RATE = 0.25


def _shortfall_note(requested, returned, summary, stopped_early, length_range, *, constrained=False):
    """Say why a batch is smaller than asked, in the researcher's terms.

    A card reading "4 candidates · 16 requested" with nothing else invites the
    wrong conclusion -- that the tool broke, or that only 4 were worth keeping.
    The real reason is concrete and worth knowing before changing the request:
    in the live batch, 92 of 96 draws simply fell outside a 12-20 residue window.
    """
    if returned >= requested:
        return None
    drawn=summary.get("total") or 0
    flags=summary.get("flag_counts") or {}
    dominant=max(flags.items(), key=lambda item: item[1])[0] if flags else None
    note={"requested":requested,"returned":returned,"sequences_drawn":drawn,
          "acceptance_rate":round(returned/drawn,4) if drawn else None,
          "chunks":summary.get("chunk_count"),
          "main_exclusion":dominant,"exclusion_counts":flags,
          "stopped_early":stopped_early}
    reason=_FILTER_REASONS.get(dominant,"did not pass the basic sanity checks")
    note["explanation"]=(
        f"The generator produced {drawn} sequences and {returned} met the request. "
        f"Most of the rest {reason}"
        + (f" ({length_range[0]}-{length_range[1]} residues)." if dominant=="length_outside_sanity_range" else ".")
        + ((" The length was chosen inside the requested window while decoding rather "
            "than drawn and filtered, so widening the window is not what is short here; "
            "the exclusion counts above say what was. Asking again redraws."
            if dominant!="length_outside_sanity_range" else
            " The length was enforced while decoding, so a length exclusion here is a "
            "contradiction worth reporting rather than a window to widen: the decoder "
            "claimed a length it did not emit, or the filter and the constraint disagree "
            "about the window.")
           if constrained else
           " The generator's delivered length is not directly steerable, so a narrow "
           "window is met by drawing and filtering. Widening the range, or asking for "
           "fewer candidates, gets a full batch; asking again also redraws.")
        + (" Generation stopped at its time budget rather than keeping you waiting."
           if stopped_early=="generation_time_budget" else "")
        + (" Generation stopped because the local generator failed partway through, not"
           " because the request was too narrow; the shortfall is a fault to fix, not a"
           " constraint to relax." if stopped_early=="generator_did_not_run" else ""))
    # An acceptance rate this low is the strongest evidence in the run about the request
    # itself, and it kept arriving as a sampling inconvenience. A live batch drew 208
    # sequences, rejected 190 of them on length, spent its whole time budget and still
    # returned 8 of 16 -- and the answer the researcher read was "5 aa 这个窄长度窗下，
    # 生成器实际只抽到了 8 条合格序列", with the time budget not mentioned at all. The
    # numbers are already computed; what was missing was the sentence that reads them.
    rate=note["acceptance_rate"]
    if (isinstance(rate,(int,float)) and rate < LOW_ACCEPTANCE_RATE
            and dominant=="length_outside_sanity_range" and drawn):
        note["feasibility_reading"]={
            "acceptance_rate":rate,"sequences_drawn":drawn,"rejected_on_length":flags.get(dominant),
            "stopped_early":stopped_early,
            "reading":(str(flags.get(dominant))+" of "+str(drawn)+" draws were rejected on length alone "
                       "and "+str(returned)+" of "+str(requested)+" were returned"
                       +(", with generation stopping at its time budget rather than reaching the batch size"
                         if stopped_early=="generation_time_budget" else "")
                       +". An acceptance rate of "+str(round(rate*100,1))+" % is not a sampling "
                       "inconvenience: it is what a length window outside what the generator can "
                       "produce looks like from the inside."),
            "required_next_action":(
                "Give the researcher these numbers, not a phrase like \"a narrow length window\": how many "
                "were drawn, how many were rejected on length, and whether generation ran out of time. Then "
                "say plainly that the requested length is the binding constraint on this batch, and offer "
                "widening it as a real option rather than only redrawing. Do not present a shortfall at this "
                "acceptance rate as a batch that merely came back small.")}
    return note


def _batch_filter_summary(attempts, returned_count):
    flags={}
    for attempt in attempts:
        for key,value in attempt.get("sanity_filter",{}).get("flag_counts",{}).items():
            flags[key]=flags.get(key,0)+value
    return {"schema":"candidate_batch_filter_summary_v1","scope":"all_generation_chunks",
        **{key:sum(a.get("sanity_filter",{}).get(key,0) for a in attempts) for key in ("total","passed","filtered")},
        "flag_counts":flags,"additional_cysteine_or_duplicate_exclusions":sum(a.get("additional_cysteine_or_duplicate_exclusions",0) for a in attempts),
        "returned_count":returned_count,"chunk_count":len(attempts),"role":"sanity_gate_only_not_final_ranking"}


# The length_bin token, unlike the sampler's length prior, really does move the
# delivered length. Measured over 24 draws each at a fixed seed:
#   very_short  median  6.5     short  median 10.5
#   medium      median 22.0     long   median 41.5
# The old mapping read those bins as if they named the requested range, so a 12-20
# request (midpoint 16) asked for "short" and got a median of 10.5. Worse, the other
# attribute bins shift this too: the same 12-20 request in a live turn delivered 1 of
# 16 after 208 draws, an 0.48% acceptance rate, because the researcher's charge and
# hydrophobicity constraints pushed lengths further down. A fixed table cannot know
# that, so the bin starts from the measured medians and is then corrected from what
# the generator actually returns.
_LENGTH_BINS = ("very_short", "short", "medium", "long")
_BIN_MEDIAN = {"very_short": 6.5, "short": 10.5, "medium": 22.0, "long": 41.5}


def _starting_length_bin(min_length, max_length):
    target=(min_length+max_length)/2
    return min(_LENGTH_BINS, key=lambda name: abs(_BIN_MEDIAN[name]-target))


def _corrected_length_bin(current, drawn_lengths, min_length, max_length):
    """Step the bin toward the requested window using the lengths just delivered.

    Returns the same bin when the draw already overlaps the window, or when there is
    no bin left to move to; a caller can compare to detect a change worth recording.
    """
    if not drawn_lengths:
        return current
    inside=[value for value in drawn_lengths if min_length<=value<=max_length]
    if len(inside)*4>=len(drawn_lengths):          # A quarter landing in range is workable.
        return current
    ordered=sorted(drawn_lengths)
    median=ordered[len(ordered)//2]
    index=_LENGTH_BINS.index(current)
    if median<min_length and index+1<len(_LENGTH_BINS):
        return _LENGTH_BINS[index+1]
    if median>max_length and index>0:
        return _LENGTH_BINS[index-1]
    return current


# Which of the request's stated requirements the decoder can be made to honour exactly,
# rather than drawn-and-filtered. Both of these are ALREADY hard gates in this tool -- the
# length window is validated here and filtered afterwards, and `cys_bin: none` drops every
# cysteine-bearing sequence a few lines below -- so moving them into the decoder changes
# when they are enforced and not what is enforced. The attribute bins are deliberately not
# promoted: `charge_bin: high_positive` is a hint to the text conditioning that the model
# may or may not honour, and turning a hint into a requirement would quietly change what
# the researcher asked for. A charge WINDOW is a different thing, and arrives as
# design_constraints.
def _hard_constraints(min_length, max_length, explicit, design_constraints):
    """The constraint set this batch decodes under, in `ConstraintSet.to_data()` shape.

    Raises Unsatisfiable when the stated requirements contradict one another, so the
    researcher is told before a generator spends four minutes failing to satisfy them.
    """
    from amp.tools.sequence_constraints import ConstraintSet

    data = {"length": [int(min_length), int(max_length)]}
    if (explicit or {}).get("cys_bin") == "none":
        data["counts"] = {"cysteine": [0, 0]}
    for key, value in (design_constraints or {}).items():
        if key == "counts":
            data["counts"] = {**data.get("counts", {}), **(value or {})}
        elif value is not None:
            data[key] = value
    # from_data validates; to_data normalises. Round-tripping means what is recorded,
    # what crosses to the generator and what the checker is given are one object.
    return ConstraintSet.from_data(data)


def _constraint_manifest(hard, state, attempts):
    """What the batch was constrained to, how the decoder behaved, and who decided.

    Three counts that have to stay apart in the record because they stay apart in reality:
    `refused` is the decoder declining to emit rather than relaxing a constraint, which is
    the design working; `checker_rejected` is a sequence the decoder emitted and this
    side's independent checker threw out, which is a decoder defect and should be zero;
    `attached` is what survived both. A manifest that added them together would hide the
    only one of the three that means something is wrong.
    """
    # Summed over the batch's chunks, not read off the last one. `generator_diagnostics`
    # holds whichever chunk ran most recently, and a 16-candidate batch that took two
    # chunks reported "sampled 3" -- the size of the top-up -- beside a drawn count of 19.
    # Each chunk's own numbers are kept in `attempts`, so they are what this reads.
    decoding={}
    for attempt in attempts:
        block=((attempt.get("generator_run") or {}).get("constrained_decoding") or {})
        if not block:
            continue
        for key in ("sampled","refused","returned","attached","checker_rejected"):
            decoding[key]=decoding.get(key,0)+int(block.get(key) or 0)
        for key in ("refusals","checker_violations"):
            merged=dict(decoding.get(key) or {})
            for name,count in (block.get(key) or {}).items():
                merged[name]=merged.get(name,0)+int(count)
            decoding[key]=merged
        decoding["lengths_emitted"]=sorted(set(decoding.get("lengths_emitted") or [])
                                           | set(block.get("lengths_emitted") or []))
        for key in ("feasible_lengths","max_edits","max_len","constraint_set"):
            if decoding.get(key) is None:
                decoding[key]=block.get(key)
    gate=(state.get("generator_diagnostics",{}) or {}).get("constraint_gate") or {}
    from amp.tools.sequence_constraints import CLASSES
    return {
        "chunks":sum(1 for a in attempts
                     if (a.get("generator_run") or {}).get("constrained_decoding")),
        "constraints":hard.to_data(),
        "residue_classes": dict(CLASSES),
        "hydrophobic_definition": (
            "Decoding counts AVILMFWC as hydrophobic; Y is not in that class. "
            "The evaluation's longest_hydrophobic_stretch counts AVILMFWYC, including Y. "
            "A longer evaluation stretch is not a decoding-constraint violation; compare "
            "the same residue class before claiming a constraint was broken."),
        "applied":"while decoding, by masking each position's categorical with exact "
                  "feasibility lookahead -- not by filtering afterwards",
        "enforced_in":"TC-SRF-AMP, a separate project under its own licence, which owns "
                      "the sampler",
        "verified_by":"amp.tools.sequence_constraints.check, in this repository, which "
                      "shares no code with that decoder: a decoder bug that emits an "
                      "inadmissible sequence has to be caught by something that does not "
                      "share the decoder's assumptions",
        "feasible_lengths":decoding.get("feasible_lengths"),
        "lengths_emitted":decoding.get("lengths_emitted"),
        "max_edits":decoding.get("max_edits"),
        "sampled":decoding.get("sampled"),
        "refused":decoding.get("refused"),
        "refusals":decoding.get("refusals"),
        "checker_rejected":decoding.get("checker_rejected"),
        "checker_violations":decoding.get("checker_violations"),
        "attached_after_every_gate":gate.get("attached"),
        "dropped_at_the_card_gate":gate.get("dropped"),
        "refusal_is_not_a_violation":"A refusal produced no sequence. It is the decoder "
                                     "declining rather than relaxing, and is never "
                                     "counted as a constraint having been broken.",
        "establishes":"that each attached sequence satisfies the stated constraints. "
                      "Nothing more: no candidate here has been assayed and none of this "
                      "is evidence of antimicrobial activity.",
    }


_CONSTRAINED_STATUSES = {
    "unsatisfiable": (
        "No sequence of any length this generator can emit satisfies the stated "
        "constraints, so nothing was drawn and nothing was filtered: there was no "
        "candidate to reject. This is not a generator fault and not a narrow window to "
        "widen by sampling harder -- the set itself has to change."),
    "no_admissible_candidates": (
        "The constrained decoder declined to emit on every sample rather than relaxing the "
        "constraints. Nothing it produced violated anything; it produced nothing. Loosening "
        "one of the stated requirements, or removing the bound on how far a candidate may "
        "sit from the model's own proposal, is what changes this."),
    "constraints_unsupported": (
        "The generator installed on this machine has no constrained-decoding entry point, "
        "so the stated constraints could not be applied while decoding. Nothing was "
        "generated: a batch drawn freely and filtered afterwards is not the same thing and "
        "would have been presented as if it were."),
}



def prepare_candidates(store, thread_id: str, task_id: str, *, count: int, min_length: int, max_length: int, research_context: str, constraints: dict | None = None, environment: dict | None = None, design_constraints: dict | None = None, constrained_decoding: bool = True, seed: int | None = None):
    """Use the existing local generator; never substitute a proxy silently.

    `design_constraints` states requirements the decoder enforces exactly -- a net-charge
    window, residue or class counts, a residue fixed at a position, a cap on the longest run
    of a class -- in the shape `amp.tools.sequence_constraints.ConstraintSet` reads. They are
    applied while the generator decodes rather than filtered afterwards, and every sequence
    that comes back is re-checked here by a checker that shares no code with that decoder.

    `constrained_decoding=False` returns the path this tool used before: draw freely, filter
    after. It is there because the two produce different batches and a caller comparing them
    needs to be able to ask for the old one, not because filtering is equivalent.

    Constraints are about admissibility, which a sequence settles by itself. No constraint
    here, satisfied or not, is evidence that a candidate is active.
    """
    if not 1<=count<=128 or not 5<=min_length<=max_length<=80:
        raise ValueError("Choose 1–128 candidates and a length range within 5–80 residues.")
    seed_source = "request" if seed is not None else "random"
    if seed is None and os.getenv("AEGIS_TC_SRF_SEED") not in (None, ""):
        seed = int(os.environ["AEGIS_TC_SRF_SEED"])
        seed_source = "environment"
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
        raise ValueError("seed must be an integer between 0 and 4294967295.")
    fixed_seed = seed is not None
    base_seed = seed if fixed_seed else secrets.randbits(32)
    seed_policy = {"version": "increment-mod-2^32-v1", "base_seed": base_seed,
                   "source": seed_source, "wall_time_limit_enabled": not fixed_seed}
    from amp.tools.sequence_constraints import Unsatisfiable
    from amp.tools.tc_srf_attr_generator import tc_srf_configured
    config=tc_srf_configured()
    if not config.get("enabled"):
        return {"status":"unavailable","reason":"The local TC-SRF generator is not configured. No proxy candidates were substituted. Existing database records and local sequence analysis remain available."}
    hard=None
    if constrained_decoding:
        try:
            hard=_hard_constraints(min_length,max_length,constraints,design_constraints)
        except Unsatisfiable as exc:
            # Caught here, before the generator is spawned, because this class of
            # contradiction is decidable from the request alone: a cysteine fixed at
            # position 30 of a peptide capped at 20, a count range whose minimum exceeds its
            # maximum. Nothing was generated and nothing was filtered.
            return {"status":"unsatisfiable","reason":str(exc),
                    "requested_constraints":{"length":[min_length,max_length],
                                             **(design_constraints or {})},
                    "note":"The stated constraints contradict one another, so no sequence "
                           "could satisfy them. Nothing was generated. This is a set to "
                           "change, not a generator to retry."}
    from amp.generation.generator import candidate_generator_node
    from amp.generation.sanity import candidate_sanity_filter_node
    from amp.tools.generation_conditions import build_generation_condition
    sampling_bin=_starting_length_bin(min_length,max_length)
    explicit={**(constraints or {}),"length_bin":sampling_bin}
    state={"sid":uid("candidate_job"),"user_query":research_context,"initial_user_query":research_context,"intent":{"mode":"design"},
        "scenario":{"min_length":min_length,"max_length":max_length,"application":research_context,"target_context":"unspecified"},
        "design_space":{"length_range":[min_length,max_length],"generation_routes":["tc_srf_attr_generator"],"num_candidates_per_route":{"tc_srf_attr_generator":count},"strict_primary_generator":True},
        "explicit_generation_constraints":explicit, "research_environment":environment or {}, "generation_is_cancelled":lambda: not store.active(task_id), "candidate_raw_limit":count, "messages":[],
        **({"design_constraints":hard.to_data()} if hard is not None else {})}
    state["generation_condition"]=build_generation_condition(state)
    state["generation_condition"]["attribute_sources"]["length_bin"]="measured_delivered_length_medians"
    started=time.monotonic()
    provenance=_model_provenance(config)
    candidates=[]; attempts=[]; seen=set()
    # Restricting the sampler's empirical length prior to the requested window was
    # measured to leave the delivered lengths byte-identical across 12-20, 20-30,
    # 30-40 and the unrestricted prior at a fixed seed: that prior sets an allocation,
    # not the output. The length_bin token is the control that works, and it is
    # corrected below from the lengths actually returned rather than assumed.
    #
    # Chunk cost measured over 67 production chunks is about 3s fixed plus 0.6s per
    # sequence drawn, so a bigger chunk is slightly cheaper per sequence and far
    # cheaper than another six round trips. What must stay bounded is the total wait:
    # at a 4% acceptance rate, reaching 16 would take roughly 400 draws and four
    # minutes, which is not a batch worth waiting for without being asked.
    max_chunk=64
    soft_deadline=float(os.getenv("AMPILOT_GENERATION_SOFT_DEADLINE_SEC","120"))
    max_attempts=min(10,max(6,3*math.ceil(count/16)))
    audit_dir = runtime_root()/"studio-files"/thread_id/(uid("generation_audit"))
    audit_dir.mkdir(parents=True, exist_ok=False)
    def audit_write(name, value):
        blob = (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)+"\n").encode()
        (audit_dir/name).write_bytes(blob)
        return {"path": str(audit_dir/name), "sha256": hashlib.sha256(blob).hexdigest()}
    source_root = Path(__file__).resolve().parents[1]
    source_files = ["studio/candidates.py", "studio/tools.py", "amp/generation/generator.py",
                    "amp/generation/sanity.py", "amp/tools/tc_srf_attr_generator.py",
                    "amp/tools/generation_conditions.py", "amp/tools/sequence_constraints.py"]
    source_hashes = {name: hashlib.sha256((source_root/name).read_bytes()).hexdigest()
                     for name in source_files}
    audit_write("request.json", {"source_sha256": source_hashes,
        "wrapper_python": sys.version, "platform": platform.platform(), "count": count, "min_length": min_length, "max_length": max_length,
        "research_context": research_context, "constraints": constraints, "environment": environment,
        "design_constraints": design_constraints, "constrained_decoding": constrained_decoding,
        "seed_policy": seed_policy, "max_attempts": max_attempts, "max_chunk": max_chunk,
        "soft_deadline_seconds": soft_deadline, "model_provenance": provenance})
    drawn=0; stopped_early=None; generator_ceiling=None
    for attempt in range(max_attempts):
        if not store.active(task_id):
            raise Conflict("Task stopped. Candidate outputs were not attached to the research.")
        missing=count-len(candidates)
        if missing<=0:
            break
        if not fixed_seed and attempt and time.monotonic()-started>soft_deadline:
            # Return the batch that exists rather than keeping the researcher
            # waiting; the shortfall and its reason are reported with it.
            stopped_early="generation_time_budget"
            break
        rate=(len(candidates)/drawn) if drawn else 1.0
        ask=min(max_chunk,max(missing,math.ceil(missing/max(rate,0.12))))
        state["candidate_generation_seed"]=(base_seed + attempt) % 2**32
        # The raw cap truncates the draw itself, so it has to rise with the ask.
        state["candidate_raw_limit"]=ask
        state["design_space"]["num_candidates_per_route"]["tc_srf_attr_generator"]=ask
        state["candidate_sequences"]=[]
        store.emit(thread_id,task_id,"research.progress",{"text":f"TC-SRF: {len(candidates)}/{count} accepted · sampling {ask} · chunk {attempt+1}/{max_attempts}"})
        audit_write(f"chunk-{attempt:02}-input.json", {
            "seed": state["candidate_generation_seed"], "requested": ask,
            "condition": state["generation_condition"], "length_bin": sampling_bin})
        candidate_generator_node(state)
        diagnostics = state.get("generator_diagnostics", {}).get("tc_srf_attr_generator", {}) or {}
        # Retain outputs BEFORE any product filter, cancellation or ceiling check.
        # References only enter the agent-facing manifest; raw sequences stay local.
        raw_artifact = audit_write(f"chunk-{attempt:02}-raw.json", {
            "candidates": state.get("candidate_sequences") or [], "diagnostics": diagnostics})
        combined = diagnostics.get("combined_json")
        if combined and Path(combined).is_file():
            raw_dir = audit_dir/f"chunk-{attempt:02}-generator"
            raw_dir.mkdir()
            for source in Path(combined).parent.glob("*.json"):
                shutil.copyfile(source, raw_dir/source.name)
            audit_write(f"chunk-{attempt:02}-files.json", {
                file.name: hashlib.sha256(file.read_bytes()).hexdigest() for file in sorted(raw_dir.iterdir())})
        if not store.active(task_id):
            raise Conflict("Task stopped. Candidate outputs were not attached to the research.")
        # The checkpoint's own sampler ceiling, which the request is allowed to exceed: this tool
        # validates max_length up to 80 and the bundled checkpoint tops out at 48. A request for
        # 55-60 residues therefore drew for three minutes, had every sequence filtered on length,
        # and returned "the generator ran but nothing it drew passed the basic checks" -- which
        # says nothing about a ceiling. Three separate runs of a 60-residue design died there, and
        # a model left holding no candidates but asked for a plasmid invented a candidate ID to
        # carry on. One chunk is enough to know, so stop after it and name the number.
        ceiling=(((state.get("generator_diagnostics") or {}).get("tc_srf_attr_generator") or {})
                 .get("length_sampling") or {}).get("max_len")
        if isinstance(ceiling,int) and ceiling > 0 and min_length > ceiling:
            stopped_early="length_above_generator_ceiling"
            generator_ceiling=ceiling
            break
        # Keep what was drawn before the filter discards it: the rejected lengths are
        # the only evidence of which way the bin is wrong.
        drawn_lengths=[len(c.get("sequence") or c.get("sequence_canonical") or "")
                       for c in (state.get("candidate_sequences") or [])]
        candidate_sanity_filter_node(state)
        hard_filtered=0
        for candidate in state.get("candidate_sequences") or []:
            seq=candidate.get("sequence") or candidate.get("sequence_canonical") or ""
            if seq in seen or (explicit.get("cys_bin")=="none" and "C" in seq):
                hard_filtered+=1;continue
            seen.add(seq);candidates.append(candidate)
        diagnostics=state.get("generator_diagnostics",{}).get("tc_srf_attr_generator",{}) or {}
        drawn+=int((state.get("candidate_filter_summary") or {}).get("total") or 0)
        attempts.append({"raw_artifact":raw_artifact,"seed":state["candidate_generation_seed"],"requested":ask,"still_missing":missing,"length_bin":sampling_bin,
            "delivered_length_median":sorted(drawn_lengths)[len(drawn_lengths)//2] if drawn_lengths else None,
            "sanity_filter":state.get("candidate_filter_summary",{}),"additional_cysteine_or_duplicate_exclusions":hard_filtered,
            "generator_run":{k:v for k,v in diagnostics.items() if k not in {"stdout_tail","stderr_tail","command","config"}}})
        corrected=_corrected_length_bin(sampling_bin,drawn_lengths,min_length,max_length)
        if corrected!=sampling_bin:
            sampling_bin=corrected
            explicit["length_bin"]=corrected
            state["generation_condition"]=build_generation_condition(state)
            state["generation_condition"]["attribute_sources"]["length_bin"]="corrected_from_delivered_lengths"
            store.emit(thread_id,task_id,"research.progress",
                {"text":f"Delivered lengths missed {min_length}-{max_length}; asking the generator for {corrected} peptides instead."})
        if diagnostics.get("status") in _CONSTRAINED_STATUSES:
            # Redrawing cannot change any of these three: the set is impossible, the
            # decoder refused every sample rather than relaxing it, or the installed
            # generator cannot apply constraints at all. Another chunk would spend the
            # researcher's time to reach the same answer.
            stopped_early=diagnostics["status"]
            store.emit(thread_id,task_id,"research.progress",
                {"text":"Constrained decoding stopped: "+str(diagnostics["status"]).replace("_"," ")})
            break
        if diagnostics.get("status")!="ok":
            # A generator that did not run and a generator that ran and produced
            # nothing usable are different problems with different fixes, and the
            # turn reported both as "no candidates passing the basic checks" --
            # which sent the model off relaxing constraints that were never the
            # reason. Say which one happened, here and in the tool's answer.
            stopped_early="generator_did_not_run"
            failure=(diagnostics.get("reason") or diagnostics.get("status") or "unknown")
            detail=[line for line in str(diagnostics.get("stderr_tail") or "").splitlines() if line.strip()]
            store.emit(thread_id,task_id,"research.progress",
                {"text":f"TC-SRF did not run: {failure}" + (f" · {detail[-1][:160]}" if detail else "")})
            break
    audit_write("outcome.json", {"attempts": attempts, "stopped_early": stopped_early,
        "accepted_sequences": [c.get("sequence") or c.get("sequence_canonical") for c in candidates[:count]],
        "seed_policy": seed_policy})
    if not candidates:
        failed=next((a for a in reversed(attempts) if (a.get("generator_run") or {}).get("status") not in (None,"ok")),None)
        if stopped_early in _CONSTRAINED_STATUSES:
            run=(state.get("generator_diagnostics",{}).get("tc_srf_attr_generator",{}) or {})
            decoding=run.get("constrained_decoding") or {}
            return {"status":stopped_early,"reason":_CONSTRAINED_STATUSES[stopped_early],
                    "generator_reason":run.get("reason"),
                    "requested_constraints":hard.to_data() if hard is not None else None,
                    "constrained_decoding":{k:v for k,v in decoding.items()
                                            if k not in ("runs","checker_rejected_examples")},
                    "attempts":attempts,"seed_policy":seed_policy,"audit_directory":str(audit_dir),"model_provenance":provenance,
                    "note":"A refusal is the decoder declining to emit rather than "
                           "relaxing a constraint, and is not a violation of anything. "
                           "Nothing inadmissible was attached because nothing was "
                           "attached."}
        if failed:
            run=failed["generator_run"]
            reason=("The local generator did not run: " + str(run.get("reason") or run.get("status"))
                    + ". Nothing was drawn, so the constraints were never tested -- relaxing them would not help. "
                      "This is a configuration or environment fault to fix before generating again.")
        elif stopped_early=="length_above_generator_ceiling":
            reason=("The requested length window of " + str(min_length) + "-" + str(max_length)
                    + " residues is entirely above what this generator can draw: its own length "
                    "sampler tops out at " + str(generator_ceiling) + " residues for "
                    "the installed checkpoint. Nothing was filtered out for being a poor sequence; "
                    "every draw was the wrong length and no window inside this request exists. Ask "
                    "for a maximum at or below " + str(generator_ceiling) + ", or say "
                    "that a peptide this long has to come from somewhere other than this generator -- "
                    "a published sequence, an uploaded file, or a design written by hand. This is a "
                    "capability limit, not a constraint to relax.")
        else:
            reason="The configured local generator ran but nothing it drew passed the basic checks."
        return {"status":"no_candidates","reason":reason,"filter_summary":state.get("candidate_filter_summary",{}),"attempts":attempts,"seed_policy":seed_policy,"audit_directory":str(audit_dir),"model_provenance":provenance}
    batch_id=uid("batch")
    buffer=io.StringIO(); writer=csv.DictWriter(buffer,fieldnames=["candidate_id","sequence","sequence_sha256","batch_id","source_model","evidence_type","c_terminus"]);writer.writeheader()
    for i,c in enumerate(candidates[:count]):
        seq=c.get("sequence") or c.get("sequence_canonical") or ""
        writer.writerow({"candidate_id":f"AMP-{batch_id[-6:]}-{i+1:03}","sequence":seq,"sequence_sha256":hashlib.sha256(seq.encode()).hexdigest(),"batch_id":batch_id, "source_model":c.get("source") or "TC-SRF", "evidence_type":"computational_proposal_unvalidated", "c_terminus":"c_terminal_amide" if hard is not None and hard.to_data().get("c_terminal_amide") else "free_c_terminus"})
    filename="candidates-"+batch_id[-6:]+".csv"
    blob=buffer.getvalue().encode(); payload=parse_file(filename,blob); ident=uid("file")
    directory=runtime_root()/"studio-files"/thread_id;directory.mkdir(parents=True,exist_ok=True)
    path=directory/(ident+".csv");path.write_bytes(blob)
    try:
        store.add_attachment(thread_id,filename,str(path),payload,ident,task_id=task_id)
    except Exception:
        path.unlink(missing_ok=True);raise
    profiles=profile_sequences(payload)
    # At ultrashort lengths the published composition is the checkable thing, and a live batch
    # of 5-mers went out with no arginine in five of eight candidates while the answer discussed
    # predicted MIC ordering. A length floor would have been the wrong guard: activity at five
    # residues is documented. What is not documented is activity from sequences that look like
    # these.
    from amp.design.short_peptide_precedent import batch_against_the_precedent
    from amp.literature.source_scope import target_classes
    # research_context is the parameter that actually carries the target; reading it off the
    # generation condition found nothing and the Gram-negative caveat silently never fired.
    precedent=batch_against_the_precedent([row.get("sequence") for row in payload["rows"]],
                                          gram_negative="gram_negative" in target_classes(research_context),
                                          chinese=bool(re.search(r"[\u4e00-\u9fff]",str(research_context or ""))))
    # A batch that replaces one which failed on measured haemolysis, checked against the batch
    # it replaces. The first redesign this system produced came back with a median GRAVY of
    # +0.47 against -0.64 for the batch whose HC50 had sat below its MIC: it had moved toward
    # the haemolytic profile while being asked to fix haemolysis. Nothing was wrong with the
    # generator -- the conditioning kept hydrophobicity at "medium" because nothing connected
    # the measured failure to what tracks it. The bins are coarse, so this checks the result
    # rather than trying to steer them.
    lysis_note=None
    try:
        from amp.design.redesign_against_the_failure import redesign_against_the_failure
        from amp.bench.translation_risk import inverted_windows
        snapshot=store.snapshot(thread_id)
        failed={f["candidate_id"] for f in inverted_windows(snapshot.get("measurements"))}
        if failed:
            before=[]
            for item in snapshot.get("research_items") or []:
                if item.get("kind")!="generation":
                    continue
                held=(store.item(thread_id,item["id"]).get("payload") or {}).get("attachment_id")
                if not held or held==ident:
                    continue
                for row in (store.attachment(thread_id,held).get("payload") or {}).get("rows") or []:
                    if row.get("candidate_id") in failed and row.get("sequence"):
                        before.append(row["sequence"])
            lysis_note=redesign_against_the_failure(
                before,[row.get("sequence") for row in payload["rows"]],
                chinese=bool(re.search(r"[\u4e00-\u9fff]",str(research_context or ""))))
    except Exception:
        lysis_note=None
    from amp.tools.generation_conditions import GENERATOR_DEFAULTS, UNKNOWN, structured_prompt_from_generation_condition
    manifest={"seed_policy":seed_policy,"audit_directory":str(audit_dir),"model_provenance":provenance,"generation_seconds":round(time.monotonic()-started,3),"internal_chunk_limit":max_chunk,"requested_length_range":[min_length,max_length],"batch_id":batch_id,"attachment_id":ident,"requested_count":count,"returned_count":len(payload["rows"]),
        "condition":state["generation_condition"],"structured_model_prompt":structured_prompt_from_generation_condition(state["generation_condition"]),
        "applied_defaults":{k:v for k,v in GENERATOR_DEFAULTS.items() if state["generation_condition"].get(k)==UNKNOWN},
        "filter_summary":_batch_filter_summary(attempts,len(payload["rows"])),"attempts":attempts,
        "shortfall":_shortfall_note(count,len(payload["rows"]),_batch_filter_summary(attempts,len(payload["rows"])),stopped_early,[min_length,max_length],constrained=hard is not None),
        **({"short_peptide_precedent":precedent} if precedent else {}),
        **({"did_not_move_away_from_the_measured_failure":lysis_note} if lysis_note else {}),
        "length_sampling_strategy":(
            "Constrained decoding. The length is chosen explicitly from the lengths the "
            "constraint set admits, in proportion to the mass the model's own ESM-2 head "
            "puts on stopping there, and each position is then drawn from that head's "
            "categorical masked to the residues that still leave an admissible "
            "completion. The empirical LengthSampler still bounds the attention mask "
            "(max_len=config.data.max_sequence_len-2, 48 for this checkpoint), which is "
            "all it ever did: measured, it sets the ceiling and the head sets the length. "
            "The requested range is therefore enforced while decoding, not by a filter "
            "afterwards -- and every sequence is re-checked here by "
            "amp.tools.sequence_constraints, which shares no code with that decoder."
            if hard is not None else
            "Original empirical LengthSampler, max_len=config.data.max_sequence_len-2 (48 for this checkpoint). The midpoint bin is a text-conditioning hint only; exact requested bounds filter actual outputs. No fixed-length mode. Measured: restricting that sampler to the requested window leaves the delivered lengths unchanged at a fixed seed, so the prior sets an allocation and the model decides the length; the requested range is enforced only by the filter."),
        **({"design_constraints":_constraint_manifest(hard,state,attempts)} if hard is not None else {}),
        "generator_run":{k:v for k,v in (state.get("generator_diagnostics",{}).get("tc_srf_attr_generator",{}) or {}).items() if k not in {"stdout_tail","stderr_tail","command","config"}},
        "unverified_objectives":["target-specific activity","toxicity","salt tolerance","surface retention","formulation performance"],
        "note":"Conditioning is a request to the generative model, not proof that the output meets it. Evaluate the actual candidates next."}
    title,summary=research_card("generation",is_chinese(research_context),
                                batch=batch_id[-6:],count=len(payload["rows"]))
    saved=store.save_item(thread_id,task_id,"generation",title,summary,manifest)
    return {"status":"prepared","attachment_id":ident,"generation_id":saved["id"],"manifest":manifest,"count":len(payload["rows"]),"profiles":profiles["profiles"],
        "next_action":"Call evaluate_candidates with this attachment ID. Raw sequence access is not required by the language model; the evaluator reads the original local file.",
        "note":"Computational proposals only; no winner selected and no experimental activity or safety inferred. Raw sequences are stored in the local file, not sent to the language model."}


def chosen_candidate_sequences(store, thread_id, snapshot=None):
    """The sequences an order is for. Kept as a list of plain strings.

    Eight call sites pass plain string lists into `sequence_annotations` and
    `sequence_specific_fields`, and both normalise with `str(entry)`, so widening this return
    to dicts would silently turn every sequence into "{'sequence': ...}". The richer rows live
    in `chosen_candidate_rows` below; this stays the narrow view over it.
    """
    return [row["sequence"] for row in chosen_candidate_rows(store, thread_id, snapshot)]


def chosen_candidate_rows(store, thread_id, snapshot=None):
    """The chosen candidates with the predicted MIC the plate has to reach.

    One accessor because there are two readers. The tool that answers a researcher asking for
    the order form had this; the report generator that writes the SAME form into a saved
    document did not, so it called `synthesis_order` without sequences and the exported
    document silently lost every row computed from them -- the Asp-X motifs, the racemisation
    sites, the cleavage cocktail and the stock arithmetic. A researcher reading the document
    rather than the screen got the generic form.

    The predicted MIC is here because the order form plans the plate in ug/mL while the models
    predict in uM, and nothing compared them: a candidate above the top well returns "> top",
    a censored reading. Across this deployment 35.6 % of evaluated candidates sit above the
    128 ug/mL default.

    It is matched by SEQUENCE HASH, not by candidate_id. `sequence_rows` invents
    "Sample-001"-style ids for a file that has none, and those never match the ids in the
    evaluation payload; the summary row carries `sequence_sha256` for exactly this kind of
    join. `store.item` rather than the snapshot, because `snapshot` pops the payload and lifts
    only attachment_id and candidate_ids onto the evaluation entry.

    Returns [] on anything unexpected: the rest of the form does not depend on it.
    """
    import hashlib

    from studio.input_needs import researcher_chose_candidates
    from studio.screening import endpoint_readings

    snapshot = snapshot if snapshot is not None else store.snapshot(thread_id)
    chosen = set(researcher_chose_candidates(snapshot) or ())
    for item in reversed(snapshot.get("research_items") or []):
        if item.get("kind") != "evaluation":
            continue
        attachment_id = item.get("attachment_id")
        if not attachment_id:
            continue
        try:
            payload = store.attachment(thread_id, attachment_id)["payload"]
            rows = sequence_rows(payload)
        except Exception:
            continue
        # Only what the researcher picked. Warning about an Asp-Gly in a candidate they
        # discarded would put a note on the order for a peptide nobody is buying.
        picked = [(candidate_id, sequence) for candidate_id, sequence in rows
                  if not chosen or candidate_id in chosen]
        if not picked:
            continue
        mic_by_hash = _predicted_mic_by_sequence_hash(store, thread_id, item.get("id"))
        saved = store.item(thread_id, item["id"])["payload"]
        summaries = {row.get("sequence_sha256"): row for row in saved.get("summary", [])}
        chemistry = {row.get("candidate_id"): row for row in payload.get("rows", [])}
        return [{**chemistry.get(candidate_id, {}),
                 **summaries.get(hashlib.sha256(sequence.encode()).hexdigest(), {}),
                 "candidate_id": candidate_id, "sequence": sequence,
                 "predicted_mic_um": mic_by_hash.get(
                     hashlib.sha256(sequence.encode()).hexdigest())}
                for candidate_id, sequence in picked]
    return []


def _predicted_mic_by_sequence_hash(store, thread_id, item_id):
    """{sequence_sha256: predicted MIC in uM} from one evaluation's saved payload.

    `endpoint_readings` is the one accessor that resolves which model answered the MIC
    question for a candidate; re-deriving it by matching task text would be a second
    definition of a choice the repository already makes carefully.

    Never `model_feature_compatibility.legacy_mass_feature_da` anywhere near this: that field
    is a historical model input carrying an extra water, says so itself
    ("Legacy mass calculation includes an extra water molecule"), and sits on 933 of 1042
    candidates. The mass used for the conversion is the one `sequence_annotations` computes
    from the sequence it is already drawing, so the uM on screen and the ug/mL beside it
    cannot disagree.
    """
    from studio.screening import endpoint_readings

    if not item_id:
        return {}
    try:
        payload = store.item(thread_id, item_id)["payload"]
    except Exception:
        return {}
    mic_by_id = {}
    for candidate in payload.get("candidates") or []:
        reading = (endpoint_readings(candidate) or {}).get("mic_um") or {}
        value = reading.get("value")
        if isinstance(value, (int, float)):
            mic_by_id[candidate.get("candidate_id")] = float(value)
    out = {}
    for row in payload.get("summary") or []:
        digest = row.get("sequence_sha256")
        value = mic_by_id.get(row.get("candidate_id"))
        if digest and value is not None:
            out[digest] = value
    return out
