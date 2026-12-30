"""Design constraints a researcher can state, and a checker that is not the generator.

A researcher who needs "18 to 22 residues, cysteine at position 4, net charge +4 to +6, at
most two tryptophans" currently gets free generation followed by filtering, so most of a
generation budget is spent on candidates that were never admissible. Applying the constraint
during decoding is the fix, and it is NOT implementable here: TC-SRF-AMP is a separate
project run as a subprocess in its own virtualenv, so AMPilot never sees its logits and
cannot mask them. That belongs in the generator's own repository.

What belongs here, and what this module is, is the half that is architecture-independent and
that any approach needs first:

  * a constraint vocabulary expressible as DATA, so it can cross the API boundary and be
    recorded beside a result rather than living in prose
  * a checker that decides admissibility by reading a sequence alone, with the violated
    constraint named

The checker is deliberately written against the sequence and nothing else -- no model, no
prediction, no generator state. When a masking decoder is built, in this repository or in the
generator's, this is the thing it has to agree with, and it must not share code with it: a
decoder bug that emits an inadmissible sequence has to be caught by something that does not
share the decoder's assumptions.

Admissibility is a property of a sequence and is verifiable. Activity is not, and nothing in
this module touches it: a sequence that satisfies every constraint here has been shown to
satisfy the constraints, and nothing whatever has been shown about whether it works.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Sequence

from .sequence_utils import formal_charge, normalize_sequence

# The 20 proteinogenic residues, in the one-letter code the rest of the repository uses.
ALPHABET = "ACDEFGHIKLMNPQRSTVWY"
# Named residue classes, so a constraint can say "hydrophobic" without the caller spelling it
# and two callers cannot spell it differently.
CLASSES: dict[str, str] = {
    "hydrophobic": "AVILMFWC",
    "cationic": "KR",
    "anionic": "DE",
    "aromatic": "FWY",
    "polar": "STNQ",
    "helix_breaking": "GP",
    "cysteine": "C",
}


class Unsatisfiable(ValueError):
    """The constraint set cannot be satisfied by any sequence, so nothing should try."""


@dataclass(frozen=True)
class Verdict:
    """Admissible, or not and why. `violated` names constraints, never a reason in prose."""

    admissible: bool
    violated: tuple[str, ...] = ()

    def __bool__(self) -> bool:
        return self.admissible


@dataclass(frozen=True)
class ConstraintSet:
    """Everything a caller can require of a sequence, as data.

    Every field is optional and an empty set admits any sequence over the alphabet. The
    fields are deliberately few: each one is decidable by reading the sequence, and a
    requirement that needs a model to check does not belong here.
    """

    length: tuple[int, int] | None = None
    # position (1-based) -> the residue that must be there.
    fixed: dict[int, str] = field(default_factory=dict)
    # Residues allowed anywhere; None means the whole alphabet.
    allowed: str | None = None
    # residue or class name -> (minimum, maximum) occurrences.
    counts: dict[str, tuple[int, int]] = field(default_factory=dict)
    net_charge: tuple[int, int] | None = None
    # class name -> the longest run of residues from that class that is allowed.
    max_run: dict[str, int] = field(default_factory=dict)
    # A C-terminal amide changes the formal charge by about +1 and is a design decision, so
    # it is stated here rather than assumed. formal_charge takes it as a keyword.
    c_terminal_amide: bool = False

    def __post_init__(self) -> None:
        if self.length is not None:
            low, high = self.length
            if low < 1 or high < low:
                raise Unsatisfiable(f"length range {self.length} is empty")
            for position in self.fixed:
                if position < 1 or position > high:
                    raise Unsatisfiable(
                        f"a residue is fixed at position {position}, which no sequence of "
                        f"length at most {high} has")
        for position, residue in self.fixed.items():
            if residue not in ALPHABET:
                raise Unsatisfiable(f"{residue!r} at position {position} is not a residue")
            if self.allowed is not None and residue not in self.allowed:
                raise Unsatisfiable(
                    f"position {position} is fixed to {residue}, which `allowed` excludes")
        for name, (low, high) in self.counts.items():
            if name not in ALPHABET and name not in CLASSES:
                raise Unsatisfiable(f"{name!r} is neither a residue nor a known class")
            if low < 0 or high < low:
                raise Unsatisfiable(f"count range for {name} is empty: {(low, high)}")
        for name in self.max_run:
            if name not in CLASSES:
                raise Unsatisfiable(f"{name!r} is not a known residue class")

    # ---- serialisation, because a constraint set has to survive the API boundary --------

    def to_data(self) -> dict[str, Any]:
        out: dict[str, Any] = {}
        if self.length is not None:
            out["length"] = list(self.length)
        if self.fixed:
            out["fixed"] = {str(k): v for k, v in sorted(self.fixed.items())}
        if self.allowed is not None:
            out["allowed"] = self.allowed
        if self.counts:
            out["counts"] = {k: list(v) for k, v in sorted(self.counts.items())}
        if self.net_charge is not None:
            out["net_charge"] = list(self.net_charge)
        if self.max_run:
            out["max_run"] = dict(sorted(self.max_run.items()))
        if self.c_terminal_amide:
            out["c_terminal_amide"] = True
        return out

    @classmethod
    def from_data(cls, data: dict[str, Any] | None) -> "ConstraintSet":
        data = data or {}
        return cls(
            length=(tuple(int(v) for v in data["length"][:2])  # type: ignore[arg-type]
                    if data.get("length") else None),
            fixed={int(k): str(v).upper() for k, v in (data.get("fixed") or {}).items()},
            allowed=(str(data["allowed"]).upper() if data.get("allowed") else None),
            counts={str(k): tuple(int(v) for v in value[:2])  # type: ignore[misc]
                    for k, value in (data.get("counts") or {}).items()},
            net_charge=(tuple(int(v) for v in data["net_charge"][:2])  # type: ignore[arg-type]
                        if data.get("net_charge") else None),
            max_run={str(k): int(v) for k, v in (data.get("max_run") or {}).items()},
            c_terminal_amide=bool(data.get("c_terminal_amide")),
        )


def _members(name: str) -> str:
    return CLASSES.get(name, name)


def check(sequence: str, constraints: ConstraintSet) -> Verdict:
    """Admissible or not, naming every constraint the sequence violates.

    Every violation is reported rather than the first, because a repair step needs to know
    what it is up against and a yield measurement needs the failure modes.
    """
    # Not normalize_sequence alone. It keeps only alphabetic characters, so "KRWW1KWWRR"
    # becomes a NINE-residue peptide and then fails a length-ten constraint for a reason the
    # researcher cannot see from their own input. A checker whose job is to explain a refusal
    # must not silently change what it was asked about, so formatting (whitespace, hyphens)
    # is accepted and anything else is refused by name.
    raw = re.sub(r"[\s-]+", "", str(sequence or "")).upper()
    seq = normalize_sequence(sequence)
    violated: list[str] = []
    if not seq or raw != seq or any(residue not in ALPHABET for residue in seq):
        violated.append("not_a_sequence" if raw != seq else "alphabet")
        if not seq:
            violated = ["not_a_sequence"]
        return Verdict(False, tuple(violated))
    if constraints.length is not None:
        low, high = constraints.length
        if not low <= len(seq) <= high:
            violated.append("length")
    for position, residue in sorted(constraints.fixed.items()):
        if position > len(seq) or seq[position - 1] != residue:
            violated.append(f"fixed:{position}{residue}")
    if constraints.allowed is not None:
        if any(residue not in constraints.allowed for residue in seq):
            violated.append("allowed")
    for name, (low, high) in sorted(constraints.counts.items()):
        members = _members(name)
        found = sum(1 for residue in seq if residue in members)
        if not low <= found <= high:
            violated.append(f"count:{name}")
    if constraints.net_charge is not None:
        low, high = constraints.net_charge
        charge = formal_charge(seq, c_terminal_amide=constraints.c_terminal_amide)
        if not low <= charge <= high:
            violated.append("net_charge")
    for name, longest in sorted(constraints.max_run.items()):
        members = _members(name)
        run = max((len(match) for match in re.findall(f"[{members}]+", seq)), default=0)
        if run > longest:
            violated.append(f"max_run:{name}")
    return Verdict(not violated, tuple(violated))


def edit_distance(left: str, right: str) -> int:
    """Levenshtein distance, for bounding how far a repair may move a proposal.

    A constraint satisfied by replacing the generator's suggestion with something it never
    suggested is not a repair, so a harness that repairs has to be able to say how far it
    went. RapidFuzz is already a dependency and is the same implementation the similarity
    exclusion uses.
    """
    from rapidfuzz.distance import Levenshtein

    return int(Levenshtein.distance(normalize_sequence(left), normalize_sequence(right)))


def admissible_yield(proposals: Iterable[str], constraints: ConstraintSet, *,
                     reference: Sequence[str] | None = None,
                     max_edits: int | None = None) -> dict[str, Any]:
    """What a set of proposals is worth against a constraint set.

    The metric a constrained decoder has to beat: how many UNIQUE admissible sequences came
    out, not how many sequences came out. Reported with the failure modes, because "it
    produced nothing admissible" and "it produced the same admissible peptide forty times"
    are different problems with the same yield.

    `reference` and `max_edits` bound how far each proposal may sit from the proposal it was
    derived from, so a repair that replaces a suggestion rather than fixing it is counted as
    a failure (`too_far`) instead of a success.

    A bound that cannot be checked REFUSES the proposal rather than admitting it. Until
    2026-10-16 this read `if max_edits is not None and index < len(references)`, so a proposal
    with no reference at its index -- a short `reference` list, or an empty string in it --
    skipped the budget silently and counted as admissible. That is the same defect an external
    review found in the generator's own bounded decoder, where an empty reference sequence
    bypassed a "at most 8 edits" limit and let 4 sequences per set exceed it. A budget that is
    quietly waived where it cannot be applied is not a budget, so a proposal whose reference is
    missing or empty is now counted under `no_reference` and dropped. Passing `max_edits`
    without a reference for every proposal is therefore a visible zero yield, not a silent
    full one.
    """
    seen: set[str] = set()
    admissible: list[str] = []
    failures: dict[str, int] = {}
    total = 0
    references = list(reference or [])
    for index, proposal in enumerate(proposals):
        total += 1
        verdict = check(proposal, constraints)
        if not verdict.admissible:
            for name in verdict.violated:
                failures[name] = failures.get(name, 0) + 1
            continue
        if max_edits is not None:
            source = references[index] if index < len(references) else ""
            if not normalize_sequence(source):
                # No reference means the bound cannot be evaluated. Refuse, do not waive.
                failures["no_reference"] = failures.get("no_reference", 0) + 1
                continue
            if edit_distance(source, proposal) > max_edits:
                failures["too_far"] = failures.get("too_far", 0) + 1
                continue
        normalised = normalize_sequence(proposal)
        if normalised in seen:
            failures["duplicate"] = failures.get("duplicate", 0) + 1
            continue
        seen.add(normalised)
        admissible.append(normalised)
    return {
        "proposals": total,
        "unique_admissible": len(admissible),
        "yield": (len(admissible) / total) if total else 0.0,
        "failures": dict(sorted(failures.items())),
        "distinct_lengths": len({len(s) for s in admissible}),
        "sequences": admissible,
    }
