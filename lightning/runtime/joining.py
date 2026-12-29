"""Connecting this PC to a phone, from its button until the person's Yes on the phone (3.3, owner 2026-12-29).

The wait can last two minutes, so it runs on its own thread and the page asks how it stands. One at a time."""
from __future__ import annotations

import threading

from lightning.sync.control import Peer
from lightning.sync.service import LinkDown
from lightning.sync.state import ProtocolError

from . import homes
from .paths import borrowed_profile
from .session import ProfileError


class Joining:
    def __init__(self, devices, address: str, phone_name: str, pc_name: str):
        self.devices, self.address, self.phone_name, self.pc_name = devices, address, phone_name, pc_name
        self.number, self.error, self.profile_id = "", "", ""
        self._stop, self._changed = threading.Event(), threading.Event()
        self.thread = threading.Thread(target=self._run, name="lightning-joining", daemon=True)

    def start(self) -> "Joining":
        self.thread.start()
        return self

    @property
    def state(self) -> str:
        """"waiting" for the Yes, then "connected" or "failed"."""
        return "connected" if self.profile_id else "failed" if self.error else "waiting"

    def settle(self, seconds: float) -> None:
        """Wait a moment for the number, or for a quick refusal, so the first page already shows it."""
        self._changed.wait(seconds)

    def stop(self) -> None:
        self._stop.set()

    def _show(self, number: str) -> None:
        self.number = number
        self._changed.set()

    def _run(self) -> None:
        from lightning.sync.transport import join_home, pair
        try:
            identity = self.devices.identity(self.pc_name)
            paired = pair(self.address, identity, on_number=self._show, stopped=self._stop.is_set)
            reply = paired.reply
            homes.follow(self.devices, reply.profile_id, reply.home_id)
            homes.remember(self.devices, Peer(reply.home_id, reply.home_name, paired.public_key, self.address,
                                              paired.fingerprint))
            node = join_home(paired, endpoint=self.address, identity=identity, borrowed_profile=borrowed_profile,
                             root=self.devices.root)
            self.profile_id = node.model.profile_id
        except (ProfileError, ValueError, LinkDown, ProtocolError) as exc:
            self.error = str(exc)
        except Exception:  # noqa: BLE001 - the page must hear that it ended, whatever ended it
            self.error = "The connection could not be saved. Check the free space and try again."
        finally:
            self._changed.set()
