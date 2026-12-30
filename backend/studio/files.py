"""Bounded local file parsing and explicit measured-data validation."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import math
import posixpath
import re
import zipfile
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

MAX_BYTES = 8 * 1024 * 1024
MAX_ROWS = 5000
ALLOWED = {".csv", ".tsv", ".txt", ".md", ".json", ".xlsx", ".pdf", ".fasta", ".fa", ".gb", ".gbk", ".genbank"}
SEQUENCE_TOKEN = re.compile(r"(?<![A-Za-z])[ACDEFGHIKLMNPQRSTVWY]{10,}(?![A-Za-z])")
SEQUENCE_KEYS = {"sequence", "seq", "peptide_sequence", "raw_sequence", "canonical_sequence", "sequence_canonical", "display_sequence", "序列", "氨基酸序列", "dna", "nucleotide_sequence"}


def redacted(value: Any):
    if isinstance(value, dict):
        return {str(k): ("[sequence retained locally]" if str(k).lower() in SEQUENCE_KEYS else redacted(v)) for k,v in value.items()}
    if isinstance(value, list):
        return [redacted(v) for v in value]
    if isinstance(value, str):
        return SEQUENCE_TOKEN.sub("[sequence retained locally]", value)
    return value


def redact_known_sequences(value: Any, sequences):
    """Remove complete input strings even from derived motif fields and short peptides."""
    known=sorted({str(s) for s in sequences if s},key=len,reverse=True)
    def clean(item):
        if isinstance(item,dict):
            return {k:clean(v) for k,v in item.items()}
        if isinstance(item,list):
            return [clean(v) for v in item]
        if isinstance(item,str):
            for seq in known:
                item=item.replace(seq,"[sequence retained locally]")
        return item
    return clean(redacted(value))


def _table(rows):
    rows = list(rows)
    if len(rows) > MAX_ROWS + 1:
        raise ValueError(f"Import up to {MAX_ROWS} rows at a time. Split the file to continue.")
    if not rows:
        return {"columns":[], "rows":[]}
    headers = [str(v or "").strip() for v in rows[0]]
    if len(headers) > 100:
        raise ValueError("The table exceeds 100 columns. Keep only the columns needed for this research.")
    if not all(headers) or len(set(headers)) != len(headers):
        raise ValueError("Column headers are empty or duplicated. Correct the first row.")
    out = []
    for index,row in enumerate(rows[1:],start=2):
        if not any(str(v or "").strip() for v in row):
            continue
        if len(row) > len(headers):
            raise ValueError(f"Row {index} has more fields than the header. Check the delimiter.")
        out.append({key: row[i] if i < len(row) else "" for i,key in enumerate(headers)})
    return {"columns":headers, "rows":out}


def _xlsx(blob: bytes):
    ns = {"m":"http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        if sum(i.file_size for i in z.infolist()) > 40*1024*1024:
            raise ValueError("The uncompressed workbook is too large. Split the file.")
        shared=[]
        if "xl/sharedStrings.xml" in z.namelist():
            root=ElementTree.fromstring(z.read("xl/sharedStrings.xml"))
            shared=["".join(e.itertext()) for e in root.findall("m:si",ns)]
        sheets=sorted(n for n in z.namelist() if re.fullmatch(r"xl/worksheets/sheet\d+\.xml",n))
        if not sheets:
            raise ValueError("No readable worksheet was found.")
        first=sheets[0]
        if "xl/workbook.xml" in z.namelist() and "xl/_rels/workbook.xml.rels" in z.namelist():
            workbook=ElementTree.fromstring(z.read("xl/workbook.xml"))
            sheet=workbook.find("m:sheets/m:sheet",ns)
            if sheet is not None:
                relationship=sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
                links=ElementTree.fromstring(z.read("xl/_rels/workbook.xml.rels"))
                target=next((link.get("Target", "") for link in links if link.get("Id")==relationship), "")
                if target:
                    first=target.lstrip("/") if target.startswith("/") else posixpath.normpath("xl/"+target)
                    if first not in sheets:
                        raise ValueError("The first worksheet reference could not be read.")
        root=ElementTree.fromstring(z.read(first))
        rows=[]
        for row in root.findall("m:sheetData/m:row",ns):
            values=[]
            for cell in row.findall("m:c",ns):
                column=re.sub(r"\d", "", cell.get("r", "A")); index=0
                for char in column:
                    index=index*26+ord(char)-64
                if index > 100:
                    raise ValueError("The table exceeds 100 columns.")
                while len(values)<index:
                    values.append("")
                value=cell.findtext("m:v",default="",namespaces=ns)
                if cell.get("t")=="s" and value:
                    value=shared[int(value)]
                elif cell.get("t")=="inlineStr":
                    value="".join(cell.find("m:is",ns).itertext())
                values[index-1]=value
            rows.append(values)
            if len(rows)>MAX_ROWS+1:
                raise ValueError("The worksheet exceeds 5,000 rows.")
        return {**_table(rows),"warnings":["The first worksheet is shown. Formulas use the values cached in the file."],"sheet_count":len(sheets)}


def parse_file(name: str, blob: bytes):
    suffix=Path(name).suffix.lower()
    if suffix not in ALLOWED:
        raise ValueError("Supported files: CSV, TSV, Excel, PDF, JSON, Markdown, text, FASTA, and GenBank.")
    if len(blob)>MAX_BYTES:
        raise ValueError("The file exceeds 8 MB. Split it before uploading.")
    if not blob:
        raise ValueError("The file is empty.")
    payload={"bytes":len(blob),"sha256":hashlib.sha256(blob).hexdigest(),"format":suffix[1:],"warnings":[]}
    if suffix==".xlsx":
        payload.update(_xlsx(blob))
    elif suffix==".pdf":
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(blob))
        if reader.is_encrypted:
            raise ValueError("Remove password protection from the PDF first.")
        if len(reader.pages)>100:
            raise ValueError("Read up to 100 PDF pages at a time. Split this file.")
        text="\n\n".join(f"[Page {i+1}]\n{p.extract_text() or ''}" for i,p in enumerate(reader.pages))
        if not text.strip() or len(re.sub(r"\[Page \d+\]", "", text).strip())<20:
            raise ValueError("This PDF has no extractable text. Use a PDF with a text layer or upload text.")
        payload.update({"text":text[:120000],"pages":len(reader.pages)})
        if len(text)>120000:
            payload["warnings"].append("Only the first 120,000 characters are indexed. The complete original file is retained.")
    else:
        try:
            text=blob.decode("utf-8-sig")
        except UnicodeDecodeError:
            try:
                text=blob.decode("gb18030")
                payload["warnings"].append("The file was read using GB18030 encoding.")
            except UnicodeDecodeError as exc:
                raise ValueError("Text encoding was not recognized. Save as UTF-8.") from exc
        if suffix in {".gb", ".gbk", ".genbank"} or (suffix==".txt" and text.lstrip().startswith("LOCUS ")):
            from Bio import SeqIO
            records=[]
            try:
                for record in SeqIO.parse(io.StringIO(text), "genbank"):
                    if len(records)>=20:
                        raise ValueError("Import up to 20 GenBank records at a time.")
                    sequence=str(record.seq).upper()
                    if not sequence or re.search(r"[^ACGTRYSWKMBDHVN]", sequence):
                        raise ValueError("The GenBank file needs a defined DNA sequence for each record.")
                    records.append({"id":record.id,"name":record.name,"length_bp":len(sequence),
                        "topology":record.annotations.get("topology", "unknown"),
                        "feature_count":len(record.features),
                        "sequence_sha256":hashlib.sha256(sequence.encode("ascii")).hexdigest()})
            except ValueError:
                raise
            except Exception as exc:
                raise ValueError("The GenBank file could not be read. Include the complete record and DNA sequence.") from exc
            if not records:
                raise ValueError("No GenBank records were found. Check that the file includes a LOCUS and ORIGIN section.")
            payload.update({"format":"genbank", "records":records,
                "text":"\n".join(f"{r['id']} · {r['length_bp']} bp · {r['topology']} · {r['feature_count']} annotated features" for r in records),
                "warnings":["Original DNA is retained locally. Record annotations and candidate translation matches require review before assembly."]})
        elif suffix in {".csv",".tsv"}:
            payload.update(_table(csv.reader(io.StringIO(text),delimiter="\t" if suffix==".tsv" else ",")))
        elif suffix==".json":
            data=json.loads(text)
            if isinstance(data,list) and data and all(isinstance(x,dict) for x in data):
                if len(data)>MAX_ROWS:
                    raise ValueError("Import up to 5,000 rows at a time.")
                cols=list(dict.fromkeys(k for row in data for k in row))
                if len(cols)>100:
                    raise ValueError("The table exceeds 100 columns.")
                payload.update({"columns":cols,"rows":data})
            else:
                payload["text"]=json.dumps(data,ensure_ascii=False,indent=2)[:120000]
        else:
            payload["text"]=text[:120000]
            if len(text)>120000:
                payload["warnings"].append("Only the first 120,000 characters are indexed. The complete original file is retained.")
    payload["row_count"]=len(payload.get("rows",[]))
    return payload


ALIASES={
    "candidate_id":["candidate_id","candidate","sample_id","sample","id","候选编号","样品编号","样品","编号"],
    "endpoint":["measurement_name","measurement_type","endpoint","assay","终点","指标","测量指标"],
    "value":["measurement_value","value","result","数值","结果","测量值"],
    "unit":["measurement_unit","unit","units","单位"],
    "condition":["condition_label","condition","conditions","条件","实验条件"],
    "organism":["organism","target","strain","菌株","菌种","对象"],
}


def suggest_mapping(columns: list[str]):
    lookup={str(c).strip().lower():c for c in columns}
    return {key:next((lookup[a] for a in aliases if a in lookup),"") for key,aliases in ALIASES.items()}


def validate_measurements(payload: dict, mapping: dict | None = None):
    mapping = mapping or suggest_mapping(payload.get("columns",[]))
    unknown=set(mapping.values())-set(payload.get("columns",[]))-{None,""}
    if unknown:
        raise ValueError("The mapping references a column that is not in this file.")
    out=[]
    for i,row in enumerate(payload.get("rows",[])):
        values={key:str(row.get(mapping.get(key,""),"") if row.get(mapping.get(key,""),"") is not None else "").strip() for key in ALIASES}
        problems=[]
        for key,label in [("candidate_id","sample ID"),("endpoint","endpoint"),("value","value"),("unit","unit"),("condition","conditions")]:
            if not values[key]:
                problems.append("Missing "+label)
        qualifier="="
        raw=values["value"]
        match=re.fullmatch(r"\s*(<=|>=|<|>|≤|≥)?\s*([+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*",raw)
        if raw and not match:
            problems.append("Value could not be parsed. Use a number, optionally with < or >.")
        value=None
        if match:
            value=float(match[2]);qualifier=match[1] or "="
            if not math.isfinite(value):
                problems.append("Value must be finite")
                value=None
            elif value < 0:
                problems.append("Measured values cannot be negative.")
            elif value == 0 and re.fullmatch(r"MIC|MBC|HC50|IC50|EC50|half.?life",values["endpoint"],re.I):
                problems.append("This endpoint requires a positive value.")
        out.append({**values,"value":value,"raw_value":raw,"qualifier":qualifier,"row_index":i,
                    "errors":problems,"status":"blocked" if problems else "ready","evidence_type":"user_reported_measurement"})
    return {"mapping":mapping,"rows":out,"ready":sum(r["status"]=="ready" for r in out),"blocked":sum(r["status"]=="blocked" for r in out)}
