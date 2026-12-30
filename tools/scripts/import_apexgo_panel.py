"""Build the APEXgo external panel from the paper's own open files.

    cd <repo> && source ops/env.sh && .venv/bin/python tools/scripts/import_apexgo_panel.py \
        --csv <Supplementary Data 1>.csv --pdf <Supplementary Information>.pdf

Torres, Zeng, Wan, Maus, Gardner & de la Fuente-Nunez, "A generative artificial intelligence
approach for peptide antibiotic optimization", Nature Machine Intelligence 8, 841-856 (2026),
https://doi.org/10.1038/s42256-026-01237-5. Open Access, CC BY 4.0.

  Supplementary Data 1 (CSV)   130 peptides x 11 strains of MIC, in uM, on a two-fold grid,
                               with ">64" where the assay reached its top dose
  Supplementary Tables 1 and 2 peptide name -> sequence, for the template derivatives and
                               the template-free designs respectively

The join is the paper's own: every name in the CSV appears in one of those two tables, so
nothing here is inferred. The script refuses to write if any name fails to resolve, because a
panel with a guessed sequence is worse than no panel.

Why this panel. Our own catalogue's wet-lab tier is 2% right-censored, and the measurement
that asked whether a censored reading is worth keeping as a bound could not separate it from
dropping the row. This one is 59.7% censored -- 854 of 1,430 cells -- and it is an external
laboratory, an external generator and peptides none of our models have seen. It is the test
that was underpowered at home.

pypdf reads the tables; it is not in requirements.txt, so this script is run by hand when the
panel is rebuilt and the result is committed. The committed JSON carries the checksums of
both source files, so a rebuild that produces something else is visible.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "backend"))

from runtime.project_paths import repo_root

PANEL = "apexgo_2026.json"
# name  sequence, as the two supplementary tables lay them out in column pairs.
PAIR = re.compile(r"([A-Za-z][A-Za-z0-9\-]*)\s+([ACDEFGHIKLMNPQRSTVWY]{8,})")
SEQUENCE_PAGES = (2, 3, 13)           # zero-based: Table 1 runs over two pages, Table 2 is one
ALPHABET = set("ACDEFGHIKLMNPQRSTVWY")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sequences(pdf: Path) -> dict[str, str]:
    from pypdf import PdfReader

    reader = PdfReader(str(pdf))
    found: dict[str, str] = {}
    for page in SEQUENCE_PAGES:
        text = reader.pages[page].extract_text() or ""
        for name, sequence in PAIR.findall(text):
            if name.lower() in {"peptide", "sequence"} or set(sequence) - ALPHABET:
                continue
            found.setdefault(name, sequence)
    return found


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", required=True)
    parser.add_argument("--pdf", required=True)
    parser.add_argument("--out", default=None)
    args = parser.parse_args()
    csv_path, pdf_path = Path(args.csv), Path(args.pdf)
    output = Path(args.out) if args.out else (
        repo_root() / "backend" / "amp" / "data" / "external_panels" / PANEL)

    rows = list(csv.reader(csv_path.open()))
    strains = [name.strip() for name in rows[0][1:]]
    body = [row for row in rows[1:] if any(cell.strip() for cell in row)]
    mapping = sequences(pdf_path)

    missing = [row[0].strip() for row in body if row[0].strip() not in mapping]
    if missing:
        raise SystemExit(f"{len(missing)} peptides have no sequence in the supplementary "
                         f"tables: {missing[:10]} -- refusing to write a panel with a gap")

    readings, peptides = [], {}
    for row in body:
        name = row[0].strip()
        sequence = mapping[name]
        peptides[name] = sequence
        for strain, cell in zip(strains, row[1:]):
            cell = cell.strip()
            if not cell:
                continue
            censor = ">" if cell.startswith(">") else ("<" if cell.startswith("<") else "")
            readings.append({"peptide": name, "strain": strain,
                             "uM": float(cell.lstrip("><")), "censor": censor})

    exact = sum(1 for r in readings if not r["censor"])
    panel = {
        "schema": "amp_external_panel_v1",
        "panel_id": "apexgo_2026",
        "title": ("Antimicrobial activity of templates and APEXgo-generated peptides against "
                  "11 clinically relevant strains"),
        "source": {
            "citation": ("Torres MDT, Zeng Y, Wan F, Maus N, Gardner J, de la Fuente-Nunez C. "
                         "A generative artificial intelligence approach for peptide antibiotic "
                         "optimization. Nature Machine Intelligence 8, 841-856 (2026)."),
            "doi": "10.1038/s42256-026-01237-5",
            "licence": "CC BY 4.0",
            "licence_url": "http://creativecommons.org/licenses/by/4.0/",
            "mic_table": ("Supplementary Data 1, https://media.springernature.com/original/"
                          "springer-static/esm/art%3A10.1038%2Fs42256-026-01237-5/MediaObjects/"
                          "42256_2026_1237_MOESM3_ESM.csv"),
            "sequence_table": ("Supplementary Tables 1 and 2, in Supplementary Information, "
                               "https://media.springernature.com/original/springer-static/esm/"
                               "art%3A10.1038%2Fs42256-026-01237-5/MediaObjects/"
                               "42256_2026_1237_MOESM1_ESM.pdf"),
            "mic_table_sha256": digest(csv_path),
            "sequence_table_sha256": digest(pdf_path),
        },
        "what_it_is_not": [
            "One study, not eleven. The 11 strains were measured in one laboratory by one "
            "group; they are not independent laboratories and must not be counted as such.",
            "A published pre-screened panel, not an open generative distribution: these are "
            "the peptides that group chose to synthesise.",
            "'>64' is a bound. It is not 64, and the true value is not identifiable from it.",
            "Not our wet-lab work. Replaying it is a retrospective external test and nothing "
            "about this project's own experiments.",
        ],
        "strains": strains,
        "peptides": peptides,
        "readings": readings,
        "counts": {"peptides": len(peptides), "strains": len(strains),
                   "readings": len(readings), "exact": exact,
                   "right_censored": len(readings) - exact},
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(panel, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"written": str(output), "bytes": output.stat().st_size,
                      **panel["counts"]}, indent=2))


if __name__ == "__main__":
    main()
