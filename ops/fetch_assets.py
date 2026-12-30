"""Download the large assets that are not in this repository, and check them.

iGEM's GitLab refuses a push whose pack exceeds 11 MiB, which is how it enforces the
rule that a software repository holds source code. Two groups of files here are not
source: the eight trained regressors (40 MB) and the standalone knowledge-base
explorers (29 MB). They are hosted outside and fetched by this script.

    python ops/fetch_assets.py            # everything
    python ops/fetch_assets.py models explorer   # what the test suite needs
    python ops/fetch_assets.py --check    # verify what is already on disk

The 88 MiB AMP catalogue is not here and does not need to be: it is built from
AMPilot_Explorer.html, which is, by tools/import_explorer_catalog.py, and the build is
byte-for-byte reproducible against the sha256 its manifest pins. Fetch explorer, then:

    python tools/import_explorer_catalog.py \
        frontend/public/explorer/AMPilot_Explorer.html \
        data/amp_database/explorer/catalog.sqlite

Every file carries its SHA-256 in ops/assets.json, recorded when it was published. A
download that does not match is deleted rather than kept, because a silently corrupt
model file produces predictions that look fine and are not.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = ROOT / "ops" / "assets.json"
# urlopen has no default timeout: it waits forever. The iGEM CI job is capped at ten minutes
# and this download spent 329s of one before the job was killed, leaving pytest 23 seconds.
# A bounded failure is a result; an unbounded one takes the whole run with it.
DOWNLOAD_TIMEOUT_SECONDS = int(os.getenv("AMPILOT_ASSET_TIMEOUT_SEC", "120"))


def digest(path: Path) -> str:
    sha = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            sha.update(block)
    return sha.hexdigest()


def state(entry: dict) -> str:
    """`missing`, `ok`, or `differs` -- never "corrupt".

    A file that does not match the manifest may be *newer* than the published archive, not
    damaged. That is the normal state of this repository after a retrain: the regressors on
    disk are the ones the model cards describe and the server serves, while the manifest still
    records the hashes of the archive that was published before them. Calling that "corrupt"
    is what licensed the download to overwrite it.
    """
    path = ROOT / entry["path"]
    if not path.exists():
        return "missing"
    return "ok" if digest(path) == entry["sha256"] else "differs"


def report(name: str, group: dict) -> list[str]:
    results = [state(entry) for entry in group["files"]]
    counts = {value: results.count(value) for value in set(results)}
    summary = ", ".join(f"{count} {value}" for value, count in sorted(counts.items()))
    print(f"  {name:10} {len(results):3} files: {summary}")
    return results


def fetch(name: str, group: dict) -> bool:
    url = group["url"]
    if url.startswith("REPLACE-WITH"):
        print(f"  {name}: no URL published yet. See the README section on data and large files.")
        return False
    print(f"  {name}: downloading {url}")
    with tempfile.TemporaryDirectory() as workspace:
        archive = Path(workspace) / "assets.tar.gz"
        with urllib.request.urlopen(url, timeout=DOWNLOAD_TIMEOUT_SECONDS) as response, archive.open("wb") as out:
            shutil.copyfileobj(response, out)
        with tarfile.open(archive) as bundle:
            bundle.extractall(workspace, filter="data")
        for entry in group["files"]:
            source = Path(workspace) / Path(entry["path"]).name
            if not source.exists():                      # archived with full paths
                source = Path(workspace) / entry["path"]
            if not source.exists():
                # The manifest lists a file the archive does not have, which means the
                # manifest is ahead of the upload. Saying so is the whole fix: the bare
                # FileNotFoundError this used to raise came from shutil several frames
                # down, landed mid-way through the group, and left CI with three of ten
                # models on disk and a stack trace that named neither cause nor remedy.
                raise SystemExit(
                    f"{entry['path']}: listed in ops/assets.json but absent from the "
                    f"published archive at {url}. The manifest is ahead of the upload -- "
                    "re-upload the archive, or drop the entry until it is published. "
                    "Nothing was changed on disk for this group beyond the files already "
                    "copied.")
            target = ROOT / entry["path"]
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
            if digest(target) != entry["sha256"]:
                target.unlink()
                raise SystemExit(f"{entry['path']}: checksum mismatch, removed. Do not use this download.")
    return True


def record(name: str, group: dict) -> int:
    """Rewrite the manifest's hashes and sizes from what is on disk.

    For use after a retrain, and before the archive is re-uploaded: the manifest is meant to
    describe the published archive, so recording first and uploading second keeps the two in
    step. A file that is missing is left as it was rather than being dropped from the manifest.
    """
    manifest = json.loads(MANIFEST.read_text())
    changed = 0
    for entry in manifest["groups"][name]["files"]:
        path = ROOT / entry["path"]
        if not path.exists():
            print(f"    {entry['path']}: missing, left as recorded")
            continue
        new_digest, new_bytes = digest(path), path.stat().st_size
        if (new_digest, new_bytes) != (entry.get("sha256"), entry.get("bytes")):
            entry["sha256"], entry["bytes"] = new_digest, new_bytes
            changed += 1
            print(f"    {entry['path']}: recorded {new_digest[:12]} ({new_bytes} bytes)")
    MANIFEST.write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"  {name}: {changed} entries updated. The archive still has to be re-uploaded to match.")
    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("groups", nargs="*", help="which groups to act on (default: all)")
    parser.add_argument("--check", action="store_true", help="verify what is on disk, download nothing")
    parser.add_argument("--record", action="store_true",
                        help="rewrite the manifest from the files on disk, after a retrain")
    parser.add_argument("--force", action="store_true",
                        help="download even where a local file differs, overwriting it")
    arguments = parser.parse_args()

    manifest = json.loads(MANIFEST.read_text())
    wanted = arguments.groups or list(manifest["groups"])

    if arguments.check:
        print("On disk:")
        everything = [value for name in wanted for value in report(name, manifest["groups"][name])]
        return 0 if all(value == "ok" for value in everything) else 1

    if arguments.record:
        print("Recording from disk:")
        for name in wanted:
            record(name, manifest["groups"][name])
        return 0

    for name in wanted:
        group = manifest["groups"][name]
        states = [state(entry) for entry in group["files"]]
        if all(value == "ok" for value in states):
            print(f"  {name}: already present and verified")
            continue
        # A local file that differs from the manifest is the normal state after a retrain: the
        # regressors on disk are the ones the cards describe and the server serves, and the
        # manifest records the archive published before them. Downloading over them would roll
        # the deployment back to models no document in this repository describes, and it would
        # do it silently, because the replacement verifies against the manifest. The README,
        # the skip message in tests/conftest.py and ops/link_zenodo.py all invoke this script,
        # so the refusal lives here rather than in a warning somebody has to read.
        differing = [entry["path"] for entry, value in zip(group["files"], states)
                     if value == "differs"]
        if differing and not arguments.force:
            print(f"  {name}: {len(differing)} file(s) on disk differ from the manifest and were "
                  f"NOT overwritten:")
            for path in differing:
                print(f"    {path}")
            print("  These may be newer than the published archive -- which is what a retrain "
                  "leaves behind.\n"
                  "  If they are the ones to keep:   python ops/fetch_assets.py --record "
                  f"{name}   (then re-upload)\n"
                  "  If the published archive is:    python ops/fetch_assets.py --force "
                  f"{name}")
            return 1
        fetch(name, group)
    print("Done.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
