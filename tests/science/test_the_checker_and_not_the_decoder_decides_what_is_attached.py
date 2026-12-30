"""Constrained decoding reaches the product, and the checker keeps the last word.

TC-SRF-AMP owns the sampler and now owns a constrained decoder: each position's categorical
is masked, with exact feasibility lookahead, to the residues that still leave an admissible
completion. AMPilot never sees a logit, so it cannot verify that by watching the decoder
work. What it can do -- and what the whole design rests on -- is refuse to attach a sequence
its own checker rejects, with that checker written against the sequence alone and sharing no
line of code with the decoder.

Three outcomes have to stay apart all the way to the researcher, because each has a
different fix and they arrived as one word before:

  a VIOLATION       the generator emitted it, this checker rejects it. A decoder defect.
                    Dropped, counted, never attached.
  a REFUSAL         the decoder declined to emit rather than relax the constraint. It
                    produced no sequence, so it violated nothing.
  UNSATISFIABLE     no sequence satisfies the set. Nothing was sampled, so there is nothing
                    to filter and nothing to relax but the set.

Admissibility is all of this. No test here asserts anything about activity, and nothing in
this repository has measured any.
"""
import json

from amp.tools.sequence_constraints import ConstraintSet, Unsatisfiable, check


# A set a researcher would actually write, and the one the benchmark measured.
PRECISE = {"length": [12, 18], "counts": {"cysteine": [0, 0], "cationic": [4, 10]},
           "net_charge": [4, 8], "max_run": {"hydrophobic": 4}}

ADMISSIBLE = "KRWIKRWFKRLL"          # 12 residues, no cysteine, charge +6, 6 cationic
INADMISSIBLE = "KRWIKRWFKRLLC"       # the same with a cysteine appended


def _fake_run(monkeypatch, tmp_path, *, proteins, refusals=None, returncode=0,
              report_status="decoded"):
    """Stand in for the generator subprocess, writing exactly the files it writes."""
    from amp.tools import tc_srf_attr_generator as adapter
    import subprocess

    checkpoint = tmp_path / "trained.pth"; checkpoint.write_bytes(b"TEST WEIGHTS")
    script = tmp_path / "scripts" / "run_strict_nl_prompt_benchmark.py"
    script.parent.mkdir(parents=True, exist_ok=True); script.write_text("# fixture")
    monkeypatch.setattr(adapter, "tc_srf_configured", lambda: {
        "enabled": True, "backend": "local_subprocess", "workdir": str(tmp_path),
        "checkpoint": str(checkpoint), "script": str(script),
        "script_name": "run_strict_nl_prompt_benchmark.py", "python": "/usr/bin/true",
        "python_exists": True, "workdir_exists": True, "checkpoint_exists": True,
        "script_exists": True})

    seen = {}

    def run(command, **kwargs):
        seen["command"] = command
        out = next(path for flag, path in zip(command, command[1:])
                   if flag == "--output-dir")
        batch = __import__("pathlib").Path(out)
        (batch / "combined.json").write_text(json.dumps(
            [{"protein": protein} for protein in proteins]), encoding="utf-8")
        (batch / "summary.json").write_text(json.dumps([{
            "length_sampling": {"file": "train.lengths.json",
                                "source": {"sha256": "a" * 64}},
            "load_mode": "ema"}]), encoding="utf-8")
        report = {"status": report_status, "constraint_set": "constraints",
                  "feasible_lengths": [12, 13, 14, 15, 16, 17, 18], "max_len": 48,
                  "runs": [{"requested": len(proteins) + sum((refusals or {}).values()),
                            "produced": len(proteins),
                            "refused": sum((refusals or {}).values()),
                            "refusals": refusals or {}, "max_edits": None,
                            "lengths_emitted": sorted({len(p) for p in proteins})}]}
        if report_status == "unsatisfiable":
            report = {"status": "unsatisfiable", "constraint_set": "constraints",
                      "reason": "no length between 1 and 48 satisfies this constraint set",
                      "max_len": 48}
        (batch / "constrained_decoding.json").write_text(json.dumps(report), encoding="utf-8")
        return subprocess.CompletedProcess(command, returncode, "", "")

    monkeypatch.setattr(subprocess, "run", run)
    return seen


def _generate(tmp_path, monkeypatch, **kwargs):
    from amp.tools.tc_srf_attr_generator import generate_with_tc_srf

    seen = _fake_run(monkeypatch, tmp_path, **kwargs)
    result = generate_with_tc_srf(
        condition={"activity": "active"}, n_samples=4, seed=0, guidance_scale=4.0,
        output_root=tmp_path / "out", constraints=ConstraintSet.from_data(PRECISE))
    return result, seen


# ---- the constraint set crosses the process boundary as data ---------------------------

def test_the_set_crosses_as_to_data_and_the_bytes_stay_on_disk(tmp_path, monkeypatch):
    """`to_data()` is the wire format, and the file the generator read is kept.

    A constraint set recovered from a command line in a log is not the same evidence as the
    file the run actually opened, so the adapter writes one and passes its path.
    """
    result, seen = _generate(tmp_path, monkeypatch, proteins=[ADMISSIBLE])
    assert result["ok"]
    command = seen["command"]
    assert "--constraints" in command
    payload = __import__("pathlib").Path(command[command.index("--constraints") + 1])
    assert payload.exists(), "the generator was passed a path to a file that is not there"
    assert json.loads(payload.read_text()) == ConstraintSet.from_data(PRECISE).to_data()


def test_no_constraints_means_no_flag_and_nothing_else_changes(tmp_path, monkeypatch):
    """The unconstrained path must stay the path it was, down to the command."""
    from amp.tools.tc_srf_attr_generator import generate_with_tc_srf

    seen = _fake_run(monkeypatch, tmp_path, proteins=[INADMISSIBLE])
    result = generate_with_tc_srf(condition={"activity": "active"}, n_samples=4, seed=0,
                                  guidance_scale=4.0, output_root=tmp_path / "out")
    assert result["ok"]
    assert "--constraints" not in seen["command"]
    assert "--max-edits" not in seen["command"]
    # Unconstrained, nothing is claimed about admissibility and nothing is dropped for it.
    assert "constrained_decoding" not in result["diagnostics"]
    assert [record["protein"] for record in result["records"]] == [INADMISSIBLE]


# ---- a violation is the checker's call, and the sequence does not survive it ------------

def test_a_sequence_the_decoder_calls_admissible_and_the_checker_does_not_is_dropped(
        tmp_path, monkeypatch):
    """The decoder's own opinion does not travel. Only the checker's verdict does.

    This is the case the separation exists for: the generator asserted the sequence
    satisfies the set, and it does not. It must not reach a candidate card, it must be
    counted against the constraint it broke, and the count must be visible.
    """
    assert check(INADMISSIBLE, ConstraintSet.from_data(PRECISE)).violated == ("count:cysteine",)

    result, _ = _generate(tmp_path, monkeypatch, proteins=[ADMISSIBLE, INADMISSIBLE])
    assert result["ok"]
    assert [record["protein"] for record in result["records"]] == [ADMISSIBLE]
    decoding = result["diagnostics"]["constrained_decoding"]
    assert decoding["checker_rejected"] == 1
    assert decoding["checker_violations"] == {"count:cysteine": 1}
    assert decoding["attached"] == 1
    assert decoding["verified_by"] == "amp.tools.sequence_constraints.check"
    # And the rejection is findable, not merely survived.
    assert decoding["checker_rejected_examples"][0]["sequence"] == INADMISSIBLE


def test_every_sequence_rejected_is_not_reported_as_a_generator_failure(tmp_path, monkeypatch):
    """The generator ran. That is a different problem from the generator not running."""
    result, _ = _generate(tmp_path, monkeypatch, proteins=[INADMISSIBLE])
    assert not result["ok"]
    assert result["diagnostics"]["status"] == "no_admissible_candidates"
    assert result["records"] == []
    assert "external_generator_failed" not in str(result["diagnostics"].get("reason"))


# ---- a refusal produced no sequence, so it violated nothing -----------------------------

def test_a_refusal_is_counted_as_a_refusal_and_never_as_a_violation(tmp_path, monkeypatch):
    """On the harder measured set the bounded decoder refused 546 of 768 samples.

    Every one of those produced no sequence. Reporting them as violations would say the
    constraint was broken 546 times when it was in fact held 546 times at the cost of a
    candidate, which is the opposite reading.
    """
    result, _ = _generate(tmp_path, monkeypatch, proteins=[ADMISSIBLE],
                          refusals={"length_outside_edit_budget": 3})
    assert result["ok"]
    decoding = result["diagnostics"]["constrained_decoding"]
    assert decoding["refused"] == 3
    assert decoding["refusals"] == {"length_outside_edit_budget": 3}
    assert decoding["checker_rejected"] == 0
    assert decoding["checker_violations"] == {}
    assert "not a violation" in decoding["refusal_note"]


# ---- unsatisfiable is neither ----------------------------------------------------------

def test_an_impossible_set_is_refused_before_a_generator_is_spawned(tmp_path, monkeypatch):
    """A contradiction decidable from the request alone costs no generation at all."""
    from studio import candidates
    from runtime.studio_store import StudioStore
    from amp.tools import tc_srf_attr_generator

    monkeypatch.setattr(tc_srf_attr_generator, "tc_srf_configured",
                        lambda: {"enabled": True})
    spawned = []
    monkeypatch.setattr("amp.generation.generator.candidate_generator_node",
                        lambda state: spawned.append(1))
    store = StudioStore(tmp_path / "w.sqlite")
    thread = store.create_thread()["id"]
    task, _ = store.submit(thread, "A disulfide scaffold.", "req-aaaaaaa", [])
    store.start(task["id"])

    result = candidates.prepare_candidates(
        store, thread, task["id"], count=4, min_length=12, max_length=20,
        research_context="Fixture", design_constraints={"fixed": {"30": "C"}})
    assert result["status"] == "unsatisfiable"
    assert spawned == [], "nothing should have been generated under an impossible set"
    assert "contradict" in result["note"]


def test_a_lattice_level_impossibility_comes_back_as_unsatisfiable_not_as_no_candidates(
        tmp_path, monkeypatch):
    """Twenty cysteines in fourteen residues is not a narrow window to sample harder at.

    `__post_init__` cannot see it -- every field is individually fine -- so the generator's
    own lattice decides, and its answer has to arrive as its own status. Reported as
    `no_candidates` it reads as "the generator drew and nothing passed", and a live turn
    answered that by relaxing constraints that were never the reason.
    """
    result, _ = _generate(tmp_path, monkeypatch, proteins=[], report_status="unsatisfiable",
                          returncode=3)
    assert not result["ok"]
    assert result["diagnostics"]["status"] == "unsatisfiable"
    assert "no length between 1 and 48" in result["diagnostics"]["reason"]
    assert result["records"] == []


def test_an_installed_generator_without_the_option_refuses_rather_than_filtering(
        tmp_path, monkeypatch):
    """Silently decoding unconstrained would hand back a batch that looks constrained."""
    from amp.tools import tc_srf_attr_generator as adapter
    from amp.tools.tc_srf_attr_generator import generate_with_tc_srf

    _fake_run(monkeypatch, tmp_path, proteins=[ADMISSIBLE])
    config = adapter.tc_srf_configured()
    monkeypatch.setattr(adapter, "tc_srf_configured",
                        lambda: {**config, "script_name": "run_nl_prompt_benchmark.py"})
    result = generate_with_tc_srf(condition={}, n_samples=2, seed=0, guidance_scale=4.0,
                                  output_root=tmp_path / "out",
                                  constraints=ConstraintSet.from_data(PRECISE))
    assert not result["ok"]
    assert result["diagnostics"]["status"] == "constraints_unsupported"
    assert result["records"] == []


# ---- the card gate keys off the constraint set, not off which route ran -----------------

def test_the_card_gate_holds_for_a_route_that_never_saw_the_constraint(tmp_path, monkeypatch):
    """A requirement the researcher stated holds for every candidate in the round.

    The adapter drops what the checker rejects on the generated path. This is the gate for
    every other way a card can reach the list -- the template route, the ESM2 fallback, and
    whatever is added later by someone who never read the adapter. It keys off the state
    carrying a constraint set, because that is what makes the requirement true, rather than
    off a named route, which the next route will not be.
    """
    from amp.generation.generator import candidate_generator_node

    state = {
        "scenario": {"min_length": 12, "max_length": 18},
        "design_space": {"generation_routes": ["template_mutation"],
                         "num_candidates_per_route": {"template_mutation": 4}},
        "generation_condition": {"condition_id": "c1"},
        "design_constraints": PRECISE,
    }
    candidate_generator_node(state)
    gate = state["generator_diagnostics"]["constraint_gate"]
    assert gate["checked"] == 4
    # Not an expected count -- the template route pads and truncates to the requested
    # length, so some of these do satisfy the set and should. The property is that nothing
    # inadmissible survives the gate, whatever the split happens to be.
    assert gate["attached"] + gate["dropped"] == gate["checked"]
    assert gate["dropped"] > 0, "a set this specific must reject some template output"
    assert gate["verified_by"] == "amp.tools.sequence_constraints.check"
    for card in state["candidate_sequences"]:
        verdict = check(card["sequence"], ConstraintSet.from_data(PRECISE))
        assert verdict.admissible, f"{card['sequence']} violated {verdict.violated}"


def test_a_route_whose_whole_output_is_inadmissible_attaches_nothing(tmp_path, monkeypatch):
    """`allowed` the templates cannot satisfy, so the gate has to empty the batch.

    A gate that keeps something because the batch would otherwise be empty is not a gate.
    """
    from amp.generation.generator import candidate_generator_node

    state = {
        "scenario": {"min_length": 12, "max_length": 18},
        "design_space": {"generation_routes": ["template_mutation", "esm2"],
                         "num_candidates_per_route": {"template_mutation": 4, "esm2": 4}},
        "generation_condition": {},
        "design_constraints": {"length": [12, 18], "allowed": "KR"},
    }
    candidate_generator_node(state)
    gate = state["generator_diagnostics"]["constraint_gate"]
    assert gate["attached"] == 0 and gate["dropped"] == gate["checked"] > 0
    assert state["candidate_sequences"] == []
    assert "allowed" in gate["violations"]


def test_an_admissible_card_is_tagged_so_the_record_says_what_was_verified(tmp_path, monkeypatch):
    from amp.generation.generator import candidate_generator_node

    state = {
        "scenario": {"min_length": 5, "max_length": 48},
        "design_space": {"generation_routes": ["template_mutation"],
                         "num_candidates_per_route": {"template_mutation": 2}},
        "generation_condition": {},
        # A set the templates do satisfy, so the kept branch is exercised too.
        "design_constraints": {"length": [5, 48]},
    }
    candidate_generator_node(state)
    assert state["candidate_sequences"], "a satisfiable set must still produce candidates"
    for card in state["candidate_sequences"]:
        assert "constraint_verified" in card["constraint_tags"]
    summary = state["candidate_batches"][-1]["generation_summary"]
    assert summary["design_constraints"] == {"length": [5, 48]}
    assert "not" in summary["design_constraints_establish"].lower()


def test_a_contradictory_set_on_the_state_generates_nothing(tmp_path, monkeypatch):
    """The node is reachable from more than one caller, so it validates for itself."""
    from amp.generation.generator import candidate_generator_node

    state = {"scenario": {}, "design_space": {"generation_routes": ["template_mutation"],
                                              "num_candidates_per_route": {"template_mutation": 4}},
             "generation_condition": {}, "design_constraints": {"length": [20, 10]}}
    candidate_generator_node(state)
    assert state["candidate_sequences"] == []
    assert state["generator_diagnostics"]["design_constraints_rejected"]["reason"]
    assert state["candidate_generation_failed"]["generator"] == "design_constraints"


# ---- what the interface shows when there is no batch ------------------------------------

def test_a_run_that_produced_no_batch_gets_no_batch_card():
    """"0 candidates · 16 requested" is the wrong thing to draw for an impossible set.

    The card is the researcher's record that a batch exists. For a constraint set nothing
    could satisfy, nothing was drawn and nothing was filtered, so a card reading zero
    invites exactly the conclusion the status exists to prevent -- that the tool broke.
    """
    from studio.milestones import candidate_batch

    for status in ("unsatisfiable", "no_admissible_candidates", "constraints_unsupported",
                   "unavailable", "no_candidates"):
        assert candidate_batch({"status": status, "reason": "..."}, requested=16) is None, status


def test_a_prepared_batch_still_gets_its_card():
    from studio.milestones import candidate_batch

    card = candidate_batch({"status": "prepared", "attachment_id": "file_1", "count": 16,
                            "manifest": {"batch_id": "b1"}}, requested=16)
    assert card["kind"] == "candidate_batch" and card["count"] == 16


# ---- what the researcher reads about a short batch --------------------------------------

def test_the_shortfall_note_stops_claiming_length_is_unsteerable_once_it_is_steered():
    """The sentence a researcher reads has to be true of the run they just did.

    "The generator's delivered length is not directly steerable, so a narrow window is met
    by drawing and filtering" was true of every batch this tool produced, and is false of a
    constrained one. Left in place it would send a researcher widening a window that was
    never the problem.
    """
    from studio.candidates import _shortfall_note

    summary = {"total": 40, "flag_counts": {"duplicate_sequence": 30}, "chunk_count": 2}
    old = _shortfall_note(16, 4, summary, None, [12, 18], constrained=False)
    new = _shortfall_note(16, 4, summary, None, [12, 18], constrained=True)
    assert "not directly steerable" in old["explanation"]
    assert "not directly steerable" not in new["explanation"]
    assert "chosen inside the requested window while decoding" in new["explanation"]


def test_a_length_exclusion_under_constrained_decoding_is_called_a_contradiction():
    """It should be impossible, so the note says so rather than advising a wider window.

    A length exclusion means the decoder claimed a length it did not emit, or the filter and
    the constraint disagree about the window. Either is a defect to report, and neither is
    fixed by widening anything.
    """
    from studio.candidates import _shortfall_note

    summary = {"total": 40, "flag_counts": {"length_outside_sanity_range": 36},
               "chunk_count": 2}
    note = _shortfall_note(16, 4, summary, None, [12, 18], constrained=True)
    assert "contradiction worth reporting" in note["explanation"]
    assert "window to widen" in note["explanation"]


# ---- a capability the agent is never told about is a capability nobody gets --------------

def test_the_skill_tells_the_model_the_constraint_line_moved():
    """`design_constraints` reachable from the tool is not the same as reachable.

    The agent reads `ampilot-research/SKILL.md` every turn, and it decides there which of a
    researcher's requirements go to the generator and which become post-generation filters.
    That guidance listed only "charge direction" as passable and never named
    `design_constraints`, so a stated net-charge window or a fixed cysteine position would
    have been filed under post_generation_checks forever and the decoder would never have
    been asked. The tool schema being right does not help if the instruction above it is
    wrong -- a withheld capability is invisible.
    """
    from pathlib import Path

    from runtime.project_paths import repo_root

    skill = (repo_root() / "backend/studio/skills/ampilot-research/SKILL.md").read_text(
        encoding="utf-8")
    assert "design_constraints" in skill, (
        "the skill must name the parameter, or the model cannot pass it")
    # The specific requirements that moved across the line, each stated so the model can
    # recognise one in a researcher's own words.
    for requirement in ("net-charge window", "fixed at a position", "longest run",
                        "allowed alphabet"):
        assert requirement in skill, f"the skill does not say {requirement!r} is enforceable"
    # And the line itself: what did NOT move.
    assert "post_generation_checks" in skill
    for stays in ("activity", "haemolysis", "stability"):
        assert stays in skill
    # A bin is a request and a window is a requirement; conflating them is how a hint gets
    # reported as a guarantee.
    assert "is a request" in skill and "is a requirement" in skill
    # The three non-failures, so none of them is reported as a broken generator.
    for status in ("unsatisfiable", "no_admissible_candidates", "constraints_unsupported"):
        assert status in skill, f"the skill does not tell the model what {status} means"
    # And the line that must never be crossed.
    assert "not evidence of activity" in skill


def test_the_brief_fields_distinguish_enforced_from_conditioned():
    """The researcher approves the brief, so it has to say which of the two they are getting.

    `generator_constraints` used to read "charge direction, hydrophobicity, cysteine policy"
    -- all three of which the model may or may not honour. Presenting an enforced net-charge
    window and a hint about hydrophobicity under one heading tells the researcher they have a
    guarantee where they have a request.
    """
    from studio.tools import DESIGN_BRIEF

    field = DESIGN_BRIEF["properties"]["generator_constraints"]["description"]
    assert "ENFORCED" in field and "CONDITIONED" in field
    assert "design_constraints" in field
    checks = DESIGN_BRIEF["properties"]["post_generation_checks"]["description"]
    assert "decidable by READING the sequence" in checks


def test_there_is_one_design_brief_schema_and_both_callers_use_it():
    """Two copies of this schema drifted the moment one of its fields gained a second kind.

    `ask_researcher` takes a design_brief directly and an input need recorded on the plan
    carries one, and the delivery loop presents a need with exactly what the need holds --
    so a brief that differs between the two can never release the first batch. Each used to
    define its own copy. The standalone one was updated for constrained decoding and the
    inline one that `ask_researcher` actually uses was not, which is the only copy the model
    ever reads.
    """
    from runtime.project_paths import repo_root
    from studio.tools import DESIGN_BRIEF, TOOL_SPECS

    source = (repo_root() / "backend/studio/tools.py").read_text(encoding="utf-8")
    assert 'design_brief":schema({' not in source, (
        "a second design_brief schema has been written inline; reference DESIGN_BRIEF")

    ask = next(spec for spec in TOOL_SPECS if spec["name"] == "ask_researcher")
    assert ask["parameters"]["properties"]["design_brief"] is DESIGN_BRIEF, (
        "ask_researcher must share the one object, not a copy of it")

    # And the prose the model is handed when a brief is missing says the same fields.
    from studio.tools import BRIEF_FIELDS_NOTE
    for field in DESIGN_BRIEF["required"]:
        assert field in BRIEF_FIELDS_NOTE, (
            f"{field} is required by the schema and missing from the instruction that asks "
            "for it")
    assert "design_constraints" in BRIEF_FIELDS_NOTE


def test_every_constraint_the_decoder_enforces_is_one_the_skill_teaches():
    """The guard for the defect class, keyed off the vocabulary rather than off prose.

    `design_constraints` was in the tool signature, enforced by the decoder, verified by the
    checker, deployed -- and absent from the skill, so the agent never passed it. The naive
    guard ("every tool parameter appears in SKILL.md") would be wrong: most parameters are
    mechanical (attachment_id, limit, version) and have no business in a skill, so it would
    either be noisy or acquire an exception list long enough to defeat it.

    `ConstraintSet` is the right thing to key off because it IS the capability surface: a
    closed dataclass whose fields are exactly what the decoder can enforce. Add a field and
    this fails until someone decides what the agent is told about it, which is the decision
    that was skipped. The phrase each field needs is declared here, beside the assertion, so
    an unmapped field fails loudly rather than silently passing.
    """
    from dataclasses import fields

    from amp.tools.sequence_constraints import ConstraintSet
    from runtime.project_paths import repo_root
    from studio.tools import DESIGN_CONSTRAINTS, TOOL_SPECS

    skill = (repo_root() / "backend/studio/skills/ampilot-research/SKILL.md").read_text(
        encoding="utf-8")
    prepare = next(spec for spec in TOOL_SPECS if spec["name"] == "prepare_candidates")
    tool_properties = prepare["parameters"]["properties"]

    # The check is scoped to the bullet that states the enforcement rule, NOT to the whole
    # file. Searched file-wide, `length` passed on an unrelated sentence about proposing a
    # sensible length floor, so deleting the rule would have left the guard green -- which is
    # how a bare-substring check stops guarding anything while staying green.
    ANCHOR = "decidable by READING the sequence"
    assert skill.count(ANCHOR) == 1, (
        "SKILL.md no longer states the enforcement rule in one identifiable place; this "
        "guard checks that rule's own wording and cannot find it")
    start = skill.rindex("\n- ", 0, skill.index(ANCHOR))
    rule = skill[start:skill.index("\n- ", skill.index(ANCHOR))]

    # How a researcher's requirement reaches each field, and the words the skill has to use
    # for it. A phrase specific enough that an unrelated sentence cannot satisfy it: a bare
    # substring guard rots -- "59" is satisfied by 59.7, as a sibling session found in a
    # figure check that had stopped guarding anything while staying green.
    TAUGHT_AS = {
        "length": "length window",
        "fixed": "fixed at a position",
        "allowed": "allowed alphabet",
        "counts": "a count of a residue or a class",
        "net_charge": "net-charge window",
        "max_run": "longest run of a class",
        "c_terminal_amide": None,   # a property of the molecule, not a design requirement
    }
    # Fields the researcher supplies through some other parameter rather than through
    # design_constraints. Declared, so a field quietly dropping out of the schema fails.
    SUPPLIED_ELSEWHERE = {"length": ("min_length", "max_length")}

    unmapped = {field.name for field in fields(ConstraintSet)} - set(TAUGHT_AS)
    assert not unmapped, (
        f"ConstraintSet gained {sorted(unmapped)}, which the decoder will enforce and the "
        "agent has never been told about. Decide what the skill says about it and add it "
        "here -- or, if it is not a requirement a researcher states, map it to None.")

    for field in fields(ConstraintSet):
        name = field.name
        if name in SUPPLIED_ELSEWHERE:
            for parameter in SUPPLIED_ELSEWHERE[name]:
                assert parameter in tool_properties, (
                    f"{name} is documented as arriving via {parameter}, which the tool no "
                    "longer takes")
        else:
            assert name in DESIGN_CONSTRAINTS["properties"], (
                f"{name} is enforceable but not exposed on design_constraints, so no "
                "caller can ask for it")

        phrase = TAUGHT_AS[name]
        if phrase is None:
            continue
        assert phrase in rule, (
            f"the decoder enforces {name} and the enforcement rule in SKILL.md does not "
            f"mention it. The agent reads that bullet to decide which requirements go to "
            "the generator and which become post-generation filters, so without "
            f"{phrase!r} a researcher stating it gets it filed as a filter and the decoder "
            "is never asked. This is the defect that shipped a working feature nobody "
            f"could reach.\n\nThe rule as it stands:\n{rule.strip()}")


def test_the_skill_does_not_promise_enforcement_of_what_cannot_be_enforced():
    """The other direction, which is the one that would mislead a researcher.

    Telling the model a bin is enforced would have it report a guarantee where there is a
    request. The bins and the windows are different kinds and the skill has to keep them
    apart by name.
    """
    from runtime.project_paths import repo_root
    from studio.tools import GENERATION_CONSTRAINTS

    skill = (repo_root() / "backend/studio/skills/ampilot-research/SKILL.md").read_text(
        encoding="utf-8")
    bins = set(GENERATION_CONSTRAINTS["properties"]) - {"target_context"}
    assert bins, "the coarse bins have moved; this guard needs rewriting"
    # Whatever the bins are called, the skill must say somewhere that they are hints rather
    # than requirements, and must not have been quietly rewritten to claim otherwise.
    assert "may or may not follow" in skill or "may or may not honour" in skill, (
        "SKILL.md no longer says the attribute bins are a request the model may ignore")
    assert "is a request" in skill and "is a requirement" in skill
