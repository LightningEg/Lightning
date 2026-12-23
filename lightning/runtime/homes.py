"""Where a profile lives, and changing it in every direction (NF-4O).

A profile has one home, the device that keeps its records. `devices.move_to_phone` sends it from its home to another
device. This module does the rest: it brings a profile that lives elsewhere to this device (`bring_home`), steps down as
the home when another device takes over (`step_down`), and remembers paired devices, so a second move needs no digits.

Bringing a profile here starts as an ordinary borrow, so at any crash before the old home answers `Released` the records
are lent to this device, exactly as when they are borrowed: nothing is lost and either side can go on or take them back.
"""
from __future__ import annotations

import json
import os
import shutil
import threading
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from lightning.sync.control import ControlStore, Peer, new_id
from lightning.sync.domain import ReleaseHome
from lightning.sync.service import BorrowerNode, LinkDown, released_to
from lightning.sync.state import BorrowerModel, BorrowerState, ProtocolError

from . import removed
from .session import ProfileError, read_slot, write_slot

BOOK = "known-devices.json"
LEAVING = "leaving.json"        # in a borrowed folder: drop it once the new home confirms ("Nothing stays")
HELD = ".before-move"
UNSENT = (BorrowerState.BORROWING, BorrowerState.SEALED, BorrowerState.RETURNING, BorrowerState.NEEDS_REPAIR)


# ==================================================================== paired devices

@dataclass(frozen=True)
class Known:
    device_id: str
    name: str
    public_key: str = ""
    endpoint: str = ""
    certificate_sha256: str = ""

    def is_at(self, fingerprint: str, public_key: str) -> bool:
        """Whether that certificate is this device's: its key when known, else the certificate pinned at pairing."""
        return public_key == self.public_key if self.public_key else (
            bool(self.certificate_sha256) and fingerprint == self.certificate_sha256)


def _book(devices) -> dict[str, dict]:
    try:
        found = read_slot(Path(devices.root) / "device" / BOOK)["devices"]
        return found if isinstance(found, dict) else {}
    except (ProfileError, KeyError, TypeError):
        return {}


def _save(devices, book: dict) -> None:
    path = Path(devices.root) / "device" / BOOK
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    write_slot(path, {"devices": dict(list(book.items())[-40:])}, replace=True)


def remember(devices, peer: Peer) -> None:
    """A device that proved the digits. A convenience list: failing to write it never breaks a pairing."""
    with devices._lock, suppress(OSError, ValueError):
        book = _book(devices)
        old = book.pop(peer.device_id, {})
        book[peer.device_id] = dict(name=peer.name, public_key=peer.public_key or old.get("public_key", ""),
                                    endpoint=peer.endpoint or old.get("endpoint", ""),
                                    certificate_sha256=peer.certificate_sha256 or old.get("certificate_sha256", ""))
        _save(devices, book)


def forget_device(devices, device_id: str) -> None:
    """Revoked: it needs the digits again."""
    with devices._lock, suppress(OSError, ValueError):
        book = _book(devices)
        book[device_id] = dict(name=str(book.get(device_id, {}).get("name", "")), forgotten=True)
        _save(devices, book)


def known(devices) -> list[Known]:
    """The devices this one paired with, by name: the book, and pairings from before it was kept."""
    book = _book(devices)
    found = {key: Known(key, str(row.get("name", "")), str(row.get("public_key", "")), str(row.get("endpoint", "")),
                        str(row.get("certificate_sha256", ""))) for key, row in book.items() if not row.get("forgotten")}
    refused = {key for key, row in book.items() if row.get("forgotten")}
    stores = []
    for node in devices.home_nodes():
        stores.append(node.store)
    for item in devices.borrowed():
        stores.append(item.node.store)
    for store in stores:
        try:
            peers = store.peers()
        except Exception:  # noqa: BLE001 - one damaged record must not hide the other devices
            continue
        for peer in peers:
            if peer.revoked and peer.device_id not in book:
                refused.add(peer.device_id)
            old = found.get(peer.device_id)
            found[peer.device_id] = Known(peer.device_id, old.name if old else peer.name,
                                          (old.public_key if old else "") or peer.public_key,
                                          peer.endpoint or (old.endpoint if old else ""),
                                          (old.certificate_sha256 if old else "") or peer.certificate_sha256)
    return sorted((item for key, item in found.items() if key not in refused and item.name),
                  key=lambda item: (item.name.casefold(), item.device_id))


def known_key(devices, device_id: str) -> str:
    return next((item.public_key for item in known(devices) if item.device_id == device_id), "")


def reach(devices, device: Known) -> str:
    """Where a paired device is now: asked on the network, else its last address. LinkDown when neither is known."""
    from lightning.sync.nearby import locate
    secret = device.certificate_sha256 or device.public_key
    with suppress(OSError):
        if secret and (found := locate(secret)):
            return found
    if device.endpoint:
        return device.endpoint
    raise LinkDown(f"{device.name} was not found. Open Lightning on it, on the same Wi-Fi. On a PC, also choose "
                   "From another device there.")


# ==================================================================== this device's record of a profile that lives elsewhere

def link_folder(devices, profile_id: str) -> Path:
    from .paths import borrowed_profile
    return borrowed_profile(profile_id, root=devices.root).data_dir


def _drop_link(devices, folder: Path, profile_id: str) -> None:
    """The record of an earlier home. Edits that never reached that home, or a copy kept from a take-back, go to Recently
    removed; a record with nothing of its own is deleted."""
    if not folder.is_dir():
        return
    try:
        node = BorrowerNode(_paths_at(folder, profile_id))
        model = node.model
        home = node.store.peer(model.home_id)
        holds = model.state in UNSENT or any(folder.glob("*.taken-back-*.db"))
        device = home.name if home else ""
    except Exception:  # noqa: BLE001 - unreadable: keep it
        holds, device = True, ""
    if not holds:
        shutil.rmtree(folder, ignore_errors=True)
        return
    target = link_folder(devices, profile_id)
    swapped = target.exists()
    spare = target.with_name(target.name + ".new")
    if folder != target:
        if swapped:
            os.rename(target, spare)
        os.rename(folder, target)
    try:
        try:
            name = json.loads((target / "profile.json").read_text(encoding="utf-8"))["name"]
        except (OSError, ValueError, KeyError):
            name = "Profile"
        removed.remove_link(devices, profile_id, name=name, device=device)
    finally:
        if swapped and folder != target:
            os.rename(spare, target)


def _paths_at(folder: Path, profile_id: str):
    from .paths import BorrowedPaths
    return BorrowedPaths(profile_id, folder)


def hold_link(devices, profile_id: str) -> None:
    """Before a move: set the record of an earlier home aside, to come back if the move does not happen."""
    folder = link_folder(devices, profile_id)
    held = folder.with_name(folder.name + HELD)
    if folder.is_dir() and not held.exists():
        os.rename(folder, held)


def restore_link(devices, profile_id: str) -> None:
    folder = link_folder(devices, profile_id)
    held = folder.with_name(folder.name + HELD)
    if held.is_dir() and not folder.exists():
        os.rename(held, folder)


def settle_link(devices, profile_id: str) -> None:
    folder = link_folder(devices, profile_id)
    _drop_link(devices, folder.with_name(folder.name + HELD), profile_id)


def follow(devices, profile_id: str, home_id: str) -> None:
    """Before keeping a new pairing: a record that names another home gives way (BT-4O)."""
    folder = link_folder(devices, profile_id)
    if not (folder / "control.db").exists():
        return
    try:
        if ControlStore(folder).read("borrower").home_id == home_id:
            return
    except Exception:  # noqa: BLE001 - a damaged record gives way too; its folder is kept in Recently removed
        pass
    _drop_link(devices, folder, profile_id)


def keep_link(devices, *, profile_id: str, name: str, keys: Path, home: Peer, lineage_id: str) -> BorrowerNode:
    """This device's record of a profile that lives on `home`: the same password opens it here."""
    from .paths import borrowed_profile
    paths = borrowed_profile(profile_id, root=devices.root)
    paths.prepare()
    shutil.copyfile(keys, paths.keys_path)
    (paths.data_dir / "profile.json").write_text(json.dumps({"name": name}), encoding="utf-8")
    store = ControlStore(paths.data_dir)
    store.save_peer(Peer(home.device_id, home.name, "", home.endpoint, home.certificate_sha256))
    store.create(BorrowerModel(profile_id=profile_id, home_id=home.device_id, lineage_id=lineage_id,
                               device_id=devices.identity().device_id))
    return BorrowerNode(paths)


# ==================================================================== after this device sent a profile away

def leave_nothing(devices, paths, profile_id: str, name: str, device: str) -> bool:
    """"Nothing stays": the old copy goes to Recently removed and the profile leaves this device's list. False while the
    new home has not confirmed yet: then the list keeps it until it does, because that home shows the profile only once
    this device has connected again (review H3)."""
    folder = link_folder(devices, profile_id)
    (folder / LEAVING).write_text(json.dumps({"folder": str(paths.data_dir), "name": name, "device": device}),
                                  encoding="utf-8")
    return _leave(devices, profile_id)


def _leave(devices, profile_id: str) -> bool:
    from .devices import confirm_move
    from .paths import borrowed_profile
    paths = borrowed_profile(profile_id, root=devices.root)
    mark = json.loads((paths.data_dir / LEAVING).read_text(encoding="utf-8"))
    node = BorrowerNode(paths)
    if node.model.state in UNSENT:
        (paths.data_dir / LEAVING).unlink(missing_ok=True)  # opened here since: it is in use, so it stays
        return True
    if not confirm_move(devices, node):
        return False
    old = Path(mark["folder"])
    if old.is_dir():
        with suppress(ProfileError):  # in use by another program: the old copy then stays where it is, unlisted
            _shelve_old_copy(devices, old, mark["name"], mark["device"])
    shutil.rmtree(paths.data_dir, ignore_errors=True)
    return True


def home_says(exc: Exception, item) -> str:
    """The home's own refusal, with its name where it only says "your phone"."""
    if getattr(exc, "code", "") == "UNLOCK_NEEDED":
        return f"Open {item.name} on {item.home_name} first, then try again."
    return str(exc)


def left_notice(name: str, there: str, gone: bool) -> str:
    return (f"{name} now lives on {there}. The old copy is in Recently removed for 30 days." if gone else
            f"{name} is on {there}. Keep both devices on the same Wi-Fi a moment longer: it leaves this list by itself.")


def _shelve_old_copy(devices, folder: Path, name: str, device: str) -> None:
    key = removed.secrets.token_hex(8)
    removed._shelve(devices, folder, folder.parent / removed.SHELF / key, "profile", name=name, kind="moved",
                    device=device)


_finishing = threading.Lock()


def finish_moves(devices, *, wait: bool = False) -> None:
    """In the background, at start and when the list opens: connect once to each home that has not heard from this device
    since a move, so the profile appears there, and drop what was to leave."""
    waiting = []
    for item in devices.borrowed():
        with suppress(Exception):
            model = item.node.model
            if model.state is BorrowerState.HANDED_BACK and model.checkpoint_id is None:
                waiting.append(item)
    if not waiting or not _finishing.acquire(blocking=False):
        return

    def work():
        from .devices import confirm_move
        try:
            for item in waiting:
                with suppress(Exception):
                    if (item.node.paths.data_dir / LEAVING).exists():
                        _leave(devices, item.profile_id)
                    elif not (item.node.paths.data_dir / "confirmed").exists() and confirm_move(devices, item.node):
                        (item.node.paths.data_dir / "confirmed").touch()
        finally:
            _finishing.release()
    thread = threading.Thread(target=work, name="lightning-finish-moves", daemon=True)
    thread.start()
    if wait:
        thread.join()


# ==================================================================== a profile arrives

def receive_from_known(devices, message, source) -> tuple[str, str]:
    """A paired device sends a profile here without digits."""
    from .devices import _receive_move
    session = devices.session
    if session is None:
        raise ProtocolError("BUSY", "Open Lightning on that device and try again.")
    return _receive_move(devices, Path(session.root), devices.identity().name, message, source)


def arrived_home(devices, node) -> None:
    """The profile is this device's now: what an earlier stay left behind steps aside, so it is listed once."""
    from .devices import MOVED_MARK
    profile_id = node.profile_id
    with suppress(Exception):
        _drop_link(devices, link_folder(devices, profile_id), profile_id)
    for other in devices.home_nodes():  # an older copy here that the other device borrowed: it borrows this one now
        with suppress(Exception):
            if other is not node and other.profile_id == profile_id:
                for peer in other.store.peers():
                    other.revoke(peer.device_id)
    for mark in node.live.parent.parent.glob(f"*/{MOVED_MARK}"):
        with suppress(Exception):
            folder = mark.parent
            if folder == node.live.parent or (folder / f"{folder.name}.db").exists():
                continue
            if json.loads(mark.read_text(encoding="utf-8"))["profile_id"] == profile_id:
                name = folder.name.rsplit("_", 3)[0].replace("_", " ")
                _shelve_old_copy(devices, folder, name, "")


# ==================================================================== bringing a profile here

def bring_home(devices, item, root: Path, key: bytes, document: dict, *, keep: bool):
    """`_bring_home`, never while another profile is moving."""
    with devices.moving:
        return _bring_home(devices, item, root, key, document, keep=keep)


def _bring_home(devices, item, root: Path, key: bytes, document: dict, *, keep: bool):
    """The profile `item` lives on another device: make this device its home. `keep`: the old home may still borrow it.
    Returns the new profile's paths. Until the old home answers, this device only has the records borrowed."""
    from .pc_copy import duplicate
    node = item.node
    link = devices.link(node)
    if node.model.state is BorrowerState.RETURNING:
        node.check_return(link)
        if node.model.state is BorrowerState.RETURNING:
            raise ProfileError(f"{item.home_name} is still taking in your last changes. Open the profile there once, "
                               "then try again.")
    if node.model.state is BorrowerState.SEALED:
        node.reopen()
    if node.model.state not in UNSENT:
        if node.model.state is not BorrowerState.BORROW_PREPARED:
            node.fetch(link, key)
        node.borrow(link, key)
    model = node.model
    identity = devices.identity()
    old_home = node.store.peer(model.home_id)
    peer = Peer(model.home_id, item.home_name, link.home_key(), link.endpoint, old_home.certificate_sha256)
    lineage = new_id()
    if keep:  # the old home comes back to this address, so listen before it is told
        with suppress(OSError):  # the port is busy: the old home then looks for this device when it opens the profile
            devices.ensure_listener()
    port = devices.server.port if devices.server is not None else (devices.port or 1)

    def take_over(target, staged) -> None:
        if keep:  # recorded first: a crash right after the answer must not leave a home nobody can reach
            _become_home(devices, target, model.profile_id, key, staged.db_path, lineage, peer)
        try:
            link.release(ReleaseHome(new_id(), model.grant.checkout_id, model.device_id, model.grant.epoch, lineage,
                                     identity.fingerprint, port, keep))
        except BaseException as exc:
            if keep:
                folder = devices.home_folder(target)
                devices.drop_node(folder)
                shutil.rmtree(folder, ignore_errors=True)
            if isinstance(exc, ProtocolError) and exc.code == "BAD_REQUEST":
                raise ProfileError(f"Update Lightning on {item.home_name}, then move the profile.") from exc
            raise

    target = duplicate(node, item.name, Path(root), key, document, as_home=take_over)
    remember(devices, peer)
    _drop_finished_link(devices, model.profile_id)
    return target


def _drop_finished_link(devices, profile_id: str) -> None:
    folder = link_folder(devices, profile_id)
    if any(folder.glob("*.taken-back-*.db")):
        _drop_link(devices, folder, profile_id)
    else:
        shutil.rmtree(folder, ignore_errors=True)  # its working copy is the profile now


def _become_home(devices, paths, profile_id: str, key: bytes, ledger: Path, lineage_id: str, peer: Peer) -> None:
    from lightning.database.connection import Database
    from lightning.sync.copies import schema_version
    from lightning.sync.service import compatibility
    from lightning.sync.state import HomeProtocolModel
    from .devices import HOME_META, LENDING_MARK
    db = Database(ledger, key=key, read_only=True)
    try:
        schema = schema_version(db)
    finally:
        db.close()
    folder = devices.home_folder(paths)
    folder.mkdir(mode=0o700, parents=True)
    store = ControlStore(folder)
    store.create(HomeProtocolModel(profile_id=profile_id, home_id=devices.identity().device_id, lineage_id=lineage_id,
                                   checkpoint_id=new_id(), checkpoint_sha256="0" * 64,
                                   compatibility=compatibility(key, schema), paired_devices={peer.device_id}))
    store.save_peer(Peer(peer.device_id, peer.name, peer.public_key, "", ""))
    (folder / HOME_META).write_text(json.dumps({"live_path": str(paths.db_path)}), encoding="utf-8")
    (ledger.parent / LENDING_MARK).write_text(json.dumps({"profile_id": profile_id}), encoding="utf-8")


# ==================================================================== the old home steps down

def step_down(devices, node, message: ReleaseHome, address: str = "") -> None:
    """On the old home, once `released.json` is written: close the profile if it is open here, put its copy in Recently
    removed, and keep a record to borrow it when asked. A failure here changes nothing about who is home; the next start
    finishes it."""
    try:
        _step_down(devices, node, message, address)
    except Exception:  # noqa: BLE001 - see above
        pass


def _step_down(devices, node, message: ReleaseHome, address: str) -> None:
    from .paths import resolve_profile
    if not node.live.exists():
        return
    devices.close_profile(node.live)
    paths = resolve_profile(db_path=node.live)
    holder = node.store.peer(message.borrower_id)
    name = holder.name if holder else ""
    if message.keep:
        follow(devices, node.profile_id, message.borrower_id)
        folder = link_folder(devices, node.profile_id)
        if not (folder / "control.db").exists():
            endpoint = f"{address}:{message.port}" if address else ""
            kept = keep_link(devices, profile_id=node.profile_id, name=paths.profile.shown, keys=paths.keys_path,
                             home=Peer(message.borrower_id, name, "", endpoint, message.certificate_sha256),
                             lineage_id=message.lineage_id)
            (kept.paths.data_dir / "confirmed").touch()
    removed.remove_profile(devices, paths, kind="moved", device=name)


def finish_steps_down(devices) -> None:
    """At start: a home that had stepped down but still lists its copy."""
    for node in devices.home_nodes():
        with suppress(Exception):
            gone = released_to(node.store.path.parent)
            if gone and gone.get("request") and node.live.exists():
                _step_down(devices, node, ReleaseHome(**gone["request"]), "")
