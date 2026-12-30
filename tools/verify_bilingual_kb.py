"""Verify a bilingual export against its original Chinese source, without a browser."""
from __future__ import annotations

import argparse
import base64
import gzip
import json
import re
from pathlib import Path

from build_bilingual_kb import CJK, NAMES, PAYLOAD


def payloads(document):
    for opening, content, _ in PAYLOAD.findall(document):
        if 'application/json' in opening:
            yield json.loads(content)
        else:
            for chunk in content.strip().splitlines():
                yield json.loads(gzip.decompress(base64.b64decode(chunk)))


def compare(source, english, path=""):
    assert type(source) is type(english), f"Type changed: {path}"
    if isinstance(source, dict):
        assert source.keys() == english.keys(), f"Fields changed: {path}"
        for key in source:
            compare(source[key], english[key], f"{path}/{key}")
    elif isinstance(source, list):
        assert len(source) == len(english), f"Record count changed: {path}"
        for index, (a, b) in enumerate(zip(source, english)):
            compare(a, b, f"{path}/{index}")
    elif isinstance(source, str):
        if path.endswith('/acc') or not CJK.search(source):
            assert source == english, f"Identifier or original English text changed: {path}"
        if not path.endswith('/acc'):
            assert not CJK.search(english), f"Untranslated text: {path}"
    else:
        assert source == english, f"Scientific value changed: {path}"


def verify(source, output):
    for name in NAMES:
        original = (source / name).read_text()
        chinese = (output / name).read_text()
        english = (output / 'en' / name).read_text()
        assert PAYLOAD.findall(original) == PAYLOAD.findall(chinese), f"Chinese data changed: {name}"
        a, b = list(payloads(original)), list(payloads(english))
        assert len(a) == len(b), f"Payload chunks changed: {name}"
        for index, (left, right) in enumerate(zip(a, b)):
            compare(left, right, f"{name}/chunk{index}")
        # Visible English markup and the original application scripts are translated;
        # the shared switch script contains both languages, selected at runtime.
        app = english.split('/* Embedded in every standalone page.')[0]
        assert not CJK.search(PAYLOAD.sub('', app)), f"Untranslated interface: {name}"
        for lang, document in (('', chinese), ('en', english)):
            for href in re.findall(r'href="([^"#]+\.html)(?:#[^"]*)?"', document):
                if '://' not in href:
                    assert (output / lang / href).is_file(), f"Broken local link: {lang}/{href}"
        print(f"PASS {name}: original Chinese data, numeric values, IDs, English text and local links")


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    verify(args.source, args.output)
