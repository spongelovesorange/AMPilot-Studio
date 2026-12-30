"""Point ops/assets.json at a published Zenodo record, and check that it works.

    python ops/link_zenodo.py 1234567          # the record id from its URL
    python ops/link_zenodo.py 10.5281/zenodo.1234567

Reads the record through Zenodo's API rather than guessing at download URLs, matches
each archive to a group by filename, writes the links and the DOI, and then actually
downloads and verifies -- because a URL that 404s is indistinguishable from a correct
one until something tries it.
"""
from __future__ import annotations

import json
import re
import subprocess
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GROUP_FOR = {"ampilot-models.tar.gz": "models", "ampilot-explorer.tar.gz": "explorer"}


def main(argument: str) -> int:
    record = re.sub(r"^.*zenodo\.", "", argument).strip("/ ")
    if not record.isdigit():
        record = argument.rstrip("/").rsplit("/", 1)[-1]
    if not record.isdigit():
        raise SystemExit(f"cannot read a record id out of {argument!r}")

    with urllib.request.urlopen(f"https://zenodo.org/api/records/{record}") as response:
        payload = json.load(response)
    doi = payload.get("doi") or f"10.5281/zenodo.{record}"
    print(f"record {record}  doi {doi}")

    manifest_path = ROOT / "ops" / "assets.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["doi"] = doi
    manifest["record"] = f"https://doi.org/{doi}"

    for entry in payload.get("files", []):
        name = entry.get("key") or entry.get("filename", "")
        group = GROUP_FOR.get(name)
        if not group:
            print(f"  {name}: not a group archive, skipped")
            continue
        url = (entry.get("links") or {}).get("self") or (entry.get("links") or {}).get("download")
        manifest["groups"][group]["url"] = url
        print(f"  {group:9} -> {url}")

    missing = [name for name, group in GROUP_FOR.items()
               if manifest["groups"][group]["url"].startswith("REPLACE-WITH")]
    if missing:
        raise SystemExit(f"the record does not carry: {', '.join(missing)}")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n")

    # Every citation surface carries the CONCEPT doi, the one Zenodo keeps pointed at the
    # newest version. Publishing a new version then touches only ops/assets.json, the one
    # file whose URLs and hashes must name an exact record.
    concept = payload.get("conceptdoi") or doi
    # Re-running must not stack a second sentence on the first. One run did, and the README
    # carried two of them naming different records, both reading as current. So every
    # existing sentence is removed before one is written back.
    sentence = re.compile(r"They are archived on Zenodo under \[[^\]]*\]\([^)]*\)[.,]?[ \t]*\n"
                          r"(?:a DOI that always resolves to the latest version\.[ \t]*\n)?")
    readme = ROOT / "README.md"
    text = sentence.sub("", readme.read_text())
    anchor = "outside it.\n"
    if anchor not in text:
        raise SystemExit("README: the paragraph this writes into has moved; fix the anchor here")
    readme.write_text(text.replace(anchor, anchor + (
        f"They are archived on Zenodo under [{concept}](https://doi.org/{concept}),\n"
        "a DOI that always resolves to the latest version.\n"), 1))
    print(f"README: {concept}  (concept doi: always the latest version)")

    citation = ROOT / "CITATION.cff"
    text = citation.read_text()
    # Already carrying the right DOI is this script succeeding, not failing. Only a
    # missing line is a fault, and it must be loud: a citation file that quietly keeps a
    # stale DOI is exactly the kind of claim nothing checks.
    doi_line = re.compile(r'(value: ")10\.5281/zenodo\.\d+(")')
    if not doi_line.search(text):
        raise SystemExit("CITATION.cff: no Zenodo DOI line to update; fix this script")
    citation.write_text(doi_line.sub(rf"\g<1>{concept}\g<2>", text, count=1))
    print(f"CITATION.cff: {concept}")

    print("\nverifying by actually fetching:")
    for directory in ("backend/amp/data/trained_models", "frontend/public/explorer"):
        target = ROOT / directory
        if target.exists():
            target.rename(target.with_suffix(".held"))
    try:
        subprocess.run([sys.executable, str(ROOT / "ops" / "fetch_assets.py")], check=True, cwd=ROOT)
        return subprocess.run([sys.executable, str(ROOT / "ops" / "fetch_assets.py"), "--check"],
                              cwd=ROOT).returncode
    finally:
        for directory in ("backend/amp/data/trained_models", "frontend/public/explorer"):
            held = (ROOT / directory).with_suffix(".held")
            if held.exists() and not (ROOT / directory).exists():
                held.rename(ROOT / directory)
            elif held.exists():
                subprocess.run(["rm", "-rf", str(held)])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(__doc__)
    sys.exit(main(sys.argv[1]))
