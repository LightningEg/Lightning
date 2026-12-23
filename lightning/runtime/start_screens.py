"""The start page's own actions, all on locked profiles (NF-4O): remove a profile and put it back, move where it lives in
either direction, and the search that finds devices by itself while a find screen is open."""
from __future__ import annotations

import asyncio
import socket
from contextlib import suppress
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from starlette.requests import Request
from starlette.responses import RedirectResponse, Response

from lightning.sync.service import LinkDown
from lightning.sync.state import ProtocolError

from . import homes, removed
from .paths import listed_profile
from .session import AttemptGuard, ProfileError, read_slot

LOOK_FIRST = 1.7  # seconds a find screen waits for a first answer before it opens and goes on looking


class Nearby:
    """One search for every kind of device: a phone or PC showing two digits, and one sharing a synchronized profile."""

    def __init__(self, devices):
        from lightning.sync.nearby import Searcher
        self.devices = devices
        self.searcher = Searcher(self._digits, self._shared)

    @staticmethod
    def _digits() -> list[dict]:
        from lightning.sync.nearby import find_phones
        return find_phones()

    def _shared(self) -> list[dict]:
        """Devices waiting for a new device of a synchronized profile: a different pairing, joined on its own screen."""
        if not self.devices.has_identity():
            return []
        from lightning.sync.journal.discovery import nearby_devices
        found = asyncio.run(nearby_devices(self.devices.identity()))
        return [dict(name=item["name"], endpoint=item["endpoint"], mode="shared") for item in found]

    def look(self) -> list[dict]:
        return self.searcher.results()

    async def first(self, mode: str) -> list[dict]:
        """For a page that opens: what is found now, waiting a moment for the first device it can use."""
        found = self.look()
        until = asyncio.get_running_loop().time() + LOOK_FIRST
        while not any(item["mode"] == mode for item in found) and asyncio.get_running_loop().time() < until:
            await asyncio.sleep(0.05)
            found = self.look()
        return found


@dataclass
class StartScreens:
    session: Any
    devices: Any
    page: Callable[..., Any]
    kept: Any                              # staying signed in on the phone, or None
    nearby: Nearby
    fingerprint: Any = None                # fingerprint unlock on the phone, or None


def this_name(devices, phone: bool) -> str:
    if devices.has_identity() and (name := devices.identity().name) != "This device":
        return name
    return "My phone" if phone else (socket.gethostname()[:60].strip() or "This PC")


def register(app, screens: StartScreens) -> None:
    session, devices, page, kept, nearby = (screens.session, screens.devices, screens.page, screens.kept, screens.nearby)

    def on_phone(request) -> bool:
        return bool(getattr(request.state, "phone", False))

    def chooser(**query) -> Response:
        from urllib.parse import urlencode
        return RedirectResponse("/profiles" + ("?" + urlencode(query) if query else ""), 303)

    def refused(request, error: str) -> Response:
        return page(request, "choose", error=error, status=400)

    # ------------------------------------------------------------ remove, forget, put back
    @app.post("/profiles/remove")
    async def remove(request: Request):
        """No password (owner, 2026-12-23): a profile whose password is forgotten can be removed too, and stays 30 days."""
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        form = await request.form()
        try:
            if link := str(form.get("id", "")):
                item = devices.find_borrowed(link)
                if item is None:
                    return chooser()
                key = await asyncio.to_thread(removed.remove_link, devices, item.profile_id, name=item.name,
                                              device=item.home_name)
            else:
                paths = listed_profile(session.root, str(form.get("db", "")))
                if paths is None:
                    raise ProfileError("Only a profile in your profiles folder can be removed here.")
                if kept is not None:
                    kept.disable(paths.profile.profile_id)
                key = await asyncio.to_thread(removed.remove_profile, devices, paths)
                _forget_reminders()
        except (ProfileError, OSError, ValueError) as exc:
            return refused(request, str(exc) if isinstance(exc, ProfileError) else removed.IN_USE)
        return chooser(removed=key)

    @app.post("/profiles/delete")
    async def delete_open(request: Request):
        """Settings › Delete your data (owner, 2026-12-23): the open profile closes and leaves this device. It waits 30 days
        in Recently removed, or goes at once and for good when `how` is "now" and its password is typed."""
        if session.container is None or session.borrowed is not None or session.paths is None or session.paths.profile is None:
            return RedirectResponse("/profiles", 303)
        form = await request.form()
        for_good = form.get("how") == "now"
        if for_good:
            try:
                session.prove_password(str(form.get("password", "")))  # on the thread that owns the encrypted database
            except ProfileError as exc:
                wrong = str(exc) == "The password is incorrect."
                return RedirectResponse(f"/settings?delete={'wrong' if wrong else 'wait'}", 303)
        paths = session.paths
        profile_id = paths.profile.profile_id
        session.close()
        app.state.container = None
        try:
            key = await asyncio.to_thread(removed.remove_profile, devices, paths)
            for unlock in (kept, screens.fingerprint if for_good else None):
                if unlock is not None:
                    unlock.disable(profile_id)
            _forget_reminders()
            if for_good:
                await asyncio.to_thread(removed.delete_now, devices, Path(session.root), key)
                return chooser()
        except (ProfileError, OSError) as exc:
            return refused(request, str(exc) if isinstance(exc, ProfileError) else removed.IN_USE)
        return chooser(removed=key)

    @app.post("/profiles/put-back")
    async def put_back(request: Request):
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        form = await request.form()
        try:
            await asyncio.to_thread(removed.put_back, devices, Path(session.root), str(form.get("key", "")))
        except (ProfileError, OSError) as exc:
            return refused(request, str(exc) if isinstance(exc, ProfileError) else removed.IN_USE)
        return chooser()

    @app.get("/profiles/removed")
    async def removed_page(request: Request):
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        return page(request, "removed", removed_items=removed.items(devices, Path(session.root)))

    # ------------------------------------------------------------ a copy to keep anywhere
    @app.post("/profiles/copy")
    async def save_copy(request: Request):
        """The profile file Settings › Save a copy makes, without opening the profile: its password proves whose it is."""
        import tempfile

        from .profile_file import write_profile_file
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        form = await request.form()
        found = listed_profile(session.root, str(form.get("db", "")))
        if found is None:
            return refused(request, "That profile is no longer there.")
        selected = str(found.db_path)
        try:
            def work():
                with (session.proved(selected, str(form.get("password", ""))) as (paths, key),
                      tempfile.TemporaryDirectory(dir=paths.data_dir, prefix=".save-a-copy-") as folder):
                    saved = write_profile_file(paths, key, folder)
                    return saved.name, saved.read_bytes()
            name, data = await asyncio.to_thread(work)
        except (ProfileError, OSError, ValueError) as exc:
            return page(request, "choose", status=400, selected_db=selected, dialog="copy", error=str(exc) if isinstance(
                exc, ProfileError) else "The copy could not be saved. Check the free space and try again.")
        name = name if name.isascii() else f"Lightning-profile{name[-len('-0000-00-00.lightning'):]}"  # headers are ASCII
        return Response(data, media_type="application/octet-stream",
                        headers={"Content-Disposition": f'attachment; filename="{name}"', "Cache-Control": "no-store"})

    # ------------------------------------------------------------ the search
    @app.get("/profiles/nearby")
    async def nearby_list(request: Request):
        """The list of a find screen again, as a fragment: what is found so far, at once."""
        mode = "move" if request.query_params.get("mode") == "move" else "pair"
        return page(request, "nearby", find_mode=mode, phones=nearby.look(),
                    find_route=_find_route(request.query_params.get("route", "")), pc_name=this_name(devices, on_phone(request)),
                    find_db=request.query_params.get("db", ""), keep=request.query_params.get("keep", ""))

    # ------------------------------------------------------------ move where a profile lives
    @app.get("/profiles/send")
    async def send_page(request: Request):
        """A device this one has not paired with yet: find it, type its two digits and the profile's password."""
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        found = listed_profile(session.root, request.query_params.get("db", ""))
        if found is None:
            return chooser()
        name = found.profile.shown
        return page(request, "send", find_db=str(found.db_path), keep="yes" if request.query_params.get("keep") == "yes" else "",
                    send_name=name, phones=await nearby.first("move"), pc_name=this_name(devices, on_phone(request)))

    @app.post("/profiles/send")
    async def send(request: Request):
        if session.container is not None:
            return RedirectResponse("/profiles", 303)
        form = await request.form()
        keep = form.get("keep") == "yes"
        if form.get("id"):
            return await bring_here(request, form, keep)
        return await send_away(request, form, keep)

    async def send_away(request, form, keep: bool):
        from lightning.security.keys import key_id
        from lightning.sync.copies import ensure_profile_id, schema_version
        from lightning.sync.passkey import normalize_passkey
        from .devices import move_to_phone
        found, to = listed_profile(session.root, str(form.get("db", ""))), str(form.get("to", ""))
        if found is None:
            return refused(request, "That profile is no longer there.")
        selected = str(found.db_path)
        if to == "new":
            from urllib.parse import urlencode
            return RedirectResponse("/profiles/send?" + urlencode(dict(db=selected, **({"keep": "yes"} if keep else {}))), 303)
        device = next((item for item in homes.known(devices) if item.device_id == to), None)
        address, code = str(form.get("endpoint", "") or form.get("address", "")).strip(), str(form.get("code", ""))
        with_digits = device is None
        shown = dict(find_db=selected, keep="yes" if keep else "", pc_name=this_name(devices, on_phone(request)), phones=[])

        def again(message: str, *, digits: bool = with_digits):
            if not digits:
                return page(request, "choose", error=message, status=400, selected_db=selected, dialog="move")
            if form.get("endpoint"):
                shown["phones"] = [dict(name=str(form.get("phone_name", ""))[:60] or "Phone", endpoint=address, mode="move")]
            return page(request, "send", error=message, status=400, send_name=found.profile.shown, **shown)

        if with_digits:
            try:
                if not address:
                    raise ValueError("Choose a device the search found, or type its address.")
                code = normalize_passkey(code)
            except ValueError as exc:
                return again(str(exc))
        if devices.role_for(selected) == "reader":
            return again("Another device has this profile open, or its lending record needs checking. Open it here first.")
        try:
            session.unlock(selected, str(form.get("password", "")))
        except ProfileError as exc:
            return again(str(exc))
        if session.journal is not None:
            session.close()
            app.state.container = None
            return again("This profile is edited on several devices at once. Open it and use Devices to choose the one it "
                         "lives on.", digits=False)
        db = session.container.db
        profile_id = ensure_profile_id(db)
        schema, kid, name, paths = schema_version(db), key_id(session.sync_key), session.name, session.paths
        session.close()
        app.state.container = None
        my_name = " ".join(str(form.get("pc_name", "")).split())[:60] or this_name(devices, on_phone(request))
        try:
            if device is not None:
                address = await asyncio.to_thread(homes.reach, devices, device)
            moved = await asyncio.to_thread(move_to_phone, devices, paths=paths, profile_id=profile_id, name=name,
                                            key_id=kid, schema=schema, address=address, code=code, pc_name=my_name,
                                            trusts=device.is_at if device is not None else None)
        except ProtocolError as exc:
            if device is not None and exc.code == "UNAUTHORIZED":  # it forgot this device, or has an older Lightning
                return again(f"{device.name} asks for its two digits this time. On it, choose From another device.", digits=True)
            return again(f"{exc}\n{name} stays here.")
        except (LinkDown, ValueError) as exc:
            return again(f"{exc}\n{name} stays here.")
        there = moved.done.home_name
        if keep:
            return page(request, "choose", notice=f"{name} now lives on {there}. You can still open it here.")
        gone = await asyncio.to_thread(homes.leave_nothing, devices, paths, profile_id, name, there)
        return page(request, "choose", notice=homes.left_notice(name, there, gone))

    async def bring_here(request, form, keep: bool):
        from contextvars import Context

        from lightning.security.keys import unwrap_key
        from lightning.sync.copies import CopyRejected
        from .instance import InstanceAlreadyRunning
        item = devices.find_borrowed(str(form.get("id", "")))
        if item is None:
            return chooser()

        def again(message: str):
            return page(request, "choose", error=message, status=400, selected_id=item.profile_id, dialog="move")
        attempts = AttemptGuard(item.node.paths.keys_path.with_name("attempts.json"))
        try:
            attempts.check()
            document = read_slot(item.node.paths.keys_path)
            try:
                key = unwrap_key(document, str(form.get("password", "")))
            except ValueError:
                attempts.failed()
                return again("The password is incorrect.")
            attempts.succeeded()
            devices.identity(this_name(devices, on_phone(request)))
            await asyncio.to_thread(Context().run, lambda: homes.bring_home(
                devices, item, Path(session.root), key, document, keep=keep))
        except LinkDown:
            return again(f"{item.home_name} did not answer. Open Lightning on it, on the same Wi-Fi, and try again.")
        except InstanceAlreadyRunning:
            return again("This profile is open in another Lightning window. Close it there first.")
        except (ProfileError, ProtocolError, CopyRejected) as exc:
            return again(homes.home_says(exc, item))
        except OSError:
            return again("The profile could not be saved here. Check the free space and try again.")
        there = item.home_name
        return page(request, "choose", notice=f"{item.name} now lives on this device." + (
            f" {there} can still open it." if keep else f" The old copy on {there} stays in its Recently removed for 30 days."))


TINTS = ("meadow", "azure", "rose", "nile")


def _changed(path: Path, locale: str) -> str:
    """When a profile's file last changed, in words: "today", "yesterday" or its date."""
    from lightning.core.dates import now
    from lightning.ui.date_text import day_text
    from lightning.ui.i18n import translate
    try:
        at = max(item.stat().st_mtime for item in (path, path.with_name(path.name + "-wal")) if item.exists())
    except (OSError, ValueError):
        return ""
    day = datetime.fromtimestamp(at, now().tzinfo).date()
    ago = (now().date() - day).days
    return {0: "changed today", 1: "changed yesterday"}.get(
        ago, translate("changed {date}", locale, date=day_text(day, locale)))


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def start_rows(session, devices, values: dict, *, phone: bool, fingerprint_offered) -> list[dict]:
    """The start page's cards, the most recently changed first. `selected_db` or `selected_id` names the one a refusal is
    about: it opens with the message in it, or in its `dialog`."""
    from lightning.sync.state import BorrowerState as At
    here = "On this phone" if phone else "On this PC"
    rows = []
    for info in values["profiles"]:
        db = str(info.db_path)
        rows.append(dict(name=info.shown, db=db, id="", where=here, changed=_changed(Path(db), str(values.get("locale", "en"))), at=_mtime(Path(db)),
                         fingerprint=fingerprint_offered(db), lent=devices.role_for(db) == "reader"))
    for item in values["borrowed"]:
        where = {At.BORROWING: here, At.SEALED: here + ", not handed back", At.RETURNING: "Going back to " + item.home_name,
                 At.NEEDS_REPAIR: "Taken back by " + item.home_name}.get(item.state, "Lives on " + item.home_name)
        rows.append(dict(name=item.name, db="", id=item.profile_id, where=where, changed="", home=item.home_name,
                         at=max(_mtime(item.node.paths.working_path), _mtime(item.node.paths.data_dir / "control.db")), on_phone="phone" in item.home_name.casefold(),
                         taken_back=item.state is At.NEEDS_REPAIR, going_home=item.state is At.RETURNING,
                         unsent=item.state in homes.UNSENT, needs_home=item.state not in (At.BORROWING, At.SEALED)))
    rows.sort(key=lambda row: (-row["at"], row["name"].casefold()))
    chosen = next((row for row in rows if (row["db"] and row["db"] == values.get("selected_db"))
                   or (row["id"] and row["id"] == values.get("selected_id"))), None)
    for n, row in enumerate(rows):
        # In an Arabic sentence a typed name is set apart: it keeps its own direction, and "Work" is never translated.
        said = "\u2068{}\u2069" if values.get("locale") == "ar" else "{}"
        row.update(said=said.format(row["name"]), said_home=said.format(row.get("home", "")))
        row.update(n=n, open=row is (chosen or rows[0]), tint=TINTS[sum(row["name"].encode()) % len(TINTS)], error="", dialog="")
    if chosen is not None and values.get("error"):
        chosen.update(error=values["error"], dialog=values.get("dialog", ""))
        chosen["open"] = True
    return rows


def _find_route(value: str) -> str:
    return value if value in ("connect", "move", "send") else "connect"


def _forget_reminders() -> None:
    """The closed-app reminders were written for the profile open last; the next profile opened writes its own."""
    from lightning.workflows import reminder_schedule
    with suppress(OSError):
        if (path := reminder_schedule.default_path()) is not None:
            reminder_schedule.clear(path)
