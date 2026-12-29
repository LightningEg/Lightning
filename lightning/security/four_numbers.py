"""Four numbers the person picks, and the hidden half that makes them enough (owner, 2026-12-29).

Forgetting the password used to need a 12-digit key on paper and a security answer. Now the app still makes the
12 random digits, but keeps them on this device where the person never sees them, and the four numbers take the
answer's place in lock 2 (`keys.py`; the format of `keys.json` is unchanged). So the four alone open nothing: a copied
profile folder or backup is as hard to guess as before, and on the device wrong tries wait (`AttemptGuard`).

`HiddenKeys` keeps the 12 digits outside the profile folder, sealed by the device: DPAPI on Windows, Keystore on
Android, a private file on a Linux development host. Someone who already runs code as this person on this device can
unseal them and try all 10,000 fours in an hour or two; no four-digit code can prevent that."""
from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

from .device_credentials import DeviceCredentialError, native_protector, seal, unseal
from .keys import normalize_answer, normalize_recovery_key

QUESTION = "Your four numbers"   # stands in keys.json where a security question used to, and marks the new kind
LENGTH = 4
_MAX_FILE_BYTES = 65536
_COMMON = {"1212", "1313", "1122", "2580", "0852", "2000", "1004", "6969", "1010", "2020"}


def is_four(document: dict) -> bool:
    return document["question"] == QUESTION


def read_four(text: str) -> str:
    """The four digits, whatever digit script or spacing they were typed with."""
    try:
        digits = normalize_answer(text).replace(" ", "")
    except ValueError:
        digits = ""
    if len(digits) != LENGTH or not all("0" <= char <= "9" for char in digits):
        raise ValueError("Type 4 numbers.")
    return digits


def pick_four(text: str) -> str:
    """A new choice: the same four digits, unless they are among the first anyone would try."""
    digits = read_four(text)
    steps = {(int(b) - int(a)) % 10 for a, b in zip(digits, digits[1:])}
    if digits in _COMMON or steps in ({0}, {1}, {9}):
        raise ValueError("Too easy to guess. Pick another 4.")
    return digits


class HiddenKeys:
    """One sealed file per recovery lock, named after the lock it opens: a file that is there is the right one, so a
    renamed, moved or copied profile on this device keeps its way back, and a stale one is never offered."""

    def __init__(self, folder: str | Path, protector=native_protector):
        self.folder, self._protector = Path(folder), protector

    @staticmethod
    def name(document: dict) -> str:
        """The file's name; `GoogleBackupAgent.java` carries it to a new phone under the same one."""
        lock = hashlib.sha256(document["recovery"]["salt"].encode("ascii")).hexdigest()[:16]
        return f"{document['key_id']}-{lock}"

    def _path(self, document: dict) -> Path:
        return self.folder / f"{self.name(document)}.json"

    def _binding(self, document: dict) -> bytes:
        return f"lightning/hidden-recovery/v1:{self.name(document)}".encode("ascii")

    def put(self, document: dict, recovery: str) -> None:
        """Seal the digits for `document`'s lock 2, and prove they read back before anything relies on them."""
        data = normalize_recovery_key(recovery).encode("ascii")
        protector = self._protector()
        if protector is not None:
            data = seal(data, self._binding(document), protector)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.folder / f".{secrets.token_hex(8)}.partial"
        fd = os.open(temporary, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(data)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self._path(document))
        finally:
            temporary.unlink(missing_ok=True)
        if self.get(document) is None:
            raise DeviceCredentialError("This device could not keep the hidden half of your 4 numbers.")

    def get(self, document: dict) -> str | None:
        """The digits, or None when this device does not hold them or can no longer open them."""
        path = self._path(document)
        try:
            if path.is_symlink():
                return None
            with path.open("rb") as handle:
                data = handle.read(_MAX_FILE_BYTES)
            protector = self._protector()
            if protector is not None:
                data = unseal(data, self._binding(document), protector)
            return normalize_recovery_key(data.decode("ascii"))
        except (OSError, ValueError):   # DeviceCredentialError is a ValueError
            return None

    def drop(self, document: dict) -> None:
        self._path(document).unlink(missing_ok=True)
