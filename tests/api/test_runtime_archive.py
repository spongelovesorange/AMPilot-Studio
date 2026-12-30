import io
import sqlite3
import tarfile
import pytest
from tools.runtime_archive import backup, restore, inventory


def test_runtime_roundtrip_preserves_sqlite_and_attachments(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    with sqlite3.connect(source / 'studio.sqlite') as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE evidence (value TEXT)')
        db.execute("INSERT INTO evidence VALUES ('synthetic restoration probe')")
    (source / 'attachment.txt').write_text('synthetic attachment')
    archive = tmp_path / 'backup.tar.gz'
    receipt = backup(source, archive)
    restored = tmp_path / 'restored'
    assert restore(restored, archive)['sqlite_integrity'] == 'passed'
    assert inventory(source) == inventory(restored)
    assert receipt['files'] == len(inventory(source))
    with sqlite3.connect(restored / 'studio.sqlite') as recovered:
        assert recovered.execute('SELECT value FROM evidence').fetchone()[0] == 'synthetic restoration probe'
    with pytest.raises(ValueError, match='empty'):
        restore(restored, archive)


def test_restore_rejects_traversal_before_writing(tmp_path):
    archive = tmp_path / 'bad.tar.gz'
    with tarfile.open(archive, 'w:gz') as tar:
        item = tarfile.TarInfo('../escape')
        item.size = 1
        tar.addfile(item, io.BytesIO(b'x'))
    with pytest.raises(ValueError, match='Unsafe'):
        restore(tmp_path / 'restored', archive)
    assert not (tmp_path / 'escape').exists()


def test_backup_rejects_symlinks(tmp_path):
    source = tmp_path / 'source'
    source.mkdir()
    (source / 'link').symlink_to(tmp_path)
    with pytest.raises(ValueError, match='symlinks'):
        backup(source, tmp_path / 'backup.tar.gz')
