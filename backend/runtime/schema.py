"""Versioned schema migrations, the way SQLite itself provides for.

The schema was built by CREATE TABLE IF NOT EXISTS on every startup, with three
`if column not in PRAGMA table_info` checks tacked on for the columns added since. That
works and says nothing: a database carries no record of which schema it is at, so nothing
can tell a database that predates a change from one that has had it, refuse to run old code
against a newer database, or hold anything but "add a nullable column" -- no backfill, no
index, no rename.

SQLite has exactly one built-in tool for this and it is PRAGMA user_version: a 32-bit
integer the database stores and SQLite never interprets. The rules that go with it are the
ones observed here:

  * one migration per write transaction, so a failure rolls back both the change and the
    version, and the next start retries that migration rather than the one after it. The
    bump goes last inside the transaction as well -- not because the rollback needs it,
    but because the day a migration has to do something SQLite will not roll back is the
    day a version committed in front of it becomes a lie;
  * never swallow a migration error and start anyway, because the alternative to a server
    that will not start is a server running against a schema nobody can describe.

Alembic was the other candidate and is not used. It would bring SQLAlchemy into a codebase
with no ORM, and its SQLite downgrades have documented failures -- a dropped table is not
restored by the rollback. For a single-file embedded database that ships with the
application, user_version is the smaller and safer thing.

Downgrades are deliberately absent. This database holds a researcher's unpublished work;
the recovery path for a bad migration is the backup in ops/backup_runtime.py, not an
automatic reversal that might drop a table on the way.
"""
from __future__ import annotations

import sqlite3
from typing import Callable, List, NamedTuple


class Migration(NamedTuple):
    version: int
    describes: str
    apply: Callable[[sqlite3.Connection], None]


def _initial(db: sqlite3.Connection) -> None:
    """The schema as it stood when versioning started.

    Left as CREATE TABLE IF NOT EXISTS so that stamping an existing database is a no-op
    rather than a conflict: the databases this runs against first are ones that already
    have these tables.

    Executed statement by statement rather than with executescript, which issues its own
    COMMIT before it starts and so would end the transaction this is supposed to run in --
    leaving a version bump that could be committed without the tables it claims.
    """
    for statement in statements(_INITIAL_SQL):
        db.execute(statement)


def statements(sql: str):
    """The individual statements of a schema script.

    Split on the semicolon, which is safe for this script and only this script: it is
    CREATE TABLE, CREATE INDEX and CREATE VIRTUAL TABLE, with no string literal and no
    trigger body to hide one in. A checked assumption rather than a general SQL parser.
    """
    for part in sql.split(";"):
        statement = part.strip()
        if not statement:
            continue
        if statement.upper().startswith("PRAGMA"):
            # A PRAGMA that sets a persistent mode cannot run inside a transaction, and does
            # not belong in a migration anyway: it is connection setup.
            raise ValueError("A PRAGMA belongs in the connection, not in a migration: " + statement)
        yield statement


def _column(db: sqlite3.Connection, table: str, column: str, declaration: str) -> None:
    if column not in {row[1] for row in db.execute(f"PRAGMA table_info({table})")}:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {declaration}")


MIGRATIONS: List[Migration] = [
    Migration(1, "the schema as it stood when versioning started", _initial),
    Migration(2, "threads keep a trash timestamp",
              lambda db: _column(db, "threads", "trashed_at", "TEXT")),
    Migration(3, "a task records the model it ran on",
              lambda db: _column(db, "tasks", "model", "TEXT NOT NULL DEFAULT ''")),
    Migration(4, "a task records the reasoning effort it was given",
              lambda db: _column(db, "tasks", "reasoning_effort", "TEXT")),
    # Migration 3 says "the model it ran on" and records the model it was ASKED to run
    # on, which is a different fact the moment a saturated pool sends the call
    # elsewhere: a turn requested on gpt-5.4-mini was answered by claude-haiku-5-5
    # while the message label went on naming the request. Both facts are kept.
    Migration(5, "a task records which models actually answered",
              lambda db: _column(db, "tasks", "answered_by", "TEXT NOT NULL DEFAULT ''")),
    Migration(6, "retryable cleanup after explicit research removal",
              lambda db: db.execute("CREATE TABLE IF NOT EXISTS purge_jobs (thread_id TEXT PRIMARY KEY, created TEXT NOT NULL)")),
]

CURRENT_VERSION = MIGRATIONS[-1].version

_INITIAL_SQL = ""  # set by studio_store, which owns the statements


def register_initial_sql(sql: str) -> None:
    """The table definitions live beside the store that uses them; this runs them."""
    global _INITIAL_SQL
    _INITIAL_SQL = sql


def version(db: sqlite3.Connection) -> int:
    return int(db.execute("PRAGMA user_version").fetchone()[0])


class SchemaIsNewerThanThisCode(RuntimeError):
    """The database was written by a later version of AMPilot.

    Raised rather than opened, because the alternative is old code reading a schema it does
    not know and writing rows that the newer code will not accept -- silently, into a
    researcher's saved work.
    """


def migrate(db: sqlite3.Connection) -> int:
    """Bring this database up to CURRENT_VERSION, one transaction per migration."""
    at = version(db)
    if at > CURRENT_VERSION:
        raise SchemaIsNewerThanThisCode(
            f"This database is at schema version {at} and this build knows {CURRENT_VERSION}. "
            "It was written by a newer AMPilot. Run the newer build, or restore the backup "
            "taken before that upgrade; do not open it with this one.")
    for migration in MIGRATIONS:
        if migration.version <= at:
            continue
        # One transaction each. The rollback is what makes a failed migration leave the
        # version where it was, so the next start retries exactly it rather than the one
        # after; the bump goes last regardless, because a migration that ever has to do
        # something SQLite will not roll back should not have a committed version in front
        # of it.
        db.execute("BEGIN IMMEDIATE")
        try:
            migration.apply(db)
            db.execute(f"PRAGMA user_version = {migration.version}")
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return version(db)
