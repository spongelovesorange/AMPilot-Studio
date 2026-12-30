"""Partitions that isolate the sequence family and the study at the same time.

A cross-study claim needs both axes held apart, and holding one does not hold the other:

  * Split by sequence family alone and a held-out peptide can still come from a paper whose
    other peptides trained the model. The study effect the model is being credited with
    estimating was already in the training set.
  * Split by study alone and a held-out paper's peptides can be one substitution away from
    peptides that trained it. QMAP and AMPBench-MT both remove near neighbours for exactly
    this reason, and the gain survives neither way round.

So the atomic unit here is neither a peptide nor a study. It is the connected component of
the bipartite graph whose nodes are sequence families and studies and whose edges are "this
family's peptide was measured in this study". A component goes wholly into one region, which
is the only assignment under which no family and no study is split.

Measured on the shipped catalogue's 9,474 MIC peptides: 3,965 similarity families at an 80 %
normalised-edit threshold (strict at the boundary -- a pair scoring exactly 0.800 is not
grouped, which docs/claims_and_limits.md records as a limitation of the exclusion rather
than a choice about it), 3,668 joint components, the largest holding 635 peptides (6.7 %),
39 families and 34 studies. 239 components carry at least one study, covering 3,121 peptides.
That the largest component is 6.7 % and not 60 % is what makes this partition possible at
all, and the manifest records it so a future import that merges everything into one blob
fails visibly rather than silently producing a partition with nothing held out.

Three regions, with the rule that a region may be opened once:

  development   everything is tuned here, and every number measured here is provisional
  calibration   priors, noise scales and policy constants are fitted here, once frozen
  confirmation  sealed; unblinded once, and never re-split after being looked at

Re-splitting data that has already been tuned on and calling the result a blind test is the
failure this module exists to make impossible to do by accident: the manifest carries the
seed, the thresholds, the component assignment and a digest of each region's observation ids,
so a later run either reproduces the same partition or says it did not.
"""
from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Sequence

from .observations import Observation

DEVELOPMENT = "development"
CALIBRATION = "calibration"
CONFIRMATION = "confirmation"
REGIONS = (DEVELOPMENT, CALIBRATION, CONFIRMATION)
# Frozen 2026-10-15, before any confirmation-region measurement was taken. The share that
# matters is not the peptide count but how many studies end up eligible to be held out, and
# eligibility is driven by a handful of large papers: 0.60/0.15/0.25 leaves 14 in the
# confirmation region, 0.50/0.15/0.35 leaves 16, 0.45/0.15/0.40 leaves 18 while taking
# development below 4,300 peptides. The middle one is the choice, made on study counts and
# nothing measured.
DEFAULT_FRACTIONS = {DEVELOPMENT: 0.50, CALIBRATION: 0.15, CONFIRMATION: 0.35}
SIMILARITY_THRESHOLD = 0.80
MANIFEST_SCHEMA = "amp_measure_split_manifest_v1"


def _digest(values: Iterable[str]) -> str:
    joined = "\n".join(sorted(values))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def similarity_families(sequences: Sequence[str], *, threshold: float = SIMILARITY_THRESHOLD,
                        cache_dir: str | Path | None = None) -> dict[str, str]:
    """sequence -> family id, grouping every pair within `threshold` normalised edit similarity.

    The same transitive-component rule `predictor_training.assign_similarity_components`
    applies to the trained baselines, called through that function so the two cannot drift.
    It is quadratic in the peptide count, though the pairs are compared inside RapidFuzz
    rather than in Python -- 0.4 s for 9,474 peptides, from 9.3 s before that move -- and
    the result is cached under a key derived from the sequence set and the threshold. The key is the
    CONTENT, not a filename: a changed catalogue produces a different key and a fresh
    computation rather than a stale hit.
    """
    from ..tools.predictor_training import assign_similarity_components

    unique = sorted({str(sequence) for sequence in sequences if sequence})
    if not unique:
        return {}
    key = hashlib.sha256(
        ("\n".join(unique) + f"|{threshold:.4f}").encode("utf-8")).hexdigest()[:24]
    path = None
    if cache_dir is None:
        try:
            from runtime.project_paths import runtime_root

            path = Path(runtime_root()) / "measure" / f"families-{key}.json"
        except Exception:
            path = None
    else:
        path = Path(cache_dir) / f"families-{key}.json"
    if path is not None and path.exists():
        try:
            cached = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(cached, dict) and len(cached) == len(unique):
                return cached
        except (OSError, ValueError):
            pass
    rows = [{"_sequence": sequence} for sequence in unique]
    assign_similarity_components(rows, threshold=threshold)
    families = {row["_sequence"]: str(row["cluster_key"]) for row in rows}
    if path is not None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(families), encoding="utf-8")
        except OSError:
            pass
    return families


def joint_components(peptide_studies: dict[str, set[str]],
                     families: dict[str, str]) -> dict[str, str]:
    """sequence -> component id, merging a family with every study its peptides appear in.

    Union-find over two kinds of node. A peptide with no study still gets a component -- its
    family -- so the partition covers the whole table rather than only the cited part.
    """
    parent: dict[tuple[str, str], tuple[str, str]] = {}

    def find(node: tuple[str, str]) -> tuple[str, str]:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    def union(left: tuple[str, str], right: tuple[str, str]) -> None:
        a, b = find(left), find(right)
        if a != b:
            parent[a] = b

    for sequence, studies in peptide_studies.items():
        family = ("family", families.get(sequence, sequence))
        find(family)
        for study in studies:
            union(family, ("study", study))
    out: dict[str, str] = {}
    for sequence in peptide_studies:
        root = find(("family", families.get(sequence, sequence)))
        out[sequence] = f"{root[0]}:{root[1]}"
    return out


@dataclass
class Partition:
    """Which region every peptide is in, and the evidence that it was decided once."""

    seed: int
    threshold: float
    fractions: dict[str, float]
    region_of_peptide: dict[str, str] = field(default_factory=dict)
    component_of_peptide: dict[str, str] = field(default_factory=dict)
    family_of_peptide: dict[str, str] = field(default_factory=dict)
    counts: dict[str, dict[str, int]] = field(default_factory=dict)
    largest_component_share: float = 0.0
    components: int = 0
    families: int = 0
    region_digest: dict[str, str] = field(default_factory=dict)

    def region(self, observation: Observation) -> str:
        return self.region_of_peptide.get(observation.sequence, DEVELOPMENT)

    def select(self, observations: Sequence[Observation], region: str) -> list[Observation]:
        if region not in REGIONS:
            raise ValueError(f"unknown region: {region}")
        return [o for o in observations if self.region(o) == region]

    def studies_in(self, observations: Sequence[Observation], region: str) -> list[str]:
        return sorted({o.study_key for o in self.select(observations, region) if o.study_key})

    def manifest(self, *, catalogue_digest: str = "") -> dict[str, Any]:
        return {
            "schema": MANIFEST_SCHEMA,
            "seed": self.seed,
            "similarity_threshold": self.threshold,
            "fractions": self.fractions,
            "isolation": ("joint connected components of the bipartite family-study graph; "
                          "no sequence family and no study spans two regions"),
            "components": self.components,
            "families": self.families,
            "largest_component_share_of_peptides": round(self.largest_component_share, 4),
            "counts": self.counts,
            "region_observation_digest": self.region_digest,
            "catalogue_payload_sha256": catalogue_digest,
            "re_splitting": ("A region that has been measured on may not be re-split. The "
                             "digests above identify each region's rows, so a later run "
                             "either reproduces this partition or reports that it did not."),
        }


def three_way(observations: Sequence[Observation], *, seed: int = 20261015,
              fractions: dict[str, float] | None = None,
              threshold: float = SIMILARITY_THRESHOLD,
              cache_dir: str | Path | None = None) -> Partition:
    """Assign every peptide to one region, isolating family and study together.

    Components are shuffled under `seed` and filled region by region to the requested share
    of PEPTIDES -- not of observations, which would let one heavily measured peptide drag a
    whole component across a boundary. Study-carrying components are assigned first, so a
    region cannot end up with no held-out study because the shuffle happened to put them all
    in one place.
    """
    shares = dict(fractions or DEFAULT_FRACTIONS)
    if abs(sum(shares.values()) - 1.0) > 1e-9:
        raise ValueError(f"region fractions must sum to 1, got {shares}")
    peptide_studies: dict[str, set[str]] = {}
    for observation in observations:
        studies = peptide_studies.setdefault(observation.sequence, set())
        if observation.study_key:
            studies.add(observation.study_key)
    families = similarity_families(list(peptide_studies), threshold=threshold,
                                   cache_dir=cache_dir)
    components = joint_components(peptide_studies, families)
    members: dict[str, list[str]] = {}
    for sequence, component in components.items():
        members.setdefault(component, []).append(sequence)
    total = len(peptide_studies)

    carries_study = {component: any(peptide_studies[s] for s in sequences)
                     for component, sequences in members.items()}
    with_study = sorted([c for c in members if carries_study[c]])
    without = sorted([c for c in members if not carries_study[c]])
    rng = random.Random(seed)
    rng.shuffle(with_study)
    rng.shuffle(without)

    quota = {region: shares[region] * total for region in REGIONS}
    assigned: dict[str, str] = {}
    filled = {region: 0 for region in REGIONS}
    # Study-carrying components first, then the rest, each stream round-robined by whichever
    # region is furthest below its quota. Largest first inside a stream, so one 635-peptide
    # component cannot arrive last and overshoot a small region by its whole size.
    for stream in (with_study, without):
        for component in sorted(stream, key=lambda c: -len(members[c])):
            region = min(REGIONS, key=lambda r: (filled[r] - quota[r]) / max(quota[r], 1.0))
            for sequence in members[component]:
                assigned[sequence] = region
            filled[region] += len(members[component])

    partition = Partition(seed=seed, threshold=threshold, fractions=shares,
                          region_of_peptide=assigned, component_of_peptide=components,
                          family_of_peptide=families)
    partition.components = len(members)
    partition.families = len(set(families.values()))
    partition.largest_component_share = (
        max((len(v) for v in members.values()), default=0) / total if total else 0.0)
    for region in REGIONS:
        rows = [o for o in observations if assigned.get(o.sequence) == region]
        partition.counts[region] = {
            "peptides": len({o.sequence for o in rows}),
            "observations": len(rows),
            "censored_observations": sum(1 for o in rows if o.is_censored),
            "studies": len({o.study_key for o in rows if o.study_key}),
            "targets": len({o.target_key for o in rows}),
        }
        partition.region_digest[region] = _digest(o.observation_id for o in rows)
    return partition


def study_groups(observations: Sequence[Observation], partition: Partition, region: str,
                 *, min_peptides: int = 6, min_observations: int = 20) -> list[str]:
    """Studies in one region big enough to be held out, largest first.

    A study below these sizes cannot support both a few reference measurements and a query
    set, so it is not a held-out study. The thresholds are declared rather than tuned: they
    are the smallest that leave a support curve of 0/1/3/5 something to be measured on.
    """
    rows = partition.select(observations, region)
    peptides: dict[str, set[str]] = {}
    counts: dict[str, int] = {}
    for observation in rows:
        if not observation.study_key:
            continue
        peptides.setdefault(observation.study_key, set()).add(observation.sequence)
        counts[observation.study_key] = counts.get(observation.study_key, 0) + 1
    eligible = [study for study, sequences in peptides.items()
                if len(sequences) >= min_peptides and counts[study] >= min_observations]
    return sorted(eligible, key=lambda study: (-len(peptides[study]), study))


# The seed and threshold the regions were sealed under. Any partition that differs from this
# one in either argument is a RE-DRAW, and a re-draw is not allowed to reach sealed members.
FROZEN_SEED = 20261015


def sealed_members(observations: Sequence[Observation], *, seed: int = FROZEN_SEED,
                   threshold: float = SIMILARITY_THRESHOLD) -> set[str]:
    """The peptides the frozen partition put in the confirmation region.

    Identity only -- sequences, no values. This is the set a re-draw has to stay out of.
    """
    frozen = three_way(observations, seed=seed, threshold=threshold)
    return {sequence for sequence, region in frozen.region_of_peptide.items()
            if region == CONFIRMATION}


def resplit_within(observations: Sequence[Observation], *, seed: int,
                   threshold: float = SIMILARITY_THRESHOLD,
                   canonical: Sequence[Observation] | None = None,
                   pool_region: str = DEVELOPMENT,
                   frozen_seed: int = FROZEN_SEED,
                   frozen_threshold: float = SIMILARITY_THRESHOLD,
                   ) -> tuple[list[Observation], Partition, dict[str, int]]:
    """Re-draw development and calibration INSIDE an already-exposed region.

    This exists because refusing `--region confirmation` does not seal anything. `three_way`
    with a new seed re-partitions the whole table, so a peptide the frozen draw sealed can be
    assigned to development or calibration by the next draw and then trained, calibrated and
    scored on. Measured by tools/audit_sealed_membership.py on the shipped catalogue: a
    re-draw at seed 11, 22 or 33 moved 45% to 53% of the sealed region's 22,202 observations
    into a region that gets looked at, and at threshold 0.7999 up to 62%. The seal was being
    enforced on the region's NAME.

    The seed is not the only door. `three_way` partitions whatever list it is handed, so a
    changed SIMILARITY THRESHOLD or a changed WET-LAB TIER re-partitions just as thoroughly
    under the frozen seed, with no argument that looks dangerous. The wider tier is the worst
    of the three: it carried 13,388 of the 22,202 sealed observations (60%) into a looked-at
    region, and the method document's declared tier sensitivity analysis had been running
    that way since before any of this was noticed. So `canonical` is what the seal is defined
    against -- the observation list the frozen partition was drawn on, which is the measured
    tier -- and it is a separate argument from the working `observations` precisely so that a
    tier change cannot silently redefine which peptides count as sealed.

    A re-draw then starts by throwing the sealed members away. The pool is the frozen
    partition's `pool_region` -- development by default, the region whose every number is
    already provisional -- plus any peptide the canonical list does not contain at all, which
    the frozen draw never sealed and so cannot expose. The new development and calibration
    come out of that pool in the original 50:15 proportion, renormalised, with no third
    region. What comes back is a sensitivity analysis *within already-exposed data*, which is
    the only kind a sealed region permits. It is a smaller pool than the frozen development
    region, because the calibration slice now comes out of it too; the tools say so.

    Returns (pool, partition, counts) and asserts the pool holds no sealed member. The
    assertion is not decoration: it is the only thing standing between a re-draw and the
    sealed region, and every re-draw run before it existed had about half the sealed region
    in its training data.
    """
    if pool_region == CONFIRMATION:
        raise ValueError(
            "the pool for a re-draw cannot be the confirmation region: that is the region "
            "being protected, and re-splitting it is the second look the seal prevents")
    reference = list(canonical) if canonical is not None else list(observations)
    frozen = three_way(reference, seed=frozen_seed, threshold=frozen_threshold)
    sealed = {sequence for sequence, region in frozen.region_of_peptide.items()
              if region == CONFIRMATION}
    pool = [o for o in observations
            if frozen.region_of_peptide.get(o.sequence, pool_region) == pool_region]
    leaked = {o.sequence for o in pool} & sealed
    assert not leaked, (
        f"{len(leaked)} sealed peptides are in the re-draw pool. The pool is built by "
        f"keeping only the frozen partition's {pool_region} region and peptides the frozen "
        f"partition never saw, so this means `canonical` does not describe the draw the "
        f"regions were sealed under")
    kept = DEFAULT_FRACTIONS[DEVELOPMENT] + DEFAULT_FRACTIONS[CALIBRATION]
    shares = {DEVELOPMENT: DEFAULT_FRACTIONS[DEVELOPMENT] / kept,
              CALIBRATION: DEFAULT_FRACTIONS[CALIBRATION] / kept,
              CONFIRMATION: 0.0}
    partition = three_way(pool, seed=seed, threshold=threshold, fractions=shares)
    spare = [o for o in pool if partition.region(o) == CONFIRMATION]
    counts = {"pool_observations": len(pool),
              "pool_peptides": len({o.sequence for o in pool}),
              "sealed_peptides_excluded": len(sealed),
              "outside_the_frozen_partition": len(
                  {o.sequence for o in pool} - set(frozen.region_of_peptide)),
              "unused_third_region": len(spare)}
    return pool, partition, counts


def identity_digest(observations: Sequence[Observation]) -> str:
    """A sha256 over a row set's observation ids, as evidence of WHICH rows they were.

    An assertion that a fold excluded the right rows holds while the run is happening and
    proves nothing afterwards. The seal taught that the hard way: `--partition-seed` asserted
    nothing, and the only reason the exposure could be sized later was that identities are
    reconstructible from the catalogue. A digest per fold is the cheap version of the same
    evidence -- it does not say what the rows were, so it leaks nothing, and two runs that
    claim the same isolation either produce the same digests or did not do the same thing.
    """
    ids = sorted(str(observation.observation_id) for observation in observations)
    return hashlib.sha256("\n".join(ids).encode("utf-8")).hexdigest()[:16]


def fold_record(study: str, *, partition: Partition,
                training: Sequence[Observation],
                calibration: Sequence[Observation],
                held: Sequence[Observation],
                support: Sequence[Observation] = (),
                query: Sequence[Observation] = ()) -> dict:
    """One auditable row per leave-one-study-out fold.

    Carries the digests and, the part that matters, the COMPONENT INTERSECTION between what
    the fold trained on and the study it was scored against. That number has to be zero, and
    a reader should be able to see that it was zero without rerunning anything.
    """
    train_components = {partition.component_of_peptide[o.sequence] for o in training}
    held_components = {partition.component_of_peptide[o.sequence] for o in held}
    record = {
        "study": study,
        "training": {"rows": len(training), "digest": identity_digest(training),
                     "components": len(train_components)},
        "calibration": {"rows": len(calibration), "digest": identity_digest(calibration)},
        "held_out": {"rows": len(held), "digest": identity_digest(held),
                     "components": len(held_components)},
        "component_overlap": len(train_components & held_components),
        "peptide_overlap": len({o.sequence for o in training} & {o.sequence for o in held}),
    }
    if support or query:
        record["support"] = {"rows": len(support), "digest": identity_digest(support)}
        record["query"] = {"rows": len(query), "digest": identity_digest(query)}
        record["support_query_overlap"] = len(
            {o.observation_id for o in support} & {o.observation_id for o in query})
    return record


def check_fold_records(records: Sequence[dict]) -> dict:
    """Aggregate the per-fold records into the one line a reader needs, and refuse a bad set.

    Raises rather than returning a flag: a fold whose training rows share a component with
    the study it was scored against is the defect this whole apparatus exists to prevent, and
    a measurement that discovered it mid-run should not go on to print a table.
    """
    bad = [r["study"] for r in records if r["component_overlap"] or r["peptide_overlap"]]
    if bad:
        raise AssertionError(
            f"{len(bad)} folds trained on the study they were scored against: "
            f"{', '.join(bad[:5])}. The per-fold refit is not excluding components.")
    straddling = [r["study"] for r in records if r.get("support_query_overlap")]
    if straddling:
        raise AssertionError(
            f"{len(straddling)} folds have a reading in both support and query: "
            f"{', '.join(straddling[:5])}")
    return {"folds": len(records),
            "component_overlap_total": 0,
            "distinct_training_digests": len({r["training"]["digest"] for r in records}),
            "calibration_digest": (records[0]["calibration"]["digest"] if records else "")}


def component_of_study(observations: Sequence[Observation], partition: Partition
                       ) -> dict[str, str]:
    """study -> the joint component its peptides belong to.

    `joint_components` unions a sequence family with every study its peptides appear in, so a
    study sits in exactly one component. Two studies in the SAME component share a fate under
    leave-one-study-out: excluding either one excludes the whole component, so both folds
    train on identical rows and their scores come from one model.
    """
    out: dict[str, str] = {}
    for observation in observations:
        if observation.study_key and observation.study_key not in out:
            component = partition.component_of_peptide.get(observation.sequence)
            if component is not None:
                out[observation.study_key] = component
    return out


def blocked_bootstrap(deltas: Sequence[float], groups: Sequence[str] | None = None, *,
                      seed: int = 97, draws: int = 4000) -> tuple[float, float, float]:
    """(mean, 2.5th, 97.5th) resampling the GROUPS when the deltas are not independent.

    Every interval in this project was a bootstrap over held-out studies, which assumes the
    per-study scores are independent draws. The per-fold manifests say they are not: 30 folds
    of the development region use only 17 distinct training sets, because 14 of the studies
    live in one family-study component, and excluding any of those 14 excludes all of them.
    Those 14 scores therefore come from ONE model and share all of its estimation noise.

    Resampling studies treats them as 14 independent pieces of evidence. Resampling components
    treats them as one, which is the conservative reading and the right one for a statement
    about how the result would hold up on different data. Pass `groups` as the component of
    each delta's study; with `groups=None` this is the old study-level bootstrap exactly, so
    the two can be printed side by side.
    """
    if not deltas:
        return float("nan"), float("nan"), float("nan")
    point = sum(deltas) / len(deltas)
    rng = random.Random(seed)
    if groups is None:
        pools = [[value] for value in deltas]
    else:
        buckets: dict[str, list[float]] = {}
        for value, group in zip(deltas, groups):
            buckets.setdefault(group, []).append(value)
        pools = list(buckets.values())
    means = []
    for _ in range(draws):
        drawn: list[float] = []
        for _ in range(len(pools)):
            drawn.extend(pools[rng.randrange(len(pools))])
        means.append(sum(drawn) / len(drawn))
    means.sort()
    return (point, means[int(0.025 * draws)], means[int(0.975 * draws)])
