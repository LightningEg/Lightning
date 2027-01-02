"""The Android probe's Python side, run on Linux before it goes to the phone.

The probe serves the shared runtime (`Host`, `profile_app`) on a copy of the dummy profile; the phone's WebView then
unlocks it through the real form. Here an HTTP client takes the WebView's place."""
import http.cookiejar
import importlib
import re
import shutil
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "tests" / "fixtures" / "roundtrip"


@pytest.fixture
def probe(tmp_path, monkeypatch):
    package = tmp_path / "packages" / "roundtrip_fixture"
    shutil.copytree(FIXTURE, package)
    (package / "__init__.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path / "packages"))
    monkeypatch.syspath_prepend(str(ROOT / "android" / "app" / "src" / "main" / "python"))
    sys.modules.pop("probe", None)
    module = importlib.import_module("probe")
    yield module
    module.stop_quietly()


def test_pages_render_and_alignment_is_reported(probe):
    from lightning.runtime.selfcheck import FINANCE_PAGES

    pages = len(FINANCE_PAGES) + 1  # and the first account's own page
    assert re.match(rf"OK  04c pages render: {pages} pages and \d+ app files", probe._check("04c pages render", probe._pages))
    line = probe._check("04c 16 KB pages", probe._sixteen_kb)
    assert "app libraries loaded" in line  # Linux wheels may be 4 KB-aligned; the phone's must not be


def test_serve_unlock_overview_and_shutdown(probe, tmp_path):
    from lightning.runtime.roundtrip import PASSWORD

    launch = probe.serve(tmp_path / "files")
    assert probe._served[1].startswith("OK  04c server guards: refused no session cookie")
    origin = launch.split("/__launch")[0]
    browser = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    assert "Dummy" in browser.open(launch).read().decode()  # the profile chooser lists the dummy profile
    unlock = browser.open(origin + "/profiles/unlock?db=" + urllib.parse.quote(str(probe._paths.db_path))).read().decode()
    selected = re.search(r'name="db" value="([^"]+)"', unlock).group(1)
    csrf = re.search(r'name="csrf" value="([^"]+)"', unlock).group(1)
    form = urllib.parse.urlencode({"csrf": csrf, "db": selected, "password": PASSWORD}).encode()
    request = urllib.request.Request(origin + "/profiles/unlock", data=form, headers={"Origin": origin})
    overview = browser.open(request)
    assert urllib.parse.urlparse(overview.geturl()).path == "/"
    assert "CIB Payroll" in overview.read().decode()
    report = probe.stop()
    assert "OK  04c shutdown: stopped in" in report and "never unlocked" not in report
    assert probe._host is None


def test_phone_app_entry_serves_the_profiles_and_reports_when_it_must_listen(tmp_path, monkeypatch):
    """`lightning_android` is what MainActivity and SyncService call."""
    monkeypatch.syspath_prepend(str(ROOT / "android" / "app" / "src" / "main" / "python"))
    sys.modules.pop("lightning_android", None)
    phone = importlib.import_module("lightning_android")
    try:
        launch = phone.start(str(tmp_path / "files"))
        assert "/__launch?code=" in launch
        # BT-11AE: a window rebuilt before it opened the link gets the same link, not a page that refuses it
        assert phone.start(str(tmp_path / "files")) == launch
        phone._host.credentials.expires = 0  # expired unused: a fresh single-use link
        fresh = phone.start(str(tmp_path / "files"))
        assert "/__launch?code=" in fresh and fresh != launch
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        assert opener.open(fresh).status == 200  # the window opens it: the profiles page
        assert phone.start(str(tmp_path / "files")) == phone._host.origin + "/"  # reopening needs no new launch link
        assert phone.background_note() == ""  # nothing paired or lent: the phone may sleep
    finally:
        if phone._host is not None:
            phone._host.stop()


def test_two_windows_starting_at_once_share_one_server(tmp_path, monkeypatch):
    """BT-11AE: a window rebuilt while Python starts calls `start` again; the lock keeps it to one server."""
    import threading
    monkeypatch.syspath_prepend(str(ROOT / "android" / "app" / "src" / "main" / "python"))
    sys.modules.pop("lightning_android", None)
    phone = importlib.import_module("lightning_android")
    urls = []
    try:
        threads = [threading.Thread(target=lambda: urls.append(phone.start(str(tmp_path / "files")))) for _ in range(3)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(120)
        assert len(urls) == 3 and len(set(urls)) == 1, urls
    finally:
        if phone._host is not None:
            phone._host.stop()


def test_the_listener_for_the_pc_ends_after_its_minutes(monkeypatch):
    """r64, 11AG: Play's dataSync type is for a transfer the person waits on. A pairing or a lent ledger keeps the
    listener ten minutes after leaving the app; a hand-back that has arrived, thirty; a copy needing repair, none."""
    from types import SimpleNamespace

    import lightning.runtime.devices as devices
    from lightning.sync.state import HomeState
    monkeypatch.syspath_prepend(str(ROOT / "android" / "app" / "src" / "main" / "python"))
    sys.modules.pop("lightning_android", None)
    phone = importlib.import_module("lightning_android")
    monkeypatch.setattr(devices, "home_state_line", lambda node: f"line {node.model.state}")

    def with_nodes(*states, pairing=False):
        pending = SimpleNamespace(paired_name="") if pairing else None
        nodes = [SimpleNamespace(model=SimpleNamespace(state=s)) for s in states]
        monkeypatch.setattr(phone, "_devices", SimpleNamespace(server=object(), desk=SimpleNamespace(pending=pending),
                                                               home_nodes=lambda: nodes))

    with_nodes(pairing=True)
    assert phone.background_note() == "Waiting for your PC to pair" and phone.background_note(10) == ""
    with_nodes(HomeState.LENT)
    assert phone.background_note(9) == "line LENT" and phone.background_note(10) == ""
    with_nodes(HomeState.NEEDS_REPAIR)
    assert phone.background_note() == ""  # nothing to move
    with_nodes(HomeState.RETURN_RECEIVED)
    assert phone.background_note(29) == "line RETURN_RECEIVED" and phone.background_note(30) == ""
