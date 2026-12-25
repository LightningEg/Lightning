"""The ready copy that new test ledgers start from (tests/ready_ledger.py) is what the real migrations make."""
import re

import pytest

import ready_ledger
from lightning import bootstrap
from lightning.database import migrator
from lightning.database.connection import Database

KEY = bytes(range(32))
CLOCK = re.compile(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}[^']*")  # when a migration ran, not what it made


def _contents(db):
    schema = [tuple(row) for row in db.conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master ORDER BY type, name")]
    tables = [name for kind, name, _, sql in schema if kind in ("table", "view") and sql]  # a view must open too
    rows = {}
    for table in tables:
        rows[table] = sorted(CLOCK.sub("<clock>", repr(tuple(row))) for row in db.conn.execute(f'SELECT * FROM "{table}"'))
    return schema, rows, db.scalar("PRAGMA user_version"), db.scalar("PRAGMA application_id"), db.scalar("PRAGMA journal_mode")


def test_every_test_ledger_opens_through_the_ready_copy():
    assert bootstrap.migrate is ready_ledger.migrate


@pytest.mark.parametrize("key", [None, KEY], ids=["plain", "encrypted"])
def test_the_ready_copy_is_what_the_migrations_make(tmp_path, key):
    if key:
        pytest.importorskip("sqlcipher3")
    real, copy = Database(tmp_path / "real.db", key=key), Database(tmp_path / "copy.db", key=key)
    try:
        assert ready_ledger.migrate(copy) == migrator.migrate(real)
        assert _contents(copy) == _contents(real)
        assert copy.scalar("PRAGMA integrity_check") == "ok"
        assert copy.scalar("PRAGMA foreign_keys") == 1
        assert ready_ledger.migrate(copy) == []  # a ledger that holds something goes through the real one
    finally:
        real.close()
        copy.close()


def test_a_test_with_its_own_migrations_runs_them(tmp_path, monkeypatch):
    own = tmp_path / "migrations"
    own.mkdir()
    (own / "0001_first.sql").write_text("CREATE TABLE only_this(id INTEGER PRIMARY KEY);", encoding="utf-8")
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", own)
    db = Database(tmp_path / "own.db")
    try:
        assert ready_ledger.migrate(db) == ["0001_first (APPLIED)"]
        assert db.scalar("SELECT count(*) FROM sqlite_master WHERE name='only_this'") == 1
    finally:
        db.close()
