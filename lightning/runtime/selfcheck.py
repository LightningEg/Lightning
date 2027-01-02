"""Frozen-app acceptance using a disposable household, never user data."""
import asyncio
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from lightning.ui.sections import PC_SECTIONS
from lightning.ui.web import UI_DIR, create_app

from .session import ProfileSession

# Every page of the PC's side menu and the pages the main ones open, rendered from the bundle on an encrypted
# synthetic profile. A template, static file or module missing from the build fails here, not on a user's PC. The app
# is put together as the PC gets it (mount_pc), or the main pages checked would be the older ones it no longer shows.
# Zakat is off in a new profile and only leads to Settings.
FINANCE_PAGES = tuple(dict.fromkeys((
    *(tab.href for section in PC_SECTIONS for tab in section.tabs
      if tab.key != "zakat"), "/money", "/accounts/new", "/activity", "/todo",
    "/plan/afford", "/plan/upcoming", "/investments/changed", "/birdview/expenses/month",
    "/birdview/expenses/categories", "/birdview/expenses/payees")))
_STATIC_LINK = re.compile(r'(?:href|src)="(/static/[^"?#]+)')
_FONT_URL = re.compile(r"url\(\s*['\"]?\./([^'\")]+)")


def get(app, path: str) -> tuple[int, bytes]:
    """One GET request through the app in this thread, with no server, network or HTTP client: (status, body).

    The encrypted database only answers on the thread that opened it, and every finance route is
    async, so the whole request runs on this thread's event loop. It behaves as an HTTP client's ASGI
    transport does: the request is received once, and any later receive (a disconnect listener) waits
    until the response is complete, then reports the client gone, so nothing waits forever. The shipped
    apps carry no HTTP client (httpx is a test tool, excluded from the Windows build), so it uses none."""
    route, _, query = path.partition("?")
    scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"}, "http_version": "1.1",
             "method": "GET", "scheme": "http", "path": route, "raw_path": route.encode(), "root_path": "",
             "query_string": query.encode(), "headers": [(b"host", b"127.0.0.1")],
             "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 80)}
    status, body = 0, []

    async def request():
        complete = asyncio.Event()
        asked = False

        async def receive():
            nonlocal asked
            if not asked:
                asked = True
                return {"type": "http.request", "body": b"", "more_body": False}
            await complete.wait()
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            elif message["type"] == "http.response.body":
                body.append(message.get("body", b""))
                if not message.get("more_body", False):
                    complete.set()

        try:
            await app(scope, receive, send)
        finally:
            complete.set()

    asyncio.run(request())
    return status, b"".join(body)


def finance_page_checks(container) -> dict[str, bool]:
    """Render each finance page and every app file the Overview and the font sheet name."""
    from lightning.demo import build_demo  # an offline sample household, so pages have content
    from lightning.ui.pc import mount_pc

    if not container.accounts.list():
        build_demo(container)
    app = create_app(container)
    mount_pc(app)
    checks: dict[str, bool] = {}
    pages = list(FINANCE_PAGES)
    first_account = next(iter(container.accounts.list()), None)
    if first_account is not None:
        pages.append(f"/accounts/{first_account.id}")
    static: set[str] = set()
    for path in pages:
        started = perf_counter()
        try:
            status, body = get(app, path)
        except Exception:  # an unexpected error, a missing module included: the report names this page
            status, body = 0, b""
        text = body.decode("utf-8", "replace")
        checks[f"page {path}"] = (status == 200 and "</html>" in text and "Traceback" not in text
                                  and perf_counter() - started < 30)
        static.update(_STATIC_LINK.findall(text))
    fonts = (UI_DIR / "static" / "fonts" / "fonts.css").read_text(encoding="utf-8")
    static.update(f"/static/fonts/{name}" for name in _FONT_URL.findall(fonts))
    checks["static files linked"] = bool(static)
    for path in sorted(static):
        status, body = get(app, path)
        checks[f"file {path}"] = status == 200 and bool(body)
    return checks


def run_profile_checks() -> dict[str, bool]:
    checks = {"profile_resources": all((UI_DIR / item).is_file() for item in (
        "templates/profiles.html", "static/profiles.css", "static/session.js",
        "static/app.js", "static/fonts/fonts.css",
        "templates/onboarding/base.html", "templates/onboarding/nile.html", "static/nile.css", "static/onboarding.js",
    )), "profile_setup": False, "profile_reopen": False, "profile_recovery": False,
              "finance_routes": False, "profile_backup": False}
    with TemporaryDirectory(prefix="lightning-profile-check-") as folder:
        session = ProfileSession(Path(folder) / "Profiles", hidden=Path(folder) / "recovery")
        try:
            session.create("Synthetic household", "temporary synthetic password", "temporary synthetic password", "4071")
            path = session.paths.db_path
            session.container.settings.set("profile_check", "synthetic marker")
            checks["profile_setup"] = path.is_file() and b"synthetic marker" not in path.read_bytes()
            app = create_app(session.container)
            checks["finance_routes"] = (str(app.url_path_for("dashboard")) == "/"
                                        and str(app.url_path_for("new_account")) == "/accounts/new")
            checks.update(finance_page_checks(session.container))
            session.close()
            session.unlock(str(path), "temporary synthetic password")
            checks["profile_reopen"] = session.container.settings.get("profile_check") == "synthetic marker"
            checks["profile_backup"] = bool(session.container.backup_files())
            session.close()
            session.recover(str(path), "4071", "recovered synthetic password", "recovered synthetic password")
            session.unlock(str(path), "recovered synthetic password")
            checks["profile_recovery"] = session.container.settings.get("profile_check") == "synthetic marker"
        finally:
            session.close()
    return checks
