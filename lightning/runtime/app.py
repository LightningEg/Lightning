"""Profile screens and serialized access to the existing finance application."""
from __future__ import annotations

import asyncio
import re
import time
from contextlib import suppress
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlencode, urlsplit

from starlette.requests import Request
from starlette.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response

from lightning.core.limits import MAX_WORKSHEET_REQUEST_BYTES, MAX_STATEMENT_UPLOAD_FILES
from lightning.security.four_numbers import HiddenKeys
from lightning.ui.web import create_app

from .http import (MARKET_IMPORT_PATH, PRICE_CSV_PATH, MAX_IMPORT_CONFIRM_BODY, MAX_IMPORT_CONFIRM_FIELDS, MAX_MARKET_IMPORT_BODY,
                   MAX_IMPORT_MAP_BODY, MAX_WORKBOOK_BODY, PROFILE_FILE_PATH, WORKBOOK_PATHS, Credentials, Guard,
                   body_receiver, configure_memory_only_import_uploads, equal)
from .devices import Devices, home_state_message
from .borrow_screens import BorrowScreens, register as register_borrow_screens
from .device_screens import DeviceScreens, register as register_device_screens
from .profile_screens import ProfileScreens, register as register_profile_screens
from .restore_screens import register as register_restore_screens
from .start_screens import Nearby, StartScreens, register as register_start_screens
from .roles import READ_ONLY_REFUSAL

READ_ONLY_PATH = "/__read-only"
# Where the phone draws Settings › Password, the refused forms included: its rows ask the phone about the fingerprint and Recents.
PASSWORD_PAGES = ("/profiles", "/profiles/password", "/profiles/four")
from .session import CannotOpen, ProfileError, ProfileSession
from .way_back_screens import register as register_way_back

_DEFAULT_FORM_FIELDS = 2_000
_IMPORT_CONFIRM_FORM_FIELDS = MAX_IMPORT_CONFIRM_FIELDS


def _form_field_limit(path: str) -> int:
    if re.fullmatch(r"/accounts/\d+/import/sheets", path):
        return 100
    if re.fullmatch(r"/accounts/\d+/import/\d+/confirm", path):
        return _IMPORT_CONFIRM_FORM_FIELDS
    return _DEFAULT_FORM_FIELDS


def _form_part_limit(path: str) -> int:
    if re.fullmatch(r"/accounts/\d+/import/sheets", path):
        return MAX_WORKSHEET_REQUEST_BYTES
    # The mapping page carries the CSV as base64 in one multipart text field.
    if re.fullmatch(r"/accounts/\d+/import/map", path):
        return MAX_IMPORT_MAP_BODY
    # A large CSV can include a correspondingly long notes cell in one review row.
    if re.fullmatch(r"/accounts/\d+/import/\d+/confirm", path):
        return MAX_IMPORT_CONFIRM_BODY
    if path == MARKET_IMPORT_PATH:
        return MAX_MARKET_IMPORT_BODY
    if path == PRICE_CSV_PATH:
        return MAX_IMPORT_MAP_BODY
    if path in WORKBOOK_PATHS:
        return MAX_WORKBOOK_BODY  # the upload, and the review's base64 copy of it
    return 512 * 1024


def _form_file_limit(path: str) -> int:
    # Only the initial CSV upload, the market price file, the price CSV and "Open a profile file" accept a file
    # part. Rejecting files on every other form avoids creating spooled temporary files on those routes.
    if re.fullmatch(r"/accounts/\d+/import", path):
        return MAX_STATEMENT_UPLOAD_FILES
    return 1 if path in (MARKET_IMPORT_PATH, PRICE_CSV_PATH, PROFILE_FILE_PATH) or path in WORKBOOK_PATHS else 0


class _Alone:
    """The gate's lock for whatever may change or close the profile: it waits for a running copy and for the page under
    way. A page that only reads takes `pages` alone, so tabs open while a copy is written (3.3.0 made them wait
    seconds on a phone). Always in this order, copy then page, so the two can never wait for each other."""

    def __init__(self):
        self.copy, self.pages = asyncio.Lock(), asyncio.Lock()

    async def acquire(self) -> bool:
        await self.copy.acquire()
        try:
            await self.pages.acquire()
        except BaseException:   # cancelled while waiting
            self.copy.release()
            raise
        return True

    def release(self) -> None:
        self.pages.release()
        self.copy.release()

    def locked(self) -> bool:
        return self.pages.locked()

    async def __aenter__(self):
        await self.acquire()

    async def __aexit__(self, *_):
        self.release()


class SessionGate:
    """Serialize entire requests, including awaits, with lifecycle transitions.

    Every write also carries the token rendered with its profile. An old tab can
    never write into a new profile, even if it submits after that profile unlocks.
    """
    def __init__(self, app, session: ProfileSession):
        self.app, self.session = app, session
        session.copy_after_page = True
        self.mutex = _Alone()
        self.outside_task = self.daily_task = None
        self.copied = ("", "")   # the profile and the day whose copy is known to be there

    async def set_mode(self, mode: str) -> None:
        """Sync's mode change for the open profile (lightning.runtime.devices.AppBridge), between requests."""
        async with self.mutex:
            try:
                self.session.set_mode(mode)
            finally:
                self.app.state.container = self.session.container

    async def close_profile(self, live: Path) -> None:
        """Another device became this profile's home (NF-4O): lock it if it is the one open here."""
        async with self.mutex:
            paths = self.session.paths
            if paths is not None and Path(paths.db_path) == live:
                self.session.close()
                self.app.state.container = None

    def device_line(self) -> tuple[str, str, dict]:
        """The status line under the header while a ledger is borrowed or lent, and its action.

        The line is an i18n template; ``values`` holds the placeholders (for example ``name``).
        """
        devices, session = getattr(self, "devices", None), self.session
        if session.journal is not None:
            runtime = session.journal
            pending = runtime.store.pending_count()
            return (f"{pending} edits waiting for the home" if pending else "Synchronized profile", "", {})
        if devices is None or session.paths is None:
            return "", "", {}
        if session.borrowed is not None:
            if session.role.writable:
                if session.borrowed_home:
                    return "Borrowed from {name}", "hand-back", {"name": session.borrowed_home}
                return "Borrowed from your phone", "hand-back", {}
            return "Read only on this PC: your records are going home or need repair.", "", {}
        try:
            lending = devices.lending_state(session.paths)
            line, values = home_state_message(devices.home_node(session.paths) if lending == "ok" else None, lending)
        except Exception:  # noqa: BLE001 - an unreadable record shows as needing the Devices page
            line, values = "The lending record of your records needs checking.", {}
        return line, ("take-back" if line else ""), values

    def outside_row(self, path: str):
        """For the phone's Settings › Backup: None when the phone cannot keep a copy outside the app, else its
        status (BT-2AI3). Loading Settings or Home is also when a due copy is written, at most once a day."""
        return self._kept_row(getattr(self, "outside", None), path)

    def google_row(self, path: str):
        """The same for the copy Google's phone backup takes (3.3, `lightning.runtime.google_copy`)."""
        return self._kept_row(getattr(self, "google", None), path)

    def _kept_row(self, keeper, path: str):
        if keeper is None or path not in ("/", "/home", "/settings") or self.session.container is None:
            return None
        try:
            if self.outside_task is None or self.outside_task.done():   # one copy at a time; the other waits for the next page
                job = keeper.reserve(self.session)
                if job:
                    self.outside_task = asyncio.create_task(self._outside_copy(keeper, job, self.session.paths))
            profile = self.session.paths.profile if self.session.paths is not None else None
            return keeper.status(profile.profile_id if profile is not None else "") if path == "/settings" else None
        except Exception:  # noqa: BLE001 - a bridge that cannot answer offers no row
            return None

    def daily_copy(self, path: str) -> None:
        """The day's copy, made after a page so that nobody waits for it: the first page of a profile just opened, whichever
        it is, and Home when a profile stays open for days (3.3)."""
        session = self.session
        first = getattr(session, "copy_waiting", False) and not path.startswith(("/profiles", "/sync/", "/__"))
        if (not (first or path in ("/", "/home")) or session.container is None or session.journal is not None or session.borrowed is not None
                or not session.role.writable or session.paths is None or session.paths.profile is None
                or (self.daily_task is not None and not self.daily_task.done())):
            return
        from lightning.database.backup import _today, backed_up_today
        session.copy_waiting = False
        due = (str(session.paths.db_path), _today())
        if self.copied == due:
            return
        if backed_up_today(session.paths.backups_dir, session.paths.db_path):
            self.copied = due
        else:
            self.daily_task = asyncio.create_task(self._daily_copy(session.paths))

    async def _daily_copy(self, paths):
        from lightning.database.backup import backup
        from lightning.database.connection import Database

        def copy(key):
            db = Database(paths.db_path, key=key, read_only=True)   # this thread's own connection
            try:
                backup(db, paths.backups_dir)
            finally:
                db.close()
        async with self.mutex.copy:   # nothing is saved or closed meanwhile, and pages still open
            key = await self._copy_key(paths)
            if key is not None:
                with suppress(Exception):   # tried again when Home is opened next
                    await asyncio.to_thread(copy, key)

    async def _copy_key(self, paths) -> bytes | None:
        """The open profile's key for a copy's own connection, once the page that asked is sent; None when it closed."""
        async with self.mutex.pages:
            if self.session.paths is not paths or self.session.container is None:
                return None
            return self.session.container.db.copy_key()

    def _only_reads(self, scope) -> bool:
        """A page of the open profile, which may be drawn while a copy is written. Everything else waits for the copy:
        saves, the profile's own screens, and a borrowed or synchronized profile."""
        session, path = self.session, scope.get("path", "")
        return (scope["method"] in ("GET", "HEAD") and path != "/profiles" and not path.startswith(("/profiles/", "/sync/", "/__"))
                and session.container is not None and session.borrowed is None and session.journal is None)

    async def _outside_copy(self, keeper, job, paths):
        from .profile_file import write_profile_file

        try:
            # The initiating request finishes before this job reads the key.
            # Only the snapshot needs the open profile. Use a worker-owned SQLCipher
            # connection; pages stay open, and Android folder writes then proceed without any lock.
            async with self.mutex.copy:
                key = await self._copy_key(paths)
                if key is None:
                    keeper.retry()
                    return
                saved = await asyncio.to_thread(write_profile_file, paths, key, keeper.staging)
            await asyncio.to_thread(keeper.deliver, job, saved)
        except Exception as error:
            keeper.failed(error)

    async def change_role(self, role) -> None:
        """Change the open profile's role between requests, never during one (multi-device task 06)."""
        async with self.mutex:
            try:
                self.session.change_role(role)
            finally:
                self.app.state.container = self.session.container

    def recents_row(self, path: str) -> str:
        """For Settings › Password: "" when the phone has no Recents switch, else "on" (hidden) or "off"."""
        recents = getattr(self, "recents", None)
        if path not in PASSWORD_PAGES or recents is None:
            return ""
        try:
            return "on" if recents.hidden() else "off"
        except Exception:  # noqa: BLE001 - a bridge that cannot answer offers no row
            return ""

    def fingerprint_row(self, path: str) -> str:
        """For Settings › Password and setup's step 6 (IV-11N2): "" when fingerprint unlock is not offered here, else
        "on" or "off"."""
        fingerprint = getattr(self, "fingerprint", None)
        session = self.session
        if (path not in (*PASSWORD_PAGES, "/start/phone") or fingerprint is None or session.container is None or session.borrowed is not None
                or session.paths is None or session.paths.profile is None or not fingerprint.available()):
            return ""
        return "on" if fingerprint.enabled(session.paths.profile.profile_id) else "off"

    def no_way_back(self, path: str) -> bool:
        """For Settings: a forgotten password could not be replaced on this device, so its row wears a "!"."""
        session = self.session
        if path != "/settings" or session.container is None or session.borrowed is not None or session.paths is None:
            return False
        try:
            return session.recovery_state()[0] != "four"
        except (ProfileError, OSError, ValueError):
            return True

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        generation = self.session.token
        path = scope.get("path", "")
        if path.startswith("/static/") and scope["method"] in ("GET", "HEAD"):
            # Stylesheets, scripts and fonts never touch the ledger (backend roadmap B3): they no longer wait
            # behind a slow page, so a phone's page paints while its numbers are still being worked out.
            scope.setdefault("state", {}).update(phone=getattr(self, "phone", False))
            return await self.app(scope, receive, send)
        async with self.mutex.pages if self._only_reads(scope) else self.mutex:
            request = Request(scope)
            profile_route = request.url.path == "/profiles" or request.url.path.startswith("/profiles/")
            public = profile_route or request.url.path.startswith("/static/")
            if not public and self.session.container is None and self.session.paths is None:
                return await RedirectResponse("/profiles", 303)(scope, receive, send)
            if not public and self.session.container is None:
                # Sync closed the ledger for a moment (a returned copy going in): wait, not the chooser.
                return await RedirectResponse("/profiles/checking", 303)(scope, receive, send)
            if scope["method"] not in ("GET", "HEAD") and not profile_route and not self.session.role.writable:
                line, _, values = self.device_line()
                line = line.format(**values) if values else line
                if request.headers.get("x-requested-with") == "fetch":  # an inline save shows this text as is
                    text = f"{line}. Nothing was saved." if line else READ_ONLY_REFUSAL
                    return await PlainTextResponse(text, 403)(scope, receive, send)
                # A form: say so in a page of the app, with who has the ledger and a way on (see read_only_page).
                scope = dict(scope, method="GET", path=READ_ONLY_PATH, raw_path=READ_ONLY_PATH.encode(),
                             query_string=b"")
            elif scope["method"] not in ("GET", "HEAD"):
                if generation != self.session.token:
                    return await PlainTextResponse("Profile changed. Reload before submitting.", 409)(scope, receive, send)
                body = scope["state"]["request_body"]
                parsed = Request(scope, body_receiver(body))
                selected = ""
                try:
                    async with parsed.form(max_files=_form_file_limit(request.url.path),
                                           max_fields=_form_field_limit(request.url.path),
                                           max_part_size=_form_part_limit(request.url.path)) as form:
                        token = form.get("csrf" if profile_route else "__session", "")
                        expected = self.session.csrf if profile_route else self.session.token
                        valid = isinstance(token, str) and equal(token, expected)
                        selected = str(form.get("db", ""))
                except Exception:
                    valid = False
                if (not valid and request.url.path in ("/profiles/unlock", "/profiles/new")
                        and self.session.container is not None):
                    # The unlock form, or a new profile's last step, sent twice (Enter and a click, or a slow phone's
                    # second tap): the first opened the profile and renewed the token. Open the app (2AC, BT-12BA).
                    return await RedirectResponse("/", 303)(scope, receive, send)
                if not valid and request.url.path == "/profiles/unlock":  # still locked: the form again, password empty
                    again = "/profiles/unlock" + (f"?{urlencode({'db': selected})}" if selected else "")
                    return await RedirectResponse(again, 303)(scope, receive, send)
                if not valid:
                    return await PlainTextResponse("This form expired. Reload the page and try again.", 403)(scope, receive, send)
            line, device_action, device_values = self.device_line()
            scope.setdefault("state", {}).update(fingerprint_row=self.fingerprint_row(request.url.path),
                                                 no_way_back=self.no_way_back(request.url.path),
                                                  recents_row=self.recents_row(request.url.path),
                                                  outside_row=self.outside_row(request.url.path) if scope["method"] == "GET" else None,
                                                  google_row=self.google_row(request.url.path) if scope["method"] == "GET" else None,
                                                  borrowed_from=self.session.borrowed_home if self.session.borrowed is not None else None,
                                                  secure_profiles=True, goes_back=(
                                                      self.session.journal is None and self.session.borrowed is None
                                                      and self.session.role.writable), csrf=self.session.csrf, profile_name=getattr(self.session, "name", ""),
                                                  phone=getattr(self, "phone", False),
                                                  session_token=self.session.token,
                                                  read_only=not self.session.role.writable,
                                                  device_line=line, device_action=device_action,
                                                  device_line_values=device_values)
            self.app.state.container = self.session.container
            if scope["method"] == "GET":
                self.daily_copy(request.url.path)
            play = getattr(self.app.state, "play_store", None)
            if play is not None and self.session.container is not None and scope["method"] == "GET":
                play.tend()  # never waits: Google Play is asked in a thread of its own (BT-12BA)
            updates = getattr(self, "updates", None)
            if self.session.journal is not None and self.session.journal.task is None:
                self.session.journal.start(self, files_dir=self.session.root.parent if getattr(self, "phone", False) else None)
            if self.session.container is not None and request.url.path not in ("/profiles/health", "/profiles/nearby") and not request.url.path.startswith("/static/"):
                self.session.last_activity = time.monotonic()
            if updates is not None and updates.after_update and scope["method"] == "GET" and path in ("/", "/profiles"):
                success = False

                async def chooser_response(message):
                    nonlocal success
                    if message["type"] == "http.response.start":
                        success = message["status"] == 200
                    await send(message)

                await self.app(scope, receive, chooser_response)
                if success:
                    updates.chooser_loaded()
            else:
                await self.app(scope, receive, send)


def profile_app(credentials: Credentials, root: Path | str | None = None, devices: Devices | None = None,
                *, phone: bool = False, sms=None, biometric=None, stay=None, files=None, updates=None, recents=None,
                billing=None, outside=None, google=None):
    """`phone`: the Android app, whose pages use the phone frame and screens (guideline Part C). `sms`: where
    bank messages come from on that phone (`lightning.sms_imports.SmsSource`), or None. `biometric`: the phone's
    optional fingerprint unlock (`lightning.security.biometric.FingerprintUnlock`), or None: never on a PC.
    `stay`: staying signed in on the phone (the same slots over `StayBridge`, no prompt), or None: never on a PC.
    `files`: where the phone saves downloads (`lightning.runtime.phone_files.FileSaver`), or None.
    `updates`: the Windows app's `UpdateController` (Settings › Lightning version), or None: never elsewhere.
    `recents`: the phone's "Hide in recent apps" switch (`hidden()`, `set_hidden(bool)`; NF-11B6), or None.
    `billing`: Google Play Billing in the Play build (`lightning.ui.play_store.PlayBilling`), or None: the GitHub APK and
    the PC sell themes on the website instead. `outside`: the phone's copy outside the app
    (`lightning.runtime.outside_copy.OutsideCopy`; BT-2AI3), or None. `google`: the copy Android's own Google backup takes
    (`lightning.runtime.google_copy.GoogleCopy`), or None."""
    configure_memory_only_import_uploads()
    session = ProfileSession(root)
    session.borrowed_home = ""
    app = create_app(None)
    if phone:
        from lightning.ui.phone.router import mount_phone
        mount_phone(app)  # the phone's own routes first (3AY4); the shared routes answer what it does not own
    else:
        from lightning.ui.pc import mount_pc
        mount_pc(app)   # V2: the five main pages, the phone's own, in the PC's frame
    app.state.profile_session = session
    from .journal_ui_routes import journal_ui_router
    from .journal_enrollment_routes import journal_enrollment_router
    from .journal_setup_routes import journal_setup_router
    from .journal_recovery_routes import journal_recovery_router
    app.include_router(journal_ui_router(session))
    app.include_router(journal_enrollment_router(session))
    app.include_router(journal_recovery_router(session))
    app.state.sms_source = sms
    from lightning.ui.play_store import PlayDesk
    app.state.play_store = PlayDesk(billing) if phone and billing is not None else None
    if phone and files is not None:
        from .phone_files import PhoneSaves
        gate = SessionGate(PhoneSaves(app, files), session)  # inside the gate: only authorized files (2F)
    else:
        gate = SessionGate(app, session)
    devices = devices if devices is not None else Devices()
    session.hidden = HiddenKeys(devices.root / "recovery")   # beside this device's other private files, never in a profile
    app.include_router(journal_setup_router(session, devices))
    gate.devices = devices
    gate.phone = phone
    app.state.updates = updates
    gate.updates = updates
    if updates is not None:  # what only the profile app knows: how to lock, and what is borrowed
        updates.devices, updates.lock_profile = devices, session.close
        updates.profiles_root, updates.borrowed_root = session.root, devices.root / "borrowed"
    fingerprint = biometric if phone else None
    gate.fingerprint = fingerprint
    gate.recents = recents if phone else None
    gate.outside = outside if phone else None
    gate.google = google if phone else None
    # Stay signed in (owner, 2026-11-01): the phone opens the profile by itself until Lock, and never locks for idling.
    kept = stay if phone else None

    def open_profile_id() -> str:
        if session.container is None or session.paths is None or session.paths.profile is None:
            return ""
        return session.paths.profile.profile_id

    def kept_on() -> bool:
        profile_id = open_profile_id()
        return kept is not None and bool(profile_id) and kept.enabled(profile_id)

    def keep_signed_in(form) -> None:
        """After an unlock on the phone: "Stay signed in" ticked wraps the data key in a Keystore key that needs no
        fingerprint (only an unlocked phone); unticked removes it. A read-only copy is never kept."""
        profile_id = open_profile_id()
        if kept is None or not profile_id or not session.role.writable or session.data_key is None:
            return
        if form.get("stay") == "yes":
            kept.enrol(profile_id, session.data_key)
        else:
            kept.disable(profile_id)

    async def open_kept(found) -> bool:
        """Opening the app on the phone: a profile kept signed in opens without its password. Anything that does
        not work (the phone is locked, the key changed) leaves the profile list, as before."""
        from lightning.security.biometric import Outcome
        if kept is None or session.container is not None:
            return False
        for info in found:
            selected = str(info.db_path)
            try:
                profile_id, ident = session.fingerprint_target(selected)
            except (ProfileError, OSError, ValueError):
                continue
            if not profile_id or not kept.enabled(profile_id) or devices.role_for(selected) == "reader":
                continue
            result = await asyncio.to_thread(kept.unlock, profile_id, ident)
            if result.outcome is not Outcome.OK:
                continue
            try:
                session.unlock_with_key(selected, result.key)
                if session.journal is None:
                    devices.after_unlock(session.paths)
            except CannotOpen:
                return False   # the profile list leads on to the way back
            except Exception:  # noqa: BLE001 - the password screen says what is wrong
                continue
            app.state.container = session.container
            return True
        return False

    async def expire_sessions():
        while True:
            await asyncio.sleep(1)
            async with gate.mutex:
                if (session.container and time.monotonic() - session.last_activity >= session.idle_seconds
                        and not kept_on()):
                    borrowed, return_key = session.borrowed, session.sync_key
                    session.close()
                    session.ask_fingerprint = True
                    app.state.container = None
                    if borrowed is not None:  # idle lock: hand back if the phone answers, else seal (review L13)
                        # The transfer holds the borrower file lock across the snapshot.
                        asyncio.get_running_loop().run_in_executor(None, devices.hand_back_or_seal, borrowed, return_key)

    @asynccontextmanager
    async def lifespan(_app):
        devices.start(asyncio.get_running_loop(), session, gate)
        expiry = asyncio.create_task(expire_sessions())
        try:
            yield
        finally:
            expiry.cancel()
            with suppress(asyncio.CancelledError):
                await expiry
            for copy in (gate.outside_task, gate.daily_task):   # a copy being written is finished, never cut
                if copy is not None:
                    await copy
            borrowed, return_key = session.borrowed, session.sync_key
            session.close()
            app.state.container = None
            if borrowed is not None:
                # Closing Lightning on the PC: hand back if the phone answers, else keep the lend sealed here.
                with suppress(Exception):
                    await asyncio.to_thread(devices.hand_back_or_seal, borrowed, return_key)
            devices.stop()

    app.router.lifespan_context = lifespan

    @app.get("/profiles/health")
    async def health():
        # Locked means closed. While sync briefly closes an open ledger (a returned copy going in) it is not.
        return JSONResponse({"ok": True, "locked": session.paths is None, "session": session.token})

    @app.get("/profiles/checking")
    async def checking(request: Request):
        """While a copy a PC handed back goes in, the phone's ledger is closed for a moment: wait here."""
        if session.container is not None:
            return RedirectResponse("/", 303)
        if session.paths is None:
            return RedirectResponse("/profiles", 303)
        return page(request, "checking")

    @app.get(READ_ONLY_PATH)
    async def read_only_page(request: Request):
        """A form saved while this device only reads the ledger: the gate turns that POST into this page."""
        from lightning.ui import web
        if session.container is None or session.role.writable:
            return RedirectResponse("/", 303)
        action = gate.device_line()[1]
        came_from = urlsplit(request.headers.get("referer", ""))
        back = came_from.path + (f"?{came_from.query}" if came_from.query else "")
        if not back.startswith("/") or back.startswith("//") or came_from.path == READ_ONLY_PATH:
            back = "/"
        return web.render(request, "read_only.html", 403, holder=lent_to(), action=action, back=back,
                          refusal=READ_ONLY_REFUSAL)

    def lent_to() -> str:
        """The PC this phone's ledger is lent to, or "" when it reads only for another reason."""
        from lightning.sync.state import HomeState
        if session.borrowed is not None or session.paths is None or devices.lending_state(session.paths) != "ok":
            return ""
        node = devices.home_node(session.paths)
        home = node.model if node is not None else None
        if home is None or home.state is not HomeState.LENT or home.active is None:
            return ""
        peer = node.store.peer(home.active.grant.borrower_id)
        return peer.name if peer else "A PC"

    @app.post("/__activity")
    async def activity():
        # Admitted under the current profile token; JS sends only in response to
        # trusted keyboard/pointer input, never from the background health poll.
        return Response(status_code=204)

    screens = register_profile_screens(app, ProfileScreens(session, devices, gate, fingerprint, kept, open_kept, keep_signed_in))
    page, action = screens.page, screens.action
    register_way_back(app, session, devices, page)
    register_restore_screens(app, session, devices, page)

    @app.post("/profiles/recents")
    async def recents_switch(request: Request):
        """Settings › This phone › Hide in recent apps (NF-11B6): on by default; a phone setting, not the profile's,
        so it holds while the profile is locked too."""
        if gate.recents is not None:
            form = await request.form()
            gate.recents.set_hidden("1" in form.getlist("on"))
        return RedirectResponse("/profiles", 303)   # Settings › Password while open, the profile list while locked

    @app.post("/profiles/outside-copy")
    async def outside_copy(request: Request):
        """Settings › Backup › Keep a copy outside the app (BT-2AI3): choose the folder, or stop. A phone setting:
        the folder belongs to the phone, not to one profile."""
        if gate.outside is not None:
            form = await request.form()
            if gate.outside_task is not None and not gate.outside_task.done():
                return PlainTextResponse("A backup is in progress. Try again when it finishes.", status_code=409)
            if form.get("action") == "retry":
                gate.outside.retry()
            elif form.get("action") == "stop":
                gate.outside.stop()
            else:
                gate.outside.choose()
        return RedirectResponse("/settings" if session.container else "/profiles", 303)

    @app.post("/profiles/google-copy")
    async def google_copy(request: Request):
        """Settings › Backups › In your Google backup (3.3): on by default; off empties what Google may take."""
        if gate.google is not None:
            form = await request.form()
            if gate.outside_task is not None and not gate.outside_task.done():
                return PlainTextResponse("A backup is in progress. Try again when it finishes.", status_code=409)
            gate.google.turn("1" in form.getlist("on"))
        return RedirectResponse("/settings" if session.container else "/profiles", 303)

    register_device_screens(app, DeviceScreens(session, devices, gate, page))
    nearby = Nearby(devices)
    register_borrow_screens(app, BorrowScreens(session, devices, page, action, kept, open_profile_id, nearby))
    register_start_screens(app, StartScreens(session, devices, page, kept, nearby, fingerprint))

    secured = Guard(gate, credentials)
    secured.session = session  # Lifecycle tests inspect synthetic state only.
    secured.gate = gate  # The sync service (task 07) changes roles through gate.change_role.
    return secured
