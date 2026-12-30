"""A rebuilt AMP catalogue has to prove it came from the committed payload.

catalog.sqlite is 88 MiB, gitignored as a *.sqlite and published nowhere -- so eighteen
tests over reference peptides, organism models and known clinical failures could only run
on a machine that happened to have it. They skipped on every CI runner.

They do not have to. The catalogue is built from AMPilot_Explorer.html, which IS
published, by tools/import_explorer_catalog.py in this repository. What stopped the
pipeline building its own was that two builds of the same payload produced different
bytes: the targets rows were inserted in the iteration order of a set of strings, which
Python randomises per process. ExplorerCatalog refuses a file whose sha256 does not match
the manifest -- correctly, since a silently different catalogue is different science --
so an unreproducible build could not be verified by anyone who had not run it.

This is the guard on that. It is cheap: it rebuilds nothing, and asserts on the one
property that made the rebuild unverifiable.
"""
import ast
import pathlib

import pytest

IMPORTER = pathlib.Path(__file__).resolve().parents[2] / "tools" / "import_explorer_catalog.py"


def inserts_into(table):
    """Every expression handed to an INSERT into `table`, read from the source.

    Read rather than run, because running it needs the 9 MiB explorer payload and two
    builds of an 88 MiB database to compare -- minutes, for a property the source states.
    """
    tree = ast.parse(IMPORTER.read_text())
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        sql = node.args[0]
        if isinstance(sql, ast.Constant) and isinstance(sql.value, str) \
                and f"INSERT INTO {table}" in sql.value and len(node.args) > 1:
            found.append(node.args[1])
    return found


def test_the_rows_whose_order_is_a_set_are_sorted_before_they_are_written():
    written = inserts_into("targets")
    assert written, "the importer no longer inserts into targets under that name"
    for expression in written:
        source = ast.unparse(expression)
        if "set(" not in source:
            continue
        assert "sorted(" in source, (
            "a set of strings iterates in a different order on every run, so this insert "
            f"makes the catalogue's bytes unreproducible and its pinned sha256 unverifiable: {source}")


def test_a_rebuild_must_match_the_committed_manifest_on_what_the_payload_decides():
    """catalog_sha256 cannot carry this: the bytes differ between machines, and a rebuild
    rewrites the manifest that holds it. What the payload decides does not differ."""
    source = IMPORTER.read_text()
    assert "moved = {'catalog_sha256', 'source_name', 'source_sha256'}" in source, \
        "only the file's own digest and which copy of the explorer it came from may move"
    assert "previous.get(k) != v" in source
    assert "destination.unlink(missing_ok=True)" in source, \
        'a build that does not match must not leave a catalogue behind'


def test_the_mismatch_is_refused_and_nothing_is_written(tmp_path):
    """Run it: a committed manifest describing a different payload stops the build."""
    import json
    import subprocess
    import sys
    explorer = IMPORTER.parents[1] / "frontend" / "public" / "explorer" / "AMPilot_Explorer.html"
    committed = IMPORTER.parents[1] / "data" / "amp_database" / "explorer" / "catalog.manifest.json"
    if not (explorer.exists() and committed.exists()):
        pytest.skip("the explorer export is not fetched -- run: python ops/fetch_assets.py explorer")
    manifest = json.loads(committed.read_text())
    manifest["payload_sha256"] = "0" * 64
    destination = tmp_path / "catalog.sqlite"
    destination.with_suffix(".manifest.json").write_text(json.dumps(manifest, ensure_ascii=False))

    done = subprocess.run([sys.executable, str(IMPORTER), str(explorer), str(destination)],
                          capture_output=True, text=True)
    assert done.returncode != 0
    assert "payload_sha256" in done.stderr
    assert not destination.exists(), 'a refused build must not leave a catalogue behind'


def test_the_catalogue_on_disk_matches_what_its_manifest_pins(amp_catalog):
    """And the file this checkout actually reads is the one the manifest describes."""
    import hashlib
    import json
    manifest = json.loads(amp_catalog.with_suffix(".manifest.json").read_text())
    digest = hashlib.sha256()
    with amp_catalog.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    assert digest.hexdigest() == manifest["catalog_sha256"]
    assert manifest["source_name"] == "AMPilot_Explorer.html", \
        "the source has to be the published explorer, or nobody else can rebuild this"
