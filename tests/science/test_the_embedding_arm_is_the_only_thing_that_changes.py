"""The ESM2 comparison has to differ in the features and in nothing else.

Section 9 of docs/measurement_decision_method.md owes a protein-language-model baseline
under the real protocol -- leave-one-study-out with component isolation -- because QMAP's
own strong baseline is an ESM2 linear probe. The row said "cannot be run here" until
2026-10-16 and that was false: torch and transformers are pinned for the generator
interpreter and the t12 35M weights are on disk.

What makes it a comparison rather than two runs is everything that is held fixed: the
treatment, the estimator, the splits, the calibration region and the scoring. Only the
feature matrix moves. These tests pin the two ways that is easy to lose -- a feature
source that leaks past its block, and a cache miss that quietly serves descriptors to
half the embedding arm and reports the mixture as a result.
"""
from __future__ import annotations

import pytest

from amp.measure.baselines import (DESCRIPTOR_FEATURES, EMBEDDING_FEATURES, FOREST,
                                   feature_source, peptide_features)

PEPTIDE = "KRWWKWWRRWKK"
OTHER = "FLPIIGKLLSGLL"


def test_the_two_arms_are_different_representations_of_the_same_peptide():
    descriptors = peptide_features(PEPTIDE)
    with feature_source(EMBEDDING_FEATURES, {PEPTIDE: [0.25] * 480}):
        embedded = peptide_features(PEPTIDE)
    assert len(descriptors) == 34, "14 scalars and 20 amino-acid fractions"
    assert len(embedded) == 480, "ESM2 t12 35M mean-pooled"


def test_the_switch_does_not_outlive_its_block():
    with feature_source(EMBEDDING_FEATURES, {PEPTIDE: [0.25] * 480}):
        pass
    assert len(peptide_features(PEPTIDE)) == 34, (
        "a leaked switch would silently run the next arm on the wrong representation")


def test_it_is_restored_even_when_the_block_raises():
    with pytest.raises(RuntimeError):
        with feature_source(EMBEDDING_FEATURES, {PEPTIDE: [0.25] * 480}):
            raise RuntimeError("a fold that failed")
    assert len(peptide_features(PEPTIDE)) == 34


def test_a_sequence_the_cache_misses_is_an_error_and_never_a_descriptor_row():
    """The failure that would look like a result: descriptors inside the embedding arm."""
    with feature_source(EMBEDDING_FEATURES, {PEPTIDE: [0.25] * 480}):
        with pytest.raises(KeyError) as raised:
            peptide_features(OTHER)
    assert "embed_sequences_esm2" in str(raised.value), (
        "the message has to say how to produce the missing vector")
    assert "mixture" in str(raised.value), (
        "and why a fallback to descriptors would be worse than stopping")


def test_the_embedding_arm_refuses_to_start_without_vectors():
    with pytest.raises(ValueError, match="lookup"):
        with feature_source(EMBEDDING_FEATURES):
            pass


def test_the_descriptor_arm_needs_no_lookup():
    with feature_source(DESCRIPTOR_FEATURES):
        assert len(peptide_features(PEPTIDE)) == 34


def test_parallelism_is_off_by_default_so_a_serving_process_keeps_its_cores():
    """AMPILOT_MEASURE_FOREST_JOBS raises it for a measurement run; see the comment there.

    It is a wall-clock setting and not a model setting: on 6,000 x 487 random rows under
    the pinned scikit-learn, n_jobs=1 and n_jobs=-1 agree to 3.3e-16.
    """
    assert FOREST["n_jobs"] == 1
