"""The copy Google's phone backup takes (3.3): one locked file per profile, a switch, and Welcome back on a new phone.

Android itself is played by `night`: it does what `GoogleBackupAgent.java` does and hands the folder to another phone."""
from __future__ import annotations

import re
import shutil
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from lightning.runtime import google_copy
from lightning.runtime.app import profile_app
from lightning.runtime.devices import Devices
from lightning.runtime.google_copy import GoogleCopy
from lightning.runtime.http import Credentials
from lightning.runtime.paths import discover_profiles
from lightning.security.four_numbers import HiddenKeys
from tests.test_phone_downloads import PASSWORD, SECRET, _created

FOUR = SECRET["four"]
ANDROID = Path(__file__).resolve().parents[1] / "android/app/src/main"


class Night:
    day, time, big = "", "", False

    def last(self):
        return self.day, self.time

    def too_big(self):
        return self.big


class Phone:
    """One phone's private files, with the app running on them."""

    def __init__(self, files: Path, port: int):
        self.files, self.bridge = files, Night()
        self.hidden = HiddenKeys(files / "appdata/recovery")
        self.google = GoogleCopy(self.bridge, files / "google-backup", files / "google-copy", files / "appdata/google-copy.json")
        self.came_back = self.google.bring_back(files / "Lightning", self.hidden)
        cfg = Credentials(f"http://127.0.0.1:{port}")
        self.app = profile_app(cfg, files / "Lightning", devices=Devices(files / "appdata", port=0), phone=True, google=self.google)
        self.browser = TestClient(self.app, base_url=cfg.origin, headers={"Origin": cfg.origin})
        self.code = cfg.launch_code

    def __enter__(self):
        self.browser.__enter__()
        self.browser.get("/__launch", params={"code": self.code})
        return self

    def __exit__(self, *exc):
        self.browser.__exit__(*exc)

    def copies(self):
        return sorted((self.files / "google-backup").glob("*.lightning"))

    def settle(self, path="/settings"):
        """A page, then the copy it started, then the page again."""
        self.browser.get(path)
        task = self.app.gate.outside_task
        if task is not None:
            async def wait():
                await task
            self.browser.portal.call(wait)
        return self.browser.get(path).text

    def post(self, path, **data):
        page = self.browser.get("/settings" if self.app.gate.session.container else "/profiles").text
        csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
        return self.browser.post(path, data={"csrf": csrf, **data})


def night(old: Phone, files: Path, *, halves=True):
    """Android's nightly backup of `old`, put back on a phone whose app files are `files`."""
    shutil.copytree(old.files / "google-backup", files / "google-backup")
    if halves:
        (files / "google-backup/keys").mkdir()
        for sealed in (old.files / "appdata/recovery").glob("*.json"):   # a development host does not seal
            shutil.copyfile(sealed, files / "google-backup/keys" / sealed.stem)


@pytest.fixture
def old(tmp_path):
    with Phone(tmp_path / "old", 9861) as phone:
        _created(phone.browser)
        phone.settle()
        yield phone


def test_a_copy_is_made_by_itself_and_the_switch_takes_it_away(old, monkeypatch):
    assert len(old.copies()) == 1
    page = old.browser.get("/settings").text
    assert "In your Google backup" in page and "Not yet" in page and re.search(r'id="google-on"[^>]*checked', page)
    first = old.copies()[0].read_bytes()
    old.settle()
    assert old.copies()[0].read_bytes() == first           # not again within the same hours
    later = google_copy.now().replace(hour=(google_copy.now().hour + google_copy.HOURS) % 24)
    monkeypatch.setattr(google_copy, "now", lambda: later)
    old.settle()
    assert len(old.copies()) == 1 and old.copies()[0].read_bytes() != first

    old.post("/profiles/google-copy", on="0")
    page = old.settle()
    assert old.copies() == [] and not re.search(r'id="google-on"[^>]*checked', page)
    assert (old.files / "google-backup/on.json").exists()   # so the next backup replaces the last one
    old.post("/profiles/google-copy", on=["0", "1"])
    old.settle()
    assert len(old.copies()) == 1


def test_a_deleted_profile_leaves_the_folder(old):
    old.post("/profiles/delete")
    old.browser.get("/profiles")
    assert old.copies() == [] and (old.files / "google-backup/on.json").exists()


def test_too_big_for_google_is_said_in_settings(old, monkeypatch):
    monkeypatch.setattr(google_copy, "LIMIT", 10)
    old.google.turn(True)
    assert "too big for Google" in old.settle()
    old.bridge.big = True
    monkeypatch.undo()
    assert old.google.status()["problem"] == google_copy.TOO_BIG


def test_a_new_phone_opens_with_the_four_numbers(old, tmp_path):
    assert not list((old.files / "google-backup").glob("keys*"))   # the digits are never left lying there
    night(old, tmp_path / "new")
    with Phone(tmp_path / "new", 9862) as new:
        assert new.came_back == 1 and not (new.files / "google-backup/keys").exists()
        page = new.browser.get("/profiles").text
        assert "Welcome back" in page and "Open my records" in page and 'name="four"' in page and "/tmp" not in page.split("<form", 1)[0]
        db = str(discover_profiles(new.files / "Lightning")[0].db_path)
        wrong = new.post("/profiles/welcome", db=db, four="9911", name="Home")
        assert wrong.status_code == 400 and "Those are not your 4 numbers." in wrong.text and "Welcome back" in wrong.text
        new.app.gate.session.attempts(new.app.gate.session._select(db)).succeeded()
        opened = new.post("/profiles/welcome", db=db, four=FOUR)
        assert opened.status_code == 200 and new.app.gate.session.container is not None
        new.settle()
        assert len(new.copies()) == 1 and new.google.welcome() == ""   # its own copy took the old one's place
        assert new.app.gate.session.recovery_state()[0] == "four"
        new.browser.portal.call(new.app.gate.session.prove_password, PASSWORD)   # the password stayed as it was


def test_without_the_hidden_half_the_password_still_opens_it(old, tmp_path):
    night(old, tmp_path / "new", halves=False)
    with Phone(tmp_path / "new", 9863) as new:
        page = new.browser.get("/profiles").text
        assert new.came_back == 1 and "Welcome back" not in page and 'name="password"' in page


def test_a_damaged_copy_or_a_phone_in_use_changes_nothing(old, tmp_path):
    night(old, tmp_path / "new")
    copy = next((tmp_path / "new/google-backup").glob("*.lightning"))
    copy.write_bytes(copy.read_bytes()[:-5000])
    assert Phone(tmp_path / "new", 9864).came_back == 0
    assert not discover_profiles(tmp_path / "new/Lightning")
    (old.files / "google-backup/keys").mkdir()              # a backup that was cut off
    assert old.google.bring_back(old.files / "Lightning", old.hidden) == 0
    assert not (old.files / "google-backup/keys").exists() and len(discover_profiles(old.files / "Lightning")) == 1


def test_android_may_take_only_this_folder_and_only_encrypted():
    manifest = (ANDROID / "AndroidManifest.xml").read_text()
    assert 'android:backupAgent=".GoogleBackupAgent"' in manifest and 'android:fullBackupContent="@xml/backup_rules"' in manifest
    rules = ET.parse(ANDROID / "res/xml/data_extraction_rules.xml").getroot()
    assert rules.find("cloud-backup").get("disableIfNoEncryptionCapabilities") == "true"
    older = ET.parse(ANDROID / "res/xml/backup_rules.xml").getroot()
    assert [node.get("requireFlags") for node in older] == ["clientSideEncryption"]
    for part in (*rules, older):
        assert [(node.tag, node.get("domain"), node.get("path")) for node in part] == [("include", "file", "google-backup/")]
    agent = (ANDROID / "java/org/lightning/app/GoogleBackupAgent.java").read_text()
    assert "FLAG_CLIENT_SIDE_ENCRYPTION_ENABLED" in agent and agent.index("super.onFullBackup") < agent.index("clear(halves);\n        }")
    assert '"lightning/hidden-recovery/v1:"' in agent and '"appdata/recovery"' in agent
