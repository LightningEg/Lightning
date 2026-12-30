"""The way back (3.3, owner 2026-12-29): records that do not open, after a broken update or damage, go back to a kept copy
with one button; the open profile goes back to an earlier day from Settings › Backups.

Going back is the ordinary restore (`restore.py`): what was there is kept, and shows in the list as "Before you went back"."""
from __future__ import annotations

import shutil
import tempfile
import time
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from lightning.database.backup import BackupFile, list_backups
from lightning.database.connection import Database
from lightning.database.migrator import inspect_schema

from .paths import ProfilePaths

HOLD_SECONDS = 15 * 60   # the proved key waits this long for the button, like a new profile's setup
TRIED = 8                # copies tried before the screen says that none opens


@dataclass(frozen=True)
class Copy:
    """One kept copy, as the screens name it."""
    name: str
    day: str     # yyyy-mm-dd here
    time: str    # HH:MM here, or "" when the file's own time says nothing (a folder that was moved)
    kind: str    # "" a day's copy, "update" just before an update, "back" just before going back, "file" before a file replaced them


@dataclass
class WayBack:
    """Records whose password was right and that do not open: the key waits for the person's one button."""
    db_path: str
    key: bytes
    reason: str            # "damaged", "update" or "" (it did not open, and neither says why)
    copy: Copy | None      # the newest copy that opens in this version, or None
    expires: float

    @property
    def waiting(self) -> bool:
        return time.monotonic() < self.expires


def _went_back(paths: ProfilePaths) -> str:
    """The restore records' text: they name the copies made just before going back."""
    text = []
    for record in paths.data_dir.glob(".lightning-restore-*.state"):
        try:
            text.append(record.read_text(encoding="utf-8")[:16384])
        except (OSError, UnicodeError):
            continue
    return "\n".join(text)


def _copy(entry: BackupFile, went_back: str) -> Copy:
    moment = datetime.fromtimestamp(entry.path.stat().st_mtime)
    named = date.fromisoformat(entry.date)   # the name's day is UTC
    known = abs((moment.date() - named).days) <= 1
    kind = "" if not entry.pre_upgrade else "file" if entry.replaced else "back" if entry.path.name in went_back else "update"
    return Copy(entry.path.name, moment.date().isoformat() if known else entry.date, moment.strftime("%H:%M") if known else "", kind)


def copies(paths: ProfilePaths, *, every: bool = False) -> list[Copy]:
    """What a person can go back to, newest first: each day's newest copy (or `every` one), and those made before a change."""
    went_back, days, found = _went_back(paths), set(), []
    entries = sorted(list_backups(paths.backups_dir, paths.db_path), key=lambda entry: entry.path.stat().st_mtime, reverse=True)
    for item in sorted((_copy(entry, went_back) for entry in entries), key=lambda item: item.day, reverse=True):   # stable
        if not item.kind:
            if item.day in days and not every:
                continue
            days.add(item.day)
        found.append(item)
    return found


def _opens(path: Path, paths: ProfilePaths, key: bytes) -> bool:
    """Whether this version opens the copy, upgrade included, tried on a private encrypted copy of it."""
    from lightning.bootstrap import build
    from lightning.database.staging import stage_database
    from .restore import EncryptedBackupRestorer
    with tempfile.TemporaryDirectory(prefix=".way-back-", dir=paths.data_dir, ignore_cleanup_errors=True) as folder:
        try:
            EncryptedBackupRestorer._verify_file(path, key)
            staged = stage_database(path, Path(folder), destination_key=key, source_key=key)
            build(staged.path, key=key, backup_dir=Path(folder) / "backups").db.close()
        except Exception:  # noqa: BLE001 - whatever stops it, this copy is no way back
            return False
    return True


def why(paths: ProfilePaths, key: bytes, error: BaseException) -> str | None:
    """Why the records did not open, or None when going back is no answer (a full disk, a newer Lightning's file)."""
    from .restore import EncryptedBackupRestorer
    text = str(error).lower()
    if isinstance(error, (OSError, MemoryError)) or "disk is full" in text or "disk i/o" in text or "newer or unknown" in text:
        return None
    try:
        if EncryptedBackupRestorer._live_is_damaged(paths.db_path, key):
            return "damaged"
        db = Database(paths.db_path, key=key, read_only=True)
        try:
            return "update" if inspect_schema(db).pending else ""
        finally:
            db.close()
    except Exception:  # noqa: BLE001 - a file that cannot even be read from the disk keeps the ordinary message
        return None


def find(paths: ProfilePaths, key: bytes, reason: str) -> WayBack:
    """The newest copy that opens. The caller holds the profile's lock."""
    for left in paths.data_dir.glob(".way-back-*"):   # a trial that was cut off
        if left.is_dir() and not left.is_symlink():
            shutil.rmtree(left, ignore_errors=True)
    best = next((item for item in copies(paths, every=True)[:TRIED] if _opens(paths.backups_dir / item.name, paths, key)), None)
    return WayBack(str(paths.db_path), key, reason, best, time.monotonic() + HOLD_SECONDS)
