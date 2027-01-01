"""Records that do not open go back to a kept copy with one button (3.3), and the open profile to an earlier day."""
from __future__ import annotations

import re
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from lightning.database import backup as backups
from lightning.database import migrator
from lightning.runtime.app import profile_app
from lightning.runtime.http import Credentials
from lightning.runtime.session import ProfileSession
from test_profile_app import PASSWORD, create, token
from test_restore_over_damage import DAMAGE


class App:
    def __init__(self, root, *, phone=True):
        self.cfg = Credentials("http://127.0.0.1:9931")
        self.app = profile_app(self.cfg, root, phone=phone)
        self.client = TestClient(self.app, base_url=self.cfg.origin, headers={"Origin": self.cfg.origin})
        self.client.__enter__()
        self.client.get("/__launch", params={"code": self.cfg.launch_code})

    @property
    def session(self) -> ProfileSession:
        return self.app.session

    def close(self):
        self.client.__exit__(None, None, None)

    def unlock(self, live, **more):
        page = self.client.get("/profiles")
        return self.client.post("/profiles/unlock", data={"csrf": token(page.text), "db": str(live), "password": PASSWORD, **more})

    def back(self, page, copy=""):
        name = copy or re.search(r'name="copy" value="([^"]+)"', page.text).group(1)
        return self.client.post("/profiles/back", data={"csrf": token(page.text), "copy": name})

    def mark(self, value):
        self.client.portal.call(self.session.container.settings.set, "way_back_marker", value)

    def marker(self):
        return self.client.portal.call(self.session.container.settings.get, "way_back_marker")

    def wait_for_copy(self):
        gate, paths, deadline = self.app.app, self.session.paths, time.monotonic() + 10
        # The file is there a moment before the copy is done, and a page opened in between starts no other one.
        while not backups.backed_up_today(paths.backups_dir, paths.db_path) or not (gate.daily_task is None or gate.daily_task.done()):
            assert time.monotonic() < deadline
            time.sleep(0.05)

    def back_up(self):
        return self.client.portal.call(self.session.container.backup_now)


@pytest.fixture
def app(tmp_path):
    app = App(tmp_path / "profiles")
    create(app.client, "Mohab")
    app.client.get("/")
    app.wait_for_copy()   # the day's own
    yield app
    app.close()


def damaged(app, damage=DAMAGE["one byte"]):
    live = app.session.paths.db_path
    app.mark("in the copy")
    app.back_up()
    app.mark("later")
    app.client.portal.call(app.session.close)
    damage(live)
    return live


@pytest.mark.parametrize("damage", DAMAGE)
@pytest.mark.parametrize("start", ["", "start"])
def test_a_damaged_file_goes_back_with_one_button(app, damage, start):
    live = damaged(app, DAMAGE[damage])
    page = app.unlock(live, **{"from": start})
    assert page.url.path == "/profiles/back" and "Your records are safe" in page.text and "Their file is damaged" in page.text
    assert 'type="password"' not in page.text and page.text.count('type="submit">Go back<') == 1
    home = app.back(page)
    assert home.url.path == "/", home.text[-800:]
    assert app.marker() == "in the copy" and app.session.way_back is None
    assert list(live.parent.glob("backups/.lightning-damaged-*.db")) and not list(live.parent.glob(".way-back-*"))


def test_with_no_good_copy_nothing_is_promised(app):
    live = damaged(app)
    copy, *others = backups.list_backups(live.parent / "backups", live)
    for each in (copy, *others):
        DAMAGE["first page"](each.path)
    page = app.unlock(live)
    assert "Your records did not open" in page.text and "are safe" not in page.text
    assert "Try again" in page.text and "Open a profile file" in page.text
    chosen = app.client.get("/profiles/back", params={"copy": copy.path.name})
    refused = app.back(chosen)
    assert refused.status_code == 400 and "That copy does not open. Nothing was changed." in refused.text


def test_an_update_that_fails_on_todays_records_goes_back_to_a_day_it_can_read(app, monkeypatch, tmp_path):
    live = app.session.paths.db_path
    app.back_up()
    app.mark("breaks the update")
    app.client.portal.call(app.session.close)
    folder = tmp_path / "next"
    shutil.copytree(migrator.MIGRATIONS_DIR, folder)
    new = migrator.BUNDLED_LATEST_VERSION + 1
    (folder / f"{new:04d}_next_release.sql").write_text(
        "CREATE TABLE next_release(value TEXT CHECK(value NOT LIKE '%breaks%'));\n"
        "INSERT INTO next_release SELECT value FROM settings WHERE key='way_back_marker';")
    monkeypatch.setattr(migrator, "MIGRATIONS_DIR", folder)
    monkeypatch.setattr(migrator, "BUNDLED_LATEST_VERSION", new)
    before = live.read_bytes()
    page = app.unlock(live)
    assert "The update did not finish" in page.text and live.read_bytes() == before
    assert app.back(page).url.path == "/" and app.marker() == ""
    assert "Before the update" in app.client.get("/profiles/back/days").text


def test_a_full_disk_a_wrong_password_and_an_old_key_offer_no_way_back(app, monkeypatch):
    live = damaged(app, lambda path: None)
    from lightning.runtime import session, way_back

    def full(*args, **kwargs):
        raise RuntimeError("database or disk is full")
    with monkeypatch.context() as patch:
        patch.setattr(session, "build", full)
        assert "The operation could not finish." in app.unlock(live, **{"from": "start"}).text
    assert app.session.way_back is None
    assert app.client.get("/profiles/back").url.path == "/profiles"
    DAMAGE["one byte"](live)
    page = app.unlock(live)
    monkeypatch.setattr(way_back.time, "monotonic", lambda now=time.monotonic: now() + way_back.HOLD_SECONDS)
    assert app.back(page, copy="x").url.path == "/profiles" and app.session.way_back is None


def test_the_open_profile_goes_back_to_an_earlier_day_and_forward_again(app):
    app.mark("first")
    older = app.back_up()
    app.mark("second")
    sheet = app.client.get("/settings").text
    assert 'href="/profiles/back/days"' in sheet and "On this phone" in sheet
    days = app.client.get("/profiles/back/days")
    assert older.name in days.text and "Pick a day" in days.text
    page = app.client.get("/profiles/back", params={"copy": older.name})
    assert "What you added after it stays in Backups" in page.text
    assert app.back(page).url.path == "/" and app.marker() == "first"
    forward = re.search(r'copy=([^"]+)"><b>[^<]*</b><span>Before you went back', app.client.get("/profiles/back/days").text).group(1)
    assert app.back(app.client.get("/profiles/back", params={"copy": forward})).url.path == "/"
    assert app.marker() == "second"
    assert app.back(page, copy="../../keys.json").status_code in (400, 403)


def test_a_copy_that_does_not_open_leaves_the_open_profile_as_it_was(app):
    app.mark("now")
    copy = app.back_up()
    DAMAGE["first page"](copy)
    refused = app.back(app.client.get("/profiles/back", params={"copy": copy.name}))
    assert refused.status_code == 400 and app.marker() == "now"


def test_a_profile_left_open_for_days_still_gets_its_daily_copy(app, monkeypatch):
    paths = app.session.paths
    before = len(backups.list_backups(paths.backups_dir, paths.db_path))
    monkeypatch.setattr(backups, "_today", lambda: "2031-05-06")
    app.client.get("/")
    app.wait_for_copy()
    app.client.get("/")
    assert len(backups.list_backups(paths.backups_dir, paths.db_path)) == before + 1


def test_when_reads_as_people_say_it(monkeypatch):
    from datetime import date
    from lightning.ui import date_text
    monkeypatch.setattr(date_text, "_today", lambda: date(2026, 12, 29))
    say = date_text.moment_text
    assert say("2026-12-29", "21:40") == "Today, 9:40\u00a0PM" and say("2026-12-29", "21:40", inside=True) == "9:40\u00a0PM"
    assert say("2026-12-28", "00:05", inside=True) == "yesterday, 12:05\u00a0AM" and say("2026-11-08", "12:00") == "8 Nov, 12:00\u00a0PM"
    assert say("2026-12-29", "21:40", "ar").endswith("٩:٤٠\u00a0م") and say("2026-11-08") == "8 Nov"


@pytest.mark.parametrize("first", ["/", "/transactions"])
def test_opening_a_profile_does_not_wait_for_the_days_copy(app, monkeypatch, first):
    live = app.session.paths.db_path
    folder = app.session.paths.backups_dir
    app.client.portal.call(app.session.close)
    monkeypatch.setattr(backups, "_today", lambda: "2099-01-02")
    page = app.client.get("/profiles")
    opened = app.client.post("/profiles/unlock", data={"csrf": token(page.text), "db": str(live), "password": PASSWORD},
                             follow_redirects=False)
    assert opened.status_code == 303 and app.session.container is not None
    assert not backups.backed_up_today(folder, live)   # nobody waited for it
    assert app.client.get(first).status_code == 200
    app.wait_for_copy()                                # and the first page, whichever it is, brings it
