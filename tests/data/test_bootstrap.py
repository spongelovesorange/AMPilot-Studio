import json
import importlib.util
from pathlib import Path

import pytest

from amp.datahub.repository import AMPDataRepository
from amp.datahub.saved_sources import ingest_saved_sources


def test_offline_bootstrap_keeps_source_identity_and_is_repeatable(tmp_path, monkeypatch):
    monkeypatch.setattr("requests.get", lambda *a, **kw: pytest.fail("Offline bootstrap used the network"))
    source = tmp_path / "PhytAMP" / "phytamp_records.jsonl"
    source.parent.mkdir()
    row = {"sequence": "ACDEFGHIK", "source_id": "fixture-1", "name": "Import fixture",
           "source_url": "https://example.org/fixture", "license": "fixture-only"}
    source.write_text(json.dumps(row) + "\n")
    repo = AMPDataRepository(tmp_path / "index.sqlite")
    first = ingest_saved_sources(repo, root=tmp_path)
    assert next(r for r in first if r["source_id"] == "phytamp")["records_imported"] == 1
    assert first[0]["missing_files"]
    ingest_saved_sources(repo, root=tmp_path)
    assert repo.count_records() == 1
    with repo.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM source_attributions").fetchone()[0] == 1
    assert json.loads(source.read_text()) == row


def test_bootstrap_honors_a_total_record_limit_and_rejects_corrupt_inputs(tmp_path):
    source = tmp_path / "CAMP_R4" / "camp_r4_sequences.jsonl"
    source.parent.mkdir()
    row = {"sequence": "ACDEFGHIK", "source_id": "fixture-1"}
    source.write_text(json.dumps(row) + "\ninvalid JSON\n")
    repo = AMPDataRepository(tmp_path / "index.sqlite")
    assert ingest_saved_sources(repo, root=tmp_path, max_records=0) == []
    assert ingest_saved_sources(repo, root=tmp_path, max_records=1)[0]["records_seen"] == 1
    with pytest.raises(ValueError, match="line 2"):
        ingest_saved_sources(repo, root=tmp_path)


def test_initialization_does_not_replace_existing_research_libraries(tmp_path, monkeypatch, capsys):
    script = Path(__file__).resolve().parents[2] / "tools/scripts/prepare_data.py"
    spec = importlib.util.spec_from_file_location("prepare_data_cli_test", script)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setenv("AEGIS_RUNTIME_ROOT", str(tmp_path))
    sentinel = tmp_path / "knowledge" / "research-notes.json"
    sentinel.parent.mkdir()
    sentinel.write_text('{"preserve": "reviewed evidence"}')
    monkeypatch.setattr(cli, "prepare_all_data", lambda **kw: pytest.fail("Existing research would be overwritten"))
    monkeypatch.setattr(cli, "prepare_amp_database", lambda **kw: {"index_reused": True})
    monkeypatch.setattr("sys.argv", [str(script)])
    cli.main()
    assert json.loads(capsys.readouterr().out)["status"] == "existing_libraries_preserved"
    assert sentinel.read_text() == '{"preserve": "reviewed evidence"}'
