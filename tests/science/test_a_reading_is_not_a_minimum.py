"""The lowest MIC anyone ever recorded is a label. The reading is the measurement.

`amp.tools.predictor_training` asks the catalogue for one number per peptide: the minimum
across every organism, with every censored reading discarded. `amp.measure.observations`
keeps the reading -- the organism, the strain, the unit it was reported in, whether a
conversion was needed, and the bound the assay reached when it got no answer.

What a pass establishes:

  * The table is a strict REFINEMENT of the shipped labels. The per-peptide minimum over its
    exact and interval rows reproduces all 9,335 of them, peptide for peptide and value for
    value. If that stops holding, one of the two has changed what it keeps, and the method
    built on the table is no longer measured against the same data as the models it replaces.
  * A bound never becomes a value, in any channel.
  * A study is a peptide's single literature citation or nothing at all. A peptide citing
    three papers cannot have its readings divided among them, and a guess there would
    manufacture the structure the study model exists to estimate.
"""
from __future__ import annotations

import collections
import json
import math
import sqlite3

import pytest

from amp.measure import baselines as table_baselines
from amp.measure import observations as table
from runtime.project_paths import repo_root

CATALOGUE = repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


@pytest.fixture(scope="module")
def mic():
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    dropped = collections.Counter()
    rows = table.load_observations(table.MIC, counts=dropped)
    if not rows:
        pytest.skip("the AMP catalogue has no MIC readings")
    return rows, dropped


def test_every_channel_the_catalogue_records_is_represented(mic):
    rows, _ = mic
    channels = collections.Counter(row.channel for row in rows)
    assert set(channels) <= set(table.CHANNELS)
    # All four exist in the shipped catalogue. A channel that silently empties is a channel
    # whose readings are being dropped somewhere upstream.
    for channel in table.CHANNELS:
        assert channels[channel] > 0, f"no {channel} readings at all"


def test_a_bound_is_never_a_value(mic):
    rows, _ = mic
    for row in rows:
        if row.channel == table.EXACT:
            assert row.value_um is not None
            assert row.low_um == row.high_um == row.value_um
            continue
        assert row.value_um is None, f"{row.channel} reading carries a point value"
        if row.channel == table.RIGHT:
            # No inhibition at the top dose: the value is somewhere above it, so the low end
            # is the dose and the high end is open.
            assert row.low_um is not None and row.high_um is None
        elif row.channel == table.LEFT:
            assert row.low_um is None and row.high_um is not None
        else:
            assert row.low_um is not None and row.high_um is not None
            assert row.low_um < row.high_um


def test_the_log_bounds_say_what_the_assay_established(mic):
    rows, _ = mic
    exact = next(row for row in rows if row.channel == table.EXACT)
    low, high = exact.log2_bounds()
    assert low == high == pytest.approx(math.log2(exact.value_um))
    # The declared option, which is an ablation and never the default: a reading of v as the
    # half-open interval a two-fold dilution series would have produced.
    low, high = exact.log2_bounds(dilution_interval=True)
    assert high - low == pytest.approx(1.0)

    right = next(row for row in rows if row.channel == table.RIGHT)
    low, high = right.log2_bounds()
    assert high == math.inf and low == pytest.approx(math.log2(right.low_um))

    left = next(row for row in rows if row.channel == table.LEFT)
    low, high = left.log2_bounds()
    assert low == -math.inf and high == pytest.approx(math.log2(left.high_um))

    interval = next(row for row in rows if row.channel == table.INTERVAL)
    low, high = interval.log2_bounds()
    assert low < high and math.isfinite(low) and math.isfinite(high)


def test_the_table_refines_the_shipped_labels_and_changes_none_of_them(mic):
    """The check that the method is measured against the same data as the models it replaces."""
    from amp.tools.predictor_training import catalog_records, collect_labelled_rows

    rows, _ = mic
    shipped = {row["_sequence"]: row["label"] for row in
               collect_labelled_rows("mic_regressor", catalog_records("mic_regressor"))}
    assert shipped, "the shipped MIC labels could not be rebuilt"
    rebuilt: dict[str, list[float]] = {}
    for row in rows:
        if row.channel in (table.EXACT, table.INTERVAL):
            rebuilt.setdefault(row.sequence, []).append(row.low_um)
    minima = {sequence: min(values) for sequence, values in rebuilt.items()}
    assert set(minima) == set(shipped), (
        f"{len(set(minima) - set(shipped))} peptides only in the table, "
        f"{len(set(shipped) - set(minima))} only in the labels")
    wrong = [s for s in shipped if abs(shipped[s] - minima[s]) > 1e-9]
    assert not wrong, f"{len(wrong)} peptide minima differ from the shipped label"
    # And the point of keeping readings: strictly more rows, and rows the labels cannot hold.
    assert len(rows) > 5 * len(shipped)
    assert sum(1 for row in rows if row.is_censored) > 0


def test_a_study_is_one_citation_or_nothing(mic):
    rows, _ = mic
    database = sqlite3.connect(f"file:{CATALOGUE}?mode=ro", uri=True)
    try:
        citations = {}
        for accession, detail in database.execute(
                "SELECT accession,detail_json FROM peptides WHERE detail_json IS NOT NULL"):
            try:
                refs = (json.loads(detail) or {}).get("refs") or []
            except (ValueError, TypeError):
                continue
            citations[accession] = sorted({f"{r.get('db')}:{r.get('id')}" for r in refs
                                           if r.get("db") in table.LITERATURE_DATABASES
                                           and r.get("id")})
    finally:
        database.close()
    multiple = 0
    for row in rows:
        cited = citations.get(row.peptide_id, [])
        if len(cited) == 1:
            assert row.study_key == cited[0]
        else:
            multiple += 1
            assert row.study_key == "", (
                f"{row.peptide_id} cites {len(cited)} papers and was assigned to one")
    assert multiple, "no peptide in the table cites zero or several papers, which cannot be right"


def test_the_coverage_audit_is_one_function(mic):
    rows, dropped = mic
    report = table.coverage(rows, dropped=dropped)
    assert report.observations == len(rows)
    assert report.peptides == len({row.peptide_id for row in rows})
    assert sum(report.by_channel.values()) == len(rows)
    assert report.studies == len({row.study_key for row in rows if row.study_key})
    # Nothing is dropped silently: every exclusion is counted under a name that says why.
    assert report.dropped, "the audit reports no exclusions at all"
    assert all(count > 0 for count in report.dropped.values())
    assert report.catalogue_payload_sha256, "the coverage report does not name the catalogue"


def test_the_wider_tier_is_a_declared_choice_and_not_the_default(mic):
    """The unclear half carries 25% censored readings against 2%. It is opt-in, and measured."""
    rows, _ = mic
    wider = table.load_observations(table.MIC,
                                    wet_lab_status=table.WET_LAB_MEASURED_OR_UNCLEAR)
    assert len(wider) > len(rows)
    narrow_censored = sum(1 for row in rows if row.is_censored) / len(rows)
    wide_censored = sum(1 for row in wider if row.is_censored) / len(wider)
    assert wide_censored > 3 * narrow_censored, (
        "the two tiers no longer differ in censoring, so the declared split has lost its point")
    with pytest.raises(ValueError):
        table.load_observations(table.MIC, wet_lab_status="whatever_is_convenient")


def test_the_haemolysis_table_keeps_the_bounds_the_trained_rows_drop():
    if not CATALOGUE.exists():
        pytest.skip("the AMP catalogue is not built")
    from amp.measure.endpoints import DIRECT_PERCENT, INTERPOLATED_HALF
    from amp.tools.predictor_training import hemolysis_percent_rows

    rows = table.load_observations(table.HAEMOLYSIS_PERCENT)
    assert rows
    assert all(row.readout in (DIRECT_PERCENT, INTERPOLATED_HALF) for row in rows)
    assert all(row.percent is not None and 0.0 <= row.percent <= 100.0 for row in rows)
    censored = [row for row in rows if row.is_censored]
    assert censored, "the percent table holds no censored readings"
    # The training path takes the uncensored ones only, so the table is strictly larger.
    trained = hemolysis_percent_rows()
    assert len(rows) - len(censored) == len(trained), (
        f"{len(rows)} readings minus {len(censored)} censored should be the {len(trained)} "
        "rows the trainer assembles")


def test_the_pair_arm_separates_the_conditioning_from_the_aggregation(mic):
    """D - A was a contrast of two changes at once, and nobody had noticed.

    Treatment A aggregates to one minimum per PEPTIDE. That destroys the organism dimension
    -- the row is not about any one organism -- so A carries sequence features only, and it
    could not carry organism features and still be A. B, C and D are per reading and do carry
    them. So "keeping the reading beats keeping one number per peptide" was measured against a
    baseline that was also blind to which organism it was predicting for, and the headline
    gain could have been the conditioning rather than the aggregation.

    E aggregates to one minimum per (peptide, organism) PAIR and keeps the organism features,
    which makes the contrast decomposable: E - A is the conditioning, B - E is the per-reading
    structure, D - B is the censored handling. This test holds the property that makes the
    decomposition valid -- E sits strictly between A and B in what it is allowed to see.
    """
    rows, _ = mic
    region = rows[:4000]
    fitted = {treatment: table_baselines.fit_baseline(treatment, region)
              for treatment in (table_baselines.MINIMUM, table_baselines.PAIR_MINIMUM,
                                table_baselines.PER_READING_DROPPED)}
    peptides = fitted[table_baselines.MINIMUM].train_rows
    pairs = fitted[table_baselines.PAIR_MINIMUM].train_rows
    readings = fitted[table_baselines.PER_READING_DROPPED].train_rows
    assert peptides < pairs < readings, (
        f"E must sit between A and B in row count: {peptides} / {pairs} / {readings}")
    assert fitted[table_baselines.PAIR_MINIMUM].notes["peptides"] == peptides, (
        "E and A must cover the same peptides, or the contrast between them is not even "
        "about the same molecules")

    # A is blind to the organism; E and B are not. That asymmetry IS the confound, so it is
    # asserted rather than described: a future change that gave A organism features would
    # silently make the decomposition meaningless.
    first = region[0]
    assert len(fitted[table_baselines.MINIMUM]._design(first)) \
        < len(fitted[table_baselines.PAIR_MINIMUM]._design(first))
    assert (fitted[table_baselines.PAIR_MINIMUM]._design(first)
            == fitted[table_baselines.PER_READING_DROPPED]._design(first))
