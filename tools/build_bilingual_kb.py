"""Build standalone Chinese/English explorers from a supplied Chinese KB export.

The Chinese payload is kept byte-for-byte. English payloads translate text only;
numbers, list order, keys, sequences and scientific identifiers are preserved.
No network access, HTML execution, deployment or published-manifest edits occur.
"""
from __future__ import annotations

import argparse
import base64
import gzip
import hashlib
import json
import re
from pathlib import Path

SUPPORT = Path(__file__).with_name("kb")
NAMES = ("index.html", "AMPilot_Explorer.html", "AMP_Literature_Explorer.html",
         "AMP_Drug_Explorer.html", "AMP_Trial_Explorer.html")
CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff]")
PAYLOAD = re.compile(r'(<script[^>]*type="application/(?:json|octet-stream)"[^>]*>)(.*?)(</script>)', re.S)


def translations():
    result = {}
    for name in ("en.tsv", "patents.en.tsv"):
        for line in (SUPPORT / name).read_text().splitlines():
            if not line or line.startswith("#"):
                continue
            source, target = line.split("\t", 1)
            if source in result:
                raise ValueError(f"Duplicate translation: {source}")
            result[source] = json.loads(target)
    return result


def build(source: Path, output: Path):
    if source.resolve() == output.resolve():
        raise ValueError("Source and output must be different directories")
    mapping = translations()
    # A count suffix must not consume the start of a longer phrase, e.g.
    # " 项" must not steal "项试验" simply because its space occurs first.
    count_suffixes = {" 年", " 人", " 篇", " 条", " 项", " 个"}
    pattern = re.compile("|".join(re.escape(k) + (r"(?![\u3400-\u9fff])" if k in count_suffixes else "")
                                 for k in sorted(mapping, key=len, reverse=True)))

    def translate(text):
        return pattern.sub(lambda m: mapping[m[0]], text)

    def translate_data(value, key=""):
        if isinstance(value, str):
            # Accessions are identifiers, including the original excluded-record IDs.
            if key == "acc":
                return value
            translated = translate(value) if CJK.search(value) else value
            # Search compares a lower-case query with these precomputed haystacks.
            if key == "hay":
                translated = translated.lower()
            if key == "sub" and CJK.search(value):
                translated = translated.replace("(", " (")
            if CJK.search(translated):
                raise ValueError(f"Missing English data translation ({key}): {value[:160]}")
            return translated
        if isinstance(value, list):
            return [translate_data(v, key) for v in value]
        if isinstance(value, dict):
            return {k: translate_data(v, k) for k, v in value.items()}
        return value

    def translate_payload(match):
        opening, content, closing = match.groups()
        if 'application/json' in opening:
            data = translate_data(json.loads(content))
            encoded = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        else:
            # Literature details are independently compressed, lazy-loaded chunks.
            parts = []
            for chunk in content.strip().splitlines():
                raw = gzip.decompress(base64.b64decode(chunk))
                data = translate_data(json.loads(raw))
                translated = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
                parts.append(base64.b64encode(gzip.compress(translated, mtime=0)).decode())
            encoded = "\n".join(parts)
        return opening + encoded.replace("</script", "<\\/script") + closing

    output.mkdir(parents=True, exist_ok=True)
    (output / "en").mkdir(exist_ok=True)
    source_manifest = []
    for name in NAMES:
        original = (source / name).read_text()
        source_manifest.append({"name": name, "sha256": hashlib.sha256((source / name).read_bytes()).hexdigest()})
        # Protect data from HTML/JS substitutions; JSON is translated structurally.
        payloads = []

        def hold(match):
            payloads.append(translate_payload(match))
            return f"__KB_PAYLOAD_{len(payloads)-1}__"

        english = translate(PAYLOAD.sub(hold, original)).replace('lang="zh-CN"', 'lang="en"')
        if CJK.search(english):
            raise ValueError(f"Missing English UI translation in {name}")
        for i, payload in enumerate(payloads):
            english = english.replace(f"__KB_PAYLOAD_{i}__", payload)
        # Give translated patent titles a visible provenance note, with the existing
        # patent-ID links leading to the source. The Chinese export remains available.
        if name == "AMP_Drug_Explorer.html":
            english = english.replace('r.patents.length + " papers"', 'r.patents.length + " patents"')
            english = english.replace('return "<table><thead>',
                'return \'<p class="kb-translation-note">Non-English patent titles are translated for display. Follow a patent ID for the source record.</p>\' + "<table><thead>')
        if name == "AMP_Trial_Explorer.html":
            english = english.replace('label:"Discontinued"', 'label:"Terminated"')
        for lang, document, destination in (("zh", original, output / name), ("en", english, output / "en" / name)):
            css = (SUPPORT / "language.css").read_text()
            script = (SUPPORT / "language.js").read_text()
            document = document.replace("</head>", f"<style>{css}</style>\n</head>")
            document = document.replace("</body>", f"<script>{script}</script>\n</body>")
            destination.write_text(document)
    files = []
    for path in sorted(output.rglob("*.html")):
        files.append({"path": "frontend/public/explorer/" + path.relative_to(output).as_posix(),
                      "bytes": path.stat().st_size, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
    receipt = {"source_files": source_manifest, "files": files,
               "languages": ["zh-CN", "en"], "published": False}
    (output / "build-receipt.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(f"Built {len(files)} pages in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    build(args.source, args.output)
