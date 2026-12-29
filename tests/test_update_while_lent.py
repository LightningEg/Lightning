"""A Lightning update that changes the database, while two devices share one profile: nobody is locked out (the
2.5.0 to 3.2.0 update refused the phone's lent ledger, the PC's borrowed copy and a second editing device).

The update is played by one more migration, so this keeps testing the next real one."""
from __future__ import annotations

import os
import shutil
from types import SimpleNamespace

import pytest

from lightning.database import migrator
from lightning.database.connection import Database
from lightning.sync import service
from lightning.sync.journal.upgrades import upgrade_profile
from test_journal_finance import devices, groups  # noqa: F401
from test_profile_app import PASSWORD
from test_two_devices import borrow, mohab, moved  # noqa: F401


@pytest.fixture
def update(monkeypatch, tmp_path):
    def install():
        folder = tmp_path / "next-migrations"
        shutil.copytree(migrator.MIGRATIONS_DIR, folder)
        new = migrator.BUNDLED_LATEST_VERSION + 1
        (folder / f"{new:04d}_next_release.sql").write_text("CREATE TABLE next_release(id INTEGER PRIMARY KEY);")
        monkeypatch.setattr(migrator, "MIGRATIONS_DIR", folder)
        for module in (migrator, service):
            monkeypatch.setattr(module, "BUNDLED_LATEST_VERSION", new)
        return new
    return install


def lent_overnight(phone, pc):
    moved(phone, pc)
    borrow(pc)
    pc.spend("Wallet", "2026-10-05", "Carrefour", "300")
    phone.away()
    pc.close_app()   # not handed back: sealed on the PC


def test_a_lent_phone_opens_after_an_update_and_takes_the_pcs_changes_back(mohab, update):
    phone, pc = mohab
    lent_overnight(phone, pc)
    live = next(phone.app.session.root.glob("*/*.db"))
    before = live.read_bytes()
    new = update()

    phone.restart()
    assert phone.unlock().path == "/"
    assert phone.b.open("/").shows("Lent to Office PC") and phone.owns() == "650"
    assert live.read_bytes() == before   # read from an upgraded copy; the lent ledger itself waits
    phone.back()

    pc.restart()
    home = borrow(pc)   # the PC's copy from before the update goes home by itself
    assert home.shows("Mohab is home on My phone")
    phone.wait_while_checking()
    assert phone.owns() == "350" and "Carrefour" in phone.register("Wallet")
    assert phone.client.portal.call(phone.app.session.container.db.scalar, "SELECT max(version) FROM schema_migrations") == new
    assert not list(live.parent.glob(".*.reading.db"))
    assert list((live.parent / "backups").glob("*_upgrade_*.db"))
    phone.spend("Wallet", "2026-10-06", "Kiosk", "15")

    assert borrow(pc).path == "/" and pc.owns() == "335"
    pc.spend("Wallet", "2026-10-07", "Cafe", "35")
    pc.b.go("Profiles & lock")
    assert pc.b.submit({}, button="Hand back").shows("back on My phone")
    assert phone.owns() == "300"


def test_an_updated_pc_reads_its_copy_until_the_phone_is_back(mohab, update):
    phone, pc = mohab
    lent_overnight(phone, pc)
    update()
    pc.restart()
    assert borrow(pc).shows("This copy is read only until it does")
    assert pc.owns() == "350"
    pc.b.open("/profiles")
    pc.close_app()
    phone.restart()
    phone.unlock()
    phone.back()
    pc.restart()
    assert borrow(pc).shows("Mohab is home on My phone")
    phone.wait_while_checking()
    assert phone.owns() == "350"


def test_the_phone_can_still_take_its_records_back_after_an_update(mohab, update):
    phone, pc = mohab
    lent_overnight(phone, pc)
    update()
    phone.restart()
    phone.unlock()
    phone.b.open("/profiles/devices")
    phone.b.submit({"confirm": "yes"}, action="take-back")
    phone.spend("Wallet", "2026-10-06", "Kiosk", "15")
    assert phone.owns() == "635"


def test_a_second_editing_device_upgrades_and_keeps_its_unsent_edits(devices, update, tmp_path):  # noqa: F811
    home, pc = devices
    pc.save(groups(pc))
    kept = pc.store.fingerprint()
    paths = []
    for name, device in (("home", home), ("pc", pc)):
        path, key = device.store.db.path, device.store.db.copy_key()
        device.store.db.close()
        paths.append((SimpleNamespace(db_path=path, backups_dir=tmp_path / f"{name}-backups"), key))
    new = update()
    assert upgrade_profile(*paths[0]) is not None   # the home publishes its checkpoint next
    assert upgrade_profile(*paths[1]) is None
    db = Database(paths[1][0].db_path, key=paths[1][1], read_only=True)
    try:
        assert db.scalar("SELECT max(version) FROM schema_migrations") == new
        assert db.scalar("SELECT COUNT(*) FROM journal_local WHERE name IN ('upgrade_barrier', 'upgraded_replica_87')") == 0
        assert db.scalar("SELECT COUNT(*) FROM journal_outbox") >= 1
        from lightning.sync.journal.effects import Replicator
        import json
        profile = json.loads(db.scalar("SELECT config FROM journal_meta WHERE id=1"))["profile"]
        assert Replicator(db, profile).fingerprint(cached=False) == kept
    finally:
        db.close()
    assert os.listdir(paths[1][0].backups_dir)
