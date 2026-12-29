"""The copy Google's phone backup takes (3.3, owner 2026-12-29): on by default, with a switch.

Android backs an app up about nightly, on Wi-Fi, and keeps only the newest copy (25 MB at most). Lightning lets it have
one folder, `google-backup/`: the newest profile file of each profile, refreshed as the app is used. Android is told to
take it only when Google encrypts it with the phone's own screen lock (Android 9 and later), and the profile file is
itself locked by the password. The hidden half of the four numbers goes along: `GoogleBackupAgent.java` opens it from the
Keystore for the minutes of the backup, into `keys/`, and deletes it again.

On a new phone Android puts the folder back before Lightning first opens. `bring_back` then turns each file into a locked
profile and seals the hidden halves in that phone's own Keystore, so the four numbers work there too.

`on.json` always stays in the folder: a backup with something in it replaces the last one, so switching off, or deleting
your data, also takes the copy off Google with the next nightly backup."""
from __future__ import annotations

import json
import logging
import os
import secrets
import shutil
from pathlib import Path
from typing import Protocol

from lightning.core.dates import now

from .outside_copy import WRITE_FAILED
from .paths import discover_profiles
from .profile_file import SUFFIX, place_profile_file
from .session import ProfileError

LOG = logging.getLogger("lightning")
LIMIT = 24 * 1024 * 1024     # Android refuses the whole backup above 25 MB
HOURS = 4                    # a copy older than this is made again when Lightning is used
TOO_BIG = "Your records are too big for Google's backup. Keep a copy in a folder instead."


class GoogleBridge(Protocol):
    def last(self) -> tuple[str, str]: ...     # the day and time Android last took the folder, or ("", "")
    def too_big(self) -> bool: ...             # Android refused it for its size


def _write(path: Path, document) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f".{path.name}.{secrets.token_hex(8)}")
    temporary.write_text(json.dumps(document, sort_keys=True), "utf-8")
    os.replace(temporary, path)


class GoogleCopy:
    """Duck-typed like `OutsideCopy` for `SessionGate`: reserve on a page, write in a worker, deliver."""

    def __init__(self, bridge: GoogleBridge, folder: str | Path, staging: str | Path, state_path: str | Path):
        self.bridge, self.folder = bridge, Path(folder)
        self.staging, self.state_path = Path(staging), Path(state_path)
        shutil.rmtree(self.staging, ignore_errors=True)

    # -- what this phone remembers: when each profile was last copied, a problem, and who was brought back ----------
    def _read(self) -> dict:
        try:
            document = json.loads(self.state_path.read_text("utf-8"))
        except (OSError, ValueError):
            document = {}
        document = document if isinstance(document, dict) else {}
        return {"copied": {}, "tried": [], "problem": "", "welcome": []} | document

    def _change(self, **values) -> None:
        _write(self.state_path, self._read() | values)

    def on(self) -> bool:
        try:
            return json.loads((self.folder / "on.json").read_text("utf-8")) is not False
        except (OSError, ValueError):
            return True

    def _file(self, profile_id: str) -> Path:
        return self.folder / f"{profile_id}{SUFFIX}"

    # -- Settings ------------------------------------------------------------------------------------------
    def status(self, profile_id: str = "") -> dict:
        """For Settings › Backups: the switch, when Google last took a copy, and a problem."""
        day, time = self.bridge.last()
        on = self.on()
        problem = (TOO_BIG if self.bridge.too_big() else self._read()["problem"]) if on else ""
        return {"on": on, "day": day if on else "", "time": time if on else "", "problem": problem}

    def turn(self, on: bool) -> None:
        _write(self.folder / "on.json", on)
        if not on:
            for path in self.folder.glob(f"*{SUFFIX}"):
                path.unlink()
        self._change(copied={}, tried=[], problem="")

    def keep_only(self, profile_ids: set[str]) -> None:
        """A profile that left this phone's list leaves the folder too."""
        copied = self._read()["copied"]
        gone = set(copied) - profile_ids
        for profile_id in gone:
            self._file(profile_id).unlink(missing_ok=True)
        if gone:
            self._change(copied={key: value for key, value in copied.items() if key not in gone})

    # -- the copy itself -----------------------------------------------------------------------------------
    def reserve(self, session):
        """The open profile and the hours its copy is for, when one is due and none was tried in them."""
        self.welcomed()
        profile = getattr(session.paths, "profile", None)
        if session.container is None or profile is None or session.borrowed is not None \
                or not session.container.db.encrypted or not self.on():
            return None
        at, state = now(), self._read()
        job = [profile.profile_id, f"{at:%Y-%m-%d} {at.hour // HOURS}"]
        if state["copied"].get(job[0]) == job[1] or state["tried"] == job:
            return None
        self._change(tried=job)
        self.staging.mkdir(parents=True, exist_ok=True)
        return job

    def deliver(self, job, saved: Path) -> bool:
        profile_id, due = job
        target = self._file(profile_id)
        try:
            others = sum(path.stat().st_size for path in self.folder.glob(f"*{SUFFIX}") if path != target)
            if not self.on() or others + saved.stat().st_size > LIMIT:
                self._change(problem=TOO_BIG if self.on() else "")
                return False
            if not (self.folder / "on.json").exists():
                _write(self.folder / "on.json", True)
            os.replace(saved, target)    # the staging folder is on the same storage
        finally:
            saved.unlink(missing_ok=True)
        self._change(copied=self._read()["copied"] | {profile_id: due}, tried=[], problem="")
        return True

    def failed(self, exc) -> None:
        LOG.warning("google copy failed: %s", type(exc).__name__)
        try:
            self._change(problem=WRITE_FAILED)
        except OSError:
            pass

    def retry(self) -> None:
        self._change(tried=[])

    # -- a new phone ---------------------------------------------------------------------------------------
    def bring_back(self, root: str | Path, hidden) -> int:
        """Before the first page: on a phone where Lightning never ran, turn what Android put back into locked profiles.
        A file that is damaged stays where it is and stops nothing. Returns how many came back."""
        halves = self.folder / "keys"
        try:
            if self.state_path.exists() or not self.folder.is_dir() or discover_profiles(root):
                return 0
            copied, welcome = {}, []
            for path in sorted(self.folder.glob(f"*{SUFFIX}")):
                try:
                    opened, document = place_profile_file(path, root)
                except (ProfileError, OSError) as exc:
                    LOG.warning("a profile from Google's backup did not come back: %s", type(exc).__name__)
                    continue
                try:
                    hidden.put(document, (halves / hidden.name(document)).read_text("ascii"))
                except (OSError, ValueError):   # no hidden half: the password still opens it
                    LOG.warning("a profile came back without its hidden half")
                profile_id = opened.paths.profile.profile_id
                os.replace(path, self._file(profile_id))   # it is this profile's copy until the next one
                copied[profile_id] = ""
                welcome.append(str(opened.paths.db_path))
            self._change(copied=copied, welcome=welcome)
            return len(welcome)
        finally:
            shutil.rmtree(halves, ignore_errors=True)

    def welcome(self) -> str:
        """The profile that came back and was not opened here yet, for "Welcome back"; "" when none waits."""
        return next((path for path in self._read()["welcome"] if Path(path).is_file()), "")

    def welcomed(self) -> None:
        if self._read()["welcome"]:
            self._change(welcome=[])
