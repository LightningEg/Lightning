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
AFTER_A_SAVE = {"/": 180, "/plan": 170, "/money": 145}  # the first draw once something was saved; before, 203, 183 and 155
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
    client = TestClient(app)
    client.inner = inner
    return client


@pytest.fixture
def sample(c, monkeypatch):
    monkeypatch.setenv("LIGHTNING_TODAY", "2026-10-02")
    load_mohab_2026(c)
    return c


def _count_reads(c, monkeypatch):
    """Follow every statement from now on; the answer counts the reads since it was last asked."""
    original, statements = type(c.db).conn.fget, []

    def traced(db):
        conn = original(db)
        conn.set_trace_callback(statements.append)
        return conn

    def reads():
        count = sum(sql.lstrip().upper().startswith(("SELECT", "WITH")) for sql in statements)
        statements.clear()
        return count
    monkeypatch.setattr(type(c.db), "conn", property(traced))
    return reads


def test_a_tab_opened_again_barely_reads_the_records(sample, monkeypatch):
    c = sample
    with _phone(c) as phone:
        for path in TABS * 2:
            assert phone.get(path).status_code == 200
        reads = _count_reads(c, monkeypatch)
        for path in TABS:
            reads()
            phone.get(path)
            assert (count := reads()) <= READS_AGAIN, f"{path} opened again read the records {count} times"


def test_the_first_page_after_a_save_asks_each_thing_once(sample, monkeypatch):
    c = sample
    with _phone(c) as phone:
        for path in TABS:
            assert phone.get(path).status_code == 200
        reads = _count_reads(c, monkeypatch)
        for number, (path, most) in enumerate(AFTER_A_SAVE.items()):
            c.settings.set("test_note", str(number))   # any save empties every kept figure
            reads()
            assert phone.get(path).status_code == 200
            assert (count := reads()) <= most, f"{path} after a save read the records {count} times"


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


def test_home_reads_a_bank_message_once_and_a_new_one_when_it_comes(sample):
    """The phone gives its newest message again at every visit: that wrote to the records and emptied the kept figures."""
    import time
    from tests.test_sms_imports import NBE_BUY, FakeSource
    c, received = sample, int(time.time() * 1000) - 3 * 3600 * 1000   # the inbox goes by the phone's own clock
    source, asked = FakeSource([("NBE", NBE_BUY, received)]), []
    source.since, inbox = lambda after: asked.append(after) or inbox(after), source.since
    with _phone(c) as phone:
        phone.inner.state.sms_source = source

        def rows_written():
            return phone.portal.call(lambda: c.db.conn.total_changes)   # on the app's own connection
        phone.get("/")
        assert len(c.sms_imports.waiting_messages()) == 1
        phone.get("/")   # its figures are kept from here on
        for path in ("/", "/plan", "/"):
            written, kept, times = rows_written(), set(c.db.figures.values), len(asked)
            assert phone.get(path).status_code == 200
            assert rows_written() == written, f"{path} wrote with no new message"
            assert kept and kept <= set(c.db.figures.values), f"{path} emptied the kept figures"
            assert len(asked) == times + (path == "/")   # Home did look at the inbox
        source.inbox.append(("NBE", NBE_BUY, received + 60_000))   # the same purchase again, a minute later
        phone.get("/")
        assert len(c.sms_imports.waiting_messages()) == 2
        written = rows_written()
        phone.get("/")
        assert rows_written() == written and len(c.sms_imports.waiting_messages()) == 2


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
