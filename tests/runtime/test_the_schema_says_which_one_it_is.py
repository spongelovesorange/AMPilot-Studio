"""The database records which schema it is at, and refuses to be opened by older code.

The schema was built by CREATE TABLE IF NOT EXISTS on every startup, with three
`if column not in PRAGMA table_info` checks for the columns added since. That works and
says nothing: a database carried no version, so nothing could tell one that predates a
change from one that has had it, refuse to run old code against a newer database, or hold
a migration that is not "add a nullable column" -- no backfill, no index, no rename.

SQLite provides exactly one thing for this, PRAGMA user_version, and the rules that come
with it are the ones tested here: one migration per write transaction with the version
bump last, and never a swallowed migration error. Alembic was the alternative and would
bring SQLAlchemy into a codebase with no ORM, with documented SQLite downgrade failures --
a dropped table that the rollback does not restore.

Downgrades are deliberately absent. This database holds unpublished research; the recovery
path is the backup, not an automatic reversal that might drop a table on the way.
"""
import sqlite3

import pytest

from runtime import schema
from runtime.studio_store import StudioStore


def version_of(path):
    db = sqlite3.connect(path)
    try:
        return db.execute("PRAGMA user_version").fetchone()[0]
    finally:
        db.close()


def test_a_new_database_is_stamped_at_the_current_version(tmp_path):
    StudioStore(tmp_path / "new.sqlite")
    assert version_of(tmp_path / "new.sqlite") == schema.CURRENT_VERSION


def test_a_database_from_before_versioning_is_brought_up_without_losing_anything(tmp_path):
    """The databases this meets first are the ones that already have every column and a
    user_version of zero. Re-running the migrations over them has to be a no-op that
    stamps, not a conflict."""
    path = tmp_path / "existing.sqlite"
    store = StudioStore(path)
    thread = store.create_thread()["id"]
    store.submit(thread, "设计一批抗菌肽", "request-id", [])

    sqlite3.connect(path).execute("PRAGMA user_version = 0")    # as it was before this existed
    reopened = StudioStore(path)
    assert version_of(path) == schema.CURRENT_VERSION
    assert len(reopened.snapshot(thread)["messages"]) == 1


def test_a_newer_database_is_refused_rather_than_opened(tmp_path):
    """Old code reading a newer schema writes rows the newer code will not accept, into a
    researcher's saved work, without saying anything. Not starting is the better failure."""
    path = tmp_path / "newer.sqlite"
    StudioStore(path)
    db = sqlite3.connect(path)
    db.execute(f"PRAGMA user_version = {schema.CURRENT_VERSION + 3}")
    db.commit()
    db.close()
    with pytest.raises(schema.SchemaIsNewerThanThisCode) as raised:
        StudioStore(path)
    assert "restore the backup" in str(raised.value)


def test_a_failed_migration_leaves_the_version_where_it_was(tmp_path, monkeypatch):
    """The version bump is the last statement before the commit, so a half-applied
    migration cannot leave a version claiming it finished. The next start retries exactly
    that migration rather than the one after it."""
    path = tmp_path / "broken.sqlite"
    StudioStore(path)
    db = sqlite3.connect(path)
    db.execute("PRAGMA user_version = 1")
    db.commit()

    def explode(_db):
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(schema, "MIGRATIONS", [
        schema.MIGRATIONS[0], schema.Migration(2, "one that fails", explode)])
    monkeypatch.setattr(schema, "CURRENT_VERSION", 2)
    with pytest.raises(sqlite3.OperationalError):
        schema.migrate(db)
    assert db.execute("PRAGMA user_version").fetchone()[0] == 1
    db.close()


def test_a_failed_migration_is_not_swallowed(tmp_path, monkeypatch):
    """The alternative to a server that will not start is one running against a schema
    nobody can describe."""
    path = tmp_path / "loud.sqlite"
    StudioStore(path)

    def explode(_db):
        raise sqlite3.OperationalError("disk is full")

    monkeypatch.setattr(schema, "MIGRATIONS",
                        [*schema.MIGRATIONS, schema.Migration(99, "one that fails", explode)])
    monkeypatch.setattr(schema, "CURRENT_VERSION", 99)
    with pytest.raises(sqlite3.OperationalError):
        StudioStore(path)


def test_a_pragma_cannot_be_smuggled_into_a_migration():
    """A persistent mode cannot be set inside the transaction a migration runs in, so a
    PRAGMA in the schema script is a mistake that has to be caught where it is written."""
    with pytest.raises(ValueError, match="belongs in the connection"):
        list(schema.statements("PRAGMA journal_mode=WAL; CREATE TABLE t(a);"))


def test_every_migration_has_a_version_that_only_goes_up():
    """A repeated or out-of-order version silently skips a migration on some databases."""
    versions = [migration.version for migration in schema.MIGRATIONS]
    assert versions == sorted(set(versions)) == versions
    assert versions[0] == 1 and schema.CURRENT_VERSION == versions[-1]
    assert all(migration.describes for migration in schema.MIGRATIONS)


def test_the_connection_still_gets_the_modes_that_left_the_schema(tmp_path):
    """journal_mode moved out of the schema script into connection setup. It has to still
    be set, or a crash mid-write is no longer recoverable."""
    store = StudioStore(tmp_path / "modes.sqlite")
    with store.connect() as db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
        assert db.execute("PRAGMA foreign_keys").fetchone()[0] == 1
