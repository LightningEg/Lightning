"""Recently removed (NF-4O): a profile taken off this device's list waits 30 days here, whole, before it is deleted.

Nothing is opened or checked with a password: a removed profile is its own folder, moved aside. Two shelves, because the
two kinds of folder live in two places and a move must stay a plain rename:

    <profiles folder>/.removed/<key>/      removed.json, profile/<folder>/     a profile kept on this device
    <app data>/removed/<key>/              removed.json, borrowed/<uuid>/      a profile that lives on another device
    <app data>/removed/<key>/home/<id>/    beside a profile: its lending record, so putting it back restores that too

`removed.json` is written before the folder moves in and deleted after it moves out, so a crash leaves either the profile
in its place or a complete item here; an item with no folder in it is an unfinished removal and is swept away.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from lightning.core.dates import wall_now
from lightning.sync.service import RELEASED_NAME, released_to

from .instance import InstanceAlreadyRunning, InstanceLock
from .paths import ProfilePaths
from .session import ProfileError

KEEP_DAYS = 30
SHELF, NOTE = ".removed", "removed.json"
_KEY = re.compile(r"[0-9a-f]{16}\Z")
IN_USE = "Another program is using this profile's files. Close it, or wait a minute, and try again."


@dataclass(frozen=True)
class Removed:
    key: str
    name: str
    kind: str           # "profile", "moved" (its old copy after a move) or "link" (it lives on another device)
    device: str         # "moved" and "link": the other device
    removed_at: datetime
    folder: Path        # the item on its shelf
    payload: Path       # the profile's or link's own folder inside it

    @property
    def days_left(self) -> int:
        left = self.removed_at + timedelta(days=KEEP_DAYS) - wall_now(timezone.utc)
        return max(0, min(KEEP_DAYS, -(-left // timedelta(days=1))))


def _rename(source: Path, target: Path) -> None:
    """Windows refuses to move a folder while a virus scanner or a sync program looks inside: wait for it a moment."""
    target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    for wait in (0.05, 0.2, 0.5, 1.0, None):
        try:
            os.rename(source, target)
            return
        except PermissionError as exc:
            if wait is None:
                raise ProfileError(IN_USE) from exc
            time.sleep(wait)
        except OSError as exc:
            raise ProfileError(IN_USE) from exc


def _app_shelf(devices) -> Path:
    return Path(devices.root) / "removed"


def _write_note(folder: Path, **note) -> None:
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    partial = folder / f"{NOTE}.part"
    with open(partial, "x", encoding="utf-8") as handle:
        json.dump(dict(format=1, removed_at=wall_now(timezone.utc).isoformat(), **note), handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(partial, folder / NOTE)


def _read(folder: Path) -> Removed | None:
    try:
        if folder.is_symlink() or not _KEY.fullmatch(folder.name):
            return None
        note = json.loads((folder / NOTE).read_text(encoding="utf-8"))
        at = datetime.fromisoformat(note["removed_at"])
        inside = folder / ("borrowed" if note["kind"] == "link" else "profile")
        payload = next(child for child in inside.iterdir() if child.is_dir() and not child.is_symlink())
        return Removed(folder.name, str(note["name"])[:200], str(note["kind"]), str(note.get("device", "")),
                       at if at.tzinfo else at.replace(tzinfo=timezone.utc), folder, payload)
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return None


def _shelve(devices, folder: Path, item: Path, inside: str, **note) -> None:
    with devices.shelf_lock:
        _write_note(item, **note)
        try:
            _rename(folder, item / inside / folder.name)
        except BaseException:
            shutil.rmtree(item, ignore_errors=True)  # holds only the note: the profile never left
            raise


def shelves(devices, root: Path) -> list[Path]:
    return [Path(root) / SHELF, _app_shelf(devices)]


def items(devices, root: Path) -> list[Removed]:
    """What can still be put back, the latest first."""
    found = []
    for shelf in shelves(devices, root):
        if shelf.is_dir() and not shelf.is_symlink():
            found += [item for child in shelf.iterdir() if (item := _read(child)) is not None and item.days_left > 0]
    return sorted(found, key=lambda item: item.removed_at, reverse=True)


def find(devices, root: Path, key: str) -> Removed | None:
    return next((item for item in items(devices, root) if item.key == key), None) if _KEY.fullmatch(key) else None


def remove_profile(devices, paths: ProfilePaths, *, kind: str = "profile", device: str = "", name: str = "") -> str:
    """Take a locked profile off this device's list. Its lending record goes with it, so a paired PC finds no profile
    here until it is put back. Returns the item's key."""
    if paths.profile is None:
        raise ProfileError("Only a profile in your profiles folder can be removed here.")
    folder = Path(paths.data_dir)
    if folder.is_symlink() or not folder.is_dir():
        raise ProfileError("That profile is no longer there.")
    try:
        with InstanceLock(paths.lock_path):
            pass
    except InstanceAlreadyRunning as exc:
        raise ProfileError("This profile is open in another Lightning window. Close it there first.") from exc
    key = secrets.token_hex(8)
    item = folder.parent / SHELF / key
    _shelve(devices, folder, item, "profile", name=name or paths.profile.shown, kind=kind, device=device)
    home = devices.home_folder(paths)
    if home is not None and home.is_dir() and kind == "profile":
        devices.drop_node(home)
        try:
            _rename(home, _app_shelf(devices) / key / "home" / home.name)
        except ProfileError:
            pass  # the record names a profile that is not there, so it serves nobody; putting back finds it in place
    return key


def delete_now(devices, root: Path, key: str) -> None:
    """Delete one removed item for good, backups inside its folder included, without waiting the 30 days. Its records go
    before its note, so an interrupted delete still shows in the list and can be finished."""
    item = find(devices, root, key)
    if item is None:
        raise ProfileError("That profile is no longer in Recently removed.")
    with devices.shelf_lock:
        try:
            shutil.rmtree(item.payload)
        except OSError as exc:
            raise ProfileError(IN_USE) from exc
        shutil.rmtree(item.folder, ignore_errors=True)
        shutil.rmtree(_app_shelf(devices) / key, ignore_errors=True)


def remove_link(devices, profile_id: str, *, name: str, device: str) -> str:
    """Forget a profile that lives on another device. What was typed here and never reached that device stays whole
    in Recently removed."""
    folder = Path(devices.root) / "borrowed" / profile_id
    if folder.is_symlink() or not folder.is_dir():
        raise ProfileError("That profile is no longer there.")
    key = secrets.token_hex(8)
    _shelve(devices, folder, _app_shelf(devices) / key, "borrowed", name=name, kind="link", device=device)
    return key


def put_back(devices, root: Path, key: str) -> Removed:
    """Back on the list exactly as it was. The old copy of a moved profile comes back read only: Devices asks whether it
    should become the records again, so two devices never both count as home."""
    item = find(devices, root, key)
    if item is None:
        raise ProfileError("That profile is no longer in Recently removed.")
    if item.kind == "link":
        target = Path(devices.root) / "borrowed" / item.payload.name
        if target.exists():
            raise ProfileError("This profile is already on the list.")
        _rename(item.payload, target)
    else:
        target = item.folder.parent.parent / item.payload.name
        if target.exists():
            raise ProfileError("A profile with the same folder is already on the list.")
        if item.kind == "moved":
            old_copy_as_reader(devices, item.payload)
        _rename(item.payload, target)
        spare = _app_shelf(devices) / key
        for home in (spare / "home").glob("*"):
            place = Path(devices.root) / "home" / home.name
            if not place.exists():
                _rename(home, place)
        shutil.rmtree(spare, ignore_errors=True)
    shutil.rmtree(item.folder, ignore_errors=True)
    return item


def old_copy_as_reader(devices, folder: Path) -> None:
    """The file a move left behind gets its profile name back, marked as lent with no record here: that opens read only
    (review H1) and Devices offers "Keep this copy as your records"."""
    from .devices import LENDING_MARK
    live, old = folder / f"{folder.name}.db", folder / f"{folder.name}.moved-to-phone.db"
    mark = folder / LENDING_MARK
    if not mark.exists():
        moved = folder / "moved.json"
        profile_id = ""
        try:
            profile_id = json.loads(moved.read_text(encoding="utf-8"))["profile_id"]
        except (OSError, ValueError, KeyError):
            pass
        mark.write_text(json.dumps({"profile_id": profile_id}), encoding="utf-8")
    if old.exists() and not live.exists():
        os.rename(old, live)
    home = Path(devices.root) / "home" / folder.name.rsplit("_", 1)[-1].lower()
    if released_to(home) is not None and (home / RELEASED_NAME).exists():
        devices.drop_node(home)
        shutil.rmtree(home, ignore_errors=True)


def sweep(devices, root: Path) -> None:
    """Delete for good what has waited 30 days, and what an interrupted removal left empty. Never raises: it runs while
    the list opens."""
    root_shelf = Path(root) / SHELF
    with devices.shelf_lock:
        for shelf in shelves(devices, root):
            try:
                children = [child for child in shelf.iterdir() if _KEY.fullmatch(child.name) and not child.is_symlink()]
            except OSError:
                continue
            for child in children:
                item = _read(child)
                if item is not None and item.days_left > 0:
                    continue
                if item is None:
                    if any(path.is_dir() for inside in ("profile", "borrowed") for path in (child / inside).glob("*")):
                        continue  # a damaged note never deletes a profile
                    if any((child / "home").glob("*")) and not _old(child):
                        continue  # a lending record: its profile's item, perhaps in another folder, deletes it
                shutil.rmtree(child, ignore_errors=True)
                if shelf == root_shelf:
                    shutil.rmtree(_app_shelf(devices) / child.name, ignore_errors=True)


def _old(child: Path) -> bool:
    try:
        return time.time() - child.stat().st_mtime > KEEP_DAYS * 86400
    except OSError:
        return False
