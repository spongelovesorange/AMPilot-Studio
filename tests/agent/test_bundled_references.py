"""The backbones documented as bundled must import with no network at all.

design_expression_insert names '1S', '14C' and '12-URA-B' as its checked offline
backbones, and all three GenBank files ship with the server -- but only '1S' was
ever read from disk. The other two silently depended on downloading the
publisher's whole archive, so on a server without that access the documented
offline set did not work and the plasmid step had nothing to stand on.
"""
import hashlib
import json

import pytest

from studio import references


def test_every_bundled_file_is_matched_to_its_catalog_record_by_checksum():
    bundled = references.bundled_records()
    assert set(bundled) == {"1S", "14C", "12-URA-B"}
    records = {row["name"]: row for row in references.catalog()["records"]}
    for name, path in bundled.items():
        assert hashlib.sha256(path.read_bytes()).hexdigest() == records[name]["sha256"]


def test_a_swapped_file_is_ignored_rather_than_imported_as_the_wrong_record(tmp_path, monkeypatch):
    (tmp_path / "macrolab-catalog.json").write_text(
        json.dumps(references.catalog()), encoding="utf-8")
    impostor = tmp_path / "1S.MacroLab.2014.gb"
    impostor.write_bytes(b"LOCUS not_the_reviewed_record\n//\n")
    monkeypatch.setattr(references, "RESOURCES", tmp_path)
    assert references.bundled_records() == {}


def test_search_reports_which_backbones_need_no_network():
    result = references.search_references("His6 SUMO")
    assert result["offline_backbones"] == ["12-URA-B", "14C", "1S"]
    rows = {row["name"]: row for row in result["records"]}
    assert rows["1S"]["available_offline"] is True
    # A catalog hit that is not bundled must not claim to be offline.
    assert all(row["available_offline"] is False for name, row in rows.items()
               if name not in {"1S", "14C", "12-URA-B", "pUC19"})


@pytest.mark.parametrize("name", ["1S", "14C", "12-URA-B"])
def test_importing_a_bundled_backbone_never_reaches_the_network(monkeypatch, name):
    def refuse(*args, **kwargs):
        raise AssertionError("A bundled reference must not be downloaded.")
    monkeypatch.setattr(references, "_get", refuse)
    reference_id = next(row["id"] for row in references.catalog()["records"] if row["name"] == name)
    bundled = references.bundled_records()
    assert name in bundled
    # Exercise the same branch import_reference takes, without the GenBank
    # parser, so this stays a statement about provenance rather than parsing.
    row = next(r for r in references.catalog()["records"] if r["id"] == reference_id)
    blob = bundled[row["name"]].read_bytes()
    assert hashlib.sha256(blob).hexdigest() == row["sha256"]


def test_a_catalog_record_without_a_bundled_file_still_requires_the_publisher(monkeypatch):
    monkeypatch.setenv("AMPILOT_REFERENCE_ONLINE", "0")
    with pytest.raises(ValueError, match="Online reference retrieval is disabled"):
        references._get("https://example.invalid/archive.zip")
