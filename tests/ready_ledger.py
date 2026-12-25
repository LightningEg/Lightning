"""New test ledgers start from one migrated copy instead of replaying every migration (the suite makes thousands).

Replaying about a hundred migrations took 0.3 of the 0.4 seconds each new ledger needs, half the time of the UI tests.
Each test process now runs the real `migrate` once, keeps the result, and copies it into every new, empty ledger that
`lightning.bootstrap.build` opens. Everything else still runs the real code: a ledger that already holds something, a
test with migration files of its own, a direct call to `migrator.migrate`, and the seed that follows.
tests/test_ready_ledger.py holds the copy equal to a real migration, plain and encrypted.
"""
from __future__ import annotations

import atexit
import shutil
import tempfile
import threading
from pathlib import Path

from lightning.database import migrator
from lightning.database.connection import Database

_lock = threading.Lock()
_ready: tuple[Database, list[str]] | None = None


def _ready_ledger() -> tuple[Database, list[str]]:
    global _ready
    if _ready is None:
        folder = Path(tempfile.mkdtemp(prefix="lightning-ready-"))
        atexit.register(shutil.rmtree, folder, ignore_errors=True)
        db = Database(folder / "ready.db")
        applied = migrator.migrate(db)
        db.close()
        _ready = db, applied
    return _ready


def migrate(db: Database) -> list[str]:
    """`migrator.migrate`, with a new and empty ledger filled from the ready copy."""
    if migrator.MIGRATIONS_DIR != migrator._BUNDLED_MIGRATIONS_DIR or db.scalar("SELECT count(*) FROM sqlite_master"):
        return migrator.migrate(db)
    with _lock:
        ready, applied = _ready_ledger()
    if db.encrypted:
        # Pages cannot be copied into an encrypted file; SQLCipher's own export writes them through the key.
        db.conn.execute("ATTACH DATABASE ? AS ready KEY ''", (ready.path,))
        try:
            with db.transaction():
                db.conn.execute("SELECT sqlcipher_export('main', 'ready')").fetchone()
        finally:
            db.conn.execute("DETACH DATABASE ready")
        # The export writes views and triggers straight into the schema table, which only a new connection reads.
        db.conn.close()
        db._local.conn = None
    else:
        source = db.driver.connect(ready.path)
        try:
            source.backup(db.conn)
        finally:
            source.close()
    return list(applied)
