"""The parts of this workbench another team can call, without running it.

AMPilot's own sixty-odd routes exist to drive a conversation: create a thread, run a
turn, save a document. Nobody else wants that. What another iGEM team might actually
want is five things this project computes, and computes the same way every time:

  - what a peptide's numbers are, and which model produced each one
  - how to measure it so the number means something
  - a real expression construct for it, in GenBank and SBOL
  - what the curated corpus says, with the provenance attached
  - what a few of THEIR OWN measurements say about a candidate pool, and which measurement
    to take next -- the one endpoint here that takes a researcher's data as input

Everything here is deterministic, local and stateless. No language model is called, no
GPU is touched, nothing is stored, and no account is needed -- which is the only way an
API is useful to a team that is not us. The generator is deliberately not here: it
needs 2.4 GB of weights and minutes per sample, and belongs behind the application.

Versioned at /api/v1 because a published contract that changes under its callers is
worse than no contract.
"""
from __future__ import annotations

import io
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v1", tags=["tools"])

MAX_SEQUENCES = 50
MAX_LENGTH = 200
RESIDUES = set("ACDEFGHIKLMNPQRSTVWY")


def _checked(sequence: str) -> str:
    peptide = "".join(str(sequence).split()).upper()
    if not peptide:
        raise HTTPException(400, "An empty sequence has nothing to evaluate.")
    if len(peptide) > MAX_LENGTH:
        raise HTTPException(400, f"{len(peptide)} residues is past this endpoint's limit of {MAX_LENGTH}.")
    unknown = sorted(set(peptide) - RESIDUES)
    if unknown:
        raise HTTPException(400, "Not one-letter amino acid codes: " + ", ".join(unknown)
                            + ". This endpoint takes unmodified linear peptides.")
    return peptide


class Peptides(BaseModel):
    sequences: list[str] = Field(..., description="One-letter amino acid sequences, unmodified linear peptides.",
                                 examples=[["KRWWKWWRRWKK", "GIGKFLKKAKKFGKAFV"]])


class ReferenceReading(BaseModel):
    """One measurement the researcher has already made, in the channel they measured it in."""

    sequence: str = Field(..., description="The peptide that was measured.",
                          examples=["GLFDIIKKIAESF"])
    organism: str = Field(..., description="The organism it was measured against.",
                          examples=["Staphylococcus aureus"])
    strain: str = Field("", description="The strain, if it was recorded.")
    value_um: float | None = Field(None, description="The reading, in micromolar.", examples=[16.0])
    qualifier: str = Field("=", description="'=' for a value, '>' when the assay reached its "
                           "top dose without an answer, '<' for inhibition at the lowest dose. "
                           "A bound stays a bound: it is never read as its own number.")
    upper_um: float | None = Field(None, description="With '=' and a value, the top of a "
                                   "reported range, which makes the reading an interval.")


class CandidatePeptide(BaseModel):
    sequence: str = Field(..., description="A candidate to predict for.",
                          examples=["KRWWKWWRRWKK"])
    organism: str = Field(..., description="The organism the decision is about.",
                          examples=["Staphylococcus aureus"])


class MeasurementPlan(BaseModel):
    candidates: list[CandidatePeptide] = Field(..., description="The pool being decided over.")
    reference_measurements: list[ReferenceReading] = Field(
        default_factory=list,
        description="Your own readings. Each one moves the prediction for every candidate, "
                    "because a study's parameters are shared.")
    decision: str = Field("ranking", description="'ranking' -- which candidate is best -- or "
                          "'threshold' -- which clear an absolute activity threshold. They are "
                          "different questions: a laboratory's overall offset cancels in the "
                          "first and is the whole of the second.")
    threshold_um: float = Field(8.0, description="With 'threshold', the activity threshold.")
    budget: int = Field(1, ge=0, le=10, description="How many next measurements to suggest.")
    selection_policy: Literal["greedy_mean", "random", "target_contrast_weighted"] = Field(
        "greedy_mean", description="Simple baseline by default; target_contrast_weighted is an explicit experimental heuristic.")
    tolerance_log2: float = Field(1.0, gt=0, le=4,
                                  description="How far from the best a recommendation may land "
                                  "and still be acceptable, in doublings of concentration.")


class Construct(BaseModel):
    peptide: str = Field(..., description="The peptide to express.", examples=["KRWWKWWRRWKK"])
    candidate_id: str = Field("candidate", description="A name for the insert, carried into the record.")
    backbone_genbank: str = Field(..., description="The backbone as GenBank text. It must carry real "
                                  "Lic_v1_For/Lic_v1_rev adapters and a His6 tag feature; the reading frame "
                                  "is established from them rather than assumed.")
    host: str = Field("ecoli", description="Codon table to optimise for.")


@router.get("", summary="What this API does, and what it will not do")
def index() -> dict[str, Any]:
    return {
        "name": "AMPilot tools",
        "version": "v1",
        "computes": {
            "POST /api/v1/peptides/evaluate": "descriptors and predictions, each with the model card behind it",
            "POST /api/v1/peptides/assay": "assay conditions under which a MIC means something",
            "POST /api/v1/constructs/design": "a codon-optimised expression insert, as GenBank and SBOL",
            "GET /api/v1/corpus/search": "the curated AMP corpus, with provenance",
            "POST /api/v1/measurements/plan": ("your own readings, adapted to your laboratory, "
                                               "plus which measurement to take next and why"),
        },
        "does_not": [
            "generate candidates -- that needs the TC-SRF-AMP weights and belongs behind the application",
            "rank candidates -- this project reports what each is good and bad at and asks a person to choose",
            "store anything -- every call is independent and nothing is kept",
        ],
        "limits": {"sequences_per_call": MAX_SEQUENCES, "residues_per_sequence": MAX_LENGTH},
        "licence": "Apache-2.0",
        "source": "https://gitlab.igem.org/2026/software/xjtlu-software/ampilot",
    }


@router.post("/peptides/evaluate", summary="Descriptors and predictions, each with its model card")
def evaluate(body: Peptides) -> dict[str, Any]:
    """Every number this workbench would compute for a peptide, and what produced it.

    A prediction is returned with the model's name, version, task and training set
    rather than on its own, because a bare number cannot be checked and a project that
    hands one over is asking to be trusted instead of read.
    """
    from amp.analysis.deterministic_profile import build_rule_computed_sequence_profile
    from amp.tools.predictors import predict_candidate

    if len(body.sequences) > MAX_SEQUENCES:
        raise HTTPException(400, f"{len(body.sequences)} sequences is past this endpoint's limit of {MAX_SEQUENCES}.")
    results = []
    for raw in body.sequences:
        peptide = _checked(raw)
        profile = build_rule_computed_sequence_profile(peptide)
        results.append({
            "sequence": peptide,
            "length": len(peptide),
            "descriptors": profile.__dict__ if hasattr(profile, "__dict__") else dict(profile),
            "predictions": predict_candidate({"candidate_id": peptide[:12], "sequence": peptide}),
        })
    return {"count": len(results), "results": results,
            "note": "Computational only. None of this is experimental validation."}


@router.post("/measurements/plan",
             summary="Your readings, adapted to your laboratory, and what to measure next")
def plan_measurements(body: MeasurementPlan) -> dict[str, Any]:
    """What a handful of your own measurements says about a candidate pool, and what next.

    The problem this answers is the one a database cannot: a catalogue says a peptide is
    good, and you are in a different laboratory with a different strain, medium and
    inoculum. Give it the readings you already have -- including the ones where the assay
    reached its top dose without an answer, which are measurements and are kept as bounds --
    and it returns a distribution per candidate, an explicit "not established" where the
    evidence does not reach a call, and which measurement would settle the most.

    Deterministic, local and stateless, like everything else at /api/v1: no language model,
    no GPU, nothing stored. Measured in docs/measurement_decision_method.md over 30 held-out
    studies, with each study's whole family-study component excluded from its own fold:

      * five reference readings beat a plug-in offset correction on the proper score,
        +0.0386 log score [+0.0064, +0.0706], and at ONE reading +0.1276 [+0.0374, +0.2221];
      * they do NOT measurably improve either the probability error or the share of
        candidates that can be called at all (+0.0004 and +0.0499, both crossing zero);
      * most candidates cannot be called. Against an 8 uM threshold the undetermined share
        is 0.945 with no readings and 0.70-0.75 with five, because a single reading's
        predictive spread is about 1.9 log2. The "not established" above is the common
        answer, not an edge case, and it is the honest one;
      * no reference reading can improve a RANKING -- an offset cancels between two
        candidates, +0.0000 in 30 of 30 -- which the response says in its own limits.

    This docstring stated a different headline until 2026-10-15: "five reference readings cut
    the share of candidates the model cannot call from 59 % to 14 %". That figure is
    WITHDRAWN. It came from a harness that fitted its base model on the region it evaluated
    and whose arms computed two different probabilities, and it is recorded as withdrawn in
    docs/claims_and_limits.md. It survived here, in the description a caller actually reads,
    after being retracted everywhere else.
    """
    from amp.measure.service import Bundle, plan

    if len(body.candidates) > MAX_SEQUENCES:
        raise HTTPException(400, f"{len(body.candidates)} candidates is past this endpoint's "
                            f"limit of {MAX_SEQUENCES}.")
    if len(body.reference_measurements) > MAX_SEQUENCES:
        raise HTTPException(400, "More reference readings than this endpoint accepts "
                            f"({MAX_SEQUENCES}).")
    if not body.candidates:
        raise HTTPException(400, "A plan needs at least one candidate.")
    if body.decision not in ("ranking", "threshold"):
        raise HTTPException(400, "decision must be 'ranking' or 'threshold'.")
    if body.threshold_um <= 0:
        raise HTTPException(400, "A threshold has to be a positive concentration.")
    bundle = Bundle.load()
    if bundle is None:
        raise HTTPException(503, "The measurement model is not installed in this deployment. "
                            "It is built by tools/scripts/train_measurement_model.py and "
                            "lives at backend/amp/data/trained_models/"
                            "measure_study_model.joblib.")
    candidates = []
    for candidate in body.candidates:
        candidates.append({"sequence": _checked(candidate.sequence),
                           "organism": candidate.organism})
    references = []
    for reading in body.reference_measurements:
        if reading.qualifier not in ("=", ">", "<"):
            raise HTTPException(400, f"qualifier {reading.qualifier!r} is not '=', '>' or '<'.")
        if reading.value_um is None or reading.value_um <= 0:
            raise HTTPException(400, "Every reference reading needs a positive value in uM; a "
                                "bound carries one too, with '>' or '<' beside it.")
        references.append({"sequence": _checked(reading.sequence),
                           "organism": reading.organism, "strain": reading.strain,
                           "value_um": reading.value_um, "qualifier": reading.qualifier,
                           "upper_um": reading.upper_um})
    return plan(bundle, candidates=candidates, references=references,
                decision=body.decision, threshold_um=body.threshold_um,
                budget=body.budget, tolerance_log2=body.tolerance_log2,
                selection_policy=body.selection_policy)


@router.post("/peptides/assay", summary="Conditions under which a MIC means something")
def assay(body: Peptides) -> dict[str, Any]:
    """What to hold fixed when measuring these peptides, and why each one matters.

    Cationic peptides adsorb to polystyrene, lose activity in salt and serum, and are
    read differently depending on the broth. A MIC reported without these is a number
    whose conditions nobody can reconstruct.
    """
    from amp.analysis.deterministic_profile import build_rule_computed_sequence_profile
    from amp.bench.assay_conditions import assay_conditions

    descriptors, charges = [], []
    for raw in body.sequences[:MAX_SEQUENCES]:
        profile = build_rule_computed_sequence_profile(_checked(raw))
        flat = profile.__dict__ if hasattr(profile, "__dict__") else dict(profile)
        descriptors.append(flat)
        # A descriptor here is not a bare number: it is a RuleComputedValue carrying
        # the value, the method and the assumption, because a number whose method is
        # not attached cannot be checked. It serialises to JSON as an object, which is
        # why reading it as one works over HTTP and returns None in process.
        entry = flat.get("estimated_net_charge_at_ph")
        value = getattr(entry, "value", entry.get("value") if isinstance(entry, dict) else entry)
        if isinstance(value, (int, float)):
            charges.append(float(value))
    conditions = assay_conditions(descriptors=descriptors)
    return {"highest_net_charge": max(charges) if charges else None,
            "conditions": [c.__dict__ if hasattr(c, "__dict__") else dict(c) for c in conditions],
            "note": "Conditions are the same for a batch: they describe how to measure, not what to expect."}


@router.post("/constructs/design", summary="A codon-optimised expression insert, in GenBank and SBOL")
def design(body: Construct, sbol_format: str = Query("turtle", description="turtle, rdfxml, jsonld or ntriples")) -> dict[str, Any]:
    """Splice a peptide's CDS into a backbone's own LIC junction.

    The reading frame is established from the backbone's real His6 and Lic_v1 features,
    not assumed from its name, and a backbone missing either is refused by name rather
    than silently spliced wrong.
    """
    from amp.constructs.expression_insert_design import design_lic_fusion_insert

    peptide = _checked(body.peptide)
    # Two different things go wrong here and a caller can only act on one of them if
    # they are told apart. BioPython answers unparseable input with "No records found
    # in handle", which says nothing about what to send instead.
    from Bio import SeqIO
    try:
        SeqIO.read(io.StringIO(body.backbone_genbank), "genbank")
    except Exception:
        raise HTTPException(400, "backbone_genbank is not a readable GenBank record. "
                                 "Send the full text of a .gb file, starting at its LOCUS line.")
    try:
        result = design_lic_fusion_insert(body.backbone_genbank, peptide, body.candidate_id, body.host)
    except (ValueError, KeyError) as problem:
        raise HTTPException(400, str(problem))
    try:
        from amp.constructs.sbol import genbank_to_sbol3, SERIALIZATIONS
        if sbol_format not in SERIALIZATIONS:
            raise HTTPException(400, f"Unknown SBOL serialization {sbol_format!r}. "
                                     f"Choose one of: {', '.join(SERIALIZATIONS)}.")
        result["sbol"] = genbank_to_sbol3(result["genbank_text"], fmt=sbol_format)
        result["sbol_format"] = sbol_format
    except ImportError:
        result["sbol"] = None
        result["sbol_unavailable"] = "sbol3 is not installed in this deployment."
    return result


@router.get("/corpus/search", summary="The curated AMP corpus, with provenance")
def corpus(q: str = Query(..., min_length=2, description="What to look for."),
           limit: int = Query(8, ge=1, le=50)) -> dict[str, Any]:
    """Lexical search over the local corpus. Every chunk carries where it came from."""
    from amp.literature.knowledge_corpus import search_amp_corpus
    return search_amp_corpus(q, limit=limit)
