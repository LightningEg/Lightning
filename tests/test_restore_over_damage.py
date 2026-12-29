"""A good backup restores over a database that is itself damaged: that is what the backup is for."""
from __future__ import annotations

import os

import pytest

from lightning.database.promotion import SqlitePromotionJournalStore
from lightning.runtime.session import ProfileError, ProfileSession
from tests.test_profile_session import PASSWORD, created


def _flip(path):
    with path.open("r+b") as handle:
        handle.seek(path.stat().st_size // 2)
        byte = handle.read(1)
        handle.seek(-1, os.SEEK_CUR)
        handle.write(bytes([byte[0] ^ 255]))


DAMAGE = {"one byte": _flip, "cut short": lambda path: os.truncate(path, path.stat().st_size // 2 // 4096 * 4096),
          "first page": lambda path: path.write_bytes(b"\x00" * 4096 + path.read_bytes()[4096:])}


def _damaged(tmp_path, damage):
    session, _ = created(tmp_path)
    live = session.paths.db_path
    session.container.settings.set("restore_marker", "in the backup")
    backup = session.container.backup_now()
    session.close()
    damage(live)
    return session, live, backup, live.read_bytes()


@pytest.mark.parametrize("damage", DAMAGE)
def test_a_good_backup_replaces_a_damaged_database_and_keeps_its_bytes(tmp_path, damage):
    session, live, backup, broken = _damaged(tmp_path, DAMAGE[damage])
    with pytest.raises(Exception):  # noqa: B017 - it does not open; the kind depends on the damage
        ProfileSession(session.root).unlock(str(live), PASSWORD)
    session.retry_at = 0.0
    session.restore_backup(str(live), str(backup), PASSWORD)
    for _ in range(2):   # the kept files are checked again at every unlock
        again = ProfileSession(session.root)
        again.unlock(str(live), PASSWORD)
        assert again.container.settings.get("restore_marker") == "in the backup"
        again.close()
    assert next(backup.parent.glob(".lightning-damaged-*.db")).read_bytes() == broken


def test_an_interrupted_restore_over_a_damaged_database_can_be_finished(tmp_path, monkeypatch):
    session, live, backup, _ = _damaged(tmp_path, _flip)
    original = SqlitePromotionJournalStore.prepare

    def fail_after(self, journal):
        original(self, journal)
        raise OSError("injected interruption")
    with monkeypatch.context() as patch:
        patch.setattr(SqlitePromotionJournalStore, "prepare", fail_after)
        with pytest.raises(ProfileError):
            session.restore_backup(str(live), str(backup), PASSWORD)
    again = ProfileSession(session.root)
    again.resume_interrupted_restore(str(live), PASSWORD)
    again.unlock(str(live), PASSWORD)
    assert again.container.settings.get("restore_marker") == "in the backup"
    again.close()


def test_a_damaged_kept_copy_is_still_noticed(tmp_path):
    session, live, backup, _ = _damaged(tmp_path, _flip)
    session.restore_backup(str(live), str(backup), PASSWORD)
    _flip(next(backup.parent.glob(".lightning-damaged-*.db")))
    with pytest.raises(ProfileError, match="retained restore backup"):
        ProfileSession(session.root).unlock(str(live), PASSWORD)
