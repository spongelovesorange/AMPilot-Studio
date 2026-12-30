"""An external panel: somebody else's peptides, somebody else's laboratory, mostly censored.

Our own catalogue's wet-lab tier is 2% right-censored, and the measurement that asked whether
a censored reading is worth keeping as a bound could not separate it from dropping the row --
there was almost nothing for the channel to carry. This panel is 59.7% censored: 854 of its
1,430 readings are ">64 uM", which is the published result of a group deciding which of their
generated peptides to synthesise and finding most of them inactive against most strains.

    Torres, Zeng, Wan, Maus, Gardner & de la Fuente-Nunez, Nature Machine Intelligence 8,
    841-856 (2026), doi:10.1038/s42256-026-01237-5. Open Access, CC BY 4.0.

What it is, exactly, and what it is not:

  * **One study, not eleven.** Eleven strains measured by one group in one laboratory. Each
    strain is its own prediction task; none of them is an independent replication of another,
    and `study_key` is the same for all of them for that reason.
  * **A published, pre-screened panel.** These are the peptides that group chose to make. It
    is not a sample from a generative distribution and carries whatever selection they
    applied.
  * **A bound is a bound.** ">64" says the peptide did not work up to 64 uM. The true value
    is not identifiable, and the declared evaluation target truncates at the panel's own top
    dose -- `oracle.truncated_truth` with a ceiling of log2(64).
  * **Not our wet-lab work.** Replaying it is a retrospective external test.

`overlap_with` is the part that decides whether a result on it means anything: a panel peptide
that is one substitution from a training peptide is not an external test of that peptide, and
the templates here are natural sequences from extinct proteomes, which is exactly the kind of
thing a curated AMP catalogue already holds.
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Sequence

from ..tools.organism_classes import organism_class
from .observations import EXACT, RIGHT, Observation

PANEL_DIR = "external_panels"
APEXGO = "apexgo_2026"

# The panel writes strains the way a paper does. Expanding the genus is a declared mapping of
# seven unambiguous abbreviations -- each confirmed by its strain designation, ATCC 19606
# being A. baumannii's type strain and so on -- and not a fuzzy match. Without it every
# reading would fall back to its organism class and the target encoding would lose the
# organism it already knows a great deal about.
GENUS = {
    "A.": "Acinetobacter", "E. coli": "Escherichia coli", "K.": "Klebsiella",
    "P.": "Pseudomonas", "S.": "Staphylococcus", "E. faecalis": "Enterococcus faecalis",
    "E. faecium": "Enterococcus faecium",
}
EXPANSIONS = {
    "A. baumannii": "Acinetobacter baumannii",
    "E. coli": "Escherichia coli",
    "K. pneumoniae": "Klebsiella pneumoniae",
    "P. aeruginosa": "Pseudomonas aeruginosa",
    "S. aureus": "Staphylococcus aureus",
    "E. faecalis": "Enterococcus faecalis",
    "E. faecium": "Enterococcus faecium",
}


def panel_path(panel_id: str = APEXGO, *, root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root) / f"{panel_id}.json"
    return Path(__file__).resolve().parents[1] / "data" / PANEL_DIR / f"{panel_id}.json"


def split_strain(label: str) -> tuple[str, str]:
    """('A. baumannii ATCC 19606') -> ('Acinetobacter baumannii', 'ATCC 19606')."""
    text = str(label or "").strip()
    for abbreviation, full in EXPANSIONS.items():
        if text.startswith(abbreviation):
            return full, text[len(abbreviation):].strip(" -")
    return text, ""


def load_panel(panel_id: str = APEXGO, *, root: str | Path | None = None) -> list[Observation]:
    """The panel's readings, in the same four-channel form as the catalogue's."""
    path = panel_path(panel_id, root=root)
    if not path.exists():
        return []
    payload = json.loads(path.read_text(encoding="utf-8"))
    peptides = payload["peptides"]
    out: list[Observation] = []
    for index, reading in enumerate(payload["readings"]):
        sequence = peptides[reading["peptide"]]
        organism, strain = split_strain(reading["strain"])
        value = float(reading["uM"])
        censored = str(reading.get("censor") or "") == ">"
        out.append(Observation(
            observation_id=f"{panel_id}-{index}",
            peptide_id=reading["peptide"],
            sequence=sequence,
            endpoint="mic",
            channel=RIGHT if censored else EXACT,
            value_um=None if censored else value,
            low_um=value,
            high_um=None if censored else value,
            organism=organism,
            strain=strain,
            organism_class=organism_class(organism),
            organism_group="bacteria",
            gram="",
            reported_value=("&gt;" if censored else "") + f"{value:g}",
            reported_unit="uM",
            converted=False,
            molecular_form_complete=True,
            source_context="external_panel",
            source_databases=(),
            # One laboratory, one group, one paper. Eleven strains is eleven tasks and one
            # study, and calling it eleven would be the error the panel's own note names.
            study_key=f"panel:{panel_id}",
        ))
    return out


def panel_notes(panel_id: str = APEXGO, *, root: str | Path | None = None) -> dict:
    path = panel_path(panel_id, root=root)
    if not path.exists():
        return {}
    payload = json.loads(path.read_text(encoding="utf-8"))
    return {key: payload[key] for key in ("panel_id", "title", "source", "what_it_is_not",
                                          "counts") if key in payload}


def truncation_ceiling(panel: Sequence[Observation]) -> float:
    """log2 of the panel's own top tested dose, which is where a censored reading maps."""
    bounds = [observation.log2_bounds()[0] for observation in panel
              if observation.channel == RIGHT]
    if bounds:
        return max(bounds)
    return max(math.log2(o.value_um) for o in panel if o.value_um)


def overlap_with(panel: Sequence[Observation], training: Sequence[Observation], *,
                 threshold: float = 0.8) -> dict[str, str]:
    """Panel sequence -> the nearest training sequence at or above `threshold` identity.

    A panel peptide one substitution from a training peptide is not an external test of that
    peptide. The templates here are natural sequences from extinct proteomes, and a curated
    AMP catalogue is exactly the sort of place their relatives live, so this is checked
    rather than assumed and whatever it finds is excluded by the caller and reported.
    """
    from rapidfuzz.distance import Levenshtein

    training_sequences = sorted({observation.sequence for observation in training})
    hits: dict[str, str] = {}
    for sequence in sorted({observation.sequence for observation in panel}):
        for candidate in training_sequences:
            shorter, longer = sorted((len(sequence), len(candidate)))
            if shorter / longer < threshold:
                continue
            if Levenshtein.normalized_similarity(sequence, candidate,
                                                 score_cutoff=threshold) >= threshold:
                hits[sequence] = candidate
                break
    return hits
