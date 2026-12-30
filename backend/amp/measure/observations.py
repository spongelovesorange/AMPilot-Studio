"""One row per measurement, with what the measurement actually established.

`amp.tools.predictor_training` asks the catalogue for one number per peptide: the lowest MIC
anyone ever recorded, against any organism, with every censored reading discarded. That is a
label, and it is not a measurement. The catalogue holds 101,823 MIC readings over 14,560
peptides, each with the organism and strain it was measured against, the unit it was reported
in, whether a conversion was needed to get to micromolar, and -- for 10,760 of them -- the
detection bound the assay reached without an answer. Collapsing that to 9,542 minima throws
away 92% of the rows and every bound.

This module keeps the reading. Four channels, which is what the catalogue records and what a
likelihood has to handle:

    exact      89,091 readings   the value is v
    right      10,602            no inhibition at the top dose: the value is above v
    interval    1,972            a reported range, "0.4-0.7 uM": the value is between
    left          158            inhibition already at the lowest dose: the value is below v

A right-censored reading is the one a minimum-aggregating pipeline cannot represent at all,
and it is not noise: it is the measurement that says this peptide did NOT work on this
organism up to the highest dose tried. Discarding it is the treatment every field that has
studied censoring rejects (Helsel 2006; Beal 2001; Bergstrand & Karlsson 2009), and in MIC
data specifically it has a direct precedent -- Annis & Craig, AAC 56:5, 2012, model left,
right and interval-censored MIC with laboratory heterogeneity, which is this module's shape.

What is deliberately NOT claimed:

  * A reported MIC of 8 uM is stored as exactly 8, not as the interval (4, 8] that a two-fold
    dilution series would imply. The catalogue does not record the dilution protocol, and
    inventing one would turn a reading into a range the experiment did not state. The
    interval reading is available as a declared option (`dilution_interval`) and is an
    ablation, never the default.
  * A `study` is a group of peptides sharing ONE literature citation, and only peptides whose
    record cites exactly one paper get a study at all. A peptide citing three papers cannot
    have its readings assigned among them, and guessing would manufacture the very structure
    the study model is supposed to estimate. 1,182 of the 9,542 MIC peptides qualify, in 332
    groups; the rest train the base model and are never used as a held-out study.
  * `converted` marks a reading that arrived in ug/ml and needed the peptide's molecular
    weight to reach micromolar. For the 347 peptides whose molecular form is not fully
    encoded by the plain sequence, that conversion rests on a mass the sequence does not
    determine, so `molecular_form_complete` travels with the row.
"""
from __future__ import annotations

import hashlib
import json
import math
import sqlite3
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable, Iterator

from ..tools.organism_classes import HUMAN_CELL_LINE, organism_class
from ..tools.sequence_utils import normalize_sequence
from .endpoints import haemolysis_percent_reading

EXACT = "exact"
RIGHT = "right"
LEFT = "left"
INTERVAL = "interval"
CHANNELS = (EXACT, RIGHT, LEFT, INTERVAL)

MIC = "mic"
HAEMOLYSIS_PERCENT = "haemolysis_percent"

ALPHABET = frozenset("ACDEFGHIKLMNPQRSTVWY")
# The window the trained baselines already apply to MIC values, kept so the observation table
# and the shipped models disagree about nothing except aggregation. It is applied to stated
# VALUES only: a reading censored at 2 mM states that the value is above 2 mM, which is true
# and usable however far outside a plausible value the bound itself lies.
PLAUSIBLE_MIC_UM = (0.05, 1000.0)
# The same, for the dose a haemolysis percentage was read at: the window
# `predictor_training.hemolysis_percent_rows` applies, so the table's exact rows are exactly
# the rows that train, and the only difference between them is the censored channel.
PLAUSIBLE_HAEMOLYSIS_DOSE_UM = (0.01, 2000.0)
LITERATURE_DATABASES = frozenset({"PMID", "doi"})
RECORD_DATABASES = frozenset({"DBAASP", "DRAMP", "APD", "YADAMP", "Hemolytik", "DADP"})

# The catalogue's `wet` column is a three-valued flag the explorer renders as
# no / yes / unclear, and the shipped catalogue holds no "no": 13,517 peptides are "yes" and
# 12,068 are "unclear". Every trained baseline in this repository reads `wet = 1`, and so does
# this table by default, so the observation rows and the shipped models disagree about nothing
# except aggregation.
#
# The unclear half is not junk and is not one bad source -- it draws on the same six databases
# -- but it carries a reporting convention of its own: 25% of its MIC readings are censored,
# against 2% of the measured half. That is a difference large enough to change what a censored
# channel is estimated from, so including it is a declared choice with its own measurement,
# never a default that quietly triples the censored rows.
WET_LAB_MEASURED = "measured"
WET_LAB_MEASURED_OR_UNCLEAR = "measured_or_unclear"
WET_LAB_STATUS = {WET_LAB_MEASURED: (1,), WET_LAB_MEASURED_OR_UNCLEAR: (1, 2)}


@dataclass(frozen=True, slots=True)
class Observation:
    """One reading, in the units and bounds the source reported it in.

    `low_um` and `high_um` are the interval the measurement establishes, in micromolar, with
    `None` for an open end. An exact reading has `low_um == high_um == value_um`. Nothing
    else in this class is allowed to imply a number the assay did not produce.
    """

    observation_id: str
    peptide_id: str
    sequence: str
    endpoint: str
    channel: str
    value_um: float | None
    low_um: float | None
    high_um: float | None
    organism: str
    strain: str
    organism_class: str
    organism_group: str
    gram: str
    reported_value: str
    reported_unit: str
    converted: bool
    molecular_form_complete: bool
    source_context: str
    source_databases: tuple[str, ...]
    study_key: str
    readout: str = ""
    percent: float | None = None

    @property
    def target_key(self) -> str:
        """Organism and strain as one key. A strain is a different assay, not a detail."""
        strain = self.strain.strip()
        return f"{self.organism.strip()}|{strain}" if strain else self.organism.strip()

    @property
    def is_censored(self) -> bool:
        return self.channel != EXACT

    def log2_bounds(self, *, dilution_interval: bool = False) -> tuple[float, float]:
        """(low, high) in log2 micromolar, with -inf / +inf for an open end.

        This is the only form the likelihood sees, so the censoring semantics live here once.
        `dilution_interval` is the declared option described in this module's docstring: it
        reads an exact reading of v as the half-open interval (v/2, v] that a two-fold series
        would have produced. It is off by default because the catalogue does not record the
        protocol.
        """
        if self.channel == EXACT:
            value = math.log2(float(self.value_um))
            return (value - 1.0, value) if dilution_interval else (value, value)
        low = math.log2(float(self.low_um)) if self.low_um else -math.inf
        high = math.log2(float(self.high_um)) if self.high_um else math.inf
        return low, high


def _catalogue_path(path: str | Path | None = None) -> Path:
    if path is not None:
        return Path(path)
    from runtime.project_paths import repo_root

    return repo_root() / "data" / "amp_database" / "explorer" / "catalog.sqlite"


def _observation_id(*parts: Any) -> str:
    joined = "|".join(str(part) for part in parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]


def _study_key(refs: Iterable[dict[str, Any]]) -> str:
    """The one paper this peptide's record cites, or "" when that is not exactly one.

    A record citing several papers cannot have its readings divided among them. Returning ""
    keeps those peptides in the base-model pool and out of every study-level split, which is
    the conservative half of the only choice available.
    """
    literature = sorted({f"{ref.get('db')}:{ref.get('id')}" for ref in refs
                         if ref.get("db") in LITERATURE_DATABASES and ref.get("id")})
    return literature[0] if len(literature) == 1 else ""


def _source_databases(refs: Iterable[dict[str, Any]]) -> tuple[str, ...]:
    return tuple(sorted({str(ref.get("db")) for ref in refs
                         if ref.get("db") in RECORD_DATABASES}))


def _channel(entry: dict[str, Any]) -> tuple[str, float | None, float | None, float | None]:
    """(channel, value, low, high) in micromolar, read from the structured fields only.

    Never from free text. A bound that becomes a value is the fabrication Helsel 2006 names,
    and `predictor_training._concentration_label` is held to the same rule by
    tests/science/test_scientific_regressions.py.
    """
    censor = str(entry.get("cen") or "").strip()
    value = entry.get("uM")
    high = entry.get("uM_hi")
    if value is None:
        return "", None, None, None
    value = float(value)
    if value <= 0:
        return "", None, None, None
    if censor == ">":
        return RIGHT, None, value, None
    if censor == "<":
        return LEFT, None, None, value
    if high is not None and float(high) > value:
        return INTERVAL, None, value, float(high)
    return EXACT, value, value, value


def _mic_rows(row: sqlite3.Row, detail: dict[str, Any], study: str,
              databases: tuple[str, ...], complete: bool,
              counts: Counter) -> Iterator[Observation]:
    sequence = normalize_sequence(str(row["sequence"] or ""))
    low, high = PLAUSIBLE_MIC_UM
    for index, entry in enumerate(detail.get("mic") or []):
        organism = str(entry.get("org") or "").strip()
        if entry.get("bad"):
            counts["dropped_invalid_original"] += 1
            continue
        if HUMAN_CELL_LINE.search(organism):
            # A reading against a human cell line is a cytotoxicity assay, not growth
            # inhibition. The trained baselines separate these; so does this table.
            counts["dropped_human_cell_line"] += 1
            continue
        channel, value, lower, upper = _channel(entry)
        if not channel:
            counts["dropped_no_value"] += 1
            continue
        if channel in (EXACT, INTERVAL):
            stated = [v for v in (value, lower, upper) if v is not None]
            if not all(low <= v <= high for v in stated):
                counts["dropped_outside_plausible_window"] += 1
                continue
        yield Observation(
            observation_id=_observation_id(row["accession"], MIC, index, organism,
                                           entry.get("strain"), entry.get("raw"),
                                           entry.get("unit"), entry.get("cen")),
            peptide_id=str(row["accession"]),
            sequence=sequence,
            endpoint=MIC,
            channel=channel,
            value_um=value,
            low_um=lower,
            high_um=upper,
            organism=organism,
            strain=str(entry.get("strain") or "").strip(),
            organism_class=organism_class(organism),
            organism_group=str(entry.get("grp") or "").strip(),
            gram=str(entry.get("gram") or "").strip(),
            reported_value=str(entry.get("raw") or ""),
            reported_unit=str(entry.get("unit") or ""),
            converted=bool(entry.get("conv")),
            molecular_form_complete=complete,
            source_context=str(entry.get("src") or ""),
            source_databases=databases,
            study_key=study,
        )


def _haemolysis_rows(row: sqlite3.Row, detail: dict[str, Any], study: str,
                     databases: tuple[str, ...], complete: bool,
                     counts: Counter) -> Iterator[Observation]:
    sequence = normalize_sequence(str(row["sequence"] or ""))
    for index, entry in enumerate(detail.get("hem") or []):
        stated = haemolysis_percent_reading(entry.get("label"), entry.get("pct"))
        if stated is None:
            counts["dropped_other_endpoint"] += 1
            continue
        percent, readout = stated
        channel, value, lower, upper = _channel(entry)
        if not channel:
            counts["dropped_no_value"] += 1
            continue
        if not (0.0 <= percent <= 100.0):
            counts["dropped_percent_out_of_range"] += 1
            continue
        low, high = PLAUSIBLE_HAEMOLYSIS_DOSE_UM
        if channel in (EXACT, INTERVAL):
            stated = [v for v in (value, lower, upper) if v is not None]
            if not all(low <= v <= high for v in stated):
                counts["dropped_outside_plausible_window"] += 1
                continue
        yield Observation(
            observation_id=_observation_id(row["accession"], HAEMOLYSIS_PERCENT, index,
                                           entry.get("label"), entry.get("raw"),
                                           entry.get("unit"), entry.get("cen")),
            peptide_id=str(row["accession"]),
            sequence=sequence,
            endpoint=HAEMOLYSIS_PERCENT,
            channel=channel,
            value_um=value,
            low_um=lower,
            high_um=upper,
            organism="human erythrocyte",
            strain="",
            organism_class="erythrocyte",
            organism_group="mammalian_cell",
            gram="",
            reported_value=str(entry.get("raw") or ""),
            reported_unit=str(entry.get("unit") or ""),
            converted=bool(entry.get("conv")),
            molecular_form_complete=complete,
            source_context=str(entry.get("kind") or ""),
            source_databases=databases,
            study_key=study,
            readout=readout,
            percent=percent,
        )


def load_observations(endpoint: str = MIC, *, path: str | Path | None = None,
                      wet_lab_status: str = WET_LAB_MEASURED, counts: Counter | None = None,
                      min_length: int = 5, max_length: int = 80) -> list[Observation]:
    """Every reading of one endpoint, as the source reported it.

    `counts`, when given, is filled with what was dropped and why. Nothing is dropped
    silently: a reading this table cannot represent is a reading somebody has to look at.
    """
    if endpoint not in (MIC, HAEMOLYSIS_PERCENT):
        raise ValueError(f"unsupported endpoint: {endpoint}")
    if wet_lab_status not in WET_LAB_STATUS:
        raise ValueError(f"unsupported wet-lab status: {wet_lab_status}")
    wanted = WET_LAB_STATUS[wet_lab_status]
    catalogue = _catalogue_path(path)
    if not catalogue.exists():
        return []
    tally = counts if counts is not None else Counter()
    build = _mic_rows if endpoint == MIC else _haemolysis_rows
    database = sqlite3.connect(f"file:{catalogue}?mode=ro", uri=True)
    database.row_factory = sqlite3.Row
    out: list[Observation] = []
    try:
        query = ("SELECT accession,sequence,wet,detail_json FROM peptides "
                 "WHERE sequence IS NOT NULL AND detail_json IS NOT NULL")
        for row in database.execute(query):
            if row["wet"] not in wanted:
                tally["skipped_wet_lab_status_unclear"] += 1
                continue
            sequence = normalize_sequence(str(row["sequence"] or ""))
            if (len(sequence) < min_length or len(sequence) > max_length
                    or set(sequence) - ALPHABET):
                tally["skipped_sequence_unsupported"] += 1
                continue
            try:
                detail = json.loads(row["detail_json"]) or {}
            except (ValueError, TypeError):
                tally["skipped_unreadable_detail"] += 1
                continue
            study = _study_key(detail.get("refs") or [])
            databases = _source_databases(detail.get("refs") or [])
            complete = not bool(detail.get("mwp"))
            out.extend(build(row, detail, study, databases, complete, tally))
    finally:
        database.close()
    return out


@dataclass
class Coverage:
    """What the table holds, in the terms a reviewer asks about."""

    endpoint: str
    observations: int = 0
    peptides: int = 0
    by_channel: dict[str, int] = field(default_factory=dict)
    by_unit: dict[str, int] = field(default_factory=dict)
    by_organism_class: dict[str, int] = field(default_factory=dict)
    targets: int = 0
    organisms: int = 0
    converted: int = 0
    incomplete_molecular_form: int = 0
    studies: int = 0
    peptides_with_a_study: int = 0
    observations_with_a_study: int = 0
    studies_with_at_least_six_peptides: int = 0
    dropped: dict[str, int] = field(default_factory=dict)
    catalogue_payload_sha256: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {"schema": "amp_observation_coverage_v1", **self.__dict__}


def coverage(observations: list[Observation], *, dropped: Counter | None = None,
             path: str | Path | None = None) -> Coverage:
    """The coverage audit. One function, so the tool and the test cannot disagree."""
    report = Coverage(endpoint=observations[0].endpoint if observations else "")
    report.observations = len(observations)
    report.peptides = len({o.peptide_id for o in observations})
    report.by_channel = dict(sorted(Counter(o.channel for o in observations).items()))
    report.by_unit = dict(Counter(o.reported_unit for o in observations).most_common())
    report.by_organism_class = dict(
        Counter(o.organism_class for o in observations).most_common())
    report.targets = len({o.target_key for o in observations})
    report.organisms = len({o.organism for o in observations})
    report.converted = sum(1 for o in observations if o.converted)
    report.incomplete_molecular_form = sum(
        1 for o in observations if not o.molecular_form_complete)
    studies = Counter(o.study_key for o in observations if o.study_key)
    peptides_by_study: dict[str, set[str]] = {}
    for observation in observations:
        if observation.study_key:
            peptides_by_study.setdefault(observation.study_key, set()).add(observation.peptide_id)
    report.studies = len(studies)
    report.observations_with_a_study = sum(studies.values())
    report.peptides_with_a_study = len({o.peptide_id for o in observations if o.study_key})
    report.studies_with_at_least_six_peptides = sum(
        1 for peptides in peptides_by_study.values() if len(peptides) >= 6)
    report.dropped = dict(sorted((dropped or Counter()).items()))
    catalogue = _catalogue_path(path)
    if catalogue.exists():
        manifest = catalogue.parent / "catalog.manifest.json"
        if manifest.exists():
            try:
                payload = json.loads(manifest.read_text(encoding="utf-8"))
                report.catalogue_payload_sha256 = str(payload.get("payload_sha256") or "")
            except (OSError, ValueError):
                pass
    return report
