"""The profile lifecycle screens: the list, new profile, unlock (password and fingerprint), recovery and the
security settings of an open profile (IT-9K). Moved out of `profile_app` unchanged; restore, devices, borrowing
and Lock live in `restore_screens`, `device_screens` and `borrow_screens`. A route here sees the session, the
devices and the gate only through `ProfileScreens`."""
from __future__ import annotations

import asyncio
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from starlette.requests import Request
from starlette.responses import RedirectResponse

from lightning.database.backup import list_backups
from lightning.database.seed import CASH_ASSETS
from lightning.security.keys import SUGGESTED_QUESTIONS, suggest_password
from lightning.ui.entitlements import use_folder as use_licence_folder
from lightning.ui.i18n import BROWSER_UI, localize_html
from lightning.ui.web import templates

from .paths import choose_data_root, discover_profiles, legacy_database_candidates, listed_profile
from .roles import SessionRole
from .session import CannotOpen, ProfileError, RestoreNeedsRepair


def could_not_finish(exc: Exception) -> str:
    """Never render native exception strings (paths, SQL, secrets); the error's kind alone helps a report."""
    return ("The operation could not finish. Your existing database was not replaced. Check the folder permissions, "
            f"available space and app version ({type(exc).__name__}).")


SKIES = {"hello": "night", "vault": "late", "pay": "late", "sort": "first", "safe": "dawn", "build": "rise"}
TOUR_SEEN = "lightning_tour_seen"  # Start fresh shows the tutorial until this device has seen it (owner, 2026-12-23)
PROFILE_STEPS = 4   # the profile's name, password and question, then its recovery key
SETUP_STEPS = 8     # the phone goes on: first account, salary, cash wallet, this phone (ui/phone/start.py)
LEGACY_GONE = "That old database is no longer there. Go back to profiles and choose again."


def legacy_databases() -> tuple[Path, ...]:
    """Old ``data/lightning.db`` files from running ``python -m lightning`` before profiles were encrypted (IT-2C2).
    Pages name one by its index in this list, never by a path taken from the request."""
    return legacy_database_candidates(project_root=Path(__file__).resolve().parents[2], cwd=Path.cwd())


def legacy_choice(value: object) -> Path | None:
    """The old database an index from the request names; None for no index; ProfileError for a bad one."""
    text = str(value or "")
    if not text:
        return None
    found = legacy_databases()
    if not text.isdigit() or int(text) >= len(found):
        raise ProfileError(LEGACY_GONE)
    return found[int(text)]


@dataclass
class ProfileScreens:
    """What the screens need from `profile_app`, and what they hand back for the routes that stay there."""
    session: Any
    devices: Any
    gate: Any
    fingerprint: Any                       # the phone's fingerprint unlock, or None
    kept: Any                              # staying signed in on the phone, or None
    open_kept: Callable[..., Any]
    keep_signed_in: Callable[[Any], None]
    page: Callable[..., Any] = None        # set by register(): render a profile screen
    action: Callable[..., Any] = None      # set by register(): run an operation, then show its result
    fingerprint_possible: Callable[[], bool] = None
    fingerprint_page: Callable[..., Any] = None


def register(app, screens: ProfileScreens) -> ProfileScreens:
    session, devices, fingerprint, kept = screens.session, screens.devices, screens.fingerprint, screens.kept
    open_kept, keep_signed_in = screens.open_kept, screens.keep_signed_in
    opening = {"sail": True}

    def locale_of(request: Request) -> str:
        locale = request.cookies.get("lightning_ui_locale", "en")
        return locale if locale in ("en", "ar") else "en"

    def shown(request: Request, template: str, locale: str, status: int, values: dict):
        response = templates.TemplateResponse(request, template, values, status_code=status)
        if locale == "ar":
            response.body = localize_html(response.body.decode("utf-8")).encode("utf-8")
            response.headers["content-length"] = str(len(response.body))
        return response

    def scene_for(request: Request, mode: str, values: dict):
        """The onboarding screen a mode is drawn as (IV-11AU): its template, stop on the river, back and step."""
        on_phone = getattr(request.state, "phone", False)
        total = SETUP_STEPS if on_phone else PROFILE_STEPS
        if mode == "setup":
            return "setup", "name", "/profiles" if on_phone else "/profiles?begin=1", 1, total
        if mode == "recovery-key":
            return "key", "key", "", PROFILE_STEPS, total
        if mode == "choose" and not any(values[k] for k in ("profiles", "borrowed", "backups", "legacy_found", "removed_count")):
            # The PC's three ways in come after its first screen; a folder choice or an error lands on them.
            if not on_phone and (values["error"] or "begin" in request.query_params or "root" in request.query_params):
                return "begin", "start", "/profiles", 0, 0
            return "welcome", "hello", "", 0, 0
        return None

    def river(request: Request, template: str, stop: str, back="", n=0, total=0, *, status=200, **values):
        from lightning.samples.tour import scenes
        from lightning.ui.web import ARABIC_UI_SRC
        values.setdefault("locale", locale_of(request))
        return shown(request, f"onboarding/{template}.html", values["locale"], status, values | dict(
            stop=stop, sky=SKIES.get(stop, "day"), back=back, n=n, total=total, tour=scenes(),
            arabic_ui_src=ARABIC_UI_SRC if values["locale"] == "ar" else ""))

    def page(request: Request, mode: str, *, error="", status=200, **context):
        locale = locale_of(request)
        values = dict(mode=mode, csrf=session.csrf, error=error, root=str(session.root), borrowed=[],
                      journal_enabled=session.journal is not None,
                      is_borrowed=session.borrowed is not None, writable=session.role.writable,
                      profiles=[], backups=[], evidence=[], restore_repair=False, finish_setup=False, selected="", backup="", name="", recovery="",
                      active_name=session.name, notice="", suggestion="", chosen_password="",
                      questions=SUGGESTED_QUESTIONS, question="", new_recovery="", locale=locale,
                      profile_currencies=CASH_ASSETS, currency="EGP", legacy="", legacy_found=[],
                      arabic_translations=BROWSER_UI if locale == "ar" else {})
        if mode == "choose":
            values.update(choices(context))
        if mode == "choose":  # NF-4O: the greeting follows the hour, as Home's does
            from lightning.core.dates import now
            from lightning.ui.phone.screens.home import greeting_at
            values["part"] = {"Good morning": "morning", "Good afternoon": "afternoon"}.get(greeting_at(now().hour), "evening")
        if mode == "setup" and not context.get("suggestion"):
            values["suggestion"] = suggest_password()
        if mode == "manage":
            values["question"] = session.current_question()
            values["borrowed_id"] = session.borrowed.model.profile_id if session.borrowed else ""
        if mode == "unlock":
            values["fingerprint"] = fingerprint_offered(str(context.get("selected", "")))
            values["stay_offered"] = kept is not None and kept.available()
        from lightning.runtime import file_picker
        values["can_pick"] = file_picker.current() is not None and not getattr(request.state, "phone", False)
        values.update(context)
        if mode == "choose":  # after the context: a refused password or move shows in its own card
            from .start_screens import start_rows
            values["rows"] = start_rows(session, devices, values, phone=bool(getattr(request.state, "phone", False)),
                                        fingerprint_offered=fingerprint_offered)
            values["stay_offered"] = kept is not None and kept.available()
            # Once: the sheet rises over the loading screen's river as the app opens, and the fingerprint is asked for
            # without a tap, then and after the profile locked by itself. Never after Lock, a refusal or a cancelled prompt.
            asking = request.method == "GET" and bool(values["rows"])
            values["arriving"], values["ask_fingerprint"] = asking and opening["sail"], asking and session.ask_fingerprint
            if asking:
                opening["sail"] = session.ask_fingerprint = False
        if mode == "restore" and values["selected"] and not values["backup"]:
            with suppress(OSError, ValueError):
                paths = listed_profile(session.root, values["selected"])
                values["backups"] = [dict(path=str(item.path), label=item.path.name, db=str(paths.db_path))
                                     for item in list_backups(paths.backups_dir, paths.db_path)] if paths else []
        values["journal_restore"] = (mode == "restore" and bool(values["backup"])
            and Path(values["backup"]).with_suffix(".journal-manifest.json").is_file())
        if mode == "nearby":
            return shown(request, "partials/find_list.html", locale, status, values)
        scene = scene_for(request, mode, values)
        if scene:
            return river(request, *scene, status=status, **values)
        if mode == "manage" and getattr(request.state, "phone", False) and session.container is not None and session.borrowed is None:
            from lightning.ui import web   # inside the phone's own frame, with its way back (owner, 2026-12-28)
            keys = ("csrf", "error", "notice", "question", "questions", "new_recovery", "journal_enabled")
            return web.render(request, "phone/password.html", status, **{key: values[key] for key in keys})
        return shown(request, "profiles.html", locale, status, values)

    def choices(context) -> dict:
        """What the start page lists: every profile here, those that live on a paired device, and where one can move."""
        from . import homes, removed
        found, backups = context.get("profiles"), context.get("backups")
        try:
            if found is None:
                found = discover_profiles(session.root)
            root = Path(session.root)
            kept_items = removed.items(devices, root)
            return dict(profiles=found, backups=backups or [], borrowed=devices.borrowed(), targets=homes.known(devices),
                        removed_count=len(kept_items), just_removed=next(
                            (item for item in kept_items if item.key == context.get("removed_key")), None))
        except (OSError, ValueError):
            return dict(targets=[], removed_count=0, just_removed=None)

    async def action(request, mode, operation, **context):
        try:
            result = operation()
            app.state.container = session.container
            return result or RedirectResponse("/" if session.container else "/profiles", 303)
        except CannotOpen:
            return RedirectResponse("/profiles/back", 303)
        except ProfileError as exc:
            return page(request, mode, error=str(exc), status=400,
                        restore_repair=isinstance(exc, RestoreNeedsRepair),
                        finish_setup=not str(exc).startswith(("The password is incorrect", "Too many wrong tries")), **context)
        except Exception as exc:
            return page(request, mode, error=could_not_finish(exc), status=400, finish_setup=True, **context)

    @app.get("/profiles")
    async def profiles(request: Request):
        if session.container:
            notice = "Your PC copy is ready in Choose a profile." if request.query_params.get("pc_copy") == "ready" else ""
            return page(request, "manage", notice=notice)
        if session.paths is not None:
            return RedirectResponse("/profiles/checking", 303)
        try:
            root_value = request.query_params.get("root")
            if root_value:
                from .devices import recover_moves
                session.root = choose_data_root(root_value)
                use_licence_folder(session.root / "cosmetics")
                await asyncio.to_thread(recover_moves, devices, Path(session.root))  # a move cut off in this folder (BT-4O)
            from . import homes, removed
            await asyncio.to_thread(removed.sweep, devices, Path(session.root))
            homes.finish_moves(devices)
            found = discover_profiles(session.root)
            before = session.way_back
            if not root_value and await open_kept(found):
                return RedirectResponse("/", 303)
            if session.way_back is not before and session.way_back is not None:
                return RedirectResponse("/profiles/back", 303)   # signed in on this phone, and the records did not open
            return page(request, "choose", profiles=found, removed_key=request.query_params.get("removed", ""),
                        legacy_found=[str(path) for path in legacy_databases()])
        except (OSError, ValueError):
            return page(request, "choose", error="That folder could not be read. Choose another location.", status=400)

    @app.get("/profiles/tour")
    async def tour(request: Request):
        """How Lightning works (IV-11N1, IV-11AU): five scenes from Welcome; ?card= picks one, 1 to 5."""
        from lightning.samples.tour import REASONS, cards
        found = cards()
        asked = request.query_params.get("card", "1")
        n = int(asked) if asked.isdigit() and 1 <= int(asked) <= len(found) else 1
        card = found[n - 1]
        # The PC's three ways in are Welcome's; with a profile or a copy already here, Start fresh goes straight on.
        here = choices({})
        fresh = any(here.get(k) for k in ("profiles", "borrowed", "backups", "removed_count"))
        way_in = "/profiles/new" if fresh or getattr(request.state, "phone", False) else "/profiles?begin=1"
        response = river(request, "tour", card.stop, f"/profiles/tour?card={n - 1}" if n > 1 else "/profiles", n,
                     len(found), card=card, reasons=REASONS, way_in=way_in,
                     before=found[n - 2].stop if n > 1 else "hello", after=found[n].stop if n < len(found) else "")
        response.set_cookie(TOUR_SEEN, "1", max_age=60 * 60 * 24 * 365, httponly=True, secure=request.url.scheme == "https",
                            samesite="lax", path="/profiles")
        return response

    @app.post("/profiles/locale")
    async def save_gate_locale(request: Request):
        """Remember the locked-screen language separately from encrypted profile settings."""
        form = await request.form()
        locale = str(form.get("locale", "en"))
        locale = locale if locale in ("en", "ar") else "en"
        return_to = str(form.get("return_to", "/profiles"))
        if not return_to.startswith("/profiles") or return_to.startswith("//") or "\\" in return_to:
            return_to = "/profiles"
        response = RedirectResponse(return_to, 303)
        response.set_cookie("lightning_ui_locale", locale, max_age=60 * 60 * 24 * 365,
                            httponly=False, secure=request.url.scheme == "https", samesite="lax", path="/")
        return response

    @app.get("/profiles/new")
    async def new(request: Request):
        if session.container:
            return RedirectResponse("/profiles", 303)
        legacy = request.query_params.get("legacy", "")
        try:
            legacy_choice(legacy)
        except ProfileError as exc:
            return page(request, "setup", error=str(exc), status=400)
        return page(request, "setup", legacy=legacy)

    @app.post("/profiles/new")
    async def prepare(request: Request):
        form = await request.form()
        suggestion = str(form.get("suggestion", ""))
        # "Use this password" takes the suggested words as the password, typed by nobody.
        chosen = suggestion if form.get("use_suggestion") == "yes" else ""
        password = chosen or str(form.get("password", ""))
        confirm = chosen or str(form.get("confirm", ""))
        currency = str(form.get("currency", "EGP"))
        legacy = str(form.get("legacy", ""))
        def operation():
            pending = session.prepare(str(form.get("name", "")), password, confirm,
                                      str(form.get("question", "")), str(form.get("answer", "")), currency,
                                      legacy_source=legacy_choice(legacy))
            return page(request, "recovery-key", recovery=pending.recovery, name=pending.paths.profile.shown, owner=str(form.get("name", "")).strip(),
                        chosen_password=chosen)  # r62 O3: no file path; the key is the one thing on this page
        return await action(request, "setup", operation, name=str(form.get("name", "")), suggestion=suggestion,
                            question=str(form.get("question", "")), currency=currency, legacy=legacy)

    @app.get("/profiles/ready")
    async def ready(request: Request):
        """The last stop of a new profile's setup (IV-11AU): morning, your name, and the way to Home."""
        if session.container is None:
            return RedirectResponse("/profiles", 303)
        return river(request, "ready", "ready", name=session.name)

    @app.post("/profiles/confirm")
    async def confirm(request: Request):
        if session.pending is None:
            return page(request, "setup", error="Setup expired. Create the profile again.", status=400)
        pending = session.pending
        # Owner, 2026-10-06: the key is shown once and confirmed with a press, not typed back.
        def operation():
            session.confirm(pending.recovery)
            # IV-11N2: on the phone a new profile goes on to setup's step 3; an imported old file opens as it is.
            if getattr(request.state, "phone", False) and pending.legacy_source is None:
                return RedirectResponse("/start", 303)
            if pending.legacy_source is not None:
                return None
            # The PC's new profile speaks the language chosen on its first screen, as the phone's does (/start).
            if request.cookies.get("lightning_ui_locale") == "ar":
                from lightning.workflows.save import settled_write
                with settled_write(session.container):
                    session.container.settings.set("locale", "ar")
            return RedirectResponse("/profiles/ready", 303)
        return await action(request, "recovery-key", operation,
                            recovery=pending.recovery, name=pending.paths.profile.shown if pending.paths.profile else "")

    @app.get("/profiles/open-file")
    async def open_file_page(request: Request):
        if session.container:
            return RedirectResponse("/profiles", 303)
        return page(request, "open-file")

    @app.post("/profiles/open-file")
    async def open_file(request: Request):
        """Bring a profile file in (BT-2AI2): it becomes a new profile here and opens. The upload is written to a
        private temporary file in the profiles folder, checked there, and deleted whatever happens."""
        import os
        import secrets
        from .http import PROFILE_FILE_PATH
        from .profile_file import MAX_BYTES, TOO_LARGE, read_profile_file
        if session.container:
            return RedirectResponse("/profiles", 303)
        assert request.url.path == PROFILE_FILE_PATH
        form = await request.form(max_files=1, max_fields=10)
        upload, password = form.get("profile"), str(form.get("password", ""))

        def operation():
            if not hasattr(upload, "file") or not getattr(upload, "filename", ""):
                raise ProfileError("Choose a profile file to open.")
            session.root.mkdir(parents=True, exist_ok=True)
            incoming = session.root / f".incoming-{secrets.token_hex(12)}.partial"
            try:
                descriptor = os.open(incoming, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                size = 0
                with os.fdopen(descriptor, "wb") as target:
                    for block in iter(lambda: upload.file.read(1024 * 1024), b""):
                        size += len(block)
                        if size > MAX_BYTES:
                            raise ProfileError(TOO_LARGE)
                        target.write(block)
                opened = read_profile_file(incoming, password, session.root)
            finally:
                incoming.unlink(missing_ok=True)
            selected = str(opened.paths.db_path)
            role = SessionRole.READER if opened.review_copy or devices.role_for(selected) == "reader" else SessionRole.HOME
            session.unlock(selected, password, role=role)
            if session.journal is None:
                devices.after_unlock(session.paths)
        return await action(request, "open-file", operation)

    @app.post("/profiles/cancel")
    async def cancel(request: Request):
        session.pending = None
        return RedirectResponse("/profiles", 303)

    @app.get("/profiles/unlock")
    async def unlock_page(request: Request):
        if session.container:
            return RedirectResponse("/profiles", 303)
        return page(request, "unlock", selected=request.query_params.get("db", ""))

    @app.post("/profiles/unlock")
    async def unlock(request: Request):
        form = await request.form()
        selected = str(form.get("db", ""))
        role = SessionRole.READER if devices.role_for(selected) == "reader" else SessionRole.HOME

        def operation():
            session.unlock(selected, str(form.get("password", "")), role=role)
            if session.journal is None:
                devices.after_unlock(session.paths)
            keep_signed_in(form)
        if form.get("from") == "start":  # the start page's own card: a refusal shows there, unless it needs a repair
            try:
                operation()
            except CannotOpen:
                return RedirectResponse("/profiles/back", 303)
            except RestoreNeedsRepair as exc:
                return page(request, "unlock", error=str(exc), status=400, selected=selected, restore_repair=True, finish_setup=True)
            except ProfileError as exc:
                if str(exc).startswith(("The password is incorrect", "Too many wrong tries")):
                    return page(request, "choose", error=str(exc), status=400, selected_db=selected)
                return page(request, "unlock", error=str(exc), status=400, selected=selected, finish_setup=True)
            except Exception as exc:
                return page(request, "unlock", error=could_not_finish(exc), status=400, selected=selected)
            app.state.container = session.container
            return RedirectResponse("/", 303)
        return await action(request, "unlock", operation, selected=selected)

    def fingerprint_offered(selected: str) -> bool:
        """The unlock screen's "Use fingerprint": only on the phone, with a slot for this profile and a phone
        that can ask for the fingerprint now."""
        if fingerprint is None or not selected or session.container is not None:
            return False
        try:
            profile_id, _ = session.fingerprint_target(selected)
        except (ProfileError, OSError, ValueError):
            return False
        return bool(profile_id) and fingerprint.offered(profile_id)

    @app.post("/profiles/unlock/fingerprint")
    async def unlock_fingerprint(request: Request):
        """The password screen's other way in. The prompt waits for the person on a worker thread; cancelling
        leaves the password screen as it was, and no attempt is counted."""
        from lightning.security.biometric import Outcome
        form = await request.form()
        selected = str(form.get("db", ""))
        role = SessionRole.READER if devices.role_for(selected) == "reader" else SessionRole.HOME
        try:
            profile_id, ident = session.fingerprint_target(selected) if fingerprint is not None else ("", "")
        except (ProfileError, OSError, ValueError) as exc:
            return page(request, "unlock", error=str(exc), status=400, selected=selected)
        if not profile_id:
            return page(request, "unlock", selected=selected, status=400,
                        error="Fingerprint unlock is not available now. Unlock with your password.")
        result = await asyncio.to_thread(fingerprint.unlock, profile_id, ident)
        if result.outcome is Outcome.OK:
            def operation():
                session.unlock_with_key(selected, result.key, role=role)
                if session.journal is None:
                    devices.after_unlock(session.paths)
            return await action(request, "unlock", operation, selected=selected)
        # The login screen it was asked from, or the password screen's own page.
        mode, at = ("choose", dict(selected_db=selected)) if form.get("from") == "start" else ("unlock", dict(selected=selected))
        if result.outcome is Outcome.CANCELLED:
            return page(request, mode, **at)
        if result.outcome in (Outcome.INVALIDATED, Outcome.MISMATCH):
            return page(request, mode, notice=result.message, **at)
        return page(request, mode, status=400, error=result.message, **at)

    def fingerprint_page(request: Request, *, status=200, error="", notice=""):
        from lightning.ui import web
        profile_id = session.paths.profile.profile_id if session.paths is not None and session.paths.profile else ""
        return web.render(request, "phone/fingerprint.html", status, csrf=session.csrf, error=error, notice=notice,
                          fingerprint_on=bool(profile_id) and fingerprint.enabled(profile_id))

    def fingerprint_possible() -> bool:
        return (fingerprint is not None and session.container is not None and session.borrowed is None
                and session.paths is not None and session.paths.profile is not None and fingerprint.available())

    @app.get("/profiles/fingerprint")
    async def fingerprint_get(request: Request):
        if not fingerprint_possible():
            return RedirectResponse("/settings" if session.container else "/profiles", 303)
        return fingerprint_page(request)

    @app.post("/profiles/fingerprint")
    async def fingerprint_post(request: Request):
        """Settings › This phone › Unlock with fingerprint. On needs the profile open and its password typed
        again, then the fingerprint prompt; off deletes the slot and the Keystore key."""
        from lightning.security.biometric import ENROL_MESSAGES, Outcome
        if not fingerprint_possible():
            return RedirectResponse("/settings" if session.container else "/profiles", 303)
        form = await request.form()
        profile_id = session.paths.profile.profile_id
        if form.get("return_to") == "/start/phone":  # setup's step 6 (IV-11N2): the answer shows there
            from lightning.ui.web import redirect
            try:
                key = session.prove_password(str(form.get("password", "")))
            except ProfileError as exc:
                return redirect("/start/phone", str(exc))
            outcome = await asyncio.to_thread(fingerprint.enrol, profile_id, key)
            return redirect("/start/phone", "Fingerprint unlock is on. Your password still works."
                            if outcome is Outcome.OK else ENROL_MESSAGES[outcome])
        if form.get("action") == "off":
            await asyncio.to_thread(fingerprint.disable, profile_id)
            return fingerprint_page(request, notice="Fingerprint unlock is off. Your password still unlocks this profile.")
        try:
            key = session.prove_password(str(form.get("password", "")))
        except ProfileError as exc:
            return fingerprint_page(request, status=400, error=str(exc))
        outcome = await asyncio.to_thread(fingerprint.enrol, profile_id, key)
        if outcome is Outcome.OK:
            return fingerprint_page(request, notice="Fingerprint unlock is on. Your password still works.")
        return fingerprint_page(request, status=400, error=ENROL_MESSAGES[outcome])

    def known_question(selected: str) -> str:
        try:
            return session.question(selected)
        except (ProfileError, OSError, ValueError):
            return ""

    @app.get("/profiles/recover")
    async def recover_page(request: Request):
        if session.container:
            return RedirectResponse("/profiles", 303)
        selected = request.query_params.get("db", "")
        question = known_question(selected)
        return page(request, "recover", selected=selected, question=question,
                    error="" if question else "This profile's key file is missing or damaged, so it cannot be recovered here.")

    @app.post("/profiles/recover")
    async def recover(request: Request):
        form = await request.form()
        selected = str(form.get("db", ""))
        def operation():
            session.recover(selected, str(form.get("recovery", "")), str(form.get("answer", "")),
                            str(form.get("password", "")), str(form.get("confirm", "")))
            return page(request, "unlock", selected=selected, notice="Password reset. Unlock with your new password.")
        return await action(request, "recover", operation, selected=selected, question=known_question(selected))

    @app.post("/profiles/password")
    async def password(request: Request):
        form = await request.form()
        def operation():
            session.change_password(str(form.get("proof", "")), str(form.get("password", "")), str(form.get("confirm", "")))
            return page(request, "manage", notice="Password changed. Your recovery key and security question are unchanged.")
        return await action(request, "manage", operation)

    @app.post("/profiles/question")
    async def question(request: Request):
        form = await request.form()
        def operation():
            session.change_question(str(form.get("recovery", "")), str(form.get("question", "")), str(form.get("answer", "")))
            return page(request, "manage", notice="Security question changed. Your password and recovery key are unchanged.")
        return await action(request, "manage", operation)

    @app.post("/profiles/recovery-key")
    async def recovery_key(request: Request):
        form = await request.form()
        def operation():
            pending = session.prepare_recovery_key(str(form.get("answer", "")))
            return page(request, "manage", new_recovery=pending.recovery)
        return await action(request, "manage", operation)

    @app.post("/profiles/recovery-key/confirm")
    async def confirm_recovery_key(request: Request):
        pending = session.pending_recovery
        def operation():
            session.confirm_recovery_key(pending.recovery if pending else "")
            return page(request, "manage", notice="New recovery key saved. The old one no longer works.")
        return await action(request, "manage", operation, new_recovery=pending.recovery if pending else "")

    screens.page, screens.action = page, action
    screens.fingerprint_possible, screens.fingerprint_page = fingerprint_possible, fingerprint_page
    return screens
