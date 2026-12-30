# Bilingual knowledge-base export

Build from the five HTML files in a Chinese `AMPilot_KB` export:

```sh
python tools/build_bilingual_kb.py /path/to/AMPilot_KB /path/to/preview
python tools/verify_bilingual_kb.py /path/to/AMPilot_KB /path/to/preview
python -m http.server 8879 --bind 127.0.0.1 --directory /path/to/preview
```

The root contains the Chinese edition; `en/` contains the English edition.
Both editions are standalone HTML files, with embedded data and no translation
service dependency. The language switch keeps the current page and record hash.
Relative links keep trial-to-drug navigation in the same language. The home page
remembers a language choice when local storage is available. Use `?lang=zh` to
explicitly open the Chinese home page.

Translation targets are JSON strings in the second TSV column, preserving meaningful
spaces without trailing source-code whitespace.

`en.tsv` translates the interface, categories and descriptive labels;
`patents.en.tsv` contains display translations of non-English patent titles.
Patent identifiers and source links remain available for checking the originals.
The builder fails on untranslated Chinese/Japanese interface or data text, except
the source's excluded-record accession IDs, which are preserved as identifiers.
The verifier checks every decoded payload and all 48 literature detail chunks:
Chinese payload bytes, record counts, field names, numeric values, identifiers and
original English text must remain unchanged. Browser QA is also required for
layout, search, filters, details, language switching, clipboard and CSV behavior.

The supplied October 2026 export removes the old internal-system `iri` links from
243 retained and 48 excluded drug records; the other drug data match the previous
local export. Sequence and trial payloads are unchanged. Localized English text
is for display; build the backend catalog from the Chinese root sequence page.

## Release handoff

1. Validate a separate preview directory before replacing any deployed files.
2. Package all ten HTML files, retaining their full repository-relative paths:
   `frontend/public/explorer/...` and `frontend/public/explorer/en/...`.
   Do not flatten filenames: the two languages intentionally share basenames.
3. Create a new version of the existing Zenodo record and upload
   `ampilot-explorer.tar.gz`; retain the required model archive.
4. After publication, update the explorer file list in `ops/assets.json` from
   `build-receipt.json`, and use the new record's exact download URL. The pending
   build receipt is not a published asset manifest.
5. Verify a clean download and both languages before syncing code to the remotes
   and replacing the deployed explorer directory. Do not update accounts or user
   research data as part of this static knowledge-base release.

This tooling does not publish to Zenodo, push Git remotes, or change production.
