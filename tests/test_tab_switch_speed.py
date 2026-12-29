"""Moving between tabs on the phone (owner, 2026-12-29: about 3 seconds on 3.3.0). Three things made it slow: each page read
the whole ledger again though nothing had changed, templates were compiled after every start, and every page waited while a
copy for Google was written. Milliseconds differ by machine, so these count reads, compilations and the order of events."""
import asyncio
import contextlib
import re

import jinja2
import pytest
from fastapi.testclient import TestClient

import lightning.ui.web as web
from lightning.core.memo import request_cache
from lightning.samples import load_mohab_2026
from lightning.ui import compiled_pages
from lightning.ui.phone.router import mount_phone

TABS = ("/", "/birdview/expenses", "/plan", "/money", "/investments")
OTHERS = ("/budget", "/activity", "/money/accounts", "/plan/upcoming", "/plan/reserves", "/plan/loans", "/plan/recurring", "/todo",
          "/financial-health", "/categories", "/settings", "/transactions", "/accounts/1", "/investments/holdings",
          "/birdview/expenses?period=all", "/budget?month=2026-08", "/zakat", "/reports", "/checks")
READS_AGAIN = 60       # a tab opened again with nothing recorded since; before, 170 to 400
ONCE = re.compile(r'nonce="[^"]*"|name="submission" value="[0-9a-f]*"')


def _pc(c):
    from lightning.ui.pc import mount_pc
    app = web.create_app(c)
    mount_pc(app)
    return TestClient(app)


def _phone(c):
    inner = web.create_app(c)
    mount_phone(inner)

    async def app(scope, receive, send):
        if scope["type"] == "http":
            scope.setdefault("state", {})["phone"] = True
        return await inner(scope, receive, send)
    return TestClient(app)


@pytest.fixture
def sample(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    return c


def test_a_tab_opened_again_barely_reads_the_records(sample, monkeypatch):
    c, original, statements = sample, type(sample.db).conn.fget, []

    def traced(db):
        conn = original(db)
        conn.set_trace_callback(statements.append)
        return conn
    with _phone(c) as phone:
        for path in TABS * 2:
            assert phone.get(path).status_code == 200
        monkeypatch.setattr(type(c.db), "conn", property(traced))
        for path in TABS:
            statements.clear()
            phone.get(path)
            reads = sum(sql.lstrip().upper().startswith(("SELECT", "WITH")) for sql in statements)
            assert reads <= READS_AGAIN, f"{path} opened again read the records {reads} times"


@pytest.mark.parametrize("on_phone", (True, False))
def test_kept_figures_never_change_a_page(sample, monkeypatch, on_phone):
    """Every page, after any other, reads the same as one worked out from nothing; and no page alters a figure it was given."""
    c = sample

    def look(path):
        browser.cookies.clear()   # the PC remembers the last period picked; here each page is opened afresh
        return ONCE.sub("", browser.get(path).text)
    with _phone(c) if on_phone else _pc(c) as browser:
        pages = [path for path in TABS + OTHERS if browser.get(path).status_code == 200]
        assert set(TABS) <= set(pages) and len(pages) > 15
        c.db.figures = None
        for path in pages:
            look(path)
        kept = {key: repr(value) for key, value in c.db.figures.values.items()}
        shown = [{path: look(path) for path in order} for order in (pages, pages[::-1])]
        assert shown[0] == shown[1]
        for key, before in kept.items():
            assert repr(c.db.figures.values[key]) == before, f"{key[0]} was altered by a page"
        monkeypatch.setattr(web, "request_cache", lambda _db, **_: contextlib.nullcontext())
        for path in pages:
            assert look(path) == shown[0][path], f"{path} differs with kept figures"


def test_kept_figures_go_with_a_save_another_connection_a_new_day_and_the_profile(tmp_path, monkeypatch):
    from lightning.bootstrap import build
    from lightning.database.connection import Database
    c = build(tmp_path / "kept.db")

    def kept():
        with request_cache(c.db, kept=True):
            c.settings.get("locale")
            return set(c.db.figures.values)

    def left():
        with request_cache(c.db, kept=True):
            c.db.figures.usable()
            return len(c.db.figures.values)
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    assert kept() and left()
    c.settings.set("locale", "ar")
    assert not left() and kept()
    other = Database(c.db.path)
    other.execute("UPDATE settings SET value='en' WHERE key='locale'")
    other.close()
    assert not left()
    with request_cache(c.db, kept=True):
        assert c.settings.get("locale") == "en"
    assert left()
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-03")
    assert not left() and kept()
    c.db.close()
    assert c.db.figures is None


def test_pages_open_while_a_copy_is_written_and_a_save_waits(tmp_path, monkeypatch):
    from lightning.runtime import profile_file
    from tests.test_google_copy import Phone, _created
    from threading import Event
    writing, finish, original = Event(), Event(), profile_file.write_profile_file

    def slow(*args, **kwargs):
        writing.set()
        assert finish.wait(30)
        return original(*args, **kwargs)
    with Phone(tmp_path / "phone", 9871) as phone:
        _created(phone.browser)
        monkeypatch.setattr(profile_file, "write_profile_file", slow)
        session = phone.app.gate.session
        phone.browser.get("/")   # starts the copy
        try:
            assert writing.wait(10)
            for path in ("/", "/plan", "/money"):
                assert phone.browser.get(path).status_code == 200
            assert not phone.app.gate.outside_task.done()

            async def save():
                asking = asyncio.create_task(phone.app.gate.change_role(session.role))
                await asyncio.sleep(.2)
                waited = not asking.done()
                finish.set()
                await asking
                return waited
            assert phone.browser.portal.call(save)
        finally:
            finish.set()
        phone.settle()
        assert len(phone.copies()) == 1


def test_templates_stay_compiled_between_starts_and_only_for_their_build(tmp_path, monkeypatch):
    compiled, original = [], jinja2.Environment.compile
    monkeypatch.setattr(jinja2.Environment, "compile", lambda self, source, name=None, *a, **k: (
        compiled.append(name), original(self, source, name, *a, **k))[1])

    def start(build):
        compiled.clear()
        env = web.templates.env.overlay()
        env.cache = jinja2.environment.create_cache(400)
        compiled_pages.keep(env, tmp_path, build)
        return compiled_pages.warm(env)
    for name in compiled_pages.MAIN:
        assert (web.UI_DIR / "templates" / name).is_file(), name
    assert start("3.3.1") > 20 and set(compiled_pages.MAIN) <= set(compiled)
    assert start("3.3.1") > 20 and not compiled
    assert start("3.3.2") > 20 and compiled and len(list(tmp_path.iterdir())) == 1
