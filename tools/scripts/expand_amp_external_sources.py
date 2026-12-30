from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
import sys
import threading
import time
import subprocess
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any
from urllib.parse import urljoin
import xml.etree.ElementTree as ET

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from amp.datahub.ingestion_service import normalize_amp_row  # noqa: E402
from amp.datahub.normalization import normalize_sequence, stable_hash  # noqa: E402
from amp.datahub.repository import AMPDataRepository, _json  # noqa: E402
from amp.datahub.schemas import IngestionRun, StructureRecord, utc_now_iso  # noqa: E402

USER_AGENT = "Aegis-AMP-ExternalSourceExpander/1.0"
RETRIEVED_AT = utc_now_iso()
TIMEOUT = 18

DATA_ROOT = ROOT / "data" / "amp_database"
EXTERNAL_ROOT = ROOT / ".amp_runtime" / "amp_data" / "external_sources"
REPORT_ROOT = ROOT / "docs" / "qa"

AA_RE = re.compile(r"[A-Za-z][A-Za-z0-9()\\[\\]{}+\\-.,;:_/ ]{1,4000}")


def sha256_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def json_dump(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def append_jsonl(path: Path, row: dict[str, Any], lock: threading.Lock) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with lock:
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict):
                rows.append(row)
    return rows


def existing_ids(path: Path, key: str = "source_id") -> set[str]:
    return {str(row.get(key) or "") for row in read_jsonl(path) if row.get(key)}


def get_url(url: str, *, timeout: int = TIMEOUT, retries: int = 2) -> requests.Response:
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            response = requests.get(
                url,
                timeout=timeout,
                headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/json,text/csv,text/plain,*/*"},
            )
            response.raise_for_status()
            return response
        except Exception as exc:  # pragma: no cover - network resilience
            last = exc
            if attempt < retries:
                time.sleep(0.4 * (attempt + 1))
    raise RuntimeError(f"GET failed for {url}: {last}")


def text_lines(html: str) -> list[str]:
    soup = BeautifulSoup(html, "html.parser")
    for bad in soup(["script", "style", "noscript"]):
        bad.decompose()
    return [line.strip() for line in soup.get_text("\n", strip=True).splitlines() if line.strip()]


def after_label(lines: list[str], *labels: str, start_at: int = 0) -> str:
    wanted = {label.strip().rstrip(":").lower() for label in labels}
    for idx, line in enumerate(lines[start_at:], start=start_at):
        raw = line.strip()
        normalized = raw.rstrip(":").strip().lower()
        if normalized in wanted:
            for nxt in lines[idx + 1 :]:
                if nxt.strip():
                    return nxt.strip()
        for label in wanted:
            prefix = f"{label}:"
            if raw.lower().startswith(prefix):
                return raw[len(prefix) :].strip()
    return ""


def between_labels(lines: list[str], start: str, stops: list[str]) -> list[str]:
    start_norm = start.rstrip(":").lower()
    stop_norms = {stop.rstrip(":").lower() for stop in stops}
    out: list[str] = []
    active = False
    for line in lines:
        norm = line.rstrip(":").lower()
        if active and norm in stop_norms:
            break
        if active:
            out.append(line)
        elif norm == start_norm:
            active = True
    return out


def parse_fasta(text: str) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    header = ""
    seq_parts: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if line.startswith(">"):
            if header or seq_parts:
                rows.append({"header": header, "sequence": "".join(seq_parts)})
            header = line[1:].strip()
            seq_parts = []
        else:
            seq_parts.append(line)
    if header or seq_parts:
        rows.append({"header": header, "sequence": "".join(seq_parts)})
    return rows


def source_url(base: str, path: str) -> str:
    return urljoin(base, path)


def camp_sequence_record(idn: int) -> dict[str, Any] | None:
    source_id = f"CAMPSQ{idn}"
    url = f"https://camp.bicnirrh.res.in/seqDisp.php?id={source_id}"
    try:
        response = get_url(url)
    except Exception as exc:
        return {"source_id": source_id, "status": "fetch_error", "error": str(exc), "source_url": url}
    lines = text_lines(response.text)
    if source_id not in lines:
        return None
    detail_start = lines.index(source_id)
    sequence = after_label(lines, "Sequence", start_at=detail_start)
    if not sequence:
        return None
    title = after_label(lines, "Title", start_at=detail_start) or lines[0]
    pubmed = after_label(lines, "PubMed", start_at=detail_start)
    activity = after_label(lines, "Activity", start_at=detail_start)
    target = after_label(lines, "Target", start_at=detail_start)
    hemolysis = after_label(lines, "Hemolytic Activity", start_at=detail_start)
    validation = after_label(lines, "Validated", start_at=detail_start)
    source = after_label(lines, "Source", start_at=detail_start)
    comment = after_label(lines, "Comment", start_at=detail_start)
    return {
        "source_database": "CAMP_R4",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"CAMP_R4:{source_id}",
        "name": title,
        "sequence": sequence,
        "sequence_length": len(re.sub(r"\\s+", "", sequence)),
        "source_organism": source,
        "target": target,
        "activity": activity,
        "toxicity": hemolysis,
        "claim": "; ".join(bit for bit in [activity, validation, f"target: {target}" if target else ""] if bit)[:1000],
        "citation": pubmed,
        "pubmed": pubmed,
        "url": url,
        "source_url": url,
        "validation_status": validation,
        "comment": comment,
        "evidence_grade": "E2" if "experiment" in validation.lower() else "E3",
        "license": "CAMP_R4_terms_apply",
        "retrieved_at": RETRIEVED_AT,
        "provenance": "CAMP_R4 seqDisp detail page parsed from official website",
    }


def camp_structure_record(idn: int) -> dict[str, Any] | None:
    source_id = f"CAMPST{idn}"
    url = f"https://camp.bicnirrh.res.in/jmol/jsmol/jsmol/strDisp.php?id={source_id}"
    try:
        response = get_url(url)
    except Exception as exc:
        return {"source_id": source_id, "status": "fetch_error", "error": str(exc), "source_url": url}
    lines = text_lines(response.text)
    if source_id not in lines:
        return None
    detail_start = lines.index(source_id)
    sequence = after_label(lines, "Sequence", start_at=detail_start)
    pdb = after_label(lines, "PDB", start_at=detail_start)
    title = after_label(lines, "Title", start_at=detail_start) or lines[0]
    return {
        "source_database": "CAMP_R4_structure",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"CAMP_R4_structure:{source_id}",
        "name": title,
        "sequence": sequence,
        "pdb": pdb,
        "pdb_id": pdb,
        "chain": after_label(lines, "Chain", start_at=detail_start),
        "structure_annotation": "; ".join(
            bit
            for bit in [
                f"PDB:{pdb}" if pdb else "",
                after_label(lines, "Experimental Method", start_at=detail_start),
                f"length:{after_label(lines, 'Length', start_at=detail_start)}"
                if after_label(lines, "Length", start_at=detail_start)
                else "",
            ]
            if bit
        ),
        "activity": after_label(lines, "Activity", start_at=detail_start),
        "citation": after_label(lines, "PubMed", start_at=detail_start),
        "pubmed": after_label(lines, "PubMed", start_at=detail_start),
        "claim": f"CAMP_R4 structure metadata; PDB {pdb}".strip(),
        "url": url,
        "source_url": url,
        "evidence_grade": "E2",
        "license": "CAMP_R4_terms_apply",
        "retrieved_at": RETRIEVED_AT,
        "provenance": "CAMP_R4 strDisp structure detail page parsed from official website",
    }


def fetch_camp(max_sequence_id: int, max_structure_id: int, workers: int, limit: int | None = None) -> dict[str, Any]:
    camp_dir = DATA_ROOT / "CAMP_R4"
    seq_path = camp_dir / "camp_r4_sequences.jsonl"
    str_path = camp_dir / "camp_r4_structures.jsonl"
    manifest_path = camp_dir / "manifest.json"
    seq_seen = existing_ids(seq_path)
    str_seen = existing_ids(str_path)
    lock = threading.Lock()

    seq_ids = [i for i in range(1, max_sequence_id + 1) if f"CAMPSQ{i}" not in seq_seen]
    str_ids = [i for i in range(1, max_structure_id + 1) if f"CAMPST{i}" not in str_seen]
    if limit:
        seq_ids = seq_ids[:limit]
        str_ids = str_ids[: max(1, min(limit, max_structure_id))]

    seq_counts = {"attempted": len(seq_ids), "written": 0, "errors": 0, "empty": 0}
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(camp_sequence_record, idn): idn for idn in seq_ids}
        for future in as_completed(futures):
            row = future.result()
            if not row:
                seq_counts["empty"] += 1
                continue
            if row.get("status") == "fetch_error":
                seq_counts["errors"] += 1
                continue
            append_jsonl(seq_path, row, lock)
            seq_counts["written"] += 1

    str_counts = {"attempted": len(str_ids), "written": 0, "errors": 0, "empty": 0}
    with ThreadPoolExecutor(max_workers=max(2, min(workers, 8))) as pool:
        futures = {pool.submit(camp_structure_record, idn): idn for idn in str_ids}
        for future in as_completed(futures):
            row = future.result()
            if not row:
                str_counts["empty"] += 1
                continue
            if row.get("status") == "fetch_error":
                str_counts["errors"] += 1
                continue
            append_jsonl(str_path, row, lock)
            str_counts["written"] += 1

    sequence_rows = read_jsonl(seq_path)
    structure_rows = read_jsonl(str_path)
    manifest = {
        "source": "CAMP_R4",
        "base_url": "https://camp.bicnirrh.res.in/",
        "retrieved_at": RETRIEVED_AT,
        "license": "CAMP_R4_terms_apply",
        "sequence_path": str(seq_path),
        "structure_path": str(str_path),
        "sequence_records": len(sequence_rows),
        "structure_records": len(structure_rows),
        "run_counts": {"sequences": seq_counts, "structures": str_counts},
        "notes": "Official list pagination omits rows after the first page; details were verified by CAMPSQ/CAMPST IDs.",
    }
    json_dump(manifest_path, manifest)
    return manifest


def parse_baamps_experiment(exp_number: int) -> dict[str, Any] | None:
    source_id = f"EXP{exp_number:05d}"
    url = f"https://www.baamps.it/experiment/{exp_number}"
    try:
        response = get_url(url, timeout=20)
    except Exception as exc:
        return {"source_id": source_id, "status": "fetch_error", "error": str(exc), "source_url": url}
    if "server returned a" in response.text.lower() and "not found" in response.text.lower():
        return None
    soup = BeautifulSoup(response.text, "html.parser")
    lines = text_lines(response.text)
    if source_id not in lines:
        return None
    peptide_block = between_labels(lines, "Peptide", ["Experimental activity", "References", "Links"])
    peptide_name = peptide_block[0] if peptide_block else ""
    peptide_sequence = ""
    for item in peptide_block[1:]:
        seq = normalize_sequence(item)
        if seq.get("canonical_sequence") and len(seq["canonical_sequence"]) >= 4:
            peptide_sequence = item
            break
    activity_rows = between_labels(lines, "Experimental activity", ["References", "Links"])
    reference_rows = between_labels(lines, "References", ["Links"])
    doi = ""
    for href in [a.get("href") or "" for a in soup.find_all("a", href=True)]:
        if "doi.org/" in href:
            doi = href.rsplit("doi.org/", 1)[-1]
            break
    return {
        "source_database": "BaAMPs",
        "source_type": "database",
        "source_id": source_id,
        "evidence_id": f"BaAMPs:{source_id}",
        "name": peptide_name or f"BaAMPs {source_id}",
        "sequence": peptide_sequence,
        "activity": after_label(lines, "Activity"),
        "target": after_label(lines, "Organism"),
        "claim": "; ".join(
            bit
            for bit in [
                f"biofilm activity: {after_label(lines, 'Activity')}" if after_label(lines, "Activity") else "",
                f"administration: {after_label(lines, 'Administration')}" if after_label(lines, "Administration") else "",
                f"organism: {after_label(lines, 'Organism')}" if after_label(lines, "Organism") else "",
            ]
            if bit
        )[:1000],
        "assay_type": after_label(lines, "Model"),
        "condition_summary": "; ".join(
            bit
            for bit in [
                f"administration={after_label(lines, 'Administration')}" if after_label(lines, "Administration") else "",
                f"model={after_label(lines, 'Model')}" if after_label(lines, "Model") else "",
                f"status={after_label(lines, 'Status')}" if after_label(lines, "Status") else "",
                f"notes={after_label(lines, 'Notes')}" if after_label(lines, "Notes") else "",
            ]
            if bit
        )[:1000],
        "formulation_context": after_label(lines, "Administration"),
        "biofilm_activity_context": after_label(lines, "Activity"),
        "experimental_activity_lines": activity_rows[:40],
        "reference_lines": reference_rows[:12],
        "doi": doi,
        "citation": doi,
        "date": after_label(lines, "Date"),
        "url": url,
        "source_url": url,
        "license": "BaAMPs_terms_apply",
        "retrieved_at": RETRIEVED_AT,
        "evidence_grade": "E2" if "validated" in after_label(lines, "Status").lower() else "E3",
        "provenance": "BaAMPs experiment detail page parsed from official website",
    }


def fetch_baamps(workers: int, limit: int | None = None) -> dict[str, Any]:
    baamps_dir = DATA_ROOT / "BaAMPs"
    csv_path = baamps_dir / "experiments_index.csv"
    records_path = baamps_dir / "baamps_experiments.jsonl"
    index_url = "https://www.baamps.it/search/download"
    response = get_url(index_url, timeout=30)
    baamps_dir.mkdir(parents=True, exist_ok=True)
    csv_path.write_bytes(response.content)
    ids: list[int] = []
    for row in csv.reader(io.StringIO(response.text)):
        if not row or not row[0].startswith("EXP"):
            continue
        try:
            ids.append(int(row[0].replace("EXP", "")))
        except ValueError:
            continue
    ids = sorted(set(ids))
    if limit:
        ids = ids[:limit]
    seen = existing_ids(records_path)
    ids = [i for i in ids if f"EXP{i:05d}" not in seen]
    lock = threading.Lock()
    counts = {"attempted": len(ids), "written": 0, "errors": 0, "empty": 0}
    with ThreadPoolExecutor(max_workers=max(2, min(workers, 8))) as pool:
        futures = {pool.submit(parse_baamps_experiment, exp_number): exp_number for exp_number in ids}
        for future in as_completed(futures):
            row = future.result()
            if not row:
                counts["empty"] += 1
                continue
            if row.get("status") == "fetch_error":
                counts["errors"] += 1
                continue
            append_jsonl(records_path, row, lock)
            counts["written"] += 1
    rows = read_jsonl(records_path)
    manifest = {
        "source": "BaAMPs",
        "base_url": "https://www.baamps.it/",
        "index_url": index_url,
        "retrieved_at": RETRIEVED_AT,
        "license": "BaAMPs_terms_apply",
        "index_path": str(csv_path),
        "records_path": str(records_path),
        "records": len(rows),
        "records_with_sequence": sum(1 for row in rows if row.get("sequence")),
        "coated_records": sum(1 for row in rows if "coated" in str(row.get("formulation_context", "")).lower()),
        "preformed_biofilm_records": sum(1 for row in rows if "preformed" in str(row.get("biofilm_activity_context", "")).lower()),
        "run_counts": counts,
    }
    json_dump(baamps_dir / "manifest.json", manifest)
    return manifest


def download_text(url: str, path: Path) -> str:
    response = get_url(url, timeout=45)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(response.content)
    return response.text


def fetch_satpdb() -> dict[str, Any]:
    sat_dir = DATA_ROOT / "SATPdb"
    base = "https://webs.iiitd.edu.in"
    down_url = "https://webs.iiitd.edu.in/raghava/satpdb/down.php"
    html = download_text(down_url, sat_dir / "down.php.html")
    soup = BeautifulSoup(html, "html.parser")
    wanted = {
        "antimicrobial": "Antimicrobial Peptides",
        "antibacterial": "Antibacterial Peptides",
        "antifungal": "Antifungal Peptides",
        "antiviral": "Antiviral Peptides",
        "antiparasitic": "Antiparasitic Peptides",
    }
    rows: list[dict[str, Any]] = []
    downloaded: list[dict[str, Any]] = []
    for link in soup.find_all("a", href=True):
        label = link.get_text(" ", strip=True)
        href = link["href"]
        matched = next((key for key, title in wanted.items() if title.lower() == label.lower()), "")
        if not matched:
            continue
        url = source_url(base, href)
        fasta_path = sat_dir / f"{matched}.fasta"
        text = download_text(url, fasta_path)
        fasta_rows = parse_fasta(text)
        downloaded.append({"category": matched, "url": url, "path": str(fasta_path), "records": len(fasta_rows)})
        for item in fasta_rows:
            source_id = item["header"].split()[0] if item["header"] else f"SATPdb:{sha256_text(item['sequence'])[:12]}"
            rows.append(
                {
                    "source_database": "SATPdb",
                    "source_type": "database",
                    "source_id": f"{matched}:{source_id}",
                    "evidence_id": f"SATPdb:{matched}:{source_id}",
                    "name": item["header"] or "SATPdb peptide",
                    "sequence": item["sequence"],
                    "activity": matched,
                    "activity_labels": matched,
                    "claim": f"SATPdb {matched} therapeutic peptide metadata record",
                    "url": url,
                    "source_url": url,
                    "license": "SATPdb_terms_apply",
                    "retrieved_at": RETRIEVED_AT,
                    "evidence_grade": "E2",
                    "provenance": "SATPdb official FASTA download",
                }
            )
    records_path = sat_dir / "satpdb_amp_subsets.jsonl"
    write_jsonl(records_path, rows)
    manifest = {
        "source": "SATPdb",
        "base_url": "https://webs.iiitd.edu.in/raghava/satpdb/",
        "download_page": down_url,
        "retrieved_at": RETRIEVED_AT,
        "license": "SATPdb_terms_apply",
        "downloads": downloaded,
        "records_path": str(records_path),
        "records": len(rows),
        "unique_sequences": len({normalize_sequence(row.get("sequence", "")).get("sequence_hash") for row in rows if row.get("sequence")}),
    }
    json_dump(sat_dir / "manifest.json", manifest)
    return manifest


def fetch_hemolytik2() -> dict[str, Any]:
    hem_dir = DATA_ROOT / "Hemolytik2"
    base = "https://webs.iiitd.edu.in/raghava/hemolytik2/"
    files = [
        "Hemolytik2_complete_data.csv",
        "Hemolytik2_fasta_sequences.fasta",
        "natural.fasta",
        "modified.fasta",
    ]
    downloads = []
    rows: list[dict[str, Any]] = []
    csv_rows: list[dict[str, str]] = []
    for filename in files:
        url = base + filename
        path = hem_dir / filename
        try:
            text = download_text(url, path)
        except Exception as exc:
            downloads.append({"filename": filename, "url": url, "status": "error", "error": str(exc)})
            continue
        downloads.append({"filename": filename, "url": url, "path": str(path), "bytes": path.stat().st_size})
        if filename.endswith(".csv"):
            reader = csv.DictReader(io.StringIO(text))
            csv_rows = [dict(row) for row in reader]
    sequence_keys = ["Sequence", "sequence", "Peptide Sequence", "Peptide", "seq"]
    id_keys = ["ID", "HemoPI ID", "Peptide ID", "Accession", "Name"]
    class_keys = ["Class", "Activity", "Hemolytic", "Toxicity", "Label"]
    for idx, row in enumerate(csv_rows):
        sequence = next((str(row.get(key) or "").strip() for key in sequence_keys if str(row.get(key) or "").strip()), "")
        if not sequence:
            continue
        source_id = next((str(row.get(key) or "").strip() for key in id_keys if str(row.get(key) or "").strip()), f"Hemolytik2:{idx+1}")
        label = next((str(row.get(key) or "").strip() for key in class_keys if str(row.get(key) or "").strip()), "")
        rows.append(
            {
                "source_database": "Hemolytik2",
                "source_type": "database",
                "source_id": source_id,
                "evidence_id": f"Hemolytik2:{source_id}",
                "name": str(row.get("Name") or row.get("Peptide Name") or source_id),
                "sequence": sequence,
                "toxicity": label or "hemolysis metadata",
                "activity": "hemolysis safety metadata",
                "claim": f"Hemolytik2 hemolytic/non-hemolytic peptide metadata: {label}".strip(),
                "url": base,
                "source_url": base,
                "license": "Hemolytik2_terms_apply",
                "retrieved_at": RETRIEVED_AT,
                "evidence_grade": "E2",
                "provenance": "Hemolytik2 official complete CSV download",
            }
        )
    if not rows:
        fasta_path = hem_dir / "Hemolytik2_fasta_sequences.fasta"
        if fasta_path.exists():
            for item in parse_fasta(fasta_path.read_text(encoding="utf-8", errors="ignore")):
                source_id = item["header"].split()[0] if item["header"] else f"Hemolytik2:{sha256_text(item['sequence'])[:12]}"
                rows.append(
                    {
                        "source_database": "Hemolytik2",
                        "source_type": "database",
                        "source_id": source_id,
                        "evidence_id": f"Hemolytik2:{source_id}",
                        "name": item["header"] or source_id,
                        "sequence": item["sequence"],
                        "toxicity": "hemolysis metadata",
                        "activity": "hemolysis safety metadata",
                        "claim": "Hemolytik2 peptide hemolysis metadata record",
                        "url": base,
                        "source_url": base,
                        "license": "Hemolytik2_terms_apply",
                        "retrieved_at": RETRIEVED_AT,
                        "evidence_grade": "E2",
                        "provenance": "Hemolytik2 official FASTA download",
                    }
                )
    records_path = hem_dir / "hemolytik2_records.jsonl"
    write_jsonl(records_path, rows)
    manifest = {
        "source": "Hemolytik2",
        "base_url": base,
        "retrieved_at": RETRIEVED_AT,
        "license": "Hemolytik2_terms_apply",
        "downloads": downloads,
        "records_path": str(records_path),
        "records": len(rows),
        "unique_sequences": len({normalize_sequence(row.get("sequence", "")).get("sequence_hash") for row in rows if row.get("sequence")}),
    }
    json_dump(hem_dir / "manifest.json", manifest)
    return manifest


def fetch_dadp_supplementary() -> dict[str, Any]:
    dadp_dir = DATA_ROOT / "DADP"
    dadp_dir.mkdir(parents=True, exist_ok=True)
    zip_path = dadp_dir / "bioinformatics_28_10_1406_s1.zip"
    extract_dir = dadp_dir / "supplementary_extract"
    doc_path = extract_dir / "DADP-Supplementary33.doc"
    txt_path = extract_dir / "DADP-Supplementary33.txt"
    records_path = dadp_dir / "dadp_representative_records.jsonl"
    article_url = "https://academic.oup.com/bioinformatics/article/28/10/1406/211965"
    supplemental_zip_url = (
        "https://oup.silverchair-cdn.com/oup/backfile/Content_public/Journal/bioinformatics/28/10/"
        "10.1093_bioinformatics_bts141/2/bioinformatics_28_10_1406_s1.zip"
    )
    if not zip_path.exists():
        response = requests.get(
            supplemental_zip_url,
            timeout=60,
            headers={"User-Agent": USER_AGENT, "Referer": article_url},
        )
        response.raise_for_status()
        zip_path.write_bytes(response.content)
    extract_dir.mkdir(parents=True, exist_ok=True)
    if not doc_path.exists():
        with zipfile.ZipFile(zip_path) as archive:
            archive.extractall(extract_dir)
    if not txt_path.exists() and doc_path.exists():
        try:
            subprocess.run(
                ["textutil", "-convert", "txt", "-output", str(txt_path), str(doc_path)],
                check=True,
                capture_output=True,
                text=True,
            )
        except Exception:
            txt_path.write_text("", encoding="utf-8")
    text = txt_path.read_text(encoding="utf-8", errors="ignore") if txt_path.exists() else ""
    seq_pattern = re.compile(r"(?P<name>[A-Za-z0-9\[\],.()'\- ]{2,120})\s*/\s*(?P<sequence>[ACDEFGHIKLMNPQRSTVWYXBZOU]{5,120})")
    rows: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for match in seq_pattern.finditer(text):
        name = re.sub(r"\s+", " ", match.group("name")).strip(" -")
        sequence = match.group("sequence").strip()
        key = (name.lower(), sequence)
        if key in seen:
            continue
        seen.add(key)
        before = text[: match.start()].splitlines()[-10:]
        context = [line.strip() for line in before if line.strip()]
        context = context[-6:]
        source_id = f"DADP-REP-{len(rows) + 1:04d}"
        rows.append(
            {
                "source_database": "DADP",
                "source_type": "literature_supplementary_representative",
                "source_id": source_id,
                "evidence_id": f"DADP:{source_id}",
                "name": name or f"DADP representative {len(rows) + 1}",
                "sequence": sequence,
                "source_organism": "Anura; species varies in DADP source database",
                "activity": "anuran defense peptide representative entry",
                "activity_labels": "anuran defense peptide; antimicrobial peptide context",
                "claim": "Representative mature peptide/sequence from DADP supplementary Table S3; not a full DADP entry export.",
                "citation": "doi:10.1093/bioinformatics/bts141",
                "doi": "10.1093/bioinformatics/bts141",
                "url": article_url,
                "source_url": article_url,
                "supplementary_source_path": str(txt_path),
                "context_lines": context,
                "license": "Oxford_Academic_article_terms_apply",
                "retrieved_at": RETRIEVED_AT,
                "evidence_grade": "E3",
                "provenance": "DADP Oxford article supplementary DOC converted to text; representative rows only.",
            }
        )
    write_jsonl(records_path, rows)
    table_counts = {
        "reported_entries": 2571,
        "reported_nonredundant_bioactive_sequences": 1923,
        "reported_species": 167,
        "representative_sequences_extracted": len(rows),
    }
    manifest = {
        "source": "DADP",
        "article_url": article_url,
        "doi": "10.1093/bioinformatics/bts141",
        "retrieved_at": RETRIEVED_AT,
        "license": "Oxford_Academic_article_terms_apply",
        "zip_path": str(zip_path),
        "doc_path": str(doc_path),
        "text_path": str(txt_path),
        "records_path": str(records_path),
        "records": len(rows),
        "unique_sequences": len({normalize_sequence(row.get("sequence", "")).get("sequence_hash") for row in rows if row.get("sequence")}),
        "knowledge_tables": table_counts,
        "notes": (
            "The accessible supplementary file contains summary tables and representative peptides, "
            "not the full 2,571-entry DADP export. Representative rows are imported with E3 evidence only."
        ),
    }
    json_dump(dadp_dir / "manifest.json", manifest)
    return manifest


def _clean_xml_value(value: Any) -> str:
    text = str(value or "").strip()
    return "" if text.lower() in {"<null>", "null", "none", "nan"} else text


def fetch_phytamp() -> dict[str, Any]:
    phy_dir = DATA_ROOT / "PhytAMP"
    phy_dir.mkdir(parents=True, exist_ok=True)
    base_url = "http://phytamp.pfba-lab-tun.org/"
    fasta_url = source_url(base_url, "entrieslist.php?export=fasta&RecPerPage=ALL")
    xml_url = source_url(base_url, "entrieslist.php?export=xml&RecPerPage=ALL")
    fasta_path = phy_dir / "phytamp_export_fasta.fasta"
    xml_path = phy_dir / "phytamp_export_xml.xml"
    html_path = phy_dir / "phytamp_export_html.html"
    session = requests.Session()
    session.trust_env = False
    for url, path in [(fasta_url, fasta_path), (xml_url, xml_path), (source_url(base_url, "entrieslist.php?RecPerPage=ALL"), html_path)]:
        if not path.exists() or path.stat().st_size == 0:
            response = session.get(url, timeout=45, headers={"User-Agent": USER_AGENT})
            response.raise_for_status()
            path.write_bytes(response.content)
    fasta_by_id: dict[str, str] = {}
    for item in parse_fasta(fasta_path.read_text(encoding="utf-8", errors="ignore")):
        source_id = item["header"].split("|", 1)[0].strip()
        if source_id:
            fasta_by_id[source_id] = item["sequence"]
    xml_by_id: dict[str, dict[str, str]] = {}
    root = ET.parse(xml_path).getroot()
    for record in root.findall(".//record"):
        payload = {child.tag: _clean_xml_value(child.text) for child in record}
        source_id = payload.get("id", "")
        if source_id:
            xml_by_id[source_id] = payload
    rows: list[dict[str, Any]] = []
    for source_id in sorted(set(fasta_by_id) | set(xml_by_id)):
        meta = xml_by_id.get(source_id, {})
        name = meta.get("Name") or source_id
        taxonomy = meta.get("Taxonomy", "")
        rows.append(
            {
                "source_database": "PhytAMP",
                "source_type": "database_export",
                "source_id": source_id,
                "evidence_id": f"PhytAMP:{source_id}",
                "name": name,
                "sequence": fasta_by_id.get(source_id, ""),
                "sequence_length": meta.get("SeqLen") or "",
                "source_organism": meta.get("Strain") or (taxonomy.split(";")[-1].strip() if taxonomy else ""),
                "taxonomy": taxonomy,
                "activity": "plant antimicrobial peptide",
                "activity_labels": "plant antimicrobial peptide; phytamp",
                "target": meta.get("Gram", ""),
                "pdb": meta.get("PDBEntry", ""),
                "pdb_id": meta.get("PDBEntry", ""),
                "uniprot": meta.get("UniProt", ""),
                "gene": meta.get("Gene", ""),
                "mass": meta.get("Mass", ""),
                "isoelectric_point": meta.get("pI", ""),
                "chemical_formula": meta.get("Formula", ""),
                "claim": "PhytAMP official export record for a plant antimicrobial peptide.",
                "url": source_url(base_url, source_id),
                "source_url": xml_url,
                "license": "PhytAMP_terms_apply",
                "retrieved_at": RETRIEVED_AT,
                "evidence_grade": "E2",
                "provenance": "PhytAMP official entrieslist FASTA/XML export from legacy pfba-lab-tun.org host",
            }
        )
    records_path = phy_dir / "phytamp_records.jsonl"
    write_jsonl(records_path, rows)
    manifest = {
        "source": "PhytAMP",
        "base_url": base_url,
        "retrieved_at": RETRIEVED_AT,
        "license": "PhytAMP_terms_apply",
        "fasta_url": fasta_url,
        "xml_url": xml_url,
        "fasta_path": str(fasta_path),
        "xml_path": str(xml_path),
        "records_path": str(records_path),
        "records": len(rows),
        "records_with_sequence": sum(1 for row in rows if row.get("sequence")),
        "unique_sequences": len({normalize_sequence(row.get("sequence", "")).get("sequence_hash") for row in rows if row.get("sequence")}),
        "records_with_pdb": sum(1 for row in rows if parse_pdb_ids(row.get("pdb"))),
        "notes": "Legacy PhytAMP detail pages return 500, but official entrieslist export endpoints provide FASTA/XML records.",
    }
    json_dump(phy_dir / "manifest.json", manifest)
    return manifest


def fetch_unified_amp_2024() -> dict[str, Any]:
    out_dir = DATA_ROOT / "UnifiedAMP2024"
    metadata_url = "https://entrepot.recherche.data.gouv.fr/api/datasets/:persistentId/?persistentId=doi:10.57745/NZ0IRX"
    metadata = get_url(metadata_url, timeout=30).json()
    json_dump(out_dir / "dataverse_metadata.json", metadata)
    files = metadata.get("data", {}).get("latestVersion", {}).get("files", [])
    amp_file = next((item.get("dataFile", {}) for item in files if item.get("dataFile", {}).get("filename") == "amp.fasta"), {})
    file_id = amp_file.get("id")
    if not file_id:
        raise RuntimeError("Dataverse amp.fasta file id not found")
    download_url = f"https://entrepot.recherche.data.gouv.fr/api/access/datafile/{file_id}"
    fasta_path = out_dir / "amp.fasta"
    text = download_text(download_url, fasta_path)
    rows = []
    for item in parse_fasta(text):
        source_id = item["header"].split()[0] if item["header"] else f"UnifiedAMP2024:{sha256_text(item['sequence'])[:12]}"
        rows.append(
            {
                "source_database": "UnifiedAMP2024",
                "source_type": "database",
                "source_id": source_id,
                "evidence_id": f"UnifiedAMP2024:{source_id}",
                "name": item["header"] or source_id,
                "sequence": item["sequence"],
                "activity": "antimicrobial peptide benchmark positive set",
                "claim": "Unified AMP 2024 positive AMP benchmark metadata record",
                "url": "https://doi.org/10.57745/NZ0IRX",
                "source_url": "https://doi.org/10.57745/NZ0IRX",
                "license": "etalab-2.0",
                "retrieved_at": RETRIEVED_AT,
                "evidence_grade": "E3",
                "provenance": "Dataverse official amp.fasta download; secondary aggregated AMP benchmark source",
            }
        )
    records_path = out_dir / "unified_amp_2024_records.jsonl"
    write_jsonl(records_path, rows)
    manifest = {
        "source": "UnifiedAMP2024",
        "doi": "10.57745/NZ0IRX",
        "retrieved_at": RETRIEVED_AT,
        "license": "etalab-2.0",
        "download_url": download_url,
        "fasta_path": str(fasta_path),
        "records_path": str(records_path),
        "records": len(rows),
        "unique_sequences": len({normalize_sequence(row.get("sequence", "")).get("sequence_hash") for row in rows if row.get("sequence")}),
        "notes": "Secondary benchmark source compiled from multiple AMP databases; use as coverage backfill, not primary assay evidence.",
    }
    json_dump(out_dir / "manifest.json", manifest)
    return manifest


def ingest_jsonl_sources(paths: list[Path], source_id: str, max_records: int | None = None, chunk_size: int = 2000) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        rows.extend(read_jsonl(path))
    rows = [row for row in rows if row.get("sequence")]
    seen = rows[: max_records or len(rows)]
    repo = AMPDataRepository()
    run = IngestionRun(run_id=f"INGEST-{stable_hash([source_id, RETRIEVED_AT, len(seen)])[:12]}", source_id=source_id)
    run.records_seen = len(seen)
    bulk_payloads: list[tuple[Any, dict[str, list[Any]]]] = []
    chunks_committed = 0
    for row in seen:
        try:
            row_source_id = None if source_id == "local_repository" else source_id
            record, related, warnings = normalize_amp_row(row, source_id=row_source_id)
            run.warnings.extend(warnings)
            if not record:
                run.records_skipped += 1
                continue
            bulk_payloads.append((record, related))
            run.records_imported += 1
            if len(bulk_payloads) >= chunk_size:
                repo.upsert_many(bulk_payloads, rebuild_fts=False)
                chunks_committed += 1
                print(
                    json.dumps(
                        {
                            "event": "ingest_chunk_committed",
                            "source_id": source_id,
                            "chunks_committed": chunks_committed,
                            "records_imported": run.records_imported,
                            "records_seen": run.records_seen,
                        },
                        ensure_ascii=False,
                    ),
                    flush=True,
                )
                bulk_payloads = []
        except Exception as exc:
            run.records_skipped += 1
            run.errors.append(str(exc)[:500])
    if bulk_payloads:
        repo.upsert_many(bulk_payloads, rebuild_fts=False)
        chunks_committed += 1
        print(
            json.dumps(
                {
                    "event": "ingest_chunk_committed",
                    "source_id": source_id,
                    "chunks_committed": chunks_committed,
                    "records_imported": run.records_imported,
                    "records_seen": run.records_seen,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
    repo.rebuild_fts()
    run.status = "completed"
    run.finished_at = utc_now_iso()
    repo.save_ingestion_run(run)
    return {
        "source_id": source_id,
        "run_id": run.run_id,
        "records_seen": run.records_seen,
        "records_imported": run.records_imported,
        "records_skipped": run.records_skipped,
        "error_count": len(run.errors),
        "warning_count": len(run.warnings),
        "errors": run.errors[:5],
    }


def parse_pdb_ids(value: Any) -> list[str]:
    text = str(value or "").upper()
    ids = re.findall(r"\b[0-9][A-Z0-9]{3}\b", text)
    return sorted(set(ids))


def collect_pdb_links_from_db() -> list[dict[str, str]]:
    repo = AMPDataRepository()
    rows: list[dict[str, str]] = []
    with repo.connect() as conn:
        dbamp_att = conn.execute(
            """
            SELECT sa.internal_id, sa.source_record_id, ar.record_json
            FROM source_attributions sa
            JOIN amp_records ar ON ar.internal_id = sa.internal_id
            WHERE sa.source_id = 'dbamp'
            """
        ).fetchall()
        dbamp_json = DATA_ROOT / "dbAMP" / "dbAMP3_pepinfo.json"
        dbamp_by_id: dict[str, dict[str, Any]] = {}
        if dbamp_json.exists():
            for item in json.loads(dbamp_json.read_text(encoding="utf-8")):
                dbamp_by_id[str(item.get("dbamp_id") or "")] = item
        for row in dbamp_att:
            source = dbamp_by_id.get(str(row["source_record_id"]) or "")
            if not source:
                continue
            for pdb_id in parse_pdb_ids(source.get("pdb")):
                rows.append(
                    {
                        "amp_internal_id": row["internal_id"],
                        "pdb_id": pdb_id,
                        "source_name": "dbAMP 3.0 PDB linkout",
                        "source_record_id": row["source_record_id"],
                        "source_url": f"https://www.rcsb.org/structure/{pdb_id}",
                    }
                )
    camp_struct = DATA_ROOT / "CAMP_R4" / "camp_r4_structures.jsonl"
    for item in read_jsonl(camp_struct):
        sequence = item.get("sequence")
        if not sequence:
            continue
        record, _related, _warnings = normalize_amp_row(item, source_id="camp")
        if not record:
            continue
        for pdb_id in parse_pdb_ids(item.get("pdb") or item.get("pdb_id")):
            rows.append(
                {
                    "amp_internal_id": record.internal_id,
                    "pdb_id": pdb_id,
                    "source_name": "CAMP_R4 structure page",
                    "source_record_id": str(item.get("source_id") or ""),
                    "source_url": str(item.get("url") or f"https://www.rcsb.org/structure/{pdb_id}"),
                }
            )
    phytamp_rows = DATA_ROOT / "PhytAMP" / "phytamp_records.jsonl"
    for item in read_jsonl(phytamp_rows):
        sequence = item.get("sequence")
        if not sequence:
            continue
        record, _related, _warnings = normalize_amp_row(item, source_id="phytamp")
        if not record:
            continue
        for pdb_id in parse_pdb_ids(item.get("pdb") or item.get("pdb_id")):
            rows.append(
                {
                    "amp_internal_id": record.internal_id,
                    "pdb_id": pdb_id,
                    "source_name": "PhytAMP PDB linkout",
                    "source_record_id": str(item.get("source_id") or ""),
                    "source_url": f"https://www.rcsb.org/structure/{pdb_id}",
                }
            )
    unique: dict[tuple[str, str, str], dict[str, str]] = {}
    for row in rows:
        unique[(row["amp_internal_id"], row["pdb_id"], row.get("source_record_id", ""))] = row
    return list(unique.values())


def fetch_rcsb_metadata(pdb_ids: list[str], limit: int | None = None, workers: int = 6) -> dict[str, Any]:
    out_dir = EXTERNAL_ROOT / "structure_metadata"
    metadata_path = out_dir / "rcsb_pdb_metadata.jsonl"
    seen = existing_ids(metadata_path, key="pdb_id")
    todo = [pdb_id for pdb_id in sorted(set(pdb_ids)) if pdb_id not in seen]
    if limit:
        todo = todo[:limit]
    lock = threading.Lock()
    counts = {"attempted": len(todo), "written": 0, "errors": 0}

    def one(pdb_id: str) -> dict[str, Any] | None:
        url = f"https://data.rcsb.org/rest/v1/core/entry/{pdb_id}"
        try:
            payload = get_url(url, timeout=20).json()
        except Exception as exc:
            return {"pdb_id": pdb_id, "status": "fetch_error", "error": str(exc), "source_url": url}
        return {
            "pdb_id": pdb_id,
            "title": payload.get("struct", {}).get("title", ""),
            "experimental_method": "; ".join(
                str(item.get("method") or "") for item in payload.get("exptl", []) if item.get("method")
            ),
            "deposition_date": payload.get("rcsb_accession_info", {}).get("deposit_date", ""),
            "revision_date": payload.get("rcsb_accession_info", {}).get("revision_date", ""),
            "source_url": f"https://www.rcsb.org/structure/{pdb_id}",
            "api_url": url,
            "license": "RCSB_PDB_terms_apply",
            "retrieved_at": RETRIEVED_AT,
            "provenance": "RCSB Data API core entry metadata",
        }

    with ThreadPoolExecutor(max_workers=max(2, min(workers, 8))) as pool:
        futures = {pool.submit(one, pdb_id): pdb_id for pdb_id in todo}
        for future in as_completed(futures):
            row = future.result()
            if not row or row.get("status") == "fetch_error":
                counts["errors"] += 1
                continue
            append_jsonl(metadata_path, row, lock)
            counts["written"] += 1
    return {"path": str(metadata_path), "records": len(read_jsonl(metadata_path)), "run_counts": counts}


def index_structures(fetch_rcsb: bool, rcsb_limit: int | None, workers: int) -> dict[str, Any]:
    repo = AMPDataRepository()
    links = collect_pdb_links_from_db()
    link_path = EXTERNAL_ROOT / "structure_metadata" / "amp_pdb_links.jsonl"
    write_jsonl(link_path, links)
    pdb_ids = sorted({row["pdb_id"] for row in links if row.get("pdb_id")})
    rcsb = fetch_rcsb_metadata(pdb_ids, limit=rcsb_limit, workers=workers) if fetch_rcsb else {}
    metadata_by_pdb = {row.get("pdb_id"): row for row in read_jsonl(EXTERNAL_ROOT / "structure_metadata" / "rcsb_pdb_metadata.jsonl")}
    with repo.connect() as conn:
        inserted = 0
        for row in links:
            pdb_id = row["pdb_id"]
            metadata = metadata_by_pdb.get(pdb_id, {})
            struct = StructureRecord(
                structure_id=f"STRUCT-{stable_hash([row['amp_internal_id'], pdb_id, row.get('source_record_id')])[:18]}",
                amp_internal_id=row["amp_internal_id"],
                pdb_id=pdb_id,
                structure_source=row.get("source_name", ""),
                confidence=0.9 if metadata else 0.75,
                notes=json.dumps(
                    {
                        "source_record_id": row.get("source_record_id", ""),
                        "source_url": row.get("source_url", ""),
                        "rcsb_title": metadata.get("title", ""),
                        "experimental_method": metadata.get("experimental_method", ""),
                        "retrieved_at": RETRIEVED_AT,
                        "license": metadata.get("license") or "structure_source_terms_apply",
                    },
                    ensure_ascii=False,
                    sort_keys=True,
                ),
            )
            conn.execute(
                "INSERT OR REPLACE INTO structures (structure_id, amp_internal_id, pdb_id, record_json) VALUES (?, ?, ?, ?)",
                (struct.structure_id, struct.amp_internal_id, struct.pdb_id, _json(struct)),
            )
            conn.execute("UPDATE amp_records SET has_structure = 1 WHERE internal_id = ?", (row["amp_internal_id"],))
            inserted += 1
    return {"link_path": str(link_path), "pdb_link_records": len(links), "unique_pdb_ids": len(pdb_ids), "structures_upserted": inserted, "rcsb": rcsb}


def fetch_clinical_trials(term: str) -> list[dict[str, Any]]:
    url = "https://clinicaltrials.gov/api/v2/studies"
    params = {"query.term": term, "pageSize": 25, "format": "json"}
    try:
        payload = requests.get(url, params=params, timeout=25, headers={"User-Agent": USER_AGENT}).json()
    except Exception:
        return []
    rows: list[dict[str, Any]] = []
    for study in payload.get("studies", []):
        protocol = study.get("protocolSection", {})
        ident = protocol.get("identificationModule", {})
        status = protocol.get("statusModule", {})
        design = protocol.get("designModule", {})
        conditions = protocol.get("conditionsModule", {})
        arms = protocol.get("armsInterventionsModule", {})
        nct_id = ident.get("nctId", "")
        rows.append(
            {
                "query": term,
                "nct_id": nct_id,
                "title": ident.get("briefTitle", ""),
                "overall_status": status.get("overallStatus", ""),
                "phase": ", ".join(design.get("phases", []) or []),
                "conditions": conditions.get("conditions", []),
                "interventions": [item.get("name", "") for item in arms.get("interventions", [])],
                "source_url": f"https://clinicaltrials.gov/study/{nct_id}" if nct_id else url,
                "license": "ClinicalTrials.gov_terms_apply",
                "retrieved_at": RETRIEVED_AT,
                "provenance": "ClinicalTrials.gov v2 API metadata",
            }
        )
    return rows


def fetch_pubchem(term: str) -> dict[str, Any] | None:
    base = "https://pubchem.ncbi.nlm.nih.gov/rest/pug"
    try:
        cid_payload = get_url(f"{base}/compound/name/{term}/cids/JSON", timeout=20).json()
        cids = cid_payload.get("IdentifierList", {}).get("CID", [])
        if not cids:
            return None
        cid = cids[0]
        props = get_url(
            f"{base}/compound/cid/{cid}/property/MolecularFormula,MolecularWeight,CanonicalSMILES/JSON",
            timeout=20,
        ).json()
        prop = (props.get("PropertyTable", {}).get("Properties", []) or [{}])[0]
        return {
            "query": term,
            "cid": cid,
            "molecular_formula": prop.get("MolecularFormula", ""),
            "molecular_weight": prop.get("MolecularWeight", ""),
            "canonical_smiles": prop.get("CanonicalSMILES", ""),
            "source_url": f"https://pubchem.ncbi.nlm.nih.gov/compound/{cid}",
            "license": "PubChem_terms_apply",
            "retrieved_at": RETRIEVED_AT,
            "provenance": "PubChem PUG REST name lookup and property metadata",
        }
    except Exception:
        return None


def fetch_chembl(term: str) -> list[dict[str, Any]]:
    url = f"https://www.ebi.ac.uk/chembl/api/data/molecule/search.json?q={term}"
    try:
        payload = get_url(url, timeout=20).json()
    except Exception:
        return []
    rows = []
    for item in payload.get("molecules", [])[:10]:
        chembl_id = item.get("molecule_chembl_id", "")
        rows.append(
            {
                "query": term,
                "chembl_id": chembl_id,
                "pref_name": item.get("pref_name", ""),
                "molecule_type": item.get("molecule_type", ""),
                "max_phase": item.get("max_phase", ""),
                "source_url": f"https://www.ebi.ac.uk/chembl/explore/compound/{chembl_id}" if chembl_id else url,
                "license": "ChEMBL_terms_apply",
                "retrieved_at": RETRIEVED_AT,
                "provenance": "ChEMBL API molecule search metadata",
            }
        )
    return rows


def fetch_translational_metadata(workers: int) -> dict[str, Any]:
    terms = [
        "pexiganan",
        "omiganan",
        "brilacidin",
        "LL-37",
        "nisin",
        "colistin",
        "polymyxin B",
        "bacitracin",
        "gramicidin",
        "daptomycin",
        "melittin",
        "lactoferricin",
    ]
    out_dir = EXTERNAL_ROOT / "translational"
    trials: list[dict[str, Any]] = []
    pubchem: list[dict[str, Any]] = []
    chembl: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=max(2, min(workers, 8))) as pool:
        trial_futures = {pool.submit(fetch_clinical_trials, term): term for term in terms}
        pubchem_futures = {pool.submit(fetch_pubchem, term): term for term in terms}
        chembl_futures = {pool.submit(fetch_chembl, term): term for term in terms}
        for future in as_completed(trial_futures):
            trials.extend(future.result())
        for future in as_completed(pubchem_futures):
            row = future.result()
            if row:
                pubchem.append(row)
        for future in as_completed(chembl_futures):
            chembl.extend(future.result())
    write_jsonl(out_dir / "clinicaltrials_amp_terms.jsonl", trials)
    write_jsonl(out_dir / "pubchem_amp_terms.jsonl", pubchem)
    write_jsonl(out_dir / "chembl_amp_terms.jsonl", chembl)
    manifest = {
        "source": "translational_metadata",
        "retrieved_at": RETRIEVED_AT,
        "terms": terms,
        "clinicaltrials_records": len(trials),
        "pubchem_records": len(pubchem),
        "chembl_records": len(chembl),
        "paths": {
            "clinicaltrials": str(out_dir / "clinicaltrials_amp_terms.jsonl"),
            "pubchem": str(out_dir / "pubchem_amp_terms.jsonl"),
            "chembl": str(out_dir / "chembl_amp_terms.jsonl"),
        },
    }
    json_dump(out_dir / "manifest.json", manifest)
    return manifest


def write_site_status() -> dict[str, Any]:
    status_path = EXTERNAL_ROOT / "source_status" / "p1_p2_source_status.json"
    targets = [
        ("LAMP2", "http://biotechlab.fudan.edu.cn/database/lamp/"),
        ("YADAMP", "http://www.yadamp.unisa.it/"),
        ("DADP_legacy", "http://split4.pmfst.hr/dadp/"),
        ("DADP_article", "https://academic.oup.com/bioinformatics/article/28/10/1406/211965"),
        ("PhytAMP", "https://phytamp.pfba-lab.org/"),
        ("PhytAMP_legacy_export", "http://phytamp.pfba-lab-tun.org/entrieslist.php?export=fasta&RecPerPage=ALL"),
        ("DBAASP_API", "https://dbaasp.org/api/v1"),
        ("APD_downloads", "https://aps.unmc.edu/downloads"),
    ]
    rows = []
    session = requests.Session()
    session.trust_env = False
    for name, url in targets:
        try:
            response = session.get(url, timeout=15, headers={"User-Agent": USER_AGENT}, allow_redirects=True)
            rows.append(
                {
                    "source": name,
                    "url": url,
                    "status_code": response.status_code,
                    "final_url": response.url,
                    "content_type": response.headers.get("content-type", ""),
                    "bytes": len(response.content),
                    "retrieved_at": RETRIEVED_AT,
                }
            )
        except Exception as exc:
            rows.append({"source": name, "url": url, "status": "error", "error": str(exc), "retrieved_at": RETRIEVED_AT})
    payload = {
        "retrieved_at": RETRIEVED_AT,
        "rows": rows,
        "notes": "Unavailable official sites are not mirrored into primary evidence. Use accessible papers or secondary benchmark sources until official downloads/API recover.",
    }
    json_dump(status_path, payload)
    return payload


def datahub_counts() -> dict[str, Any]:
    repo = AMPDataRepository()
    with repo.connect() as conn:
        tables = {
            name: int(conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0])
            for name in [
                "amp_records",
                "amp_records_fts",
                "source_attributions",
                "bioactivities",
                "toxicities",
                "stabilities",
                "structures",
                "evidence_cards",
                "ingestion_runs",
            ]
        }
        source_counts = [
            dict(row)
            for row in conn.execute(
                "SELECT source_id, COUNT(*) AS attributions, COUNT(DISTINCT internal_id) AS distinct_amp_records FROM source_attributions GROUP BY source_id ORDER BY attributions DESC"
            )
        ]
    return {"tables": tables, "source_counts": source_counts, "status": repo.status()}


def write_report(results: dict[str, Any]) -> Path:
    REPORT_ROOT.mkdir(parents=True, exist_ok=True)
    path = REPORT_ROOT / "amp_external_source_expansion_2026-06-23.md"
    lines = [
        "# AMP External Source Expansion - 2026-06-23",
        "",
        "Scope: P0/P1/P2 AMP source repair and expansion with provenance-first, metadata-only web retrieval where applicable.",
        "",
        "## Results",
        "",
    ]
    for key, value in results.items():
        lines.append(f"### {key}")
        lines.append("")
        lines.append("```json")
        lines.append(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True)[:12000])
        lines.append("```")
        lines.append("")
    path.write_text("\n".join(lines), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-camp", action="store_true")
    parser.add_argument("--skip-baamps", action="store_true")
    parser.add_argument("--skip-p1-downloads", action="store_true")
    parser.add_argument("--skip-unified", action="store_true")
    parser.add_argument("--skip-translational", action="store_true")
    parser.add_argument("--skip-structures", action="store_true")
    parser.add_argument("--no-ingest", action="store_true")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--camp-max-seq-id", type=int, default=24850)
    parser.add_argument("--camp-max-structure-id", type=int, default=950)
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument("--rcsb-limit", type=int, default=None)
    args = parser.parse_args()

    results: dict[str, Any] = {"retrieved_at": RETRIEVED_AT, "site_status": write_site_status()}
    ingestion_results: list[dict[str, Any]] = []
    if not args.skip_camp:
        results["camp"] = fetch_camp(args.camp_max_seq_id, args.camp_max_structure_id, args.workers, args.limit)
        if not args.no_ingest:
            ingestion_results.append(
                ingest_jsonl_sources(
                    [DATA_ROOT / "CAMP_R4" / "camp_r4_sequences.jsonl", DATA_ROOT / "CAMP_R4" / "camp_r4_structures.jsonl"],
                    "camp",
                )
            )
    if not args.skip_baamps:
        results["baamps"] = fetch_baamps(args.workers, args.limit)
        if not args.no_ingest:
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "BaAMPs" / "baamps_experiments.jsonl"], "baamps"))
    if not args.skip_p1_downloads:
        results["satpdb"] = fetch_satpdb()
        results["dadp"] = fetch_dadp_supplementary()
        results["phytamp"] = fetch_phytamp()
        results["hemolytik2"] = fetch_hemolytik2()
        if not args.no_ingest:
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "SATPdb" / "satpdb_amp_subsets.jsonl"], "satpdb"))
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "DADP" / "dadp_representative_records.jsonl"], "dadp"))
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "PhytAMP" / "phytamp_records.jsonl"], "phytamp"))
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "Hemolytik2" / "hemolytik2_records.jsonl"], "hemolytik2"))
    if not args.skip_unified:
        results["unified_amp_2024"] = fetch_unified_amp_2024()
        if not args.no_ingest:
            ingestion_results.append(ingest_jsonl_sources([DATA_ROOT / "UnifiedAMP2024" / "unified_amp_2024_records.jsonl"], "unified_amp_2024"))
    results["ingestion"] = ingestion_results
    if not args.skip_structures:
        results["structures"] = index_structures(fetch_rcsb=True, rcsb_limit=args.rcsb_limit, workers=args.workers)
    if not args.skip_translational:
        results["translational"] = fetch_translational_metadata(args.workers)
    results["datahub_counts"] = datahub_counts()
    results["report_path"] = str(write_report(results))
    json_dump(EXTERNAL_ROOT / "amp_external_source_expansion_manifest.json", results)
    print(json.dumps(results, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
