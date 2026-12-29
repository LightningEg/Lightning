"""Offline duplication through lost acknowledgements, local faults and a killed writer."""
import json
import subprocess
import sys

import pytest

from lightning.database.connection import Database
from lightning.runtime import pc_copy
from lightning.runtime.paths import discover_profiles
from lightning.sync.copies import profile_id_of
from lightning.sync.service import LinkDown

from test_sync_lend import FIXTURE, KEY, Pair, counterparties

DOCUMENT = json.loads((FIXTURE / "keys.json").read_text())


@pytest.mark.parametrize("phase", ["fetched", "grant reply lost", "editing", "sealed", "return reply lost", "returned"])
def test_offline_copy_at_each_transfer_phase(tmp_path, phase):
    pair = Pair(tmp_path)
    pair.pc.fetch(pair.link, KEY)
    if phase == "grant reply lost":
        pair.link.drop_reply = True
        with pytest.raises(LinkDown):
            pair.pc.borrow(pair.link, KEY)
    elif phase != "fetched":
        pair.pc.borrow(pair.link, KEY)
        pair.pc_edit()
        if phase == "sealed":
            pair.pc.seal()
        if phase == "returned":
            pair.pc.hand_back(pair.link)
        if phase == "return reply lost":
            pair.link.drop_reply = True
            with pytest.raises(LinkDown):
                pair.pc.hand_back(pair.link)
    pair.link.down = True
    before = pair.pc.model.to_record()
    root = tmp_path / "profiles"
    saved = pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    assert discover_profiles(root)[0].db_path == saved.db_path
    assert ("PC" in counterparties(saved.db_path)) == (phase not in ("fetched", "grant reply lost"))
    db = Database(saved.db_path, key=KEY)
    try:
        assert profile_id_of(db) != pair.pc.model.profile_id
        db.execute("UPDATE transactions SET counterparty='Separate'")
    finally:
        db.close()
    assert pair.pc.model.to_record() == before
    assert json.loads(saved.keys_path.read_text()) == json.loads((saved.backups_dir / "keys.json").read_text()) == DOCUMENT
    phone = Database(pair.live, key=KEY, read_only=True)
    try:
        assert not phone.scalar("SELECT count(*) FROM transactions WHERE counterparty='Separate'")
    finally:
        phone.close()


@pytest.mark.parametrize("fault", ["missing", "truncated", "disk full", "process killed"])
def test_failed_copy_never_publishes_a_partial_profile(tmp_path, monkeypatch, fault):
    pair = Pair(tmp_path)
    checkpoint = pair.pc.fetch(pair.link, KEY)
    source = pair.pc.paths.prefetch_dir / f"{checkpoint.checkpoint_id}.db"
    original = source.read_bytes()
    root = tmp_path / "profiles"
    if fault == "process killed":
        script = """
import json, os, sys
from pathlib import Path
from lightning.runtime import pc_copy
from lightning.runtime.paths import borrowed_profile
from lightning.sync.service import BorrowerNode
from lightning.security.keys import unwrap_key
from lightning.runtime.roundtrip import PASSWORD
slots = json.loads(Path(sys.argv[4]).read_text())
node = BorrowerNode(borrowed_profile(sys.argv[1], root=Path(sys.argv[2])))
pc_copy.publish_keys = lambda *a, **kw: os._exit(71)
pc_copy.duplicate(node, 'Budget', Path(sys.argv[3]), unwrap_key(slots, PASSWORD), slots)
"""
        run = subprocess.run([sys.executable, "-c", script, pair.pc.model.profile_id,
                              str(pair.pc.paths.data_dir.parent.parent), str(root), str(FIXTURE / "keys.json")])
        assert run.returncode == 71
    else:
        with monkeypatch.context() as m:
            if fault == "missing":
                source.unlink()
            elif fault == "truncated":
                source.write_bytes(original[:100])
            else:
                def no_space(*args, **kwargs):
                    raise OSError("disk full")
                m.setattr(pc_copy, "publish_keys", no_space)
            with pytest.raises((pc_copy.ProfileError, OSError)):
                pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    assert not discover_profiles(root)
    if fault in ("missing", "truncated"):
        source.write_bytes(original)
    assert source.read_bytes() == original
    assert pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT).db_path.is_file()


def test_pc_upgrade_migrates_only_the_separate_copy(tmp_path, monkeypatch):
    import shutil
    from lightning.database import migrator
    from lightning.runtime.session import ProfileSession

    pair = Pair(tmp_path)
    pair.pc.fetch(pair.link, KEY)
    pair.pc.borrow(pair.link, KEY)
    pair.pc_edit()
    before = pair.pc.paths.working_path.read_bytes()
    migrations = tmp_path / "upgraded"
    shutil.copytree(migrator.MIGRATIONS_DIR, migrations)
    next_version = migrator.BUNDLED_LATEST_VERSION + 1
    (migrations / f"{next_version:04d}_upgrade_probe.sql").write_text("CREATE TABLE upgrade_probe(id INTEGER);")
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", migrations)
    monkeypatch.setattr(migrator, "BUNDLED_LATEST_VERSION", next_version)
    root = tmp_path / "profiles"
    session = ProfileSession(root)
    session.open_borrowed(pair.pc, KEY, name="Budget", writable=True)
    assert not session.role.writable and session.container.db.has_table("upgrade_probe")  # read from an upgraded copy
    session.close()
    saved = pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    assert pair.pc.paths.working_path.read_bytes() == before
    db = Database(saved.db_path, key=KEY, read_only=True)
    try:
        assert db.has_table("upgrade_probe") and "PC" in counterparties(saved.db_path)
    finally:
        db.close()



def test_missing_prefetch_does_not_lend_the_phone_and_fetch_can_retry(tmp_path):
    from lightning.sync.copies import CopyRejected
    from lightning.sync.state import HomeState

    pair = Pair(tmp_path)
    checkpoint = pair.pc.fetch(pair.link, KEY)
    (pair.pc.paths.prefetch_dir / f"{checkpoint.checkpoint_id}.db").unlink()
    with pytest.raises(CopyRejected, match="missing or damaged"):
        pair.pc.borrow(pair.link, KEY)
    assert pair.home.model.state == HomeState.AT_HOME
    pair.pc.fetch(pair.link, KEY)
    pair.pc.borrow(pair.link, KEY)
    assert pair.pc.writable


def test_committed_wal_edits_are_copied_and_never_handed_back_incomplete(tmp_path):
    from lightning.sync.state import ProtocolError

    pair = Pair(tmp_path)
    pair.pc.fetch(pair.link, KEY)
    pair.pc.borrow(pair.link, KEY)
    writer = Database(pair.pc.paths.working_path, key=KEY)
    try:
        assert writer.scalar("PRAGMA journal_mode=WAL") == "wal"
        writer.execute("UPDATE transactions SET counterparty='PC' WHERE id=(SELECT min(id) FROM transactions)")
        with pytest.raises(ProtocolError, match="before handing it back"):
            pair.pc.hand_back(pair.link)
        saved = pc_copy.duplicate(pair.pc, "Budget", tmp_path / "profiles", KEY, DOCUMENT)
        assert "PC" in counterparties(saved.db_path)
        assert "PC" not in counterparties(pair.live)
    finally:
        writer.close()
    pair.pc.hand_back(pair.link, KEY)
    assert "PC" in counterparties(pair.live)


def test_offline_after_moving_to_phone_or_pairing_without_a_download(tmp_path):
    import shutil

    pair = Pair(tmp_path)
    root = tmp_path / "profiles"
    with pytest.raises(pc_copy.ProfileError, match="No complete local copy"):
        pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    moved = root / "Budget"
    moved.mkdir()
    shutil.copyfile(pair.live, moved / "Budget.moved-to-phone.db")
    first = pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    second = pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    assert first.profile.name != second.profile.name
    assert len(discover_profiles(root)) == 2


def test_a_newer_schema_is_refused_without_changing_the_working_ledger(tmp_path):
    pair = Pair(tmp_path)
    pair.pc.fetch(pair.link, KEY)
    pair.pc.borrow(pair.link, KEY)
    source = Database(pair.pc.paths.working_path, key=KEY)
    try:
        source.execute("INSERT INTO schema_migrations VALUES(9999,'future','APPLIED','2026-12-05')")
    finally:
        source.close()
    before = pair.pc.paths.working_path.read_bytes()
    root = tmp_path / "profiles"
    with pytest.raises(ValueError, match="newer or unknown"):
        pc_copy.duplicate(pair.pc, "Budget", root, KEY, DOCUMENT)
    assert not discover_profiles(root)
    assert pair.pc.paths.working_path.read_bytes() == before


def test_restart_rebuilds_a_truncated_return_checkpoint_before_accepting(tmp_path):
    from lightning.sync.copies import sha256_file
    from lightning.sync.service import derived_id

    pair = Pair(tmp_path)
    pair.pc.fetch(pair.link, KEY)
    pair.pc.borrow(pair.link, KEY)
    pair.pc_edit()
    pair.bridge.unlocked = False
    receipt = pair.pc.hand_back(pair.link, KEY)
    checkpoint_id = derived_id("accepted", receipt.return_id)
    checkpoint = pair.home.checkpoints / f"{checkpoint_id}.db"
    checkpoint.write_bytes(b"interrupted checkpoint")
    pair.bridge.unlocked = True
    pair.home.recover()
    assert sha256_file(checkpoint) == receipt.candidate_sha256
    assert "PC" in counterparties(pair.live)
    pair.pc.check_return(pair.link)
    pair.pc.fetch(pair.link, KEY)
