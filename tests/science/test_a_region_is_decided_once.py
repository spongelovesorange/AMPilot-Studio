"""A split that holds one axis and not the other is not a cross-study split.

`amp.measure.splits` partitions at the level of the connected component of the bipartite
family-study graph, which is the only unit under which neither a sequence family nor a study
can span two regions. Both halves matter:

  * family only -- a held-out peptide's paper may already have trained the model, so the study
    effect the method claims to estimate was in the training set.
  * study only -- a held-out paper's peptides may be one substitution from training peptides,
    which is the leak QMAP and AMPBench-MT remove near neighbours to avoid.

What a pass establishes: the partition isolates both axes, is reproducible from its seed,
covers every peptide exactly once, and carries a manifest that identifies each region's rows
-- so re-splitting data that has already been measured on shows up as a different digest
rather than as a fresh blind test.
"""
from __future__ import annotations

import collections

import pytest

from amp.measure import splits
from amp.measure.observations import MIC, load_observations
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


@pytest.fixture(scope="module")
def observations():
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    rows = load_observations(MIC)
    if not rows:
        pytest.skip("the AMP catalogue has no MIC readings")
    return rows


@pytest.fixture(scope="module")
def partition(observations):
    return splits.three_way(observations)


def test_no_family_and_no_study_spans_two_regions(partition, observations):
    by_family = collections.defaultdict(set)
    by_study = collections.defaultdict(set)
    for observation in observations:
        region = partition.region(observation)
        by_family[partition.family_of_peptide[observation.sequence]].add(region)
        if observation.study_key:
            by_study[observation.study_key].add(region)
    split_families = {key for key, regions in by_family.items() if len(regions) > 1}
    split_studies = {key for key, regions in by_study.items() if len(regions) > 1}
    assert not split_families, f"{len(split_families)} sequence families span regions"
    assert not split_studies, f"{len(split_studies)} studies span regions"


def test_every_peptide_is_in_exactly_one_region(partition, observations):
    sequences = {observation.sequence for observation in observations}
    assert set(partition.region_of_peptide) == sequences
    assert set(partition.region_of_peptide.values()) <= set(splits.REGIONS)
    counted = sum(partition.counts[region]["peptides"] for region in splits.REGIONS)
    assert counted == len(sequences)
    observed = sum(partition.counts[region]["observations"] for region in splits.REGIONS)
    assert observed == len(observations)


def test_the_same_seed_gives_the_same_partition_and_a_different_one_does_not(observations):
    first = splits.three_way(observations, seed=7)
    again = splits.three_way(observations, seed=7)
    other = splits.three_way(observations, seed=8)
    assert first.region_digest == again.region_digest
    assert first.region_of_peptide == again.region_of_peptide
    assert first.region_digest != other.region_digest, (
        "two seeds produce the same partition, so the seed is not doing anything")


def test_each_region_gets_roughly_its_share_and_some_studies(partition, observations):
    total = len({observation.sequence for observation in observations})
    for region, share in partition.fractions.items():
        peptides = partition.counts[region]["peptides"]
        # A component goes wholly into one region and the largest holds 6.7% of the peptides,
        # so an exact share is impossible; the tolerance is that component's size.
        assert abs(peptides / total - share) <= partition.largest_component_share + 0.02, (
            f"{region} holds {peptides / total:.3f} of the peptides, not about {share}")
        assert partition.counts[region]["studies"] > 0
        assert partition.counts[region]["censored_observations"] > 0
    assert partition.largest_component_share < 0.25, (
        "one component holds a quarter of the peptides; no partition of this table isolates "
        "both axes and the manifest has to say so")


def test_a_held_out_study_is_big_enough_to_support_and_query(partition, observations):
    for region in splits.REGIONS:
        eligible = splits.study_groups(observations, partition, region)
        assert eligible, f"{region} has no study large enough to hold out"
        rows = partition.select(observations, region)
        for study in eligible:
            peptides = {o.sequence for o in rows if o.study_key == study}
            readings = [o for o in rows if o.study_key == study]
            assert len(peptides) >= 6 and len(readings) >= 20
    # The confirmation region is the sealed one and has to carry enough studies to pair over.
    assert len(splits.study_groups(observations, partition, splits.CONFIRMATION)) >= 10


def test_the_manifest_identifies_the_rows_it_sealed(partition):
    manifest = partition.manifest(catalogue_digest="deadbeef")
    assert manifest["schema"] == splits.MANIFEST_SCHEMA
    assert manifest["seed"] == partition.seed
    assert manifest["catalogue_payload_sha256"] == "deadbeef"
    assert set(manifest["region_observation_digest"]) == set(splits.REGIONS)
    assert len({*manifest["region_observation_digest"].values()}) == len(splits.REGIONS)
    assert "re_splitting" in manifest


def test_the_fractions_have_to_be_a_partition(observations):
    with pytest.raises(ValueError):
        splits.three_way(observations, fractions={splits.DEVELOPMENT: 0.5,
                                                  splits.CALIBRATION: 0.1,
                                                  splits.CONFIRMATION: 0.1})


def test_the_sealed_region_cannot_be_re_split_from_the_command_line():
    """A second split of the confirmation region would be a second look at it.

    `--partition-seed` exists so the development-region result can say how much of itself
    is the draw of the split rather than the studies -- the weakness of a single frozen
    partition, and one this project has already been caught by once. On the sealed region
    the same flag is the opposite of a sensitivity check: re-splitting it and reading the
    answer is an unblinding, and the region is allowed exactly one. So the tool refuses it
    before it opens the catalogue, and the refusal says why rather than just exiting.
    """
    import subprocess
    import sys

    run = subprocess.run([sys.executable, "tools/measure_observation_model.py",
                          "--region", "confirmation", "--partition-seed", "5"],
                         cwd=repo_root(), capture_output=True, text=True, timeout=300)
    assert run.returncode != 0, "the sealed region was re-split without complaint"
    assert "sealed" in run.stderr and "unblinding" in run.stderr, run.stderr[-400:]

    # The same flag on the provisional region gets past the seal check -- the refusal is
    # about the region, not about the flag. Rather than run a measurement to prove it, this
    # asks for an impossible tier as well: the seal check comes first, so if it were
    # refusing every seed the complaint would be about the seal, and it is about the tier.
    passed_the_seal = subprocess.run([sys.executable, "tools/measure_observation_model.py",
                                      "--region", "development", "--partition-seed", "5",
                                      "--tier", "whatever_is_convenient"],
                                     cwd=repo_root(), capture_output=True, text=True,
                                     timeout=300)
    assert passed_the_seal.returncode != 0
    complaint = passed_the_seal.stdout + passed_the_seal.stderr
    assert "sealed" not in complaint, (
        "a development-region seed was refused by the seal check\n" + complaint[-400:])
    assert "whatever_is_convenient" in complaint, complaint[-400:]
